"""Who is who: names given in the web UI, where they are kept and what they outlive, and the
resolver that decides between a person's word, the voice library, the screen and what was said."""

from __future__ import annotations

import json

import pytest

from audiocool_desktop import naming
from audiocool_desktop import sessionfmt as fmt
from audiocool_desktop.library import Library, turns_key
from conftest import aac_bytes, phone_session

SID = "a1b2c3d4e5f6"
# A meeting of two: the second speaks while the first is still going, then answers.
LINES = [
    {"s": 400, "e": 2640, "t": "so the kestrel launch moved to friday"},
    {"s": 1200, "e": 1440, "t": "yeah"},
    {"s": 3440, "e": 4560, "t": "friday works for me"},
    {"s": 6400, "e": 6640, "t": "good"},
]


def spoken(env, lines=LINES, voices=(0, 1, 1, 0), model="talkers"):
    """A session whose recording has a desktop transcript that says who spoke each line."""
    if env.app.library.get(SID) is None:
        env.sync_with_audio(SID, seconds=8.0)
    env.app.library.set_transcript(SID, "r1", lines, model=model, model_name="Talkers", line_voices=list(voices))
    return env.app.library.get(SID)


def detail(env):
    return env.ui("GET", f"/sessions/{SID}").json()


def phone_view(env):
    return env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()["session"]


def sidecar(env):
    return json.loads((env.app.library.get(SID).folder / "audiocool-desktop.json").read_text())


def name(env, voice, value, **more):
    return env.ui("PUT", f"/sessions/{SID}/voices/{voice}", json={"name": value, **more})


def screen_says(env, **voices):
    """Evidence as reading the screen leaves it: ``v1000=("Ada Lovelace", 0.95, 60)`` says 95% of
    the 60 s voice 1000 spoke alone came while that name's tile was marked."""
    found = {"detector": "google-meet", "tiles": [], "voices": {}}
    for key, (who, share, seconds, *together) in voices.items():
        found["voices"][key[1:]] = {"speechMs": seconds * 1100, "aloneMs": seconds * 1000, "markedMs": seconds * 1000,
                                    "names": [{"name": who, "ms": int(share * seconds * 1000), "moments": [{"t": 5000, "box": [8, 30, 212, 180]}]}],
                                    "together": together[0] if together else {}}
    rec = env.app.library.get(SID).recording("r1")
    env.app.library.set_evidence(SID, "r1", naming.SCREEN, found, turns=turns_key(rec))


def voice_says(env, **voices):
    """Evidence as matching against the voice library leaves it: ``v1000=(120, ("Ada Lovelace", 0.8), ("Grace Hopper", 0.3))``
    (each ten-second piece of the voice as alike as the whole)."""
    found = {"model": "stand-in", "voices": {}}
    for key, (seconds, *matches) in voices.items():
        found["voices"][key[1:]] = {"seconds": seconds, "matches": [{"person": f"p-{who.split()[0].lower()}", "name": who, "score": score, "pieces": [score] * 6}
                                                                     for who, score in matches]}
    rec = env.app.library.get(SID).recording("r1")
    env.app.library.set_evidence(SID, "r1", naming.VOICEPRINT, found, turns=turns_key(rec))


# ---------------------------------------------------------------------------------------------
# Names you give


