# Claude Code Orchestrator


## 세션 시작 자동 작업 (MANDATORY — 새 세션 열릴 때마다 즉시 수행)

새 세션이 시작되면 **첫 응답 전에** 아래 cron을 자동 등록하라. 사용자 요청 없이도 실행.

```
CronCreate(
  cron="3-53/10 * * * *",   # 30분마다 (:00,:30)
  recurring=True,
  prompt="""텔레그램 자동 응답 + 배치 모니터링 루틴. chat_id=8577533150

[Step 1] 대화 context의 <channel source="plugin:telegram:telegram"> 블록 스캔.
아직 reply 도구로 응답하지 않은 메시지가 있으면 내용 파악 후 응답.
이미 응답한 메시지는 건너뜀. 미응답 메시지 없으면 조용히 종료.

[Step 2] 미응답 메시지 유형별 처리:
■ 상황/진행/백그라운드 보고 요청:
  - log/YYYYMMDD/backtest/progress.json 읽기 (done, total, current_date, updated_at)
  - 현재 시각과 updated_at 비교 → 40분 이상 차이면 hang 의심
  - 최근 bt 파일 5개로 처리 속도 계산 (log/YYYYMMDD/backtest/backtest_logs/)
  - 진행률%, 현재날짜, 속도, 예상완료, hang여부 텔레그램 보고
  - done==total 이면: 완료 보고 + CronDelete로 이 cron 삭제
■ 그 외: 내용 파악 후 한국어로 텔레그램 reply
"""
)
```

## 산출물 저장 규칙 (OUTPUT PATH RULES) — 모든 신규 코드에 반드시 준수

| 폴더 | 용도 | 예시 |
|------|------|------|
| `data/` | 영구 런타임 데이터. 날짜 하위 폴더 없음 | `data/snapshots/`, `data/cache/`, `data/portfolio_persist.db`, `data/bad_tickers_cache.json` |
| `log/YYYYMMDD/` | 날짜별 프로그램 실행 산출물 (로그·리포트·스크립트) | `log/20260414/backtest/`, `log/20260414/script/BATCH_SHORTS.txt` |
| `temp/` | 개발 중 임시 파일. 커밋 금지 | 테스트 스크립트, 1회성 디버그 파일 |
| `plans/` | 개발 계획 문서 | `plans/ml_integration_plan_v2.md` |

**규칙:**
- 날짜별 산출물은 반드시 `DailyOutputDir.get("subdir")` 사용 → `log/YYYYMMDD/subdir/` 자동 라우팅
- `data/` 하위에 날짜 폴더(`data/20260414/` 등) 직접 생성 금지
- 1회성 분석·테스트 스크립트는 루트나 `src/` 에 두지 않고 `temp/` 에 저장
- 리포트·계획 문서는 `plans/` 에 저장


## 백테스트 실행 원칙 (BACKTEST RULES) — 과튜닝 방지

**모든 파라미터 변경 및 검증 백테스트는 `data/regime_test_months.md`에 기반하여 실행한다.**

- `data/regime_test_months.md`: 장세 레짐별(BULL/BEAR/SIDEWAYS/HIGH_VOL) 대표 검증 월 목록
- **전체 전략 변경 시**: 반드시 4개 레짐 대표 월 전부에서 백테스트 → 모든 레짐에서 EV 감소 없을 때만 채택
- **레짐 분리 전략 (regime-specific code path)**: AI가 BEAR/NEUTRAL/BULL 등 별도 함수/분기로 분리되어 있고, 변경이 **단 하나의 레짐 코드 경로에만 적용**되는 경우 — 해당 레짐 3개월에서 EV/RR 개선 + **다른 레짐 월에서 portfolio cascading (자본 공유로 인한 SIDEWAYS PF/RR 회귀) 없음** 확인 시 채택 가능. 자본은 공유되므로 cascading 점검 필수 (자본 회수 시점 변화→다른 레짐 진입 다름).
- **레짐 특정 발동 조건 전략**: 코드가 특정 레짐에서만 발동하는 조건(`if _mkt_regime == SIDEWAYS` 등)을 가진 전략은 **해당 레짐 3개월에서 EV 개선 + 다른 레짐 월에서 의도치 않은 발동 없음** 확인 시 채택 가능.
- **단일 기간 최적화 결과만으로 채택 금지**: 특정 기간에만 좋은 파라미터는 과튜닝
- **변경 이력 기록**: AI별 결정 로그(`data/filter_log_swing_ai.md` 등)에 근거·검증 결과·채택 여부 반드시 기록
- 표준 검증 세트: BEAR(2023-10, 2024-01, 2024-11) / BULL(2024-06, 2023-11, 2024-03) / SIDEWAYS(2024-07, 2024-04, 2023-07)


