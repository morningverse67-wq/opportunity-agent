"""모델은 여기 한 곳에서만 고른다. OPP_MODEL=fake(기본) | 'google_genai:gemini-3.5-flash-lite' 같은 init_chat_model 문자열.
키 · 모델은 저장소 맨 위 .env(KEY=값 줄)에서 읽는다 — 이미 export한 값이 먼저."""
import json, os, re
from pathlib import Path

_env = Path(__file__).resolve().parent.parent / ".env"
if _env.exists():
    for _l in _env.read_text().splitlines():
        if "=" in _l and not _l.lstrip().startswith("#"):
            _k, _v = _l.split("=", 1); os.environ.setdefault(_k.strip(), _v.strip())
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class FakeModel(BaseChatModel):
    """키 없이 판단 흐름을 시험하는 정해진 모델: 원문의 조건 칸을 읽고 규칙대로 decide를 부른다."""

    @property
    def _llm_type(self):
        return "fake-rules"

    def bind_tools(self, tools, **kw):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kw):
        tool_out = {m.name: m.content for m in messages if isinstance(m, ToolMessage)}
        if "decide" in tool_out:
            msg = AIMessage(content="done")
        elif not tool_out:
            pid = json.loads([m for m in messages if isinstance(m, HumanMessage)][-1].content)["posting_id"]
            msg = AIMessage(content="", tool_calls=[
                {"name": "read_posting", "args": {"posting_id": pid}, "id": "c1"},
                {"name": "read_profile", "args": {}, "id": "c2"}])
        else:
            msg = AIMessage(content="", tool_calls=[{"name": "decide", "args": rule_decide(tool_out["read_posting"], tool_out["read_profile"]), "id": "c3"}])
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _cond(posting):
    m = re.search(r"```조건\n(.*?)```", posting, re.S)
    return json.loads(m.group(1)) if m else {}


def rule_decide(posting, profile):
    c, p = _cond(posting), json.loads(profile)
    checks = []
    def chk(name, ok, quote):
        checks.append({"조건": name, "판정": "맞음" if ok else "안 맞음", "원문": quote})
    if "졸업_이후" in c:
        chk("졸업 시기", p["졸업"] >= c["졸업_이후"], f"{c['졸업_이후']} 이후 졸업자")
    if "경력_최대년" in c:
        chk("경력", p["경력년"] <= c["경력_최대년"], f"경력 {c['경력_최대년']}년 이하")
    if c.get("미취업"):
        chk("미취업", p["미취업"], "미취업자")
    if c.get("전일제") and not p["선호"]["전일제_괜찮음"]:
        chk("선호: 전일제", False, "전일제 과정")
    if c.get("비용", 0) > 0 and not p["선호"]["유료_괜찮음"]:
        chk("선호: 비용", False, f"참가비 {c['비용']}원")
    bad = [x for x in checks if x["판정"] == "안 맞음"]
    return {"verdict": "silent" if bad else "speak", "checks": checks,
            "reason": "; ".join(f"{x['조건']} 안 맞음" for x in bad) or "모든 조건 맞음"}


def get_model():
    name = os.environ.get("OPP_MODEL", "fake")
    if name == "fake":
        return FakeModel()
    from langchain.chat_models import init_chat_model
    return init_chat_model(name)