def test_a_name_given_in_the_web_ui_labels_the_voice_everywhere(env):
    spoken(env)
    assert detail(env)["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
    r = name(env, 1000, "  Ada   Lovelace ")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["voiceNames"] == {"1000": "Ada Lovelace", "1001": "Speaker 2"}
    who = d["who"]["voices"]
    assert (who["1000"]["name"], who["1000"]["source"], who["1000"]["confidence"]) == ("Ada Lovelace", "you", 1.0)
    assert (who["1001"]["name"], who["1001"]["source"], who["1001"]["suggestions"]) == (None, None, [])
    assert who["1000"]["speechMs"] == 2480 and who["1000"]["aloneMs"] == 2240  # 240 ms of it under the other voice
    # In the phone's shapes, in the file on disk, and in every export.
    assert phone_view(env)["voices"] == [{"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}]
    folder = env.app.library.get(SID).folder
    assert json.loads((folder / "session.json").read_text())["voices"] == [{"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}]
    assert "- [00:00] **Ada Lovelace:** so the kestrel" in (folder / "notes.md").read_text()
    assert "[00:06] Ada Lovelace: good" in env.ui("GET", f"/sessions/{SID}/export.txt").text
    assert "\nAda Lovelace: good\n" in env.ui("GET", f"/sessions/{SID}/export.srt").text
    # It is the desktop's: kept in the sidecar, with when it was given.
    given = sidecar(env)["names"]["given"]
    assert list(given) == ["1000"] and given["1000"]["name"] == "Ada Lovelace" and given["1000"]["at"] > 0
    # The name is on offer for the next voice, here and in other sessions.
    assert d["who"]["people"] == ["Ada Lovelace"]


def test_two_voices_given_one_person_are_one_in_the_exports(env):
    spoken(env)
    name(env, 1000, "Ada Lovelace")
    d = name(env, 1001, "ada lovelace").json()  # however it is typed
    assert d["voiceNames"] == {"1000": "Ada Lovelace", "1001": "ada lovelace"}
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    # The speaker is said where it changes, and it no longer does.
    assert md.endswith("- [00:00] **Ada Lovelace:** so the kestrel launch moved to friday\n- [00:01] yeah\n- [00:03] friday works for me\n- [00:06] good\n")
    # A voice that still has no name is numbered as the app numbers it: by its place among the voices.
    env.ui("DELETE", f"/sessions/{SID}/voices/1000")
    assert detail(env)["voiceNames"] == {"1000": "Speaker 1", "1001": "ada lovelace"}


def test_rename_and_clear(env):
    spoken(env)
    name(env, 1001, "Grace Hopper")
    assert name(env, 1001, "Grace Brewster Hopper").json()["voiceNames"]["1001"] == "Grace Brewster Hopper"
    r = env.ui("DELETE", f"/sessions/{SID}/voices/1001")
    assert r.status_code == 200 and r.json()["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}
    assert "names" not in sidecar(env) and phone_view(env)["voices"] == [{"id": 1000}, {"id": 1001}]
    assert env.ui("DELETE", f"/sessions/{SID}/voices/1001").status_code == 200  # nothing to clear is not an error
    # What can't be named.
    assert name(env, 1001, "   ").status_code == 400
    assert name(env, 1001, "Ada", remember="yes").status_code == 400
    assert name(env, 1002, "Ada").status_code == 404 and name(env, "x", "Ada").status_code == 404
    assert env.ui("DELETE", f"/sessions/{SID}/voices/7").status_code == 404
    assert env.client.put(f"/ui/api/sessions/{SID}/voices/1000", json={"name": "Ada"}).status_code == 403  # no X-AudioCool header


def test_names_survive_the_phone_and_a_restart(env):
    spoken(env)
    name(env, 1000, "Ada Lovelace")
    data = aac_bytes(env.tmp, 8.0)
    # The phone sends its session again, knowing nothing of the desktop's voices or their names.
    assert env.put_session(phone_session(updated=1790000009999), {"recording-1.m4a": len(data)}).json() == {"needed": []}
    assert phone_view(env)["voices"] == [{"id": 1000, "name": "Ada Lovelace"}, {"id": 1001}]
    env.close()
    env.open()
    assert detail(env)["voiceNames"] == {"1000": "Ada Lovelace", "1001": "Speaker 2"}
    # The phone's own part of the session never held the name.
    assert "voices" not in Library._base(env.app.library.get(SID))


def test_names_survive_a_retranscription_and_follow_the_voice(env):
    spoken(env)
    name(env, 1000, "Ada Lovelace")
    name(env, 1001, "Grace Hopper")
    env.ui("POST", f"/sessions/{SID}/voices/1001/suggestion", json={"name": "Alan Turing", "accept": False})
    # The same model again finds the same voices at the same moments: each keeps its name.
    spoken(env)
    assert detail(env)["voiceNames"] == {"1000": "Ada Lovelace", "1001": "Grace Hopper"}
    # Another run hears somebody first whom the last one missed. Voices are numbered as they are
    # first heard, so the two that were named have new numbers: the names go with the speech.
    spoken(env, [{"s": 0, "e": 300, "t": "hello"}] + LINES, (2, 0, 1, 1, 0))
    d = detail(env)
    assert d["voiceNames"] == {"1000": "Speaker 1", "1001": "Ada Lovelace", "1002": "Grace Hopper"}
    assert d["speakers"] == {"r1": [1000, 1001, 1002, 1002, 1001]}
    kept = sidecar(env)["names"]
    assert sorted(kept["given"]) == ["1001", "1002"] and kept["rejected"] == {"1002": ["Alan Turing"]}
    # A run that finds one voice where there were two: a name can't say which of them it is.
    spoken(env, LINES, (0, 0, 0, 0))
    assert detail(env)["voiceNames"] == {"1000": "Speaker 1"} and "names" not in sidecar(env)


def test_a_voice_that_is_gone_takes_its_name_with_it(env):
    spoken(env)
    name(env, 1000, "Ada Lovelace")
    # A model that doesn't tell speakers apart takes over: no voices, so nothing to name.
    env.app.library.set_transcript(SID, "r1", LINES, model="fake-fast", model_name="Fake fast")
    assert detail(env)["voiceNames"] == {} and "names" not in sidecar(env)
    assert "voices" not in phone_view(env)
    # A speaker-by-speaker transcript again starts with nobody named.
    spoken(env)
    assert detail(env)["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"}


def test_the_phones_own_voices_can_be_named_and_the_phone_naming_one_later_wins(env):
    data = aac_bytes(env.tmp, 8.0)
    phone = phone_session(recordings=[{"id": "r1", "file": "recording-1.m4a", "createdAt": 1790000000000, "durationMs": 8000,
                                       "transcript": LINES, "speakers": [[0, 3000, 0], [3000, 8000, 1]]}])
    phone["voices"] = [{"id": 0, "name": "Ada Lovelace"}, {"id": 1}]
    assert env.put_session(phone, {"recording-1.m4a": len(data)}).status_code == 200
    who = detail(env)["who"]["voices"]
    assert (who["0"]["name"], who["0"]["source"]) == ("Ada Lovelace", "phone") and who["1"]["name"] is None
    # Named here, the desktop's name shows; the phone's is remembered beside it.
    assert name(env, 0, "Augusta Ada King").json()["voiceNames"] == {"0": "Augusta Ada King", "1": "Speaker 2"}
    assert name(env, 1, "Grace Hopper").json()["who"]["voices"]["1"]["source"] == "you"
    assert sidecar(env)["names"]["given"]["0"]["phoneName"] == "Ada Lovelace"
    assert Library._base(env.app.library.get(SID))["voices"] == phone["voices"]  # the phone's part is as the phone sent it
    # The phone sends the same again: nothing has changed there, so the desktop's names stay.
    env.put_session(dict(phone, updatedAt=1790000001000), {"recording-1.m4a": len(data)})
    assert detail(env)["voiceNames"] == {"0": "Augusta Ada King", "1": "Grace Hopper"}
    # Clearing the desktop's name shows the phone's again.
    assert env.ui("DELETE", f"/sessions/{SID}/voices/0").json()["voiceNames"]["0"] == "Ada Lovelace"
    name(env, 0, "Augusta Ada King")
    # The phone gives a voice another name itself: that is the newer one, and wins.
    renamed = dict(phone, updatedAt=1790000002000, voices=[{"id": 0, "name": "Countess of Lovelace"}, {"id": 1, "name": "Amazing Grace"}])
    env.put_session(renamed, {"recording-1.m4a": len(data)})
    d = detail(env)
    assert d["voiceNames"] == {"0": "Countess of Lovelace", "1": "Amazing Grace"}
    assert [d["who"]["voices"][v]["source"] for v in ("0", "1")] == ["phone", "phone"] and "names" not in sidecar(env)
    # A voice the phone drops takes the desktop's name for it along.
    name(env, 1, "Grace Hopper")
    env.put_session(dict(renamed, updatedAt=1790000003000, voices=[{"id": 0, "name": "Countess of Lovelace"}]), {"recording-1.m4a": len(data)})
    assert "names" not in sidecar(env)


def test_names_given_here_are_offered_everywhere(env):
    spoken(env)
    name(env, 1000, "Ada Lovelace")
    env.sync_with_audio("b1b2c3d4e5f6", seconds=8.0)
    env.app.library.set_transcript("b1b2c3d4e5f6", "r1", LINES, model="talkers", model_name="Talkers", line_voices=[0, 1, 1, 0])
    assert env.ui("GET", "/sessions/b1b2c3d4e5f6").json()["who"]["people"] == ["Ada Lovelace"]


# ---------------------------------------------------------------------------------------------
# The resolver: what each machine source's measurements come to


def resolved(sidecar_names, voices=(1000, 1001), phone=None):
    return naming.resolve({"names": sidecar_names}, list(voices), phone)


def prints(**voices):
    """Voiceprint evidence: ``v1=(45, ("Ada", 0.83), ("Grace", 0.31))`` is a voice with 45 s of its own speech, 0.83 like
    Ada's stored voice and 0.31 like Grace's. Each ten-second piece of it is as alike as the whole, unless a match says
    otherwise: ``("Ada", 0.72, [0.5, 0.7])``, or ``None`` for evidence kept before the pieces were compared."""
    def match(who, score, pieces=()):
        found = {"person": f"p-{who}", "name": who, "score": score}
        return found if pieces is None else {**found, "pieces": list(pieces) or [score] * 6}

    return {"voices": {key[1:]: {"seconds": seconds, "matches": [match(*m) for m in matches]} for key, (seconds, *matches) in voices.items()}}


def marks(**voices):
    return {"voices": {key[1:]: {"speechMs": seconds * 1000, "aloneMs": seconds * 1000, "markedMs": seconds * 1000,
                                 "names": [{"name": who, "ms": int(share * seconds * 1000)}], "together": dict(together[0]) if together else {}}
                       for key, (who, share, seconds, *together) in voices.items()}}


def test_a_stored_print_names_a_voice_only_on_enough_speech_a_clear_score_a_clear_lead_and_piece_by_piece():
    def claim(seconds, *matches):
        return naming.voiceprint_claims(prints(v1=(seconds, *matches))).get("1", [None])[0]

    strong = claim(45, ("Ada", 0.83), ("Grace", 0.31))
    assert (strong["name"], strong["strong"], strong["confidence"], strong["person"]) == ("Ada", True, 0.83, "p-Ada")
    assert strong["why"] == "Sounds like Ada's stored voice: 0.83 alike over 45 s of speech (the next closest person, Grace, 0.31)."
    assert "note" not in strong
    assert claim(45, ("Ada", 0.70))["strong"] and claim(45, ("Ada", 0.70), ("Grace", 0.60))["strong"]  # at the thresholds
    # Between 0.50 and 0.70: a suggestion. Under 0.50: nothing.
    assert claim(45, ("Ada", 0.69))["strong"] is False and claim(45, ("Ada", 0.50))["strong"] is False
    assert claim(45, ("Ada", 0.49)) is None
    # Sure of the voice, but two people are that close: a suggestion, which says why.
    close = claim(300, ("Ada", 0.78), ("Grace", 0.72))
    assert close["strong"] is False and close["note"] == "Too close to Grace to tell them apart by voice."
    # Alike taken together and not piece by piece: most of the voice's ten-second pieces have to be
    # 0.60 alike on their own. Three of four are; two of four, or none, are not most.
    assert claim(45, ("Ada", 0.74, [0.71, 0.66, 0.60, 0.41]))["strong"]
    half = claim(45, ("Ada", 0.74, [0.71, 0.66, 0.59, 0.41]))
    assert half["strong"] is False and half["note"] == (
        "Piece by piece it is less sure: 2 of 4 ten-second pieces of this voice are 0.60 or more alike on their own, and most would have to be.")
    # What was measured in a room of five on one microphone: a voice that wasn't remembered, 65 s
    # of it, 0.61 like somebody who was and far ahead of the next, with no piece of it 0.60 alike.
    # (Under the rule as it was first, 0.60 and a lead of 0.10, it got that person's name.)
    wrong = claim(65.4, ("Grace", 0.6085, [0.50, 0.52, 0.55, 0.55, 0.56, 0.57, 0.58]), ("Ada", 0.1767, [0.08, 0.1, 0.15, 0.15, 0.2, 0.25, 0.27]))
    assert (wrong["name"], wrong["strong"]) == ("Grace", False) and "note" not in wrong  # a suggestion, like any at that score
    assert claim(65.4, ("Grace", 0.72, [0.50, 0.52, 0.55, 0.55, 0.56, 0.57, 0.58]), ("Ada", 0.1767))["strong"] is False  # nor would it at 0.72
    # The right matches there were 0.84 to 0.97, every piece from 0.63 up.
    assert claim(87, ("Ada", 0.837, [0.63, 0.66, 0.68, 0.70, 0.71, 0.72, 0.74, 0.75, 0.77]), ("Grace", 0.349))["strong"]
    # Evidence kept before the pieces were compared can only suggest, and says how to mend that.
    old = claim(45, ("Ada", 0.83, None), ("Grace", 0.31, None))
    assert old["strong"] is False and old["note"] == "Matched before voices were compared piece by piece: have the voices matched again for the name to be applied."
    assert "note" not in claim(45, ("Ada", 0.60, None))
    # Never on less than 30 s of the voice's own speech, however alike.
    assert claim(29.9, ("Ada", 0.95)) is None and claim(30, ("Ada", 0.95))["strong"]
    assert (naming.PRINT_MIN_SECONDS, naming.PRINT_STRONG, naming.PRINT_MARGIN, naming.PRINT_PIECE, naming.PRINT_PIECES, naming.PRINT_SUGGEST) == (30.0, 0.70, 0.10, 0.60, 0.5, 0.50)
    assert naming.voiceprint_claims({"voices": {"1": {"seconds": 12.0}}}) == {}
    assert naming.voiceprint_claims({"voices": "many"}) == {} and naming.voiceprint_claims({}) == {}


def test_the_screen_names_a_voice_whose_speech_came_while_one_tile_was_marked():
    def claim(who, share, seconds):
        return naming.screen_claims(marks(v1=(who, share, seconds))).get("1", [None])[0]

    clear = claim("Ada Lovelace", 0.95, 120)
    assert (clear["name"], clear["strong"], clear["confidence"]) == ("Ada Lovelace", True, 0.95)
    assert clear["why"] == "95% of what this voice said alone (1 min 54 s of 2 min 00 s) came while Ada Lovelace's tile was marked as speaking."
    assert claim("Ada Lovelace", 0.80, 38)["strong"]  # at the thresholds: four fifths, 30 s of it
    assert claim("Ada Lovelace", 0.79, 120)["strong"] is False  # mostly, not clearly: a suggestion
    assert claim("Ada Lovelace", 0.95, 31)["strong"] is False  # clearly, but on too little
    assert claim("Ada Lovelace", 0.49, 120) is None and claim("Ada Lovelace", 1.0, 9) is None


def test_a_person_then_the_phone_then_the_machines():
    evidence = {"r1": {"screen": marks(v1000=("Grace Hopper", 0.95, 120)), "voiceprint": prints(v1000=(120, ("Grace Hopper", 0.8)))}}
    # A name you gave beats everything; the machines that say otherwise are shown, as a disagreement.
    you = resolved({"given": {"1000": {"name": "Ada Lovelace", "at": 1, "person": "p1"}}, "evidence": evidence}, phone={1000: "Countess"})[1000]
    assert (you["name"], you["source"], you["person"], you["conflict"]) == ("Ada Lovelace", "you", "p1", True)
    assert [(s["source"], s["name"], s["conflict"]) for s in you["suggestions"]] == [("voiceprint", "Grace Hopper", True), ("screen", "Grace Hopper", True)]
    # The phone's name (a person gave it there) beats the machines too.
    phone = resolved({"evidence": evidence}, phone={1000: "Countess"})[1000]
    assert (phone["name"], phone["source"], phone["conflict"]) == ("Countess", "phone", True)
    # Machines that agree with the name in use are its evidence, not suggestions.
    agreed = resolved({"given": {"1000": {"name": "grace hopper", "at": 1}}, "evidence": evidence})[1000]
    assert agreed["suggestions"] == [] and [c["source"] for c in agreed["evidence"]] == ["voiceprint", "screen"] and not agreed["conflict"]
    assert resolved({})[1000] == {"name": None, "source": None, "confidence": None, "person": None, "why": None, "evidence": [], "suggestions": [],
                                  "conflict": False, "room": None}


def test_the_voiceprint_and_the_screen_are_peers():
    def one(**sources):
        return resolved({"evidence": {"r1": sources}})[1000]

    # Only one of them speaks, and clearly: its name is applied.
    screen = one(screen=marks(v1000=("Ada Lovelace", 0.95, 120)))
    assert (screen["name"], screen["source"], screen["confidence"], screen["suggestions"]) == ("Ada Lovelace", "screen", 0.95, [])
    voice = one(voiceprint=prints(v1000=(120, ("Ada Lovelace", 0.8))))
    assert (voice["name"], voice["source"], voice["person"]) == ("Ada Lovelace", "voiceprint", "p-Ada Lovelace")
    # Only one speaks, unsure: a suggestion.
    weak = one(screen=marks(v1000=("Ada Lovelace", 0.6, 120)))
    assert weak["name"] is None and [(s["name"], s["strong"], s.get("conflict")) for s in weak["suggestions"]] == [("Ada Lovelace", False, None)]
    # They agree: applied, by both. One of them being unsure doesn't take away from the other.
    both = one(screen=marks(v1000=("Ada Lovelace", 0.95, 120)), voiceprint=prints(v1000=(120, ("ada lovelace", 0.5))))
    assert (both["name"], both["source"], both["confidence"]) == ("Ada Lovelace", "voiceprint+screen", 0.95)
    assert "Sounds like" in both["why"] and "tile was marked" in both["why"] and both["suggestions"] == []
    assert naming.is_machine("voiceprint+screen") and naming.is_machine("screen") and not naming.is_machine("you") and not naming.is_machine(None)
    # They name different people: neither is applied, however sure each is, and both are shown.
    for print_score in (0.9, 0.5):
        split = one(screen=marks(v1000=("Ada Lovelace", 0.95, 120)), voiceprint=prints(v1000=(120, ("Grace Hopper", print_score))))
        assert split["name"] is None and split["conflict"]
        assert [(s["source"], s["name"], s["conflict"]) for s in split["suggestions"]] == [("voiceprint", "Grace Hopper", True), ("screen", "Ada Lovelace", True)]


def test_what_was_said_aloud_only_ever_suggests():
    said = {"voices": {"1000": {"names": [{"name": "Ada", "count": 4, "moments": [{"t": 1000}]}, {"name": "Grace", "count": 1}]}}}
    alone = resolved({"evidence": {"r1": {"context": said}}})[1000]
    assert alone["name"] is None and [(s["source"], s["name"], s["strong"]) for s in alone["suggestions"]] == [("context", "Ada", False)]
    assert alone["suggestions"][0]["why"] == "The name Ada was said 4 times just before or after this voice's turns."
    # Against a clear screen it doesn't stop the name; it is shown as a disagreement.
    both = resolved({"evidence": {"r1": {"context": said, "screen": marks(v1000=("Grace Hopper", 0.95, 120))}}})[1000]
    assert (both["name"], both["source"], both["conflict"]) == ("Grace Hopper", "screen", True)
    assert [(s["source"], s["name"], s["conflict"]) for s in both["suggestions"]] == [("context", "Ada", True)]
    # Said once, or two names said as often: nothing.
    assert naming.context_claims({"voices": {"1": {"names": [{"name": "Ada", "count": 1}]}}}) == {}
    assert naming.context_claims({"voices": {"1": {"names": [{"name": "Ada", "count": 3}, {"name": "Grace", "count": 3}]}}}) == {}


def test_a_name_that_was_rejected_is_neither_applied_nor_suggested():
    evidence = {"r1": {"screen": marks(v1000=("Ada Lovelace", 0.95, 120)), "voiceprint": prints(v1000=(120, ("Grace Hopper", 0.8)))}}
    # With the screen's name refused, the voiceprint is the only one speaking, and clear.
    left = resolved({"rejected": {"1000": ["ada lovelace"]}, "evidence": evidence})[1000]
    assert (left["name"], left["source"], left["suggestions"], left["conflict"]) == ("Grace Hopper", "voiceprint", [], False)
    none = resolved({"rejected": {"1000": ["Ada Lovelace", "Grace Hopper"]}, "evidence": evidence})[1000]
    assert none["name"] is None and none["suggestions"] == []


def test_damaged_names_in_a_sidecar_are_left_out():
    kept = naming.clean({"given": {"1000": {"name": " Ada "}, "x": {"name": "Grace"}, "1001": {"name": ""}, "1002": "Alan"},
                         "rejected": {"1000": ["Grace", 7, ""], "1001": "Alan"}, "evidence": {"r1": {"screen": {"voices": {}}, "tarot": {}, "context": 7}, "r2": []}})
    assert kept == {"given": {"1000": {"name": " Ada "}}, "rejected": {"1000": ["Grace"]}, "evidence": {"r1": {"screen": {"voices": {}}}}}
    assert naming.clean("nonsense") is None and naming.clean({"given": {}}) is None
    assert naming.clean_name("  Ada \n Lovelace\t") == "Ada Lovelace" and naming.clean_name(7) == "" and len(naming.clean_name("x" * 500)) == 120
    assert naming.same_name("Ada  LOVELACE", "ada lovelace") and not naming.same_name("Ada", None) and not naming.same_name("", "")


# ---------------------------------------------------------------------------------------------
# A machine's name in the session, and suggestions on the page


def test_a_machines_name_is_applied_marked_and_never_taken_for_the_phones(env):
    spoken(env)
    screen_says(env, v1000=("Ada Lovelace", 0.96, 120), v1001=("Grace Hopper", 0.62, 60))
    d = detail(env)
    assert d["voiceNames"] == {"1000": "Ada Lovelace", "1001": "Speaker 2"}
    who = d["who"]["voices"]
    assert (who["1000"]["name"], who["1000"]["source"], who["1000"]["confidence"]) == ("Ada Lovelace", "screen", 0.96)
    assert who["1000"]["evidence"][0]["moments"] == [{"t": 5000, "box": [8, 30, 212, 180]}] and who["1000"]["evidence"][0]["recording"] == "r1"
    assert [(s["name"], s["source"], s["strong"]) for s in who["1001"]["suggestions"]] == [("Grace Hopper", "screen", False)]
    # The phone's shapes carry the name, marked with where it came from (a field the app ignores).
    voices = [{"id": 1000, "name": "Ada Lovelace", "nameSource": "screen"}, {"id": 1001}]
    assert phone_view(env)["voices"] == voices
    # The exports use it, and say that nobody has confirmed it.
    md = env.ui("GET", f"/sessions/{SID}/export.md").text
    assert "_Speaker names not confirmed by a person: Ada Lovelace (from the screen)._\n\n- [00:00] **Ada Lovelace:** so the kestrel" in md
    assert "(Speaker names not confirmed by a person: Ada Lovelace (from the screen))" in env.ui("GET", f"/sessions/{SID}/export.txt").text
    # It is not the phone's: read back from session.json it is still the screen's, and the phone
    # sending the session again (with or without the name) doesn't make it a person's.
    env.close()
    env.open()
    assert detail(env)["who"]["voices"]["1000"]["source"] == "screen"
    assert "voices" not in Library._base(env.app.library.get(SID))
    data = aac_bytes(env.tmp, 8.0)
    env.put_session(phone_session(updated=1790000009999), {"recording-1.m4a": len(data)})
    assert phone_view(env)["voices"] == voices
    # Rejected, it is gone, and stays gone.
    r = env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Ada Lovelace", "accept": False})
    assert r.json()["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"} and r.json()["who"]["voices"]["1000"]["suggestions"] == []
    assert phone_view(env)["voices"] == [{"id": 1000}, {"id": 1001}]
    assert "not confirmed" not in env.ui("GET", f"/sessions/{SID}/export.md").text


def test_accepting_a_suggestion_makes_it_a_name_you_gave(env):
    spoken(env)
    screen_says(env, v1000=("Ada Lovelace", 0.96, 120), v1001=("Grace Hopper", 0.62, 60))
    r = env.ui("POST", f"/sessions/{SID}/voices/1001/suggestion", json={"name": "grace hopper", "accept": True})
    assert r.status_code == 200, r.text
    who = r.json()["who"]["voices"]["1001"]
    assert (who["name"], who["source"], who["from"], who["suggestions"]) == ("Grace Hopper", "you", "screen", [])
    assert [c["source"] for c in who["evidence"]] == ["screen"]  # what it rests on is still shown
    assert sidecar(env)["names"]["given"]["1001"]["from"] == "screen"
    assert phone_view(env)["voices"][1] == {"id": 1001, "name": "Grace Hopper"}  # a person's now: no mark
    # A machine's name that is in use can be confirmed the same way.
    who = env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Ada Lovelace", "accept": True}).json()["who"]["voices"]["1000"]
    assert (who["name"], who["source"]) == ("Ada Lovelace", "you")
    # Only what something suggests can be accepted; anything can be refused.
    assert env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Alan Turing", "accept": True}).status_code == 400
    assert env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Alan Turing"}).status_code == 400
    assert env.ui("POST", f"/sessions/{SID}/voices/9/suggestion", json={"name": "Ada Lovelace", "accept": True}).status_code == 404
    # Refusing the name in use takes it back, and naming the voice that again lifts the refusal.
    env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Ada Lovelace", "accept": False})
    assert detail(env)["voiceNames"]["1000"] == "Speaker 1" and sidecar(env)["names"]["rejected"] == {"1000": ["Ada Lovelace"]}
    name(env, 1000, "Ada Lovelace")
    assert "rejected" not in sidecar(env)["names"]


def test_sources_that_disagree_are_shown_and_neither_is_applied(env):
    spoken(env)
    screen_says(env, v1000=("Ada Lovelace", 0.96, 120))
    voice_says(env, v1000=(120, ("Grace Hopper", 0.82), ("Ada Lovelace", 0.2)))
    who = detail(env)["who"]["voices"]["1000"]
    assert who["name"] is None and who["conflict"] is True
    assert [(s["source"], s["name"], s["strong"], s["conflict"]) for s in who["suggestions"]] == [
        ("voiceprint", "Grace Hopper", True, True), ("screen", "Ada Lovelace", True, True)]
    assert detail(env)["voiceNames"]["1000"] == "Speaker 1" and phone_view(env)["voices"][0] == {"id": 1000}
    # You settle it: the other stays on show as a disagreement, and can be refused.
    who = env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Ada Lovelace", "accept": True}).json()["who"]["voices"]["1000"]
    assert (who["name"], who["source"], who["conflict"]) == ("Ada Lovelace", "you", True)
    assert [(s["source"], s["name"]) for s in who["suggestions"]] == [("voiceprint", "Grace Hopper")]
    who = env.ui("POST", f"/sessions/{SID}/voices/1000/suggestion", json={"name": "Grace Hopper", "accept": False}).json()["who"]["voices"]["1000"]
    assert who["suggestions"] == [] and who["conflict"] is False


def test_what_a_machine_found_goes_when_the_speaker_turns_change(env):
    spoken(env)
    screen_says(env, v1000=("Ada Lovelace", 0.96, 120))
    assert detail(env)["voiceNames"]["1000"] == "Ada Lovelace"
    # The same turns again: what was found about them still holds.
    spoken(env)
    assert detail(env)["voiceNames"]["1000"] == "Ada Lovelace"
    # Other turns: it was about voices that may not be these.
    spoken(env, LINES[:3], (0, 1, 1))
    assert detail(env)["voiceNames"] == {"1000": "Speaker 1", "1001": "Speaker 2"} and "names" not in sidecar(env)
    # And a finding that arrives about turns already replaced isn't kept.
    stale = turns_key({"speakers": [[0, 1, 1000]]})
    env.app.library.set_evidence(SID, "r1", naming.SCREEN, {"voices": {}}, turns=stale)
    assert "names" not in sidecar(env)
    with pytest.raises(fmt.BadInput):
        env.app.library.set_evidence(SID, "r1", "tarot", {})


def test_the_phone_is_told_of_transcriptions_only(env):
    spoken(env)
    env.app.jobs.submit(SID, "r1", "voices", kind="voices")
    env.wait_jobs()
    jobs = detail(env)["jobs"]
    assert [(j["kind"], j["status"], j["info"]) for j in jobs] == [("voices", "done", "0 of 2 voices matched a remembered person.")]
    env.app.config.update(voiceLibrary=False)
    env.app.jobs.submit(SID, "r1", "voices", kind="voices")
    env.wait_jobs()
    assert detail(env)["jobs"][-1]["error"] == "The voice library is switched off (Settings)"
    # None of that is the phone's business, nor a failed transcription.
    body = env.client.get(f"/api/v1/sessions/{SID}", headers=env.auth).json()
    assert body["jobs"] == [] and detail(env)["summary"]["lastError"] is None
    listed = env.ui("GET", "/jobs").json()["jobs"]
    assert [(j["kind"], j["modelName"]) for j in listed] == [("voices", "Matching voices")] * 2
    with pytest.raises(ValueError):
        env.app.jobs.submit(SID, "r1", "x", kind="tarot")