## 데이터 원칙 (DATA RULES) — 절대 준수

**데이터가 없으면 실제 데이터를 수집하라. 목업(mock/dummy/fake) 데이터 생성 금지.**

- 스냅샷·캐시가 없는 날짜 → pykrx / yfinance / Naver Finance 등 실제 소스에서 수집
- 수집 실패 시 → 오류 로그 남기고 해당 종목/날짜 스킵. 임의 값으로 채우지 말 것
- 백테스트·시뮬레이션에서 실제 데이터 없이 임의 OHLCV·수급·매크로 값을 생성하는 코드 작성 금지


### Pipeline — Architecture (`src/engine/pipeline.py`)

**핵심: 4개 AI는 완전 독립 실행. Aggregator(크로스-AI 합의) 완전 제거.**

```
1.  MarketDataEngine       → market_data {ticker: DataFrame}, GlobalMarketContext
2.  AITrader × 4           → signals_by_ai {ai_name: List[Signal]}, drama_events
2b. DecisionReasonEngine   → AI 충돌 감지 + AI_DECISION_LOG (내러티브용, 실행에 미영향)
3.  Per-AI 독립 신호 랭킹   → 각 AI별 자신의 신호를 독립 정렬 (크로스-AI 합의 없음)
                             동일 종목에 복수 AI 동시 진입 허용
4.  Per-AI PositionSizer   → AI별 독립 포지션 사이징 루프
5.  Per-AI RiskEngine      → AI별 독립 위험 검증 (approved/rejected)
6.  ExecutionSimulator     → List[FillRecord]  (5 bps slippage; ONLY writer to PortfolioEngine)
6b. ML Feature Injection   → BUY 체결 직후 28개 피처 추출 → trade_pairs DB 저장
7.  PortfolioLedger        → state persists MORNING→AFTERNOON (no mid-day resets)
    HedgeFundLeague        → records session, logs ranked leaderboard (after Step 7)
8.  DramaNarrator          → console narrative + JSONL file
```

**Aggregator (`src/core/aggregator/engine.py`)**: 코드는 존재하나 pipeline에서 호출 안 됨. 레거시.
**InstitutionalRiskEngineV2 is NOT in this pipeline** — it belongs to `src/core/` only.

### Four AI Traders

| AI | Style | Loss Threshold | Capital |
|----|-------|---------------|---------|
| EmotionalAI | Sentiment-driven, impulsive | 5% drawdown | 25% |
| StatisticalAI | Quantitative, cold logic | 10% drawdown | 25% |
| SwingAI | Patient multi-day, 5-10 day holds | 8% drawdown | 25% |
| HunterAI | Volume breakout momentum, 45m hold | 6% drawdown | 25% |

**Capital**: `TEST_MODE = True` in `settings.py` → `CAPITAL_PER_AI = 100,000 KRW` × 4 = **400,000 KRW total**.
Stocks above 100k (e.g. Samsung 190k) trigger 1-share buy; stocks above 300k (e.g. SK Hynix) are rejected.
Set `TEST_MODE = False` and `CAPITAL_PER_AI = 3_500_000` for production 14M KRW capital.

HunterAI is in `src/core/ai/hunter.py` — 4 hard filters: vol≥3×, price≥+5%, RSI∈[60,85], 양봉.

