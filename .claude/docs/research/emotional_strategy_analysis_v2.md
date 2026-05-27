# EmotionalAI Environmental Signal Analysis (v2)

**Author**: Claude Opus 4.7 (direct main-session analysis)
**Source**: 590 unique URLs collected via Codex multi-pass crawl (`emotional_v2_strategy_links.md`)
**Date**: 2026-05-15
**Purpose**: Identify environmental/macro signals that drive Korean retail emotion and map them to concrete EmotionalAI features.

## 1. Corpus distribution

| 섹션 | URL 수 (대략) | 신호 신뢰도 |
|---|---|---|
| A. Overnight US → KR open mood | ~100 | **HIGH** (지속적·반복적 패턴) |
| B. FX & Dollar Index | ~90 | **HIGH** (수치 임계치 명확) |
| C. Commodities (Gold/Oil) | ~50 | MED (간헐적 충격) |
| D. US Yields / Rates | ~70 | MED-HIGH (장기, 성장주 영향) |
| E. US Macro (CPI/NFP/PCE/FOMC) | ~80 | **HIGH** (캘린더 이벤트) |
| F. US Volume Leaders → KR | ~60 | **HIGH** (NVDA→삼전/하이닉스 거의 결정적) |
| G. Korean Retail Communities | ~40 | LOW (scraping 어려움, qualitative) |
| H. Korean YouTube | ~50 | LOW (대부분 채널 메트릭 페이지, 콘텐츠 직접 신호 아님) |
| I. Sentiment Indicators | ~40 | **HIGH** (정량화 가능) |
| J. Cross-Asset (yen carry, BTC) | ~60 | MED-HIGH (꼬리위험 트리거) |

## 2. 핵심 패턴 (반복 확인된 시그널)

### Pattern P1: NVDA 야간 수익률 → KR 반도체 시초가
- **증거**: 기사 10+ 건이 동일한 표현으로 "엔비디아 시간외 5% 급등 → 삼성전자·SK하이닉스 프리마켓 강세" 보도 (newdaily, newspim, g-enews, hankyung, mk, busan.fnnews, moneys 등)
- **정량 관계**: NVDA ON return × 0.6 ~ 0.8 = 삼성전자 시초 갭 기대치 (반복 사례)
- **예외**: 중동 지정학·환율 급등이 동시에 있으면 갭 축소

### Pattern P2: 원/달러 환율 임계 (panic threshold)
- **1400원**: 코스피 "주의" 레벨, 외국인 매도 시작
- **1450원**: 코스피 "공포" 레벨, 외국인 1조원+ 순매도 빈발
- **1475원+**: "극단적 공포", 한국은행 구두개입/스왑 발동
- 한국 retail 검색량과 종토방 코멘트 강도가 환율 단계에 따라 비선형으로 폭증
- 본 corpus에서 가장 신뢰도 높은 패닉 임계 (BOK·MK·newsis·Reuters 다중 출처)

### Pattern P3: VIX spike + 한국 외국인 매도 동조
- VIX > 25: 코스피 위험회피 신호
- VIX > 30: 외국인 1조+ 순매도, 시초 갭다운 확률 급증
- ΔVIX > +5pt/일: "검은 화요일" 클래스 사건 (예: 트레이더AI 기사 "이란 쇼크 VIX 28")
- VIX 절대값보다 **ΔVIX**가 단기 emotional shock에 더 민감

### Pattern P4: 미 CPI/NFP/FOMC 캘린더 이벤트
- **CPI 발표 다음날 한국 시초**: surprise > +0.2%pt면 갭다운 0.5%+, surprise < -0.2%pt면 갭상승
- **FOMC dot plot 변경**: 매파 점도표 → 성장주(코스닥) 즉시 -1%~-3% 갭다운
- **NFP shock**: 강한 NFP (>예상+50k) → 채권금리 급등 → 성장주 매도
- 모든 케이스에서 한국 retail은 **다음날 아침에 강한 감정 반응** (네이버 종토방·디시 활동량 폭증)

### Pattern P5: 엔/달러 캐리트레이드 청산 (꼬리위험)
- USD/JPY -1% 이상 1일 변동 = 캐리 unwind 의심
- 캐리 청산기에는 코스피·코스닥 동반 급락 (예: 2024-08-05, 2026-03 사례)
- IMF GFSR·BIS Quarterly·다수 Reuters 기사가 이 패턴을 공식 기록
- 빈도는 낮지만 발생 시 파괴력 큼 → 보호적 veto에 적합

### Pattern P6: 한국 자체 Fear & Greed 지수 존재
- **kospifgi.com**: KOSPI 전용 F&G 일일 발표
- **daily-stock.kr**: 코스피+나스닥 동시 F&G
- **scoreport.kr/fear-greed**: 코스피+코스닥
- **davader.cloud/nk**: 야간선물+유가+환율+F&G 통합 대시보드
- 모두 무료·일간 업데이트 → 스크랩 가능한 정량 신호

