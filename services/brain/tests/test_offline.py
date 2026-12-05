"""The offline intent model: held-out accuracy, out-of-domain handling and the red-flag safety net."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain.offline_assistant import Assistant
from brain.sessions import SessionStore

sys.path.insert(0, str(Path(__file__).resolve().parent))
from intent_cases import CASES  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
TRIAGE_CALLS = []


@pytest.fixture(scope="module")
def assistant(tmp_path_factory):
    trip = json.loads((ROOT / "services/trip/data/yaounde.json").read_text(encoding="utf-8"))
    car = json.loads((ROOT / "services/career/data/career.json").read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in trip["nodes"]}

    def triage(symptoms, age, days, loc, hour, rain, weekend):
        TRIAGE_CALLS.append(list(symptoms))
        return {"level": "emergency", "level_label": "Emergency - go now", "advice": "Go now.",
                "facility": None, "disclaimer": "demo"}
    hub = SimpleNamespace(trip=SimpleNamespace(nodes=nodes, name=lambda i: nodes[i]["name"]),
                          career=SimpleNamespace(skills=car["skills"], roles=car["roles"]),
                          health=SimpleNamespace(triage=triage))
    return Assistant.build(hub, tmp_path_factory.mktemp("models"), True)


def intent_of(a, text):
    intent, conf, _ = a.classify(text)
    return "fallback" if conf < a.MIN_CONFIDENCE else intent


def test_heldout_phrasings_and_out_of_domain(assistant):
    wrong = [(t, w, intent_of(assistant, t)) for t, w in CASES if intent_of(assistant, t) != w]
    assert len(wrong) <= 0.08 * len(CASES), wrong
    ood = [t for t, w in CASES if w == "fallback"]
    assert sum(intent_of(assistant, t) == "fallback" for t in ood) >= 0.85 * len(ood)


def test_typos_are_repaired(assistant):
    assert intent_of(assistant, "hellooo") == "greet"
    assert intent_of(assistant, "nearest hopsital to Bastos") == "health_clinic"


def test_go_the_word_is_not_a_skill(assistant):
    assert assistant.extract("how do i go from Bastos to Mvan")["skills"] == []


def test_red_flag_symptoms_are_always_triaged(assistant):
    TRIAGE_CALLS.clear()
    r = assistant.reply("my father cant breathe and has chest pain")
    assert r["intent"] == "health_triage" and TRIAGE_CALLS and "chest_pain" in TRIAGE_CALLS[0]


def test_out_of_domain_does_not_pollute_the_profile(assistant):
    r = assistant.reply("write python code to sort a list")
    assert r["intent"] == "fallback" and "skills" not in r["context"]


def test_small_talk_has_dedicated_replies(assistant):
    assert assistant.reply("bye")["intent"] == "bye"
    assert assistant.reply("who are you")["intent"] == "about"


def test_session_history_never_starts_with_an_assistant_message():
    s = SessionStore(max_history=3)
    s.save("x", {"messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
                              {"role": "user", "content": "c"}, {"role": "assistant", "content": "d"}], "profile": {}})
    assert [m["role"] for m in s.get("x")["messages"]] == ["user", "assistant"]
