# KRX OpenAPI 기업 펀더멘털 → 4 AI 전략 업데이트 플랜

## Context

**왜 이 작업이 필요한가?**

2026년 3월 백테스트(고변동 하락장) 분석 결과, 4개 AI 전략 모두 기업 펀더멘털 부재로 인한 구조적 손실이 확인됨:

| AI | 수익률 | 핵심 실패 원인 |
|----|--------|----------------|
| StatisticalAI | +0.12% | PER>40 게이트 하나뿐, ROE/배당 미반영 |
| SwingAI | 0.00% (1일 폭락 후 동결) | 5-10일 보유 중 재무건전성 검증 없음 |
| HunterAI | -0.94% | 고VIX 허위 돌파 + 적자기업 추격 |
| EmotionalAI | -1.54% | QSI -49,486 KRW 단일손실 (ROE/D/E 미체크) |

**KRX OpenAPI** (`OPENAPI_KRX_API_KEY`) 키 발급 완료. 신규 제공 데이터:
ROE, 부채비율(D/E), 유동비율, 배당수익률, 순이익률, 매출증가율

**기존 인프라**: `src/data/fundamental_cache.py`에 PER/PBR/EPS (pykrx) 이미 존재.
→ 확장(Extension) 방식으로 구현. 재작성 불필요.

---

## 데이터 플로우

```
[KRX OpenAPI]              [pykrx (기존)]
ROE, D/E, 유동비율          PER, PBR, EPS
배당수익률, 순이익률
      │                         │
      └──────────┬──────────────┘
                 ▼
   src/data/fundamental_cache.py  (확장)
   load_fundamentals() → 9개 필드 통합 캐시
   data/cache/fundamental/{YYYYMMDD}.json
                 │
                 ▼
   src/core/global_context.py  (확장)
   fundamental_data[ticker] = {per, pbr, eps, roe, debt_equity,
                                current_ratio, dividend_yield,
                                net_profit_margin, revenue_growth_yoy}
   + is_quality_stock(ticker)
   + get_debt_ratio(ticker)
   + get_roe(ticker)
   + get_profit_margin(ticker)
                 │
     ┌───────────┼────────────┬────────────┐
     ▼           ▼            ▼            ▼
EmotionalAI StatisticalAI SwingAI    HunterAI
ROE confidence D/E+ROE+Div ROE/D/E/   NPM+
penalty        composite   NPM gate   turnover
               bear anchor            filter
                 │
                 ▼
   src/engine/pipeline.py (_inject_ml_features)
   entry_roe, entry_debt_equity, entry_dividend_yield
                 │
                 ▼
   src/data/database_manager.py (trade_pairs 테이블)
```

---

## 구현 계획

### Phase 1 — 인프라 (가장 먼저, 나머지를 언블록)

#### File 1: `src/data/krx_openapi_client.py` (신규)

```python
class KRXOpenAPIClient:
    BASE_URL = "http://data.krx.co.kr/comm/bldAttendant/getJsonData.cmd"
    MIN_INTERVAL = 0.6  # 초 (≈100 req/min)

    def _post(bld, params, retries=3)
        # 지수 백오프, 429/503 → 5초 sleep, 실패 시 None 반환

    def fetch_financial_ratios(ticker, year)
        # bld=dbms/MDC/STAT/standard/MDCSTAT03101
        # → {"roe": float, "debt_equity": float, "current_ratio": float}

    def fetch_dividend_data(ticker, year)
        # bld=dbms/MDC/STAT/standard/MDCSTAT04101
        # → {"dividend_yield": float}

    def fetch_income_statement(ticker, year)
        # bld=dbms/MDC/STAT/standard/MDCSTAT03201
        # → {"net_profit_margin": float, "revenue_growth_yoy": float}

    def fetch_all(ticker, year) -> dict
        # 3개 엔드포인트 호출, 부분 실패 허용, NEUTRAL_DEFAULTS 병합
```

**Sentinel defaults** (None = 미수집, 0이 아님):
```python
NEUTRAL_FUNDAMENTALS = {
    "roe": None, "debt_equity": None, "current_ratio": None,
    "dividend_yield": 0.0, "net_profit_margin": None, "revenue_growth_yoy": None,
}
```

