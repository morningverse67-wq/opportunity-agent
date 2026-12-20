# opportunity-agent — 자격 먼저 보는 기회 비서

새 공고 · 대회 · 교육 소식이 들어오면, 내 조건표와 지난 기록에 비춰 **자격이 맞고 새로운 것일 때만** 「지원 준비 묶음」을 만들고, 나머지는 까닭만 남기고 조용히 있는 개인 에이전트입니다. (2026 LangChain Personal Agent Hackathon 출품작)

## 돌려 보기

```bash
python3 -m venv .venv && .venv/bin/pip install deepagents langchain pytest sentry-sdk
.venv/bin/python -m pytest -q tests          # 키 없이: 관문 · 판정 규칙 시험
OPP_MODEL=fake .venv/bin/python -m opp.run --check   # 키 없이: 가짜 모델로 이벤트 20건 재생, expected.json과 견줌
.venv/bin/pip install langchain-google-genai && cp .env.example .env   # 키가 있어야: .env에 GOOGLE_API_KEY 적기
.venv/bin/python -m opp.run --check --out out-real  # 실제 모델로 같은 20건 → out-real/report.md(틀린 판단 · 실행 기록 5건)
```

처음 보는 시험지 둘은 `--check` 앞에 `--holdout` 또는 `--holdout2`를 붙입니다. 이 둘은 조건이 문장으로만 적혀 있어 실제 모델로 돌려야 합니다(가짜 모델은 조건표 칸만 읽음). 실제 모델로 돌린 스무 건 기록은 `records/`에 있습니다(점수 `records/report.md` · 이벤트마다 `records/trace/`).

| 갈래 | 무엇이 도나 | 필요한 것 |
|---|---|---|
| 키 없이 | 관문(중복 · 거절 · 마감 · 이미 본 글) · Deep Agents 그래프 · 도구 호출 · 침묵 · 승인 뒤 행동 · 기록 | Python 3.11+ |
| 키가 있어야 | 원문을 모델이 직접 읽고 조건을 판정 | 모델 키(`OPP_MODEL`) |

## 흐름

이벤트(`events/*.json`) → 관문(코드, 말할 까닭이 없으면 모델을 부르지 않음) → Deep Agents(`read_posting` · `read_profile` → `decide`) → 묶음(`out/pack/`) · 기록(`out/trace/`) → 바깥 행동(신청)은 사용자 '예'(`user_reply: approve`) 뒤에만(`out/sent/`).

## 말할 때 · 침묵할 때 (12-16 참가자 확정)
1. 조건 하나라도 원문상 '안 맞음'이면 침묵(마감이 가까워도).
2. 원문에 조건이 없으면 '확인 필요'로 적고 말함.
3. 같은 공고(기관 · 제목 · 마감 같음)가 다른 곳에 다시 오면 침묵.
4. 낸 곳의 새 소식은 상태 변경일 때만 말함.
5. '안 감'이라 한 곳의 뒤 소식은 침묵.
6. 마감이 바뀌면 앞서 낸 묶음을 고쳐 다시 알림(정정).
7. 돈이 드는 것 · 전일제는 선호가 '괜찮음'일 때만 말함 — 선호가 바뀌면 그 까닭으로 침묵했던 공고를 다시 봄.
8. 남은 날 1일 미만은 보류.
9. 묶음의 판정에는 원문 인용이 붙음.
10. 신청 · 메일은 초안까지, 사용자 '예' 뒤에만.

## 데이터
모든 사람 · 기관 · 공고는 가상입니다. 실제 개인정보는 없습니다.