### Pattern P7: 외국인 일일 순매도 절댓값
- |외국인 순매도| > 1조원/일 → "패닉성 매도" 명명 빈도 높음
- 코스피 시총 대비 0.5% 이상이 임계
- 이미 파이프라인 데이터 (KRX 매매동향)에 존재하므로 별도 수집 불필요 → 활용도만 끌어올리면 됨

## 3. 활용도 낮은 카테고리

### Korean 커뮤니티 (G) — 정량화 곤란
- 디시 갤러리·네이버 종토방은 API 없음, 스크래핑 가능하나 정서 분류 모델 필요
- 단기적으로 implementation 불가, 장기 R&D 과제
- 대안: **외국인/개인 순매수 비율 변동**이 retail 정서의 proxy로 충분

### Korean YouTube (H) — 메트릭 페이지에 그침
- 삼프로TV/슈카월드 채널 통계 페이지 다수 수집되었으나, 실시간 콘텐츠/조회수 변동 데이터 API 부재
- YouTube Data API 활용 시 도입 가능하나 ROI 낮음

### Commodities Gold/WTI (C) — 간헐적
- 유가 급등 시 정유·항공·2차전지 섹터 회전은 있지만 일상 신호 아님
- 사건성 (geopolitical shock)에서만 의미 → emergency veto 차원에서 활용

## 4. 권장 EmotionalAI 통합 — 우선순위 4단계

### Priority #1 (HIGH ROI, 즉시 구현 가능)

**P1: GlobalMarketContext 환경 변수 확장**

현재 `GlobalMarketContext`에 아래 7개 필드 추가:
```python
# src/core/global_context.py
@dataclass(frozen=True)
class GlobalMarketContext:
    # ... existing fields ...
    vix_level: float          # CBOE VIX 종가 (yfinance ^VIX)
    vix_delta_1d: float       # 전일 대비 변동
    usdkrw_level: float       # 원/달러 (이미 일부 활용 중일 수 있음)
    usdkrw_delta_1d: float    # 전일 대비
    us10y_level: float        # 미 10년물 (^TNX)
    us10y_delta_bp: float     # bp 단위 일일 변동
    nvda_overnight_ret: float # NVDA 야간 수익률 (전일 종가 → 현 시간외)
```

**데이터 소스**: yfinance (^VIX, ^TNX, KRW=X, NVDA) — 이미 의존성에 있음.

**P2: Emotional Regime classifier**

EmotionalAI 신호 생성 진입점에서 환경 regime 분류:
```python
def _classify_emotional_regime(ctx: GlobalMarketContext) -> str:
    if ctx.vix_level > 30 or ctx.usdkrw_level > 1475 or ctx.vix_delta_1d > +5:
        return "EXTREME_FEAR"
    if ctx.vix_level > 25 or ctx.usdkrw_level > 1450:
        return "FEAR"
    if ctx.vix_level < 15 and ctx.usdkrw_level < 1380:
        return "GREED"
    return "NEUTRAL"
```

활용:
- **EXTREME_FEAR**: EmotionalAI 신규 진입 전면 차단 (`SKIP_NEW_BUYS`) — Pattern P2/P3 결합
- **FEAR**: confidence × 0.7, position size × 0.6
- **GREED**: confidence 그대로, 단 contrarian 페널티 부여 가능
- **NEUTRAL**: 무영향

검증 방법: 4 레짐 9개월 백테스트 (CLAUDE.md 백테스트 규칙). EXTREME_FEAR 차단으로 BEAR 월 손실 축소 기대.

### Priority #2 (MED ROI, 사전 데이터 작업 필요)

**P3: NVDA Overnight → KR Semi 시초 보정**

EmotionalAI의 반도체 섹터(005930, 000660) 신호에 한해:
```python
if signal.ticker in {"005930", "000660"}:
    nvda_on_ret = ctx.nvda_overnight_ret
    if nvda_on_ret > 0.03:   # NVDA 야간 +3% 이상
        signal.confidence += 5
    elif nvda_on_ret < -0.03: # NVDA 야간 -3% 이상
        signal.confidence -= 8  # 비대칭 — 하락 영향이 더 큼
```

비대칭 이유: corpus 다수 기사에서 "엔비디아 호재는 부분 반영, 악재는 즉시·확대 반영" 패턴 관찰.

**P4: CNN Fear & Greed Index 일일 수집**

