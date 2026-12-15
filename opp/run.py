"""이벤트를 차례로 재생: 관문 → (필요하면) Deep Agents → 묶음 · 기록. --check면 expected.json과 견줌."""
import json, os, shutil, sys, uuid
import sentry_sdk, sentry_sdk.ai  # SENTRY_DSN이 없으면 아무것도 보내지 않음
from datetime import date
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


def pack(pid, meta, d, today, note=""):
    rows = "\n".join(f"| {c.get('조건', '—')} | {c.get('판정', '—')} | {c.get('원문', '—')} |" for c in d["checks"]) or "| (조건 없음) | 확인 필요 | — |"
    left = (date.fromisoformat(meta["마감"]) - today).days
    return f"""# 지원 준비 묶음 — {meta['기관']} · {meta['제목']}{note}
마감 {meta['마감']} (남은 날 {left}일)

| 조건 | 판정 | 원문 |
|---|---|---|
{rows}

할 일: ① 원문 다시 읽기 ② 제출물 준비 ③ 신청 초안 확인 — 신청은 사용자 '예' 뒤에만 보냄
"""


def run(out_dir, events_dir=ROOT / "events", profile_src=ROOT / "data/profile.json"):
    out = Path(out_dir); shutil.rmtree(out, ignore_errors=True)
    for sub in ("pack", "trace", "sent"): (out / sub).mkdir(parents=True)
    profile = out / "profile.json"; shutil.copy(profile_src, profile)
    st = {"seen": set(), "keys": set(), "spoken": set(), "applied": set(), "declined": set(), "pref_silenced": set(), "drafts": {}}
    results = {}
    sentry_sdk.ai.set_conversation_id(f"replay-{Path(events_dir).name}-{uuid.uuid4().hex[:8]}")  # 재생 한 번 = 대화 하나
    for f in sorted(Path(events_dir).glob("*.json")):
        with sentry_sdk.start_span(name=f"기회 비서 · 이벤트 {f.stem}", attributes={"sentry.op": "gen_ai.invoke_agent", "gen_ai.agent.name": "opportunity-agent"}):
            _one(f, out, profile, st, results)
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
                    (out / "pack" / f"{pid}.md").write_text(pack(pid, posting_meta(pid), d, today), encoding="utf-8")
                    verdict, reason = "speak", f"선호가 바뀌어 {pid}를 알림"
        elif ev["type"] == "user_reply":
            pid = ev.get("posting_id")
            if ev["reply"] == "decline":
                st["declined"].add(posting_meta(pid)["기관"]); verdict, reason = "silent", "거절 기록 — 이 기관 뒤 소식은 침묵"
            elif ev["reply"] == "approve" and pid in st["spoken"]:
                (out / "sent" / f"{pid}.txt").write_text("신청 초안을 보냄(시연: 실제 발송 대신 파일)", encoding="utf-8")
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
                    (out / "pack" / f"{pid}.md").write_text(pack(pid, {**meta, "마감": ev.get("새 마감", meta["마감"])}, d, today, note), encoding="utf-8")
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


if __name__ == "__main__":
    if os.environ.get("SENTRY_DSN"):
        sentry_sdk.init(dsn=os.environ["SENTRY_DSN"], traces_sample_rate=1.0, data_collection={"gen_ai": {"inputs": True, "outputs": True}, "user_info": False},  # 가상 데이터만 — 프롬프트 · 응답까지 트레이스에
                        environment=os.environ.get("OPP_MODEL", "fake").split(":")[-1])
    hold = "--holdout" in sys.argv  # 처음 보는 10건(events-holdout · expected-holdout.json)
    res = run(sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else ROOT / "out",
              events_dir=ROOT / ("events-holdout" if hold else "events"))
    if "--check" in sys.argv:
        exp = json.loads((ROOT / ("expected-holdout.json" if hold else "expected.json")).read_text(encoding="utf-8"))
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
