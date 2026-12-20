"""키 없이: 가짜 모델로 이벤트 20건을 재생해 침묵 · 정정 · 승인 뒤 행동 · 선호 반영이 도는지 본다(흐름 확인용 — 판단 점수는 실제 모델로만 잰다)."""
import json
from opp.run import run, ROOT


def test_replay_flow(tmp_path):
    res = run(tmp_path)
    exp = json.loads((ROOT / "expected.json").read_text(encoding="utf-8"))
    assert res == exp
    assert (tmp_path / "sent" / "p01.txt").exists()          # 승인 뒤에만 보냄
    assert not (tmp_path / "sent" / "p02.txt").exists()      # 알리지 않은 공고는 승인해도 안 보냄
    sent = (tmp_path / "sent" / "p01.txt").read_text(encoding="utf-8")
    assert "주니어 백엔드 캠프" in sent and "경력 2년" in sent and "졸업" not in sent   # 공고가 물은 것만 초안에
    assert "2026-12-26까지" in (tmp_path / "pack" / "p01.md").read_text(encoding="utf-8")   # 마감(12-28) 이틀 앞
    assert "정정" in (tmp_path / "pack" / "p07.md").read_text(encoding="utf-8")
    t = json.loads((tmp_path / "trace" / "02.json").read_text(encoding="utf-8"))
    assert t["steps"][1]["tools"] == ["read_posting", "read_profile", "decide"]   # 읽기 도구로 원문을 본 뒤 판정