- 출처: CNN 페이지 (https://edition.cnn.com/markets/fear-and-greed) — 무료, 일일 업데이트
- 대안: kospifgi.com 또는 daily-stock.kr (한국 전용)
- 통합: F&G < 25 (Extreme Fear) → EmotionalAI score × 0.8 (contrarian 보호)
- F&G > 75 (Extreme Greed) → contrarian flag (단, 차단은 아님)

### Priority #3 (LOW-MED ROI, 신중 검증 필요)

**P5: Yen Carry Unwind Veto**

```python
if abs(ctx.usdjpy_delta_1d_pct) > 0.01:  # USDJPY 1% 변동
    if ctx.usdjpy_delta_1d_pct < 0:  # 엔 강세
        # 캐리 unwind 의심 → 모든 risk-on 신호 보호 모드
        signal.confidence -= 10
        signal.size_multiplier *= 0.5
```

빈도 낮음 (연 2-4회) → 백테스트 효과 측정 어려움. 보호 장치로만 도입.

**P6: 미 CPI/NFP/FOMC 캘린더 veto**

```python
ECON_CALENDAR = {  # 사전 입력 또는 forexfactory API
    "2026-05-13": "CPI",
    "2026-06-12": "FOMC",
    # ...
}
def _is_calendar_risk_day(today: date) -> bool:
    return ECON_CALENDAR.get(today.isoformat()) is not None

# In EmotionalAI signal generation:
if _is_calendar_risk_day(today):
    signal.confidence -= 5  # 캘린더 이벤트 당일 보수적
```

ROI 추정: 캘린더 이벤트 day에는 시초 변동성 큼 → 진입 신호 confidence 보수화로 false-positive 감소.

### Priority #4 (R&D 장기, 즉시 구현 안 함)

**P7: 한국 retail 커뮤니티 sentiment scraping**
- 디시 갤러리, 네이버 종토방 글 수집·NLP
- 별도 R&D 트랙 필요, EmotionalAI v2 범위 초과
- 대안: 기존 외국인/개인 매매동향 비율 변동을 retail 정서 proxy로 활용 (이미 가능)

## 5. 채택 권고

이 분석을 바탕으로 **단계적 채택**을 권합니다:

| 단계 | 항목 | 예상 작업량 | 검증 방법 |
|---|---|---|---|
| Step 1 | P1 (Global ctx 확장) + P2 (Regime classifier) | 1-2일 | 9개월 4-레짐 백테스트 |
| Step 2 | P3 (NVDA→KR semi 보정) + P4 (F&G 수집) | 2-3일 | 9개월 4-레짐 백테스트 |
| Step 3 | P5 (yen carry) + P6 (캘린더 veto) | 1-2일 | 9개월 4-레짐 백테스트, **꼬리위험 month** 추가 검증 |
| Step 4 | P7 (retail community NLP) | 별도 R&D 트랙 | TBD |

**리스크 / 주의사항**:
1. P2 (regime classifier)에서 임계치(VIX>25, USDKRW>1450)는 **현재 corpus 관찰값** 기반. 백테스트로 미세조정 필요.
2. P3 (NVDA→KR semi)는 BEAR 레짐에서는 작동하지 않을 수 있음 (전체 위험회피가 우세) → 레짐 조건부로 적용 권장.
3. EmotionalAI는 이미 9개 게이트(`emotional.py`)를 통과하는 신호만 발행 — 환경 변수 추가는 추가 게이트가 아니라 **confidence 조정**으로 시작하는 것이 안전.

## 6. 데이터 소스 즉시 사용 가능 매핑

| 신호 | 소스 | 빈도 | API/Scrape |
|---|---|---|---|
| VIX | yfinance ^VIX | 일간 | 즉시 |
| USD/KRW | yfinance KRW=X | 일간 | 즉시 |
| US 10Y | yfinance ^TNX | 일간 | 즉시 |
| NVDA ON | yfinance NVDA (extended hours) | 일간 | 즉시 |
| CNN F&G | edition.cnn.com/markets/fear-and-greed | 일간 | 간단 HTML scrape |
| KOSPI F&G | kospifgi.com or daily-stock.kr | 일간 | HTML scrape |
| AAII spread | aaii.com (회원), stockq.org (미러) | 주간 | scrape |
| USD/JPY | yfinance JPY=X | 일간 | 즉시 |
| 외국인 순매도 | KRX (이미 사용 중) | 일간 | 기존 |

## 7. 결론

EmotionalAI는 지금까지 한국 retail의 정서를 **외국인/개인 매매동향 비율**로 간접 추정해왔습니다. 본 리서치는 그 외에 **6개의 실용적 환경 신호**(VIX, USD/KRW, US10Y, NVDA ON, USD/JPY, F&G index)를 식별했고, 이 중 **상위 4개(VIX/USDKRW/NVDA ON/F&G)** 가 가장 ROI 높습니다.

핵심 권고:
1. **Priority #1 즉시 구현** (1-2일 작업, GlobalMarketContext 확장 + Emotional Regime classifier)
2. **9개월 4-레짐 백테스트로 검증** (CLAUDE.md 규칙 준수)
3. 효과 있으면 Priority #2-#3 단계적 추가

Priority #4 (커뮤니티 NLP)는 별도 R&D로 분리.
