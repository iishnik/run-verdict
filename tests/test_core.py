import json
from pathlib import Path

import pytest

from runverdict import (API_ERROR, AUTH, BUDGET, DENIED, EMPTY, ERROR, MALFORMED, MAX_TURNS, OK,
                        classify, extract_result)

FIX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FIX / f"{name}.json").read_text())


# Real outputs recorded from Claude Code 2.1.337 (see tests/fixtures/README.md).
@pytest.mark.parametrize("name,status", [
    ("success", OK),
    ("denied", DENIED),
    ("max_turns", MAX_TURNS),
    ("not_logged_in", AUTH),
    ("budget", BUDGET),
])
def test_real_fixtures(name, status):
    assert classify(load(name)).status == status


def test_denied_run_looks_successful_to_the_cli():
    raw = load("denied")
    assert raw["is_error"] is False and raw["subtype"] == "success"
    verdict = classify(raw, exit_code=0)
    assert verdict.status == DENIED and not verdict.ok
    assert sorted(verdict.denied_tools) == ["Bash", "Write"]


def test_not_logged_in_has_subtype_success():
    raw = load("not_logged_in")
    assert raw["subtype"] == "success" and raw["is_error"] is True
    assert classify(raw, exit_code=1).status == AUTH


def test_exit_codes_are_distinct_and_stable():
    from runverdict import EXIT_CODES
    assert len(set(EXIT_CODES.values())) == len(EXIT_CODES)
    assert EXIT_CODES[OK] == 0


def test_empty_result_is_flagged():
    raw = load("success")
    raw["result"] = "  "
    assert classify(raw).status == EMPTY


def test_other_api_error():
    raw = {"type": "result", "is_error": True, "subtype": "success", "terminal_reason": "api_error",
           "api_error": "overloaded", "result": "Overloaded"}
    assert classify(raw).status == API_ERROR


def test_generic_error_subtype():
    raw = {"type": "result", "is_error": True, "subtype": "error_during_execution", "result": ""}
    assert classify(raw).status == ERROR


def test_nonzero_exit_without_result():
    assert classify(None, exit_code=137).status == ERROR
    assert classify(None, exit_code=0).status == MALFORMED


def test_nonzero_exit_with_clean_result_is_error():
    assert classify(load("success"), exit_code=2).status == ERROR


def test_extract_from_json_object_array_and_stream():
    obj = load("success")
    assert extract_result(json.dumps(obj))["result"] == "ok"
    events = [{"type": "system", "subtype": "init"}, {"type": "assistant"}, obj]
    assert extract_result(json.dumps(events))["type"] == "result"
    stream = "\n".join(json.dumps(e) for e in events) + "\n"
    assert extract_result(stream)["result"] == "ok"
    assert extract_result("not json at all") is None
    assert extract_result("") is None


def test_stream_with_noise_lines():
    obj = load("denied")
    text = "warning: something\n" + json.dumps({"type": "assistant"}) + "\n" + json.dumps(obj) + "\n"
    assert classify(extract_result(text)).status == DENIED
