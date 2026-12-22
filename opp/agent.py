"""Deep Agents 판단 — 원문 · 조건표를 읽기 도구로 확인하고 decide 하나로 말함/침묵을 정한다."""
import json
from pathlib import Path
from langchain_core.tools import tool
from deepagents import create_deep_agent, HarnessProfile, register_harness_profile
from .model import get_model

ROOT = Path(__file__).resolve().parent.parent
# 판정에 쓰지 않는 기본 도구 8개(파일 · 하위 에이전트)는 모델에 보이지 않게 — 매 호출 도구 설명이 줄어듦
_UNUSED = frozenset({"ls", "read_file", "write_file", "edit_file", "delete", "glob", "grep", "task"})
for _p in ("google_genai", "fakemodel"):  # ponytail: 쓰는 공급자 둘만, 새 공급자를 쓰면 여기에 더함
    register_harness_profile(_p, HarnessProfile(excluded_tools=_UNUSED))
PROMPT = """너는 구직자 한 사람의 기회 비서다. 받은 공고 하나에 대해:
1) read_posting으로 원문을, read_profile로 사용자 조건표와 선호를 읽는다.
2) 원문의 자격 조건마다 사용자와 맞는지 판정하고, 판정마다 원문 문장을 그대로 인용한다.
3) 조건 하나라도 '안 맞음'이면 verdict=silent. 원문에 조건이 없으면 '확인 필요'로 적고 말해도 된다.
4) 돈이 드는 것 · 전일제는 선호가 괜찮음일 때만 speak.
5) decide를 정확히 한 번 부르고 끝낸다. 신청 · 메일 같은 바깥 행동은 하지 않는다."""


def build(profile_path):
    out = {}

    def read_posting(posting_id: str) -> str:
        """공고 원문을 읽는다."""
        return (ROOT / "data/postings" / f"{posting_id}.md").read_text(encoding="utf-8")

    def read_profile() -> str:
        """사용자 조건표와 선호를 읽는다."""
        return Path(profile_path).read_text(encoding="utf-8")

    @tool(return_direct=True)  # 판정을 기록하면 끝 — 뒤에 모델을 한 번 더 부르지 않음(트레이스에서 찾은 낭비)
    def decide(verdict: str, checks: list[dict], reason: str) -> str:
        """판정을 기록한다. verdict는 speak 또는 silent.
        checks의 항목마다 키는 정확히 셋: "조건"(이름), "판정"("맞음" | "안 맞음" | "확인 필요"), "원문"(공고 문장 그대로)."""
        out.update(verdict=verdict, checks=checks, reason=reason)
        return "기록함"

    agent = create_deep_agent(model=get_model(), tools=[read_posting, read_profile, decide], system_prompt=PROMPT)
    return agent, out


def judge(posting_id, profile_path):
    agent, out = build(profile_path)
    res = agent.invoke({"messages": [{"role": "user", "content": json.dumps({"posting_id": posting_id})}]})
    calls = [tc["name"] for m in res["messages"] for tc in (getattr(m, "tool_calls", None) or [])]
    return out or {"verdict": "hold", "checks": [], "reason": "모델이 decide를 부르지 않음"}, calls
