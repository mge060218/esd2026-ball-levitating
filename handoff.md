# Handoff — 센서 단독 실측 완료, 팬 개루프 시험 준비

**Last session close** · 2026-12-11 16:28 KST · 종료 기록 작성 직전 기준 커밋 `1466229`

**상태** · ready · [두 번째 세션 회의록](docs/meeting-notes/2026-12-11-1240-second-session-sensor-csv.md)

## 세션 시작의 순서

1. `git pull` 후 `git log --oneline 1466229..HEAD`로 종료 기록과 이후 노트북·Pi 커밋을 확인함.
2. 이 파일과 [첫 센서 실험 기록](logs/experiments/2026-12-11-hy-srf05-first-csv.md)을 읽고 목표·단계·검증 방법을 보고함. 학생 승인 후 착수함.

## 다음 작업 시퀀스

1. 학생과 팬·드라이버·전원의 실제 사양과 배선을 확인하고, 적용할 출력 한계와 물리적 보호 장치의 근거를 정리함.
2. 센서 단독 기록을 기준으로 저출력 팬 개루프 시험의 입력, 관찰 방법, 판정 및 전원 차단 기준을 사전등재하고 학생에게 승인받음.
3. 승인 후 학생이 장치 옆에서 낮은 출력으로 실행함. 팬 반응과 실제 적용값을 기록하고, 생성한 로그를 검사해 판정을 보고함.

## 핵심 진입점

- [HY-SRF05 실험과 원본 CSV](logs/experiments/2026-12-11-hy-srf05-first-csv.md) · [센서 로그 판정 도구](tools/check_sensor_log.py) · [프로젝트 안전 규칙](AGENTS.md) §3.

## 확정 (재론 불요)

- Raspberry Pi 3 Model B, Raspbian 13 32-bit에서 SSH 및 일반 사용자 GPIO 읽기·쓰기를 확인함. 이번 단독 측정에는 HY-SRF05를 사용함 — [회의록](docs/meeting-notes/2026-12-11-1240-second-session-sensor-csv.md#진행).
- 배선 수정 후 로그 및 센서 응답 기준을 모두 통과한 결과를 승인함 — 학생 · 2026-12-11 16:24 KST · [회의록](docs/meeting-notes/2026-12-11-1240-second-session-sensor-csv.md#결정--미결). 실패 런도 실험 기록에서 추적 가능함.

## 미결 (결정할 사람)

- 팬 드라이버·전원의 최종 구성, 실제 구동 한계, 최종 제어 주기·성능 기준, 일정 — 학생.
- 커밋 trailer 및 커밋 메시지 언어 — 학생.

## 환경 유의

- 접속 정보와 SSH 키는 로컬에 보관함.
- 10 Hz는 고정 표적 센서 시험의 샘플률로 기록함.
