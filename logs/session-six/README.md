# 6차 원본과 재계산 방법

원본 파일명은 UTC임. 회의록은 한국 시간을 사용함. 파일명에 시각이 없는 rest.csv와 mid-check.csv는 초기 정적 측정임. [색인](index.csv)에서 각 파일의 행 수와 시간 검사, 정지 사유 및 유효하지 않은 센서 행 수를 확인함.

| 경로 | CSV 수 | 범위 |
|---|---:|---|
| static | 11 | 초기 2개와 센서 점검 9개 |
| open-loop | 21 | 자력 기동·유지 |
| autotune | 33 | 자동 탐색 시도별 원본 |
| control | 78 | 고정 목표 11개, 실시간 64개, 보조 측정 3개 |
| demo | 8 | 순차 변경 5개, 그 외 아랫면 2개와 중심 1개 |

원본 151개가 `tools/check_log.py`의 10 Hz 시각·tick 검사를 통과함. 센서 유효값이 전혀 없는 원본 9개는 높이 평가에서 제외함. 정상 종료 행은 측정 행이 아니므로 invalid_except_stop 집계에서 뺌. 파일이 중간에 끝나더라도 남은 행의 간격 검사를 통과할 수 있어 마지막 상태도 함께 확인함.

저장소 루트에서 다음 명령으로 index.csv와 [windows.csv](windows.csv)를 다시 생성함.

```bash
python3 -B tools/analyze_height_control.py logs/session-six
```

- bottom-first10은 hold 상태에서 ±10 mm에 처음 들어온 이후 100개 표본을 사용함. center-last5는 입력 구간 마지막 50개 표본을 사용함. 부족하거나 유효하지 않은 구간은 incomplete로 남김.
- sd_mm은 구간 내 모집단 표준편차임. rms_error_mm은 목표 대비 오차 제곱의 평균에 제곱근을 취함. longest_s는 범위 내 최장 연속 표본 수를 10으로 나눈 값임.
- fan_cmd는 0~1의 명령 비율이며 duty_pct는 퍼센트임. 실제 풍량·전류·회전수의 측정값으로 해석하지 않음. 아랫면과 중심 기록의 열 정의는 [시연 기록](../experiments/2026-12-15-height-tracking.md)에 정리함.
