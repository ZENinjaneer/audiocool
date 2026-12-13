"""Qwen3-ASR 1.7B with the Qwen3 forced aligner, through Hugging Face Transformers.

It outputs punctuated, cased text but no timestamps, so a second, non-autoregressive
model (Qwen3-ForcedAligner-0.6B) places each word in the audio (80 ms resolution).
"""

from __future__ import annotations

import gc
import logging
import math
import re
import unicodedata

import numpy as np

from .base import SR, Cancelled, Engine, IsCancelled, OomSplitter, Progress, batches_by_length, is_oom, quiet_transformers
from .segmenter import Word

log = logging.getLogger(__name__)


def _kept(ch: str) -> bool:
    """Characters the aligner keeps (letters, digits, apostrophes), as in its word splitter."""
    return ch == "'" or unicodedata.category(ch)[0] in "LN"


def _has_cjk(text: str) -> bool:
    return any(unicodedata.east_asian_width(c) in ("W", "F") and unicodedata.category(c).startswith("L") for c in text)


def _context_entries(context: str) -> list[tuple[str, ...]]:
    """The glossary's entries ("Ada Lovelace, ZEPHYR; ACME"), each as its lower-cased words."""
    entries = (tuple(re.findall(r"[^\W_]+", e.casefold())) for e in re.split(r"[,;\n]", context))
    return [e for e in entries if e]


def echoes_context(text: str, context: str | None, run: int = 3) -> bool:
    """True when a transcript recites the glossary instead of the audio.

    Given a short or unintelligible chunk, Qwen3-ASR sometimes writes its context out as if it had
    been said ("Euro, LCD, PowerPoint, Sarah."). The sign is ``run`` or more glossary entries one
    after another in the glossary's own order, which people do not say by chance.
    """
    entries = _context_entries(context or "")
    need = min(run, len(entries))
    if need < 2:
        return False
    words = re.findall(r"[^\W_]+", text.casefold())
    for first in range(len(entries) - need + 1):
        seq = [w for e in entries[first:first + need] for w in e]
        if any(words[k:k + len(seq)] == seq for k in range(len(words) - len(seq) + 1)):
            return True
    return False


def alignment_problem(text: str, aligned: list[dict], chunk_s: float) -> str | None:
    """Explain a fallback instead of presenting estimated positions as measured word times."""
    content = [t for t in text.split() if any(_kept(c) for c in t)]
    if not content:
        return None
    if _has_cjk(text):
        return "unsupported_tokenization"
    if not aligned:
        return "alignment_missing"
    if len(content) != len(aligned):
        return "token_count_mismatch"
    previous = -1.0
    for token, item in zip(content, aligned):
        if not isinstance(item, dict):
            return "invalid_alignment_time"
        if "text" in item:
            normalized = "".join(c for c in token if _kept(c)).casefold()
            aligned_text = "".join(c for c in str(item["text"]) if _kept(c)).casefold()
            if normalized != aligned_text:
                return "token_text_mismatch"
        try:
            start, end = float(item["start_time"]), float(item["end_time"])
        except (KeyError, TypeError, ValueError):
            return "invalid_alignment_time"
        if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end < start:
            return "invalid_alignment_time"
        # One 80ms alignment frame of tolerance for rounded audio boundaries.
        if start < previous or end > chunk_s + 0.081:
            return "out_of_order_or_out_of_bounds"
        previous = start
    return None


def attach_times(text: str, aligned: list[dict], offset_s: float, chunk_s: float) -> list[Word]:
    """Puts the aligner's times on the original (punctuated) words.

    The aligner's words are the transcript's whitespace-separated tokens with punctuation removed,
    in order, so they pair up one-to-one with tokens that keep any letters or digits. Tokens of
    pure punctuation ride along with the previous word. If the pairing doesn't hold (e.g. CJK
    text), times are spread over the chunk by word length instead.
    """
    tokens = text.split()
    if not tokens:
        return []
    if alignment_problem(text, aligned, chunk_s) is not None:
        return spread_words(tokens, offset_s, chunk_s)
    words: list[Word] = []
    prefix = ""
    ai = 0
    for tok in tokens:
        if not any(_kept(c) for c in tok):
            if words:
                words[-1].text += " " + tok
            else:
                prefix += tok + " "
            continue
        a = aligned[ai]
        ai += 1
        start, end = min(float(a["start_time"]), chunk_s), min(float(a["end_time"]), chunk_s)
        words.append(Word(prefix + tok, offset_s + start, offset_s + max(end, start)))
        prefix = ""
    return words


