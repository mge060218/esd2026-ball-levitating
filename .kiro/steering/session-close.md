---
inclusion: manual
---

# 세션 종료 (`/session-close` 로 호출합니다)

`AGENTS.md` §1-3 종료 절차와 §6-1 회의록 규칙에 따라 지금 세션을 닫습니다. 절차 본문은 `AGENTS.md` 에만 있습니다.

1. `date +"%Y-%m-%d %H:%M"` 으로 현재 시각을 읽습니다
2. `docs/meeting-notes/TEMPLATE.md`로 회의록을 작성합니다. 프롬프트의 공개 범위와 역할 기록은 `AGENTS.md` §6을 따릅니다.
3. `handoff.md` 를 덮어쓰고 `docs/ai-usage.md` 에 한 줄을 추가합니다
4. commit · push 한 뒤, 학생이 검토할 항목 (공개 범위 · 시각 · 결정자 · 가정으로 남긴 것) 을 짧게 보고합니다