**중요**: 클라이언트 자체는 캐시 없음. `fundamental_cache.py`가 캐싱 담당.
`DEBUG_RAW_RESPONSE=True` 플래그로 첫 호출 시 raw JSON 로깅 (엔드포인트 스키마 검증용).

#### File 2: `src/data/fundamental_cache.py` (확장)

캐시 스키마 확장 (`{YYYYMMDD}.json`):
```json
{
  "005930": {
    "per": 12.3, "pbr": 1.1, "eps": 4500,
    "roe": 18.5, "debt_equity": 35.2, "current_ratio": 220.0,
    "dividend_yield": 2.1, "net_profit_margin": 12.8,
    "revenue_growth_yoy": 8.3,
    "_krx_api_fetched": true
  }
}
```

추가 함수:
```python
def _fetch_krx_openapi(tickers, year) -> dict
    # 티커별 fetch_all() 호출, 실패 시 {} 반환

def load_fundamentals(date_str) -> dict
    # 기존: cache hit → return
    # 신규: cache hit AND _krx_api_fetched=True → return
    #       else: pykrx(PER/PBR/EPS) + KRX OpenAPI(ROE 등) 병합 후 저장

def extended_fundamental_score(fund: dict) -> float
    # [0.0, 1.0] 품질 점수
    # 0.40×per_score + 0.30×pbr_score + 0.30×roe_score
    # None 필드 → 해당 컴포넌트만 0.5 중립

def is_quality_stock(fund: dict) -> bool
    # roe > 5.0 AND debt_equity < 200.0 AND net_profit_margin > 0.0
    # None 필드 = 중립(통과). 데이터 부재로 유니버스 축소 안 함
```

#### File 3: `src/core/global_context.py` (확장)

```python
def is_quality_stock(self, ticker: str) -> bool
    # fundamental_data[ticker] → is_quality_stock() 위임
    # 데이터 없으면 True (중립)

def get_debt_ratio(self, ticker: str) -> Optional[float]
def get_roe(self, ticker: str) -> Optional[float]
def get_profit_margin(self, ticker: str) -> Optional[float]
```

패턴: 기존 `get_sector_sentiment()` / `get_kr_multiplier()`와 동일.

#### File 4: `src/config/settings.py` (2줄 추가)

```python
KRX_OPENAPI_KEY: str = os.getenv("OPENAPI_KRX_API_KEY", "")
```

---

### Phase 2 — DB 스키마 (전략 변경 전)

#### File 5: `src/data/database_manager.py`

`_ENTRY_COLUMNS` 끝에 추가:
```python
("entry_roe",            "REAL NOT NULL DEFAULT -999.0"),  # -999=미수집
("entry_debt_equity",    "REAL NOT NULL DEFAULT -1.0"),    # -1=미수집
("entry_dividend_yield", "REAL NOT NULL DEFAULT 0.0"),     # 0=미배당/미수집
```

`_migrate_trade_pairs()`의 기존 idempotent ALTER TABLE 루프가 자동 처리. 코드 변경 불필요.

---

### Phase 3 — 전략 업데이트 (하나씩, 백테스트 후 다음으로)

#### File 6: `src/strategies/statistical.py` (가장 먼저)

**위치**: 기존 PER>40 게이트 블록 교체

```python
# 기존 단순 PER 게이트 → 3요소 품질 복합 점수로 교체
_fund_s = self._market_ctx.fundamental_data.get(ticker, {}) if self._market_ctx else {}
_roe_s  = _fund_s.get("roe")
_de_s   = _fund_s.get("debt_equity")
_div_s  = float(_fund_s.get("dividend_yield", 0.0))

# Step 1: PER 게이트 (기존 동작 유지)
if _per_s > 40.0: raw *= 0.5

# Step 2: 품질 복합 점수 (ROE 가용 시)
if _roe_s is not None:
    q = extended_fundamental_score(_fund_s)   # [0, 1]
    if q < 0.30:    raw = min(100, raw * 0.70)  # 저품질 ×0.70
    elif q < 0.45:  raw = min(100, raw * 0.85)  # 보통 ×0.85
    elif q >= 0.60: raw = min(100, raw * 1.15)  # 고품질 ×1.15

# Step 3: 배당 앵커 (하락장 평균회귀 바닥 지지)
if _div_s > 3.0 and global_index < 0.60:
    _bonus = min(8.0, (_div_s - 3.0) * 2.0)   # 3%→+0, 5%→+4, 7%→+8
    raw = min(100.0, raw + _bonus)
```

