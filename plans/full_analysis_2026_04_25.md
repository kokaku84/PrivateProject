# AI Trading System 전체 핀셋 분석 (2026-04-25)

## 백테스트 결과 요약
- 기간: 2023-01-02 ~ 2026-04-24 (865거래일)
- DB: temp/full_2023_2026.db
- 총 6,621건, +8,148,283원, PF=2.26

| AI | 건수 | WR | P&L | PF |
|---|---|---|---|---|
| StatisticalAI | 3,913 | 60.9% | +5,129,104 | 2.46 |
| HunterAI | 2,265 | 56.7% | +2,920,176 | 2.64 |
| EmotionalAI | 261 | 41.0% | +67,459 | 1.09 |
| SwingAI | 182 | 41.8% | +31,543 | 1.08 |

## 개선 우선순위

### P0: StatisticalAI BULL 레짐 가드 (예상 +694K)
- gidx≥0.70에서 443건 WR=26.9% -694,398원
- 원인: MA20_PULLBACK이 상승장에서 역효과
- 해결: BULL 레짐 MA20_PULLBACK 비활성화 또는 필터 강화

### P0: SwingAI 52W_HIGH 필터 강화 (예상 +148K)
- 137건 WR=33.6% EV=-1.094% -148,067원
- vol<2x: 108건 -174K / RSI<65: 52건 -145K
- 해결: RSI≥65 필수 + vol≥2x 엄격 적용 (또는 비활성화)
- TRIPLE_TF(+70K) + PARTIAL_ALIGN(+88K)이 실제 수익원

### P1: EmotionalAI CRISIS 가드 (+61K)
- gidx<0.30에서 34건 WR=20.6% -61,276원
- SHORT_SQUEEZE가 최대 손실원 (-290K)

### P1: HunterAI 약세장 가드
- worst 거래 60%가 gidx<0.50 모멘텀 진입
- gidx≥0.50 필터 추가 권고

### P2: MFE/MAE 계산 로직 추가
- 현재 mfe_pct, mae_pct 모두 0.0 기록
- 청산 타이밍 최적화 기반 확보 필요

## 레짐별 성과 매트릭스 (AI × Regime)
|  | CRISIS(<0.30) | BEAR(0.30-0.55) | NEUTRAL(0.55-0.70) | BULL(≥0.70) |
|---|---|---|---|---|
| EmotionalAI | -61K | +58K | +105K | -34K |
| HunterAI | +555K | +1,154K | +538K | +674K |
| StatisticalAI | +850K | +3,210K | +1,764K | **-694K** |
| SwingAI | 0 | 0 | +0.3K | +31K |
| **합계** | +1,344K | +4,422K | +2,406K | **-24K** |

## SwingAI 신호별 상세
| 신호 | 건수 | WR | EV | P&L |
|---|---|---|---|---|
| 52W_HIGH | 137 | 33.6% | -1.09% | -148,067 |
| TRIPLE_TF | 15 | 73.3% | +5.25% | +69,787 |
| PARTIAL_ALIGN | 13 | 84.6% | +6.95% | +88,437 |
| MA20_BOUNCE | 8 | 37.5% | -1.58% | -2,192 |

## Cross-AI 동시 진입
- HunterAI + StatisticalAI 동시: 812건 (48.1% 전원 수익)
- 3+ AI 동시: ~10건 (대체로 수익)
