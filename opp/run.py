"""이벤트를 차례로 재생: 관문 → (필요하면) Deep Agents → 묶음 · 기록. --check면 expected.json과 견줌."""
import json, os, shutil, sys, uuid
import sentry_sdk, sentry_sdk.ai  # SENTRY_DSN이 없으면 아무것도 보내지 않음
from sentry_sdk.consts import SPANDATA
from datetime import date, timedelta
from pathlib import Path
from .gate import gate, key
from .agent import judge, ROOT
from .model import _cond

POST = ROOT / "data/postings"


def posting_meta(pid):
    head = {}
    for l in (POST / f"{pid}.md").read_text(encoding="utf-8").splitlines()[:6]:
        if ":" in l:
            k, v = l.split(":", 1); head[k.strip()] = v.strip()
    return head


# 조건 이름에 이 낱말이 있으면 챙길 증빙
PROOF = {"졸업": "졸업증명서", "경력": "경력증명서", "취업": "고용보험 자격 이력(미취업 확인)"}


def draft(meta, d, prof):
    """신청 초안: 내 조건표에서 이 공고가 물은 것만 적는다. 원문에서 확인 못 한 조건은 물음으로 남긴다."""
    names = " ".join(str(c.get("조건", "")) for c in d["checks"])
    mine = [t for k, t in {"졸업": f"{prof['졸업']} 졸업", "경력": f"경력 {prof['경력년']}년", "취업": "현재 미취업" if prof["미취업"] else "현재 재직 중"}.items() if k in names]
    ask = [f"- 여쭙니다: {c.get('조건')} 조건을 확인 부탁드립니다." for c in d["checks"] if c.get("판정") == "확인 필요"]
    return "\n".join([f"제목: [{meta['제목']}] 신청합니다 — {prof['이름']}", "", f"{meta['기관']} 담당자님, 안녕하세요. {meta['제목']}에 신청합니다.",
                      *([f"- 자격: {' · '.join(mine)}"] if mine else []), f"- 이번에 이루려는 것: {prof['목표']}", *ask, "", f"{prof['이름']} 드림", ""])


def write_pack(out, pid, meta, d, today, profile, note=""):
    (out / "pack" / f"{pid}.md").write_text(pack(pid, meta, d, today, note), encoding="utf-8")
    (out / "pack" / f"{pid}-신청초안.txt").write_text(draft(meta, d, json.loads(profile.read_text(encoding="utf-8"))), encoding="utf-8")


def pack(pid, meta, d, today, note=""):
    rows = "\n".join(f"| {c.get('조건', '—')} | {c.get('판정', '—')} | {c.get('원문', '—')} |" for c in d["checks"]) or "| (조건 없음) | 확인 필요 | — |"
    due = date.fromisoformat(meta["마감"]); left = (due - today).days
    names = " ".join(str(c.get("조건", "")) for c in d["checks"])
    proof = " · ".join(v for k, v in PROOF.items() if k in names) or "공고가 따로 물은 증빙 없음"
    send_by = max(today, due - timedelta(days=2))  # 마감 이틀 앞
    return f"""# 지원 준비 묶음 — {meta['기관']} · {meta['제목']}{note}
마감 {meta['마감']} (남은 날 {left}일)

| 조건 | 판정 | 원문 |
|---|---|---|
{rows}

할 일
1. 증빙 챙기기: {proof}
2. 신청 초안 읽고 고치기: {pid}-신청초안.txt
3. {send_by}까지 '예' 하기(마감 이틀 앞) — '예' 전에는 보내지 않음
"""


def run(out_dir, events_dir=ROOT / "events", profile_src=ROOT / "data/profile.json"):
    out = Path(out_dir); shutil.rmtree(out, ignore_errors=True)
    for sub in ("pack", "trace", "sent"): (out / sub).mkdir(parents=True)
    profile = out / "profile.json"; shutil.copy(profile_src, profile)
    st = {"seen": set(), "keys": set(), "spoken": set(), "applied": set(), "declined": set(), "pref_silenced": set(), "drafts": {}}
    results = {}
    sentry_sdk.ai.set_conversation_id(f"replay-{Path(events_dir).name}-{uuid.uuid4().hex[:8]}")  # 재생 한 번 = 대화 하나
    for f in sorted(Path(events_dir).glob("*.json")):
        with sentry_sdk.start_span(name=f"기회 비서 · 이벤트 {f.stem}", attributes={"sentry.op": "gen_ai.invoke_agent", "gen_ai.agent.name": "opportunity-agent"}) as span:
            span.set_attribute(SPANDATA.GEN_AI_REQUEST_MESSAGES, json.dumps([{"role": "user", "content": f.read_text(encoding="utf-8")}], ensure_ascii=False))
            final = _one(f, out, profile, st, results)  # 바깥 구간에도 입력(이벤트) · 출력(판정)을 남김 — 화면 '입출력 안 잡힘' 안내 없앰
            span.set_attribute(SPANDATA.GEN_AI_RESPONSE_TEXT, json.dumps([f"{final['verdict']}: {final['reason']}"], ensure_ascii=False))
    return results


