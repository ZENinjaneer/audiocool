/* The Record page's capture: hands the page the samples it is given as 16-bit PCM, channels
 * interleaved, about a quarter of a second at a time.
 *
 * Two things use it. Where the browser hands a page a track's audio directly
 * (MediaStreamTrackProcessor: Chrome and Edge), the worker in pcm-reader.js reads the microphone
 * with it and no audio graph is involved. Everywhere else, and for a meeting's sound (beside the
 * microphone, with which it has to stay in step, or alone, where a source that hands over nothing
 * has to be silence while the time goes on), the capture is a node of an audio graph on the
 * browser's audio thread (PcmCapture below). The node has no outputs and is connected to nothing
 * after it: a node like that is pulled by the graph for its own sake (an "automatic pull node" in
 * Chromium and WebKit), and a graph that has one keeps its real output running. A graph whose
 * output is silent and has none, as this one used to be (a gain of zero into the loudspeakers),
 * is run by Chromium from a timer after 30 s of silence, and a timer that wakes late loses whole
 * buffers of the microphone.
 *
 * What it is given is the microphone as it is, with the channels the first block of audio has
 * (one or two). For a meeting the page says how many channels there are (processorOptions:
 * {channels: 2}: the microphone on the first, the meeting's sound on the second); a channel the
 * input lacks is then silence, never a copy of the other, and time goes on while nothing arrives.
 *
 * Messages to the page:
 *   {type: 'format', channels, sampleRate}    once, with the first audio: what is really being delivered
 *   {type: 'audio', pcm: ArrayBuffer, frames} a piece of PCM (handed over, not copied)
 *   {type: 'level', peaks: [left, right]}     the loudest sample of each channel in the last 40 ms or so (0..1)
 *   {type: 'flushed'}                         after the page sent 'flush': all that was captured has been handed over
 *   {type: 'begun'}                           after the page sent 'begin': the piece being gathered was let go,
 *                                             and the next piece holds only what came after
 *
 * The capture runs on while a recording is paused, and the page lets what it hands over go: so
 * the graph never has to start again, and on resuming the page sends 'begin'.
 */
'use strict';

/** Gathers samples into pieces of PCM and the levels, and hands them to `post`. */
class PcmPieces {
  constructor(sampleRate, channels, fixed, post) {
    this.sampleRate = sampleRate;
    this.channels = channels; // one or two
    this.fixed = fixed; // the page said how many channels there are: one that is missing is silent
    this.post = post; // (message, transfer)
    this.pieceFrames = Math.round(sampleRate / 4);
    this.buffer = new Int16Array(this.pieceFrames * channels);
    this.filled = 0; // sample frames in the buffer
    this.peaks = [0, 0];
    this.sinceLevel = 0;
    this.extra = null; // what else goes with each piece, if anything: a function that gives it
    post({ type: 'format', channels, sampleRate });
  }

  /** Takes `frames` samples of each of `input` (an array of Float32Arrays, one per channel; empty: silence). */
  add(input, frames) {
    const { channels, buffer, peaks, fixed } = this;
    const have = input.length;
    for (let i = 0; i < frames; i++) {
      const base = this.filled * channels;
      for (let c = 0; c < channels; c++) {
        // The microphone as it is: a second channel it lacks is the first again. Channels the
        // page named: one that isn't there is silent.
        const v = c < have ? input[c][i] : fixed || !have ? 0 : input[have - 1][i];
        const loud = v < 0 ? -v : v;
        if (loud > peaks[c]) peaks[c] = loud;
        buffer[base + c] = v >= 1 ? 32767 : v <= -1 ? -32768 : Math.round(v * 32767);
      }
      if (++this.filled === this.pieceFrames) this.send();
    }
    this.sinceLevel += frames;
    if (this.sinceLevel >= 2048) {
      this.post({ type: 'level', peaks: [peaks[0], channels > 1 ? peaks[1] : peaks[0]] });
      peaks[0] = peaks[1] = 0;
      this.sinceLevel = 0;
    }
  }

  /** Adds `frames` of silence (where the source lost some: see pcm-reader.js). */
  silence(frames) {
    const { channels, buffer } = this;
    while (frames > 0) {
      const n = Math.min(frames, this.pieceFrames - this.filled);
      buffer.fill(0, this.filled * channels, (this.filled + n) * channels);
      this.filled += n;
      frames -= n;
      if (this.filled === this.pieceFrames) this.send();
    }
  }

  /** Lets go of the piece being gathered. */
  drop() {
    this.filled = 0;
  }

  send() {
    if (!this.filled) return;
    const pcm = this.buffer.slice(0, this.filled * this.channels).buffer;
    this.post({ type: 'audio', pcm, frames: this.filled, ...(this.extra ? this.extra() : {}) }, [pcm]);
    this.filled = 0;
  }
}

if (typeof AudioWorkletProcessor !== 'undefined') {
  class PcmCapture extends AudioWorkletProcessor {
    constructor(options) {
      super();
      const asked = options && options.processorOptions ? options.processorOptions.channels : 0;
      this.fixed = asked === 1 || asked === 2 ? asked : 0; // how many channels the page said there are (0: as the audio has them)
      this.pieces = null; // once the first block of audio has said how many channels there are
      this.port.onmessage = (e) => {
        if (e.data === 'flush') {
          if (this.pieces) this.pieces.send();
          this.port.postMessage({ type: 'flushed' });
        } else if (e.data === 'begin') {
          if (this.pieces) this.pieces.drop();
          this.port.postMessage({ type: 'begun' });
        }
      };
    }

    process(inputs) {
      const input = inputs[0];
      const have = input && input.length && input[0].length ? input.length : 0; // channels that arrived
      if (!have && !this.fixed) return true; // nothing is connected yet
      if (!this.pieces) {
        this.pieces = new PcmPieces(sampleRate, this.fixed || Math.min(have, 2), !!this.fixed, (m, t) => this.port.postMessage(m, t || []));
      }
      this.pieces.add(have ? input : [], have ? input[0].length : 128);
      return true;
    }
  }

  registerProcessor('pcm-capture', PcmCapture);
}
