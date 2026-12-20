from datetime import date
from opp.gate import gate, key
from opp.model import rule_decide
import json

T = date(2026, 12, 16)
M = {"기관": "가", "제목": "나", "마감": "2026-12-28"}
S = lambda **k: {"seen": set(), "keys": set(), "spoken": set(), "applied": set(), "declined": set(), **k}


def test_new_goes_to_judge():
    assert gate({"type": "new_posting", "posting_id": "x"}, M, S(), T)[0] == "judge"


def test_duplicate_is_silent():
    assert gate({"type": "new_posting", "posting_id": "y"}, M, S(keys={("가", "나", "2026-12-28")}), T)[0] == "silent"


def test_declined_org_is_silent():
    assert gate({"type": "new_posting", "posting_id": "x"}, M, S(declined={"가"}), T)[0] == "silent"


def test_deadline_today_is_hold():
    assert gate({"type": "new_posting", "posting_id": "x"}, {**M, "마감": "2026-12-16"}, S(), T)[0] == "hold"


def test_deadline_change_after_speak_is_correction():
    assert gate({"type": "deadline_change", "posting_id": "x"}, M, S(spoken={"x"}), T)[0] == "correct"


def test_rule_model_silences_on_any_mismatch():
    post = '```조건\n{"졸업_이후": "2025-02", "미취업": true}\n```'
    prof = json.dumps({"졸업": "2024-02", "경력년": 2, "미취업": True, "선호": {"전일제_괜찮음": False, "유료_괜찮음": False}})
    assert rule_decide(post, prof)["verdict"] == "silent"


def test_status_change_only_for_applied():
    assert gate({"type": "status_change", "posting_id": "x"}, M, S(), T)[0] == "silent"
    assert gate({"type": "status_change", "posting_id": "x"}, M, S(applied={"x"}), T)[0] == "speak_status"


def test_seen_is_silent_before_dup_check():
    g, why = gate({"type": "new_posting", "posting_id": "x"}, M, S(seen={"x"}), T)
    assert (g, why) == ("silent", "이미 본 글")


def test_no_condition_posting_speaks_with_empty_checks():
    prof = json.dumps({"졸업": "2024-02", "경력년": 2, "미취업": True, "선호": {"전일제_괜찮음": False, "유료_괜찮음": False}})
    d = rule_decide("조건 없음", prof)
    assert d["verdict"] == "speak" and d["checks"] == []


def test_repost_tag_is_same_posting():
    seen = {key(M)}
    assert gate({"type": "new_posting", "posting_id": "y"}, {**M, "제목": "[재공지] 나"}, S(keys=seen), T)[0] == "silent"
    assert gate({"type": "new_posting", "posting_id": "z"}, {**M, "제목": "(재공고) 나"}, S(keys=seen), T)[0] == "silent"


def test_deadline_extension_is_new_posting():
    seen = {key(M)}
    assert gate({"type": "new_posting", "posting_id": "y"}, {**M, "제목": "[마감 연장] 나", "마감": "2027-01-10"}, S(keys=seen), T)[0] == "judge"
