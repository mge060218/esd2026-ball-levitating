# Handoff — 첫 센서 CSV 준비

**Last session close**: 2026-12-11 12:22 KST · 종료 기록 작성 직전 기준 커밋 `9bab3ac`

**상태**: ready · [첫 세션 회의록](docs/meeting-notes/2026-12-11-1212-first-session-log-check.md)

## 세션 시작의 순서

1. `git pull` 후 `git log --oneline 9bab3ac..HEAD`로 종료 기록 커밋과 이후 노트북·Pi 커밋을 확인함.
2. 이 파일과 첫 세션 회의록을 읽고 다음 작업의 목표·단계·검증 방법을 보고함. 학생 승인 후 착수함.

## 다음 작업 시퀀스

1. 학생과 Pi의 실제 OS, SSH 접속, GPIO 권한, 동일 저장소 clone 여부를 확인하고 준비 상태를 기록함.
2. 학생이 사용할 초음파 센서를 확인한 뒤 센서 단독 측정의 목표 샘플률·수집 시간·판정 기준을 [실험 기록 양식](logs/experiments/TEMPLATE.md)에 사전등재함.
3. 센서만 읽어 `t`, `tick`, `distance_mm`, `sensor_valid`를 기록함. 실제 적용 조건과 평균 샘플률을 남기고 [로그 검사 스크립트](tools/check_log.py)에서 `PASS`를 확인함.

## 핵심 진입점

- [프로젝트 규칙](AGENTS.md) §3–4, §8 · [검사 스크립트](tools/check_log.py) · [첫 세션 검사 결과](docs/meeting-notes/2026-12-11-1212-first-session-log-check.md#재현-조건-및-검사-결과)

## 확정 (재론 불요)

- 하드웨어 없이 정상·누락 합성 CSV로 로그 검사기를 검증하는 계획을 승인함 — 학생 · 2026-12-11 12:17 KST · [회의록 P2](docs/meeting-notes/2026-12-11-1212-first-session-log-check.md#프롬프트-기록).
- 정상 `PASS`·누락 `VOID` 검사 결과를 승인함 — 학생 · 2026-12-11 12:19 KST · [회의록](docs/meeting-notes/2026-12-11-1212-first-session-log-check.md#결정--미결).

## 미결 (결정할 사람)

- 센서 최종 모델, Pi OS와 역할, 실제 제어 주기는 장비·측정 결과를 확인한 뒤 학생이 결정함.
- 팬 드라이버·전원 사양, 구동 안전 한계, 성능 합격 기준, 일정은 학생이 결정함.
- 커밋 trailer와 커밋 메시지 언어는 학생이 결정함.

## 환경 유의

- Pi 접속 정보는 로컬 `.env`에만 둠.
- 첫 세션의 50 Hz는 합성 CSV에 적용한 검사 조건으로 기록함.