def spread_words(tokens: list[str], offset_s: float, chunk_s: float) -> list[Word]:
    total = sum(len(t) + 1 for t in tokens) or 1
    words, pos = [], 0.0
    for t in tokens:
        share = (len(t) + 1) / total * chunk_s
        words.append(Word(t, offset_s + pos, offset_s + pos + share))
        pos += share
    return words


class Qwen3Engine(Engine):
    #: A minute at a time: the language model behind Qwen3-ASR does better with more of the
    #: conversation in front of it (measured on AMI distant-microphone meetings), and the forced
    #: aligner still places words well at this length (it degrades beyond about two minutes).
    max_chunk_s = 60.0

    def __init__(
        self,
        model_id: str,
        name: str,
        device: str,
        repo: str = "Qwen/Qwen3-ASR-1.7B-hf",
        aligner_repo: str = "Qwen/Qwen3-ForcedAligner-0.6B-hf",
        language: str | None = "English",
        context: str | None = None,
    ):
        super().__init__(model_id, name, device)
        self.repo = repo
        self.aligner_repo = aligner_repo
        self.language = language
        #: Names and terms the recordings are likely to contain ("Ada Lovelace, ZEPHYR, ACME"). Qwen3-ASR
        #: takes it as its system prompt and leans towards these spellings; None or "" for no bias.
        self.context = context
        self.model = None

    @property
    def loaded(self) -> bool:
        return self.model is not None

    def load(self) -> None:
        if self.model is not None:
            return
        import torch
        from transformers import AutoModelForTokenClassification, AutoProcessor, Qwen3ASRForConditionalGeneration

        quiet_transformers()
        self.dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
        self.processor = AutoProcessor.from_pretrained(self.repo)
        model = Qwen3ASRForConditionalGeneration.from_pretrained(self.repo, dtype=self.dtype).to(self.torch_device).eval()
        self.aligner_processor = AutoProcessor.from_pretrained(self.aligner_repo)
        self.aligner = AutoModelForTokenClassification.from_pretrained(self.aligner_repo, dtype=self.dtype).to(self.torch_device).eval()
        self.model = model

    def unload(self) -> None:
        self.model = None
        self.aligner = None
        self.processor = None
        self.aligner_processor = None
        gc.collect()
        if self.device == "cuda":
            from .. import gpuhold

            gpuhold.empty_cache()

    def _transcribe_batch(self, audios: list[np.ndarray]) -> list[str]:
        context = (self.context or "").strip()
        texts = self._generate(audios, context)
        if context:
            # A chunk whose transcript recites the glossary is recognised again without it.
            echoed = [i for i, t in enumerate(texts) if echoes_context(t, context)]
            if echoed:
                log.info("Glossary echoed in %d chunk(s); recognising them again without it", len(echoed))
                for i, t in zip(echoed, self._generate([audios[i] for i in echoed], "")):
                    texts[i] = t
        return texts

    def _generate(self, audios: list[np.ndarray], context: str) -> list[str]:
        import torch

        langs = [self.language] * len(audios) if self.language else None
        prompts = [context] * len(audios) if context else None
        inputs = self.processor.apply_transcription_request(audio=audios, language=langs, prompt=prompts)
        inputs = inputs.to(self.torch_device, self.dtype)
        longest = max(len(a) for a in audios) / SR
        max_new = int(longest * 12) + 48  # fast speech is ~4 words/s, ~1.3 tokens per word
        with torch.inference_mode():
            out = self.model.generate(**inputs, max_new_tokens=max_new, do_sample=False)
        generated = out[:, inputs["input_ids"].shape[1]:]
        return [t.strip() for t in self.processor.decode(generated, return_format="transcription_only")]

    def _align_batch(self, audios: list[np.ndarray], texts: list[str]) -> list[list[dict]]:
        import torch

        inputs, word_lists = self.aligner_processor.prepare_forced_aligner_inputs(
            audio=audios, transcript=texts, language=self.language or "English"
        )
        inputs = inputs.to(self.torch_device, self.dtype)
        with torch.inference_mode():
            logits = self.aligner(**inputs).logits
        return self.aligner_processor.decode_forced_alignment(
            logits=logits,
            input_ids=inputs["input_ids"],
            word_lists=word_lists,
            timestamp_token_id=self.aligner.config.timestamp_token_id,
        )

    def transcribe_text(self, chunks: list[np.ndarray]) -> list[str]:
        """The text of each chunk and nothing else: no aligner pass, so no word times. Live text
        (engines/live.py) asks for this about once a second, and has no use for the times."""
        self.load()
        gpu = self.device == "cuda"
        texts: list[str] = [""] * len(chunks)
        splitter = OomSplitter()
        for batch in batches_by_length([len(c) for c in chunks], max_items=24 if gpu else 2, max_total=(24 if gpu else 2) * 30 * SR):
            for i, text in zip(batch, splitter.run(batch, lambda sub: self._transcribe_batch([chunks[i] for i in sub]))):
                texts[i] = text
        return texts

    def recognize(self, chunks: list[np.ndarray], offsets_s: list[float], progress: Progress, cancelled: IsCancelled) -> list[list[Word]]:
        self.load()
        lengths = [len(c) for c in chunks]
        gpu = self.device == "cuda"
        asr_batches = batches_by_length(lengths, max_items=24 if gpu else 2, max_total=(24 if gpu else 2) * 30 * SR)
        total = max(sum(lengths), 1)
        texts: list[str] = [""] * len(chunks)
        done = 0
        splitter = OomSplitter()
        # Recognition takes most of the time; alignment is a single forward pass per batch.
        for batch in asr_batches:
            if cancelled():
                raise Cancelled()
            out = splitter.run(batch, lambda sub: self._transcribe_batch([chunks[i] for i in sub]))
            for i, t in zip(batch, out):
                texts[i] = t
            done += sum(lengths[i] for i in batch)
            progress(0.85 * done / total)

        results: list[list[Word]] = [[] for _ in chunks]
        progress(0.85, "Timing the words")
        todo = [i for i, t in enumerate(texts) if any(_kept(c) for c in t)]
        align_batches = batches_by_length([lengths[i] for i in todo], max_items=24 if gpu else 2, max_total=(24 if gpu else 2) * 30 * SR)
        done = 0

        def align(sub: list[int]) -> list[list[dict]]:
            try:
                aligned = self._align_batch([chunks[i] for i in sub], [texts[i] for i in sub])
                if len(aligned) != len(sub):
                    raise ValueError("aligner returned a different number of chunks")
                return aligned
            except Exception as e:  # keep the text even if alignment fails
                if is_oom(e):
                    raise
                log.warning("Alignment failed for %d chunks (%s); spreading times evenly", len(sub), e)
                return [[] for _ in sub]

        for batch in align_batches:
            if cancelled():
                raise Cancelled()
            idx = [todo[k] for k in batch]
            for i, st in zip(idx, splitter.run(idx, align)):
                issue = alignment_problem(texts[i], st, lengths[i] / SR)
                if issue:
                    self.record_alignment_fallback(offsets_s[i], lengths[i] / SR, issue)
                results[i] = attach_times(texts[i], st, offsets_s[i], lengths[i] / SR)
            done += sum(lengths[i] for i in idx)
            progress(0.85 + 0.15 * done / max(sum(lengths[i] for i in todo), 1))
        return results
