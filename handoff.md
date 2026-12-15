# 프로젝트 마무리 · 탁구공의 실시간 부상 높이 제어

**2026-12-15 · 시연 완료 · 최종 보고서 작성 완료**

## 최종 자료

- [한 페이지 보고서 PDF](docs/report/ball-height-final.pdf) · [편집용 Word](docs/report/ball-height-final.docx)
- [8차 회의록](docs/meeting-notes/2026-12-15-1539-eighth-session-final-report.md) · [AI 사용 기록](docs/ai-usage.md)
- [7차 회의록](docs/meeting-notes/2026-12-15-1354-seventh-session-venue-validation.md) · [시험장 실험 기록](logs/experiments/2026-12-15-session-seven-venue-validation.md) · [원본과 분석법](logs/session-seven/README.md)

## 최종 시연 구성

개발·실험 기록은 7차에서 마무리함. 8차에서는 실제 시연을 바탕으로 공 교체, 중심 높이 보정, 진동 완화 과정을 보고서에 정리함.

- 입력은 공 중심 높이(cm)임. 내부 아랫면 목표는 입력 × 10 − 22 mm임. 0 또는 2.2는 정지 후 대기, exit은 종료임.
- Pi의 `sh ~/run-ball-demo.sh`와 `sh ~/run-ball-demo-kd120.sh`는 같은 `ball-demo-center-kp017.py`를 실행함. 전 높이 Kp 0.19 버전은 `sh ~/run-ball-demo-kp019.sh`로 실행함.
- Kp는 이동 기준이 목표 100 mm에 도달했을 때 0.17, 이외 0.19임. Ki 0.07, 상승 Kd 0.098, 하강 Kd 0.120임.

## 기록 범위

시연에서 확인한 움직임과 장치 간 비교는 현장 관찰에 근거함. 정량 결과와 검증 범위는 7차 실험 기록에 따름. 프로젝트를 종료하며 추가 예정 작업은 없음.