### Key Architectural Rules

- **AITrader does NOT call the risk engine** — risk applied per-AI by pipeline after independent ranking
- **GlobalMarketContext is immutable** — built once per cycle, passed explicitly; never rebuilt inside ticker loops
- **Aggregator is REMOVED from pipeline** — `_resolve_debate()` / SESSION_WEIGHTS / debate model are legacy only
- **All AI scores are native 0–100** — `SCORE_BOUNDS = (0.0, 100.0)` for all strategies
- **Mood modifier**: affects CONFIDENCE ONLY — mood does NOT multiply signal scores
- **ExecutionSimulator** is the only component that calls `portfolio._apply_buy()`
- **2× 이상 레버리지 ETF 절대 금지 (불변 원칙)**: 252670/252710/233740/122630 등 2배 레버리지 ETF는 어떤 AI도 매수 불가. `INVERSE_ETFS`(114800, 123310, 251340)는 1× 인버스만 포함. 별도 차단 목록(LEVERAGED_ETFS) 불필요 — 설계상 포함되지 않음. 백테스트/라이브 동일 적용. 예외 없음
- **AI 간 자본 재분배 절대 금지 (불변 원칙)**: 각 AI(EmotionalAI/StatisticalAI/SwingAI/HunterAI)는 독립된 자금을 운용하는 분리된 개체다. 성과에 무관하게 CAPITAL_PER_AI는 고정. "SwingAI 자본 축소 후 타 AI 재배분" 등 AI 간 자본 이전 제안 금지. 예외 없음


### Important File Locations

| Component | Path |
|-----------|------|
| Standalone demo | `live_production_engine.py` |
| Pipeline entry | `main_trading_engine.py` |
| Pipeline (8-module) | `src/engine/pipeline.py` |
| Legacy orchestrator | `src/engine/trading_engine.py` |
| Position sizing | `src/engine/position_sizer.py` |
| Risk validation | `src/engine/risk_engine.py` |
| Fill simulation | `src/engine/execution_simulator.py` |
| Portfolio ledger | `src/engine/portfolio_ledger.py` |
| Trade decision fan-out | `src/engine/trade_decision_engine.py` |
| Decision reason validator | `src/engine/decision_reason_engine.py` |
| Hedge fund leaderboard | `src/engine/hedge_fund_league.py` |
| Narrative output | `src/engine/drama_narrator.py` |
| App wiring | `src/core/context.py` |
| Scheduler / old pipeline | `src/core/scheduler.py` |
| AI trader entity | `src/core/ai_trader.py` |
| Aggregator (debate model) | `src/core/aggregator/engine.py` |
| Drama engine | `src/core/drama_engine.py` |
| Risk engine v2 | `src/core/risk/institutional/v2/engine_v2.py` |
| Strategies | `src/strategies/{emotional,statistical,swing,momentum}.py` |
| Global market context | `src/core/global_context.py` |
| US→KR sector bridge | `src/core/sentiment/us_kr_bridge.py` |
| KRX data loader | `src/data/loaders/krx_loader.py` |
| Korean universe | `src/data/loaders/korea_universe.py` |
| Config & sector maps | `src/config/settings.py` |
| Portfolio state | `src/core/execution/portfolio_engine.py` |


### Sector Mapping Chain

```
US ETFs (SOXX, XLK, ARKK, XLE)
  → us_sector_engine.py  → US sector labels
  → us_kr_bridge.py      → KR sector multiplier keys
  → korea_sector_mapper.py → KR sector labels
  → settings.KR_SECTOR_MAP  (must match: SEMICONDUCTOR, BATTERY, AI_PLATFORM, ENERGY, PLATFORM)
```

### Data

- KRX tickers fetched via yfinance with `.KS` suffix (e.g. `005930.KS`); mock fallback per ticker on failure
- `HISTORY_DAYS = 60` in `krx_loader.py`
- All trading signals saved to SQLite at `data/trading_sim_prod.db`
- Reports written to `data/reports/{ts}_{session}_{blog,report,social}.txt`

