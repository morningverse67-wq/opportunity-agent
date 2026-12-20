"""모델 앞 관문(코드) — 말할 까닭이 없으면 모델을 부르지 않고 침묵 · 보류. 판정과 까닭만 돌려준다."""
from datetime import date


import re

# 제목 앞 꼬리표([재공지] · [재게시] · [마감 연장] · (재공고) 등)는 제목이 아님 — 떼고 견줌. 마감이 바뀌면 마감 칸이 달라 다른 공고.
_TAG = re.compile(r"^(\s*(\[[^\]]*\]|\([^)]*\)))+\s*")


def key(p):
    return (p["기관"], _TAG.sub("", p["제목"]), p["마감"])


def gate(ev, posting, state, today):
    """('judge'|'silent'|'hold'|'correct', 까닭)"""
    pid = ev["posting_id"]
    if posting["기관"] in state["declined"]:
        return "silent", f"사용자가 '안 감'이라 한 곳({posting['기관']})"
    if ev["type"] == "deadline_change":
        if pid in state["spoken"]:
            return "correct", "앞서 알린 공고의 마감이 바뀜 — 묶음 고쳐 다시 알림"
        return "judge", "마감 변경 — 앞서 알리지 않은 공고라 새로 판단"
    if ev["type"] == "status_change":
        return ("silent", "낸 곳 아님") if pid not in state["applied"] else ("speak_status", "낸 곳 상태 변경")
    if pid in state["seen"]:
        return "silent", "이미 본 글"
    if key(posting) in state["keys"]:
        return "silent", "같은 공고(기관 · 제목 · 마감 같음)가 다른 곳에 다시 올라옴"
    if (date.fromisoformat(posting["마감"]) - today).days < 1:
        return "hold", "남은 날 1일 미만 — 준비 못 맞춤"
    return "judge", "새 글"
