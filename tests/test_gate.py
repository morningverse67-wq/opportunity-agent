from datetime import date
from opp.gate import gate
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