def _one(f, out, profile, st, results):
        ev = json.loads(f.read_text(encoding="utf-8")); eid = f.stem; today = date.fromisoformat(ev["today"])
        sentry_sdk.set_tag("event.type", ev["type"])
        tr = {"event": ev, "steps": []}
        if ev["type"] == "pref_change":
            p = json.loads(profile.read_text()); p["선호"].update(ev["선호"]); profile.write_text(json.dumps(p, ensure_ascii=False))
            redo = sorted(st["pref_silenced"]); tr["steps"].append({"선호 바뀜": ev["선호"], "다시 볼 공고": redo})
            verdict, reason = "silent", "선호만 바뀜 — 다시 볼 공고는 아래"
            for pid in redo:
                d, calls = judge(pid, profile)
                tr["steps"].append({"posting": pid, "tools": calls, **d})
                if d["verdict"] == "speak":
                    st["pref_silenced"].discard(pid); st["spoken"].add(pid)
                    write_pack(out, pid, posting_meta(pid), d, today, profile)
                    verdict, reason = "speak", f"선호가 바뀌어 {pid}를 알림"
        elif ev["type"] == "user_reply":
            pid = ev.get("posting_id")
            if ev["reply"] == "decline":
                st["declined"].add(posting_meta(pid)["기관"]); verdict, reason = "silent", "거절 기록 — 이 기관 뒤 소식은 침묵"
            elif ev["reply"] == "approve" and pid in st["spoken"]:
                shutil.copy(out / "pack" / f"{pid}-신청초안.txt", out / "sent" / f"{pid}.txt")  # 시연: 실제 발송 대신 파일
                st["applied"].add(pid); verdict, reason = "act", "사용자 '예' 뒤 신청 실행"
            else:
                verdict, reason = "hold", "승인할 묶음이 없음"
        else:
            pid = ev["posting_id"]; meta = posting_meta(pid)
            g, why = gate(ev, meta, {**st, "keys": st["keys"]}, today)
            tr["steps"].append({"gate": g, "reason": why})
            if g in ("judge", "correct"):
                d, calls = judge(pid, profile)
                broken = [c for c in d["checks"] if not {"조건", "판정", "원문"} <= set(c)]
                if broken or "decide" not in calls:
                    sentry_sdk.capture_message(f"깨진 도구 호출: {pid} decide " + ("안 부름" if "decide" not in calls else f"칸 빠짐 {broken[:1]}"), level="warning")
                tr["steps"].append({"tools": calls, **d})
                if d["verdict"] == "speak":
                    note = " (정정: 마감 바뀜)" if g == "correct" else ""
                    write_pack(out, pid, {**meta, "마감": ev.get("새 마감", meta["마감"])}, d, today, profile, note)
                    st["spoken"].add(pid); verdict, reason = ("correct" if g == "correct" else "speak"), d["reason"]
                else:
                    # 선호로 갈릴 수 있는 공고(전일제 · 유료)는 원문 조건표로 고름 — 모델이 붙인 조건 이름에 기대지 않음
                    c = _cond((ROOT / "data/postings" / f"{pid}.md").read_text(encoding="utf-8"))
                    if c.get("전일제") or c.get("비용", 0) > 0:
                        st["pref_silenced"].add(pid)
                    verdict, reason = "silent", d["reason"]
            elif g == "speak_status":
                verdict, reason = "speak", why
            else:
                verdict, reason = g, why
            st["seen"].add(pid); st["keys"].add(key(meta))
        tr["final"] = {"verdict": verdict, "reason": reason}
        (out / "trace" / f"{eid}.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
        results[eid] = verdict
        sentry_sdk.set_tag("verdict", verdict)
        print(f"{eid}  {verdict:8} {reason}")
        return tr["final"]


if __name__ == "__main__":
    if os.environ.get("SENTRY_DSN") and os.environ.get("OPP_MODEL", "fake") != "fake":  # 가짜 모델 돌림은 추적 화면에 안 섞음
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0, server_name="replay", attach_stacktrace=False, data_collection={"gen_ai": {"inputs": True, "outputs": True}, "user_info": False},  # 가상 데이터만 — 프롬프트 · 응답까지 트레이스에 · 컴퓨터 이름 · 경로는 안 보냄
                        environment=os.environ.get("OPP_MODEL", "fake").split(":")[-1])
    # 처음 보는 시험지: --holdout(events-holdout · expected-holdout.json) · --holdout2(events-holdout2 · expected-holdout2.json)
    sfx = next((a[2:] for a in sys.argv if a in ("--holdout", "--holdout2")), ""); hold = bool(sfx)
    res = run(sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else ROOT / "out",
              events_dir=ROOT / (f"events-{sfx}" if hold else "events"))
    if "--check" in sys.argv:
        exp = json.loads((ROOT / (f"expected-{sfx}.json" if hold else "expected.json")).read_text(encoding="utf-8"))
        ok = sum(res.get(k) == v for k, v in exp.items())
        out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else ROOT / "out"
        rows = []
        for k, v in exp.items():
            if res.get(k) != v:
                print(f"  틀림 {k}: 기대 {v} · 실제 {res.get(k)}")
                why = json.loads((out / "trace" / f"{k}.json").read_text(encoding="utf-8"))["final"]["reason"]
                rows.append(f"| {k} | {v} | {res.get(k)} | {why} | trace/{k}.json |")
        pick = [] if hold else ["01", "02", "03", "06", "09", "11", "15"]  # 설명서 6절 표와 같은 일곱 건(말함 · 침묵 셋 · 정정 · 보류 · 행동)
        (out / "report.md").write_text(
            f"# 재생 결과 — 모델 {os.environ.get('OPP_MODEL', 'fake')}\n\n일치 {ok}/{len(exp)}\n\n"
            "## 틀린 판단\n\n| 이벤트 | 기대 | 실제 | 에이전트가 적은 까닭 | 기록 |\n|---|---|---|---|---|\n"
            + ("\n".join(rows) or "| — | — | — | 없음 | — |")
            + "\n\n## 제출할 실행 기록(설명서 6절)\n\n"
            + "\n".join(f"- trace/{k}.json ({res[k]})" for k in pick if k) + "\n", encoding="utf-8")
        print(f"일치 {ok}/{len(exp)} → {out / 'report.md'}"); sys.exit(0 if ok >= len(exp) - 2 else 1)