**근거**: 배당수익률 3% 이상 종목은 하락장에서 가격 바닥 지지. 평균회귀 전략의 타겟으로 적합.

#### File 7: `src/strategies/swing.py`

**위치**: OVERBOUGHT_GATE 직후, base score 계산 전

```python
_fund_sw = self._market_ctx.fundamental_data.get(ticker, {}) if self._market_ctx else {}
_roe_sw = _fund_sw.get("roe")
_de_sw  = _fund_sw.get("debt_equity")
_npm_sw = _fund_sw.get("net_profit_margin")

# 개별 불량 → 감쇄 (하드블록 아님)
if _roe_sw is not None and _roe_sw < 0.0:
    raw *= 0.60  # 적자기업 5-10일 보유 위험
if _de_sw is not None and _de_sw > 200.0:
    raw *= 0.75  # 고부채 다일 보유 폭락 위험

# 양쪽 모두 불량 → 하드블록 (확인된 적자+마진 부재 기업)
if (_roe_sw is not None and _roe_sw < 0.0 and
    _npm_sw is not None and _npm_sw < 0.0):
    return 0.0, bd  # bd.reason 업데이트 후

# 고ROE 보너스
if _roe_sw is not None and _roe_sw > 10.0:
    bd.positives.append(f"ROE={_roe_sw:.1f}% — 고수익 스윙 타겟 적합")
```

**핵심 원칙**: `None` = 중립(통과). 데이터 미수집으로 유니버스 축소 금지.

#### File 8: `src/core/ai/hunter.py`

**위치**: 4개 하드필터 결과 계산 직후, VCP 보너스 전

```python
_fund_ht = self._market_ctx.fundamental_data.get(ticker, {}) if self._market_ctx else {}
_npm_ht = _fund_ht.get("net_profit_margin")

# 순이익률 음수 + 고VIX = 허위 돌파 위험
if _npm_ht is not None and _npm_ht < 0.0:
    _vix = getattr(self._market_ctx, "vix_proxy", 20.0)
    if _vix > 25.0:
        raw *= 0.65  # 고VIX + 적자기업 = 가짜 돌파 ×0.65
    else:
        raw *= 0.80  # 일반 적자기업 돌파 ×0.80

# 마이크로캡 프록시 필터 (거래대금 기반 — 시총 API 불필요)
_turnover = float(prices.iloc[-1]) * float(data["volume"].iloc[-1])
if 0 < _turnover < 500_000_000 and filters_passed < 4:
    return 0.0, bd  # 5억 미만 + 4개필터 미충족 = 마이크로캡 허위돌파
```

#### File 9: `src/strategies/emotional.py`

**위치**: `raw` 계산 후, `clip()` 전

```python
_fund_e = self._market_ctx.fundamental_data.get(ticker, {}) if self._market_ctx else {}
_roe_e = _fund_e.get("roe")
_de_e  = _fund_e.get("debt_equity")

# ROE 품질 게이트 → confidence 패널티 (score 아님 — 캐릭터 보존)
# EmotionalAI는 모멘텀 추격자 → 가치투자자로 변질 금지
if _roe_e is not None and _roe_e < 0.0:
    confidence = min(confidence, 0.45)  # 적자기업 신뢰도 하드캡
elif _roe_e is not None and _roe_e < 5.0:
    confidence *= 0.80                  # 저수익 경고

# D/E 패닉 멀티플라이어 (하락장 고레버리지 = 폭락 위험)
if _de_e is not None and _de_e > 300.0 and global_index < 0.60:
    raw *= 0.70   # 부채비율 300% 초과 + 하락장 ×0.70
elif _de_e is not None and _de_e > 200.0 and global_index < 0.60:
    raw *= 0.85
```