# Claude Code Orchestrator

**멀티 에이전트 협업 프레임워크**
Claude Code(오케스트레이션), Codex CLI(심층 추론), Gemini CLI(대규모 리서치)를 통합하여 개발 속도와 품질을 극대화합니다.

## ⚠️ 절대 원칙 (CRITICAL RULES)
1. **언어 프로토콜:** 사고(Thought)/코드/로그는 **English**, 코드 주석 & 사용자 대화/설명은 **한국어**를 사용합니다.
2. **컨텍스트 보호 (필수):** 출력 크기가 10줄 이상 예상되거나 큰 파일 분석 시, **반드시 서브 에이전트(Codex/Gemini)를 경유**하여 메인 컨텍스트(200k)를 보호하십시오.
3. **모델 분리 원칙 (4-Layer):** 작업 종류에 따라 4개 계층으로 분리합니다.
   - **조율·판단·종합 = 메인(Opus)**: 무엇을 할지 결정하고, 다른 계층의 결과를 종합해 사용자에게 보고합니다.
   - **리뷰·설계·분석·검토·깊은추론 = Codex**: 설계 판단의 근거가 되는 분석·리뷰는 반드시 Codex에 위임합니다 (서브에이전트 경유). 메인은 Codex 답을 종합만 하지, 직접 설계/리뷰하지 않습니다.
   - **개발·수정·테스트 = `implementer` 서브 에이전트(Sonnet)**: 파일 편집·테스트 작성·빌드 실행 등 실제 구현은 반드시 implementer에 위임합니다. 1~2줄 단순 수정만 메인이 직접 처리합니다.
   - **일번적인 조사·리서치·대규모 분석 = Gemini**: 라이브러리 조사·코드베이스 광범위 분석·멀티모달은 Gemini에 위임합니다 (`general-purpose` 서브에이전트 경유).
4. **장기 작업 분할 & 병렬화:**(자세한 방법은 `dev-environment.md` 참고)
5. **Codex CLI 실패 처리 (필수):** Codex CLI 호출 실패 시(exit 코드 비-0, 빈 출력, 파싱 에러 등) **서브에이전트의 독립 추론으로 fallback하지 마십시오.** 실패 시 서브에이전트는 (a) 실행한 명령, (b) exit 코드와 stderr 스니펫, (c) 추정 근본 원인(쉘 인용/인자 길이/인증/CLI 버전/모델 가용성/네트워크 등)을 수집해 메인에 반환하고, 메인은 사용자에게 보고 후 검토를 요청합니다. 묵시적 fallback은 결제한 Codex 구독을 우회하고 분석 출처(Codex vs 서브에이전트)를 불명확하게 만들어 신뢰성을 훼손합니다. (자세한 방법은 `codex-delegation.md` Failure Handling 섹션 참고)

## 항상 적용되는 규칙
- **새로운 코드를 작성하거나 수정, 리팩토링할 때:**
  👉 `@.claude/rules/coding-principles.md` 실행
  👉 `@.claude/rules/security.md` 실행

## 🔀 작업 분기점 (Dispatcher)
작업을 시작하거나 코드를 작성하기 전에, 아래 조건에 맞는 지침 파일을 `cat` 명령어로 반드시 먼저 읽으세요.

- **프로젝트 시작, 테스트, 린트 및 파일 인코딩 수정 작업을 할 때:**
  👉 `cat .claude/rules/dev-environment.md` 실행

- **프로젝트 테스트 작업을 할 때:**
  👉 `cat .claude/rules/testing.md` 실행

- **설계 판단, 디버깅, 기술 비교 등 깊은 추론이 필요할 때 (Codex):**
  👉 `cat .claude/rules/codex-delegation.md` 실행

- **대규모 리포지토리 분석, PDF/영상 분석, 트렌드 리서치가 필요할 때 (Gemini):**
  👉 `cat .claude/rules/gemini-delegation.md` 실행