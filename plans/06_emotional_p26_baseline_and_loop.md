# P26 Baseline + EmotionalAI 무제한 개선 루프 계획

## P26 Baseline (2026-05-19, F-10/F-3/F-12 라이브 정합성 fix 후)

### 영향 요약 (vs P24)
- **EmotionalAI**: +82,219 → **+58,062** (Δ -24,156). BULL inst_align_bonus 룩어헤드 제거로 BULL이 22,796→4,503 (-18,293).
- 기타 3 AI: 모두 noise (±2K 미만)

### EmotionalAI 진짜 baseline (P26)
| Metric | BEAR | BULL | SIDEWAYS | OVERALL |
|---|---|---|---|---|
| n | 28 | 30 | 27 | 85 |
| KRW | +20,004 | +4,503 | +33,555 | +58,062 |
| EV% | +1.21% | +0.44% | +0.06% | +0.57% |
| PF | 1.86 | 1.22 | 1.02 | 1.30 |
| WR% | 57.1% | 46.7% | 44.4% | 49.4% |
| RR | 1.39 | 1.39 | 1.28 | 1.33 |

### 사용자 목표 (msg 2162)
- **RR 1:2** (현재 1.33)
- **500K+ KRW** (현재 58K, **약 9배 필요**)
- 과적합 회피, 새 신호·전략 선호, 보조지표 적극 활용
- EmotionalAI 컨셉(감성·심리·공포·탐욕) 유지

## 무제한 개선 루프 운영 원칙

### 절대 원칙 (이탈 금지)
1. **감성 정당성 명시**: 모든 신규 신호에 EmotionalAI 컨셉 부합 근거 작성
2. **정량 모멘텀 지표 자제**: MACD/ADX/DMI/TRIX 등 차가운 신호는 StatisticalAI 영역
3. **리서치 선행**: Gemini/Codex 경유 이론·학술 근거 확보 후 구현
4. **9개월 표준 검증**: regime_test_months.md 4 레짐 검증 후 채택
5. **레짐 특정 효과**: 한 레짐에서만 양수면 해당 레짐에만 적용 (CLAUDE.md)
6. **과적합 회피**: 과거 거래 기반 필터 차단 사용 금지

### 우선 적용 보조지표 (감성·심리 부합)
| 지표 | 감성 정당성 | 사용 의도 |
|---|---|---|
| 투자심리선 (PSY) | 직접 심리 측정 (n일 상승 비율) | 70+ 과열 / 25- 공포 → 역발상 |
| Williams %R | 단기 과매도/과매수 = 군중 감정 | -80↓ 패닉 entry / -20↑ 탐욕 caution |
| RSI 다이버전스 | 가격 vs 모멘텀 괴리 = 심리 균열 | 강세 다이버전스 = 공포 끝물 진입 |
| VR (Volume Ratio) | 거래량 폭증 = 군중 참여 | 300+ 과열 / 70- 무관심 |
| OBV 다이버전스 | 가격 vs 누적거래량 괴리 | 가격↓ OBV↑ = 스마트머니 매집 |
| Parabolic SAR | 추세 반전점 = 감정 전환점 | 패닉 후 SAR 반전 = 진입 신호 |
| 일목 구름 돌파 | 추세 전환 시각화 = 심리 변곡 | 구름 돌파 + 거래량 = momentum birth |
| Envelope/Bollinger | 변동성 극단 = 감정 극단 | 하단 이탈 + retail 투매 = 진입 |
| CCI | 평균 회귀 강도 = 추세 피로 | -100↓ 공포 매집 / +100↑ 과열 caution |

### 보류 (정량 영역 → StatAI 적합)
- MACD, ADX/DMI, TRIX, Fast/Slow STC, ROC, MOM, SAR (단순 가격)
- 단, 이들 일부는 다이버전스/감성 결합 시 EmotionalAI 활용 검토 가능

### 루프 단계
**Step 1**: Gemini 리서치 — 9개 우선 지표별 학술/실증 근거 (BEAR/BULL/SIDEWAYS 효과)
**Step 2**: Codex 설계 검토 — EmotionalAI 진입 로직에 어떻게 통합할지
**Step 3**: implementer 구현 — 1~2개 지표씩 단계 도입
**Step 4**: 9개월 검증 — P27, P28, ...
**Step 5**: 채택/기각 → 다음 사이클

각 사이클 종료 후 사용자에게 Telegram 보고. EmotionalAI 500K 도달 시 루프 종료.