**설계 의도**: EmotionalAI는 스코어가 아닌 confidence를 낮춤. Aggregator의 confidence 가중치를 통해 포지션 축소 → QSI 사태 재발 방지.

---

### Phase 4 — ML 피처 파이프라인

#### File 10: `src/engine/pipeline.py` (`_inject_ml_features`)

`features = {...}` 딕셔너리에 추가:
```python
"entry_roe":            float(fund.get("roe",            -999.0) or -999.0),
"entry_debt_equity":    float(fund.get("debt_equity",    -1.0)   or -1.0),
"entry_dividend_yield": float(fund.get("dividend_yield", 0.0)    or 0.0),
```

---

## KRX OpenAPI 엔드포인트 리스크

KRX OpenAPI `bld` 파라미터 경로는 **라이브 테스트로 검증 필요**:
- 재무비율: `bld=dbms/MDC/STAT/standard/MDCSTAT03101`
- 배당: `bld=dbms/MDC/STAT/standard/MDCSTAT04101`
- 손익계산서: `bld=dbms/MDC/STAT/standard/MDCSTAT03201`

클라이언트 첫 실행 시 raw JSON 로깅으로 스키마 확인.
실패 시 `NEUTRAL_FUNDAMENTALS` fallback → 기존 pykrx 데이터만으로 동작.

---

## 구현 우선순위

| 순서 | 파일 | 위험도 | 이유 |
|------|------|--------|------|
| 1 | `krx_openapi_client.py` (신규) | HIGH | 불확실한 엔드포인트, 먼저 검증 |
| 2 | `fundamental_cache.py` (확장) | LOW | 기존 패턴 확장 |
| 3 | `global_context.py` (확장) | LOW | 헬퍼 메서드 추가만 |
| 4 | `settings.py` (2줄) | NONE | os.getenv 패턴 |
| 5 | `database_manager.py` | LOW | _ENTRY_COLUMNS 추가, 자동 마이그레이션 |
| 6 | `statistical.py` | LOW | 기존 PER게이트 자연스러운 확장 |
| 7 | `swing.py` | MED | 감쇄 공식 추가, 백테스트 검증 필수 |
| 8 | `hunter.py` | MED | 거래대금 블록 로직 신중히 |
| 9 | `emotional.py` | HIGH | confidence 변경 → Aggregator 영향 |
| 10 | `pipeline.py` | LOW | 순수 추가, 로직 변경 없음 |

---

## 검증 방법

### 단위 테스트 (`tests/test_krx_openapi.py`)
1. `test_fetch_all_returns_neutral_on_network_failure` — requests.post mock → ConnectionError → NEUTRAL_FUNDAMENTALS
2. `test_is_quality_stock_all_none` — `{}` 입력 → `True` (중립)
3. `test_is_quality_stock_negative_roe` — `{"roe": -5.0}` → `False`
4. `test_is_quality_stock_missing_one_field` — `{"roe": 8.0, "debt_equity": None}` → `True`
5. `test_rate_limiter_min_interval` — 연속 2회 호출, 간격 ≥ 0.6s 확인

### 통합 검증 (수동)
```bash
python -c "
from src.data.fundamental_cache import load_fundamentals
d = load_fundamentals('2026-04-10')
print(d.get('005930'))
# 예상: per, pbr, eps + roe, debt_equity, dividend_yield 포함
"
```

### 백테스트 회귀 체크
- Phase 1-2만 적용 후 3월 5일치 백테스트 → 결과 동일 확인 (순수 인프라)
- 전략 변경 각각 후 3월 4일(최악 하루) 재시뮬레이션:
  - EmotionalAI: QSI(066310) 유사 거래에서 confidence ≤ 0.45 적용됐는지 확인
  - StatisticalAI: 배당 앵커가 배당주 점수 소폭 상승시키는지 확인
  - SwingAI: 한화오션(042660) 3/4 진입이 ROE/D/E 게이트로 차단됐는지 확인
  - HunterAI: 고VIX 일자 적자기업 돌파 신호 감쇄됐는지 확인
