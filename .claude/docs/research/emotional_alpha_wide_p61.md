# EmotionalAI Wide Alpha Research — P61
**Generated:** 2026-05-20
**Context:** EmotionalAI 9개월 154K KRW, RR 1.80, PF 1.89. 목표 500K KRW.
**기존 채택:** Williams %R 정점 익절, OBV BEAR ranking, 거래대금 비율, 5-day hold
**Source:** WebSearch (Gemini CLI rate-limited — capacity exhausted)

---

## 섹션 A: 행동재무학 (Behavioral Finance)

### A1: 52주 고가 앵커링 (Anchoring at 52-Week High)
- **학술 근거:** ScienceDirect (Pacific-Basin Finance Journal) — 현재 가격이 52주 고가에 근접할수록 PEAD(Post-Earnings Announcement Drift) 폭 증가. Korean stock market에서 PEAD는 앵커링 bias 때문이고, 외국인 지분율이 높으면 앵커링 효과 약화. Lasfer et al. 2024 (Financial Review) — 기업 내부자들이 52주 고/저가 앵커링을 활용해 이익 실현.
- **신호 정의:** nearness_52wk_high = close / rolling_max(252d); nearness > 0.95 (95% of 52wk high) → resistance_zone_flag; 이 구간에서 양호한 어닝 서프라이즈 + 외국인 매수 지속 시 PEAD 진행 가능 → 매수 보너스 +8. 반대로 nearness > 0.98 + 어닝 없음 → 저항 구간 페널티 -5.
- **데이터:** pykrx OHLCV (FREE, 252일 rolling max 계산)
- **백테스트 가능:** EXCELLENT (2023-2024 전체)
- **실시간:** YES
- **EmotionalAI 부합:** HIGH — 심리적 저항선 = 공포/탐욕의 핵심. 투자자들이 52주 고가를 "천장"으로 인식하는 편향 직접 반영.
- **점수:** 데이터=5, 정량화=5, 알파=4, 단순=4 → **18/20**

---

### A2: 군중행동 (Herding) — 3자 동시 매수
- **학술 근거:** MDPI IJFS (Yoon et al. 2020) — 한국 KOSPI/KOSDAQ에서 하락장에서 군중행동 출현, 저거래량·저변동성 구간에서 역군중행동. Tandfonline (Applied Economics, 2025) — 동학개미운동(2020-) 이후 개인투자자 군집행동 강화. arXiv (2026) — 개인 투자자 흐름은 자기강화적(near-explosive self-excitation).
- **신호 정의:** 3-way_consensus = (foreign_net > 0) AND (institution_net > 0) AND (retail_net > 0) in same ticker on same day → herding_long = True → consensus_bonus +12. 역방향: 3자 동시 순매도 → consensus_short = True → penalty -10.
- **데이터:** pykrx `get_market_trading_value_by_ticker()` (FREE)
- **백테스트 가능:** EXCELLENT
- **실시간:** YES (D-1 lag)
- **EmotionalAI 부합:** VERY HIGH — 군중 심리 직접 포착. "모두가 사면 나도 산다" 감성 패턴.
- **점수:** 데이터=5, 정량화=5, 알파=4, 단순=4 → **18/20**

---

### A3: 처분효과 역이용 (Disposition Effect Exploitation)
- **학술 근거:** Kim, Kim, Kim (2023, Journal of Behavioral Finance) — 한국 시장에서 V-Shaped Disposition Effect (VNSP) 확인. 큰 미실현 이익/손실 모두 후속 수익 양의 예측력. 개인투자자의 반추세 매매(good news 후 매도, bad news 후 매수)가 PEAD 발생 원인. Academia.edu (Pacific-Basin Finance Journal) — PEAD는 개인투자자가 어닝 방향과 반대로 거래할 때만 유의미.
- **신호 정의:** 어닝 발표 후 D+1~D+5에서 개인 순매도 지속 + 가격 underperformance → disposition_reversal_flag = True (개인이 이미 팔았으므로 매도압 소진). 어닝 서프라이즈 > 5% + 개인 net sell ratio > 60% → entry_window = D+2~D+5 → bonus +15.
- **데이터:** pykrx investor flow + DART 어닝 공시
- **백테스트 가능:** GOOD (DART 어닝 데이터 2023-2024 이용 가능)
- **실시간:** PARTIAL (어닝 서프라이즈 정량화에 컨센서스 데이터 필요)
- **EmotionalAI 부합:** HIGH — "남들이 팔 때 사라" 감성 역발상. 공포로 인한 처분에서 기회 포착.
- **점수:** 데이터=3, 정량화=4, 알파=4, 단순=3 → **14/20**

---

### A4: PSY 군중심리선 (Psychological Line)
- **학술 근거:** 한국 기술적 분석 교과서 표준 지표. 12일간 상승일 비율. Western 대비 한국 retail 활용도 매우 높음 (네이버 증권 기본 지표 포함).
- **신호 정의:** PSY_12 = count(close > prev_close, 12d) / 12 × 100; PSY > 75 → 군중 과열 (contrarian penalty -5); PSY < 25 → 군중 과매도 (contrarian bonus +8); PSY 급락 (10pt 이상 3일간) → 공포 전환 신호.
- **데이터:** pykrx OHLCV (FREE, 순수 계산)
- **백테스트 가능:** EXCELLENT
- **실시간:** YES
- **EmotionalAI 부합:** HIGH — 직관적 군중 심리 지표.
- **점수:** 데이터=5, 정량화=5, 알파=3, 단순=5 → **18/20**

---

## 섹션 B: 한국 시장 특수 신호

### B1: VKOSPI 변화 + 스타일 로테이션
- **학술 근거:** Investment Analysts Journal (Ryu et al. 2014) — VKOSPI 상승 다음날 성장주 > 가치주, 대형주 > 소형주 패턴 유의미. 임플라이드 볼라틸리티 지수 변화가 일별 수익 예측력 보유. 실전 매매 룰 기반 수익 가능성 제시.
- **신호 정의:** vkospi_delta = VKOSPI_today - VKOSPI_prev; if vkospi_delta > +2pt (급등) → risk_off: 대형 방어주 선호, 성장/소형 페널티 -8; if vkospi_delta < -2pt (급락) → risk_on: 성장/소형 보너스 +8. VKOSPI > 30 = 공포구간 veto.
- **데이터:** investing.com 스크래핑 또는 yfinance `^KSVKOSPI` (접근성 확인 필요)
- **백테스트 가능:** GOOD (investing.com historical data)
- **실시간:** YES
- **EmotionalAI 부합:** VERY HIGH — 공포지수 = EmotionalAI 감성의 핵심 입력값.
- **점수:** 데이터=3, 정량화=5, 알파=4, 단순=4 → **16/20**

---

### B2: 신용잔고율 과열 (Credit Balance Overheating)
- **학술 근거:** Bloomberg (2026-05) — 신용잔고 사상 최고 36.47조원 (연초 대비 +33.66%). UPI (2026-02) — 마진 거래 급증이 변동성 확대 원인. VKOSPI 50.14 (6년 최고). 신용잔고 급증 → 담보 부족으로 강제 매도 → 폭발적 하락 선행지표.
- **신호 정의:** credit_balance_ratio = 신용잔고 / 시가총액 (종목별); ratio > 3% = 과열 (contrarian caution); ratio change > +0.5%p per week = 급증 (warning flag). 시장 전체 신용잔고 신고가 갱신 주간 → risk_off_macro veto.
- **데이터:** pykrx `get_market_trading_volume_by_ticker()` — 신용잔고 직접 접근 확인 필요. KRX 공개 데이터에서 scraping 가능.
- **백테스트 가능:** GOOD (KRX 공개 데이터 2023-2024)
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM-HIGH — 탐욕 과열의 구조적 지표.
- **점수:** 데이터=3, 정량화=4, 알파=4, 단순=3 → **14/20**

---

### B3: 공매도 잔고율 변화 (Short Interest Change — Short Squeeze)
- **학술 근거:** Korea Journal of Financial Studies (2023) — 공매도 잔고 변화와 수익 예측관계 분석. S&P Global (2025-04) — 공매도 금지 해제(2025-03-31) 이후 공매도 급증, 외국인 securities lending +26.8% (2월말 대비). 공매도 금지 기간(2023-11~2025-03)의 시장 왜곡 복원 중.
- **신호 정의:** short_interest_change = (short_balance_today - short_balance_5d_ago) / short_balance_5d_ago; if < -20% (급감) → short_squeeze_potential = True → bonus +10; if > +30% (급증) → bearish_pressure = True → penalty -8.
- **데이터:** pykrx `get_shorting_status_by_date()` (FREE) — 공매도 잔고/잔량 직접 제공.
- **백테스트 가능:** PARTIAL (2023-11~2025-03 공매도 금지 기간 데이터 없음. 2023-01~10 및 2025-04+ 활용)
- **실시간:** YES (2025-04 이후 정상화)
- **EmotionalAI 부합:** HIGH — 공매도 커버링 = 강제 공포 반전. 극단 심리 반전 신호.
- **점수:** 데이터=4, 정량화=4, 알파=4, 단순=3 → **15/20**

---

### B4: KOSPI F&G (Fear & Greed) 외부 지수
- **학술 근거:** 기존 P49 연구에서 최고점 19/20 확인. feargreedchart.com FREE API, historical JSON, 2023-2024 완전 이용 가능.
- **신호 정의:** FG > 75 → FOMO zone; FG < 25 → Panic zone. 이미 P49에서 상세 설계 완료.
- **점수:** **19/20** (기존 최상위 후보 — 구현 대기)

---

### B5: 외국인 지분율 변화 (Foreign Ownership Change)
- **학술 근거:** Tandfonline (2014) — 외국인이 "상승장"에서 6개월 winner 종목 계속 매수 → 이후 6개월 지속 상승. 외국인 momentum에서 winner 포트폴리오 유의미한 초과 수익. ScienceDirect — 외국인 순매수가 가격에 지속 영향(permanent price impact). TOM effect도 외국인 주도.
- **신호 정의:** foreign_ownership_delta = (today_pct - 5d_ago_pct); if delta > +0.5%p in 5days → foreign_accumulation = True → bonus +10; 3-day cumulative net > +0.5% of market_cap → strong_accumulation → bonus +15.
- **데이터:** pykrx (FREE) — 이미 시스템에 존재(D-1 fix P26 후)
- **점수:** **19/20** (기존 P49 최상위 — 확장 구현 대기)

---

## 섹션 C: 이벤트/촉매 신호

### C1: DART 공시 모멘텀 (DART Filing Momentum)
- **학술 근거:** kfinancedecoded.com — "Seoul-based traders act on time-sensitive filings with extreme quickness". 정보 해석 속도 경쟁 → 비한국어 투자자 대비 15-60분 알파 창 존재. arXiv (2510.03195) — LLM 기반 공시 텍스트 분석이 예측 알파 추출 가능.
- **신호 정의:** DART filing within 4h of open in category ["주요계약체결","유상증자 (소규모)","합병","신규상장","기업인수"] → catalyst_bonus +15~25. "유상증자(대규모)" → dilution penalty -15. 공시 당일 외국인 순매수 동반 시 보너스 1.5× 증폭.
- **데이터:** DART OpenAPI (FREE, dart-fss Python 라이브러리). 2010년까지 히스토리 완전 이용 가능.
- **백테스트 가능:** EXCELLENT
- **실시간:** YES
- **EmotionalAI 부합:** VERY HIGH — 재료매매 = 감성 트레이더의 핵심 행동 패턴.
- **점수:** 데이터=5, 정량화=4, 알파=4, 단순=3 → **16/20**

---

### C2: 어닝 서프라이즈 모멘텀 D+1~D+5
- **학술 근거:** PEAD (Post-Earnings Announcement Drift) — 한국 시장 유의미 확인 (ScienceDirect, Pacific-Basin). 개인투자자의 반추세 매매가 PEAD 강화. 52주 고가 근접 종목에서 PEAD 폭 더 큼 (anchoring × PEAD 상호작용).
- **신호 정의:** earnings_surprise = (reported_EPS - consensus_EPS) / |consensus_EPS|; if > +10% (strong beat) AND retail_net_sell (처분효과 발동 중) → PEAD_entry = D+1~D+3 window → bonus +12. 컨센서스 없으면 전년 동기 대비 YoY > +20%.
- **데이터:** DART 어닝 공시 (FREE). 컨센서스는 FnGuide/Quantiwise (유료). YoY 계산은 pykrx + DART만으로 가능.
- **백테스트 가능:** GOOD (컨센서스 없이 YoY 기준으로 구현)
- **실시간:** YES
- **EmotionalAI 부합:** HIGH — 시장 기대 대비 서프라이즈 = 감정적 반응 촉발.
- **점수:** 데이터=4, 정량화=4, 알파=4, 단순=3 → **15/20**

---

### C3: 지수 편입/편출 효과 (Index Inclusion Effect)
- **학술 근거:** MSCI Korea, KOSPI200, KRX 300 편입 → 패시브 자금 강제 매수 → 발표 후 D+5~D+20 유의미 수익. 편출 시 역방향. 한국 시장에서 패시브 펀드 비중 지속 증가 → 효과 유지.
- **신호 정의:** index_rebalance_announcement in ["KOSPI200 편입","MSCI Korea 편입","KRX300 편입"] → passive_inflow_expected → bonus +20. 편출 발표 → penalty -20. 발표일~편입 실제일 사이 기간이 진입 창.
- **데이터:** KRX 공식 공지 (무료), MSCI 공지 (무료). DART 또는 뉴스 스크래핑 필요.
- **백테스트 가능:** GOOD (KRX 공지 archive 존재)
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM-HIGH — 기계적 자금 유입 = 강제 모멘텀. 감성과는 거리 있으나 강한 알파.
- **점수:** 데이터=3, 정량화=4, 알파=5, 단순=3 → **15/20**

---

## 섹션 D: 장중 알파 패턴

### D1: 시가 갭 모멘텀 (Opening Gap Momentum)
- **학술 근거:** arXiv (2601.11602, 2026) — 한국 주식 시장 가격 발견 구조 분석. 09:00~10:00 유동성·변동성 최고. 사전 경쟁매매(08:00~09:00 call auction)에서 형성된 시가가 당일 방향성의 40~60% 설명. 외국인/기관은 시초에 정보 기반 매매, 개인은 반추세.
- **신호 정의:** gap_pct = (open - prev_close) / prev_close; if gap_pct > +2% AND overnight_us_positive AND volume_open_30min > 1.5× avg → gap_momentum_flag = True → bonus +8. if gap_pct < -1% AND us_negative AND retail_heavy → gap_fade_candidate (contrarian).
- **데이터:** pykrx OHLCV (시가/종가, FREE). US overnight from yfinance.
- **백테스트 가능:** EXCELLENT
- **실시간:** YES (09:00 직후 판단)
- **EmotionalAI 부합:** HIGH — 갭 상승 = 감성적 흥분, 갭 하락 = 공포. 시초가는 감성의 직접 표출.
- **점수:** 데이터=5, 정량화=5, 알파=4, 단순=4 → **18/20**

---

### D2: 장 마감 기관 집중 매수 (Closing Institutional Accumulation)
- **학술 근거:** 한국 시장에서 14:30~15:20 구간 기관 순매수 집중. TOM effect 연구 (ScienceDirect) — 외국 기관이 월말 window dressing 위해 마감 근처 매수. 종가 단일가 경쟁(15:20~15:30)에서 기관 물량 쏠림.
- **신호 정의:** using 전날 데이터: if 전일 마감 1시간 거래대금 > 전일 평균 시간당 거래대금 × 1.8 → closing_accumulation_flag = True → 다음날 진입 보너스 +7.
- **데이터:** 분봉 데이터 필요 (pykrx 분봉 지원 확인 필요). 일봉으로 proxy 가능.
- **백테스트 가능:** PARTIAL (분봉 접근성 제한)
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM — 기관 심리 간접 포착.
- **점수:** 데이터=2, 정량화=3, 알파=3, 단순=3 → **11/20**

---

## 섹션 E: 크로스마켓 / 매크로

### E1: KOSPI/KOSDAQ 비율 (소형주 강세 감지)
- **학술 근거:** 한국 시장에서 소형주 vs 대형주 스타일 로테이션 주기 명확. VKOSPI 연구에서 대형주 vs 소형주 차별화 패턴 확인. KOSDAQ 소형주 강세 = 위험선호(risk-on) 환경, KOSPI 대형주 방어 = 위험회피.
- **신호 정의:** kq_ks_ratio = KOSDAQ_index / KOSPI_index (정규화); ratio 5일 이동평균 상향 돌파 AND ratio > 1달 평균 → small_cap_momentum = True → KOSDAQ 종목 가중치 boost ×1.15. 반대 → KOSPI 대형주 선호.
- **데이터:** pykrx index data (KOSPI/KOSDAQ daily, FREE)
- **백테스트 가능:** EXCELLENT
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM-HIGH — 위험선호 환경 감지. 소형주 강세 = 탐욕 국면.
- **점수:** 데이터=5, 정량화=4, 알파=3, 단순=4 → **16/20**

---

### E2: USD/KRW 장중 모멘텀
- **학술 근거:** EmotionalAI 기존 연구(P27, P49)에서 1450원 = 공포, 1400원 = 주의 임계값 확인. ScienceDirect — 외국인 순매도와 원화 약세 강한 동조. 환율 일중 변동이 KOSPI 종가 방향 예측.
- **신호 정의:** usdkrw_delta = (usdkrw_open - usdkrw_prev_close) / usdkrw_prev_close; if > +0.5% (원화 급락) → fx_risk_off = True → confidence × 0.85 + penalty -5; if < -0.5% (원화 강세) → fx_risk_on = True → bonus +5. 1450원 돌파 → macro_veto.
- **데이터:** yfinance `KRW=X` (FREE, 이미 시스템에 존재)
- **점수:** 데이터=5, 정량화=5, 알파=4, 단순=5 → **19/20** (이미 시스템 내 활용 중 — 강화 여지)

---

### E3: 닛케이225 동조성 (Nikkei Co-movement)
- **학술 근거:** 아시아 주식시장 동조성 연구 다수. 엔/달러 캐리 청산 시 KOSPI-닛케이 동반 하락 (2024-08-05 Black Monday 사례). 닛케이 갭업/갭다운이 KOSPI 시초 방향 보조지표.
- **신호 정의:** nikkei_overnight_return = (^N225 prev close 대비 현재 변화); if > +1.5% → asian_risk_on_signal → minor bonus +3; if < -1.5% AND usd_jpy falling → yen_carry_unwind_risk → strong penalty -10.
- **데이터:** yfinance `^N225` (FREE), `JPY=X` (FREE)
- **백테스트 가능:** EXCELLENT
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM — 아시아 감성 전파 채널.
- **점수:** 데이터=5, 정량화=4, 알파=3, 단순=4 → **16/20**

---

## 섹션 F: 한국 시장 고유 알파 (서구권 미발굴)

### F1: 프로그램 매매 차익잔고 (Program Trading Arbitrage Balance)
- **학술 근거:** ResearchGate (2016) — 스팟 수익률 변화가 프로그램 매매 순량 변화를 선행. 역방향은 성립 안 함 (프로그램이 변동성 증가 원인이 아님). KRX는 프로그램 매매 (차익/비차익) 일간 수치 공개.
- **신호 정의:** program_arb_buy = KRX 공개 "차익매수" 잔고; if daily_arb_buy > 500억원 → basis_positive → futures premium → KOSPI200 구성종목 수급 강화 → bonus +5 (대형주 한정). arb_sell > 500억 → 선물 할인 → 약세 압력.
- **데이터:** KRX 프로그램 매매 동향 (FREE, 일간 공개). pykrx 지원 여부 확인 필요 — KRX 직접 스크래핑 가능.
- **백테스트 가능:** GOOD
- **실시간:** YES (D-1)
- **EmotionalAI 부합:** MEDIUM — 순수 구조적 신호. 감성보다 기계적. KOSPI200 편입 종목만 해당.
- **점수:** 데이터=3, 정량화=3, 알파=3, 단순=3 → **12/20**
- **고유성:** 한국 시장 전용 데이터 — 서구권 없음. KRX만 공개.

---

### F2: 공매도 금지 해제 이후 쇼트 스퀴즈 창 (Post-Ban Short Squeeze Window)
- **한국 특수 상황:** 2025-03-31 공매도 전면 재개. CNBC, Bloomberg 보도 — securities lending +26.8% (2월말 대비). 외국인 공매도 포지션 급증 = 향후 숏 커버링(short squeeze) 후보군 확대.
- **신호 정의 (2025-04 이후 적용):** short_balance_ratio = 공매도잔고 / 상장주식수; if short_balance_ratio > 5% AND recent_short_change < -15% (5일간 감소) → squeeze_candidate = True → bonus +12. 공매도 잔고 급감 = 숏 커버링 강제 매수.
- **데이터:** pykrx `get_shorting_status_by_date()` (FREE)
- **백테스트 가능:** 2025-04 이후 데이터만 (제한적)
- **실시간:** YES
- **점수:** 데이터=4, 정량화=4, 알파=4, 단순=3 → **15/20**
- **고유성:** 공매도 금지/재개 사이클은 한국 시장 특수 이벤트. 서구권에 동일 구조 없음.

---

### F3: 재벌 계열사 동조성 (Chaebol Affiliate Contagion)
- **학술 근거:** Finance Research Letters (2024) — 재벌 그룹 내 한 계열사 주가 급락 시 인접 계열사 투자활동 위축. 내부 자본시장(internal capital market) 연결로 contagion 발생. ScienceDirect — 재벌 계열사는 비재벌 대비 위기 시 투자 감소 폭 작음 (내부 지원).
- **신호 정의:** 삼성그룹 flagship(삼성전자) 당일 -3% 이상 하락 시 삼성 계열사(삼성SDI, 삼성전기, 삼성바이오) 동반 페널티 -8. 역방향: 삼성전자 +3% 이상 시 계열사 보너스 +5. SK하이닉스 급락 → SKC, SK이노베이션 페널티. 그룹 flagship momentum이 계열사에 1-2일 lag로 전파.
- **데이터:** pykrx OHLCV (FREE). 그룹-계열사 매핑 테이블 정적 구현.
- **백테스트 가능:** EXCELLENT
- **실시간:** YES
- **EmotionalAI 부합:** MEDIUM — 감성 전파(contagion) = 감정적 반응의 연쇄.
- **점수:** 데이터=5, 정량화=4, 알파=3, 단순=3 → **15/20**
- **고유성:** 재벌 그룹 구조는 한국 독특. 삼성/SK/현대/LG/롯데 등 5대 그룹 계열사 매핑 필요.

---

### F4: 동학개미 써지 패턴 (Retail Army Surge)
- **학술 근거:** arXiv (2601.11602, 2026) — "개인 투자자 흐름은 near-explosive self-excitation". 동학개미 급증 시 정보 전달 메커니즘 붕괴 (signal-to-noise ratio 악화). 개인 매수 급증은 가격 영향 일시적 → 이후 반전.
- **신호 정의:** retail_net_buy_surge = 개인 순매수 / 전체 거래대금; if ratio > 0.7 (개인이 70% 이상 담당) AND price_up > +5% today → retail_frenzy = True → contrarian_caution (페널티 -5). if ratio > 0.8 → strong contrarian penalty -10 (버블 경고).
- **데이터:** pykrx `get_market_trading_value_by_ticker()` (FREE)
- **백테스트 가능:** EXCELLENT
- **실시간:** YES (D-1)
- **EmotionalAI 부합:** VERY HIGH — 개인 광기 = 감성 과잉 = EmotionalAI가 역이용하는 패턴.
- **점수:** 데이터=5, 정량화=4, 알파=4, 단순=4 → **17/20**
- **고유성:** 동학개미운동 2020-이후 한국만의 현상. 개인 지분율 KOSPI 55%, KOSDAQ 91%.

---

### F5: 한국 명절 전후 이상현상 (Holiday Calendar Anomaly)
- **학술 근거:** PMC (2023) — 연속 휴일 이후 소형주에서 변동성 급증. QuantifiedStrategies — 추석/설날 전 1-2일 상승 편향(pre-holiday euphoria). 한국 명절 전 특수소비 관련주(음식료, 백화점) 강세 패턴 비공식적으로 잘 알려짐.
- **신호 정의:** 추석/설날 전 2영업일 → pre_holiday_euphoria = True → consumer/retail sector 보너스 +5. 명절 이후 첫 2영업일 → post_holiday_momentum check: 연휴 중 US/글로벌 강세 시 갭업 모멘텀; 약세 시 갭다운 패닉.
- **데이터:** Python `holidays` 라이브러리 (한국 공휴일, FREE). 순수 날짜 계산.
- **백테스트 가능:** EXCELLENT (날짜 arithmetic)
- **실시간:** YES
- **EmotionalAI 부합:** HIGH — 명절 감성 = 한국 retail 고유의 심리 패턴.
- **점수:** 데이터=5, 정량화=4, 알파=3, 단순=5 → **17/20**
- **고유성:** 추석/설날 효과는 한국 시장 전용. 서구권 연구 없음.

---

## 신호 우선순위 종합 랭킹 (30+ 신호)

| 순위 | 신호 | 점수 | 데이터 | EmotionalAI 부합 | pykrx 전용 가능 |
|------|------|------|--------|-----------------|----------------|
| 1 | F&G 외부 지수 (FOMO/Panic) | 19 | FREE API | VERY HIGH | NO (feargreedchart.com) |
| 2 | 외국인 3일 누적 수급 | 19 | pykrx | VERY HIGH | YES |
| 3 | USD/KRW 모멘텀 강화 | 19 | yfinance | HIGH | NO (yfinance) |
| 4 | 시가 갭 모멘텀 (Opening Gap) | 18 | pykrx + yfinance | HIGH | PARTIAL |
| 5 | 52주 고가 앵커링 | 18 | pykrx | HIGH | YES |
| 6 | 3자 동시 매수/매도 | 18 | pykrx | VERY HIGH | YES |
| 7 | PSY 군중심리선 | 18 | pykrx | HIGH | YES |
| 8 | 동학개미 써지 역이용 | 17 | pykrx | VERY HIGH | YES |
| 9 | 한국 명절 이상현상 | 17 | holidays lib | HIGH | YES |
| 10 | VKOSPI 스타일 로테이션 | 16 | investing.com | VERY HIGH | NO |
| 11 | KOSPI/KOSDAQ 비율 | 16 | pykrx | MEDIUM-HIGH | YES |
| 12 | 닛케이 동조성 | 16 | yfinance | MEDIUM | NO |
| 13 | DART 공시 모멘텀 | 16 | DART API (FREE) | VERY HIGH | NO |
| 14 | 공매도 잔고 쇼트스퀴즈 | 15 | pykrx | HIGH | YES |
| 15 | 어닝 서프라이즈 PEAD | 15 | DART + pykrx | HIGH | PARTIAL |
| 16 | 재벌 계열사 동조성 | 15 | pykrx | MEDIUM | YES |
| 17 | 지수 편입/편출 | 15 | KRX 공지 | MEDIUM-HIGH | NO |
| 18 | 공매도 금지 해제 쇼트스퀴즈 창 | 15 | pykrx | HIGH | YES |
| 19 | 신용잔고 과열 | 14 | KRX 데이터 | MEDIUM-HIGH | PARTIAL |
| 20 | 처분효과 역이용 PEAD | 14 | pykrx + DART | HIGH | PARTIAL |
| 21 | 네이버 트렌드 급상승 | 14 | Naver DataLab | MEDIUM-HIGH | NO |
| 22 | 프로그램 매매 차익잔고 | 12 | KRX 스크래핑 | MEDIUM | NO |
| 23 | 장 마감 기관 집중매수 | 11 | pykrx (분봉) | MEDIUM | PARTIAL |
| 24 | 네이버 인기검색 | 12 | 스크래핑 | MEDIUM | NO |
| 25 | 처분효과 직접 측정 | 10 | DART + flow | MEDIUM | PARTIAL |

---

## Top 5 즉시 구현 후보 (pykrx만으로 완전 가능)

### #1: 3자 동시 매수 합의 (Herding Consensus Signal)
```
필요 데이터: pykrx get_market_trading_value_by_ticker()
thresholds:
  - foreign_net > 0 AND institution_net > 0 AND retail_net > 0 → consensus_buy_bonus = +12
  - 셋 모두 순매도 → consensus_sell_penalty = -10
구현 복잡도: 낮음 (이미 investor_flow 구조 존재, D-1 데이터 사용)
예상 알파: 외국인 주도 모멘텀 + 기관 확인 = 승률 향상
EmotionalAI 위치: divergence_bonus 또는 신규 herding_bonus 필드
```

### #2: 52주 고가 앵커링 신호
```
필요 데이터: pykrx OHLCV 252일 rolling max
thresholds:
  - nearness = close / rolling_max(252d)
  - 0.90 < nearness < 0.97 = 돌파 임박 구간 → bonus +8 (모멘텀 유지 시)
  - nearness > 0.98 = 저항 구간 → bonus 감소 / 익절 경고
  - nearness < 0.60 = 바닥권 (contrarian 관심)
구현 복잡도: 낮음 (rolling max 계산만 추가)
EmotionalAI 위치: _calculate_anchoring_factor() 신규 메서드
```

### #3: PSY 군중심리선
```
필요 데이터: pykrx OHLCV 12일
thresholds:
  - PSY_12 = count(up_days, 12) / 12 × 100
  - PSY < 25 → crowd_oversold → bonus +8 (공포 바닥)
  - PSY > 75 → crowd_overbought → penalty -5 (탐욕 과열)
  - PSY 급락 (3일간 -10pt 이상) → fear_transition → bonus +6
구현 복잡도: 매우 낮음 (순수 계산)
EmotionalAI 위치: _calculate_crowd_sentiment() 신규 or mood_input 보조
```

### #4: 동학개미 써지 역이용
```
필요 데이터: pykrx get_market_trading_value_by_ticker()
thresholds:
  - retail_ratio = retail_net_buy / total_trading_value
  - retail_ratio > 0.65 AND price_5d > +5% → retail_frenzy_warning → penalty -8
  - retail_ratio > 0.80 → strong contrarian penalty -12
  - retail_ratio < 0.20 AND foreign_dominant → quiet_accumulation → bonus +10
구현 복잡도: 낮음 (비율 계산)
EmotionalAI 위치: _calculate_retail_surge_factor()
```

### #5: 한국 명절 이상현상 + TOM 결합
```
필요 데이터: Python holidays 라이브러리 + 날짜 arithmetic
thresholds:
  - TOM window [-1, +3] (이미 P24에서 구현됨) = TOM_bonus +5
  - 추석/설날 전 2영업일 = pre_holiday_bonus +4 (consumer/retail 종목)
  - 명절 이후 첫 영업일 = post_holiday_check (글로벌 모멘텀 방향 확인 후 증폭)
구현 복잡도: 매우 낮음 (TOM 이미 구현, 명절 날짜만 추가)
EmotionalAI 위치: 기존 TOM bonus 확장
```

---

## 한국 시장 고유 발굴 알파 (서구권에 없는 것)

### 고유 알파 #1: 공매도 금지/재개 사이클 알파
- 한국은 전세계에서 공매도를 국가 차원에서 반복 금지/재개하는 유일한 주요 시장 (2023-11~2025-03, 17개월 금지 후 재개)
- 금지 기간 → 숏 커버링 강제, 주가 인위적 상승 (2024 KOSPI +20% 구간)
- 재개 후 → 숏 포지션 급증 → 향후 쇼트스퀴즈 후보군 확대
- **알파 창:** 공매도 재개 3개월 이내 숏 잔고 급증 종목 역선택 (단기 공매도 과도 → 커버링 모멘텀)
- **서구권 연구:** 없음 (미국/유럽은 장기간 전면 금지 사례 없음)

### 고유 알파 #2: 재벌 그룹 내부 자본 연동 (Chaebol Internal Capital Market)
- 삼성/SK/현대/LG 그룹 내 flagship 주가가 계열사 투자/주가에 1-2일 lag로 전파
- 삼성전자 실적 발표 → 삼성SDI, 삼성전기, 삼성바이오 순차 반응
- **알파 창:** 그룹 flagship 정보가 계열사에 반영되기 전 1-2일 선행 매수/매도
- **서구권 연구:** 없음 (재벌 구조는 한국 독특, S&P500 그룹 contagion 연구와는 성격 다름)

### 고유 알파 #3: 동학개미 써지 역이용 (Retail Army Contrarian)
- KOSDAQ 개인 거래 비중 91% — 전세계에서 가장 높은 수준
- 2020-이후 동학개미운동으로 개인 자기강화 패턴 강화 (arXiv 2026 확인)
- 개인 매수 급증 = 단기 가격 상승 → 이후 외국인/기관 매도 → 반전
- **알파 창:** 개인 거래 비중 > 80% + 5일 수익률 > +5% 조합 → 역포지션 (contrarian)
- **서구권 연구:** GameStop 등 meme stock 연구 있으나, 구조적/지속적인 91% 개인 지배 시장은 없음

---

## 데이터 가용성 분류

### pykrx 단독 구현 가능 (추가 API 없음)
- 52주 고가 앵커링 (OHLCV rolling max)
- PSY 군중심리선 (OHLCV 계산)
- 3자 동시 매수 합의 (investor flow)
- 동학개미 써지 역이용 (investor flow ratio)
- 공매도 잔고 쇼트스퀴즈 (get_shorting_status_by_date)
- 재벌 계열사 동조성 (OHLCV)
- KOSPI/KOSDAQ 비율 (index OHLCV)
- 시가 갭 모멘텀 (OHLCV + open price)

### 무료 추가 API 필요
- KOSPI F&G 지수 (feargreedchart.com — FREE, no auth)
- DART 공시 모멘텀 (dart-fss Python lib — FREE)
- 명절 캘린더 (Python holidays lib — FREE)
- USD/KRW 강화 (yfinance KRW=X — FREE, 이미 시스템에 존재)
- 닛케이 동조성 (yfinance ^N225 — FREE)
- VKOSPI (yfinance ^KSVKOSPI 접근 확인 필요)

### 유료 또는 구현 복잡 (중단기 R&D)
- 신용잔고율 상세 종목별 데이터 (FnGuide/DataGuide 유료)
- 어닝 컨센서스 서프라이즈 (FnGuide 유료 → YoY로 대체 가능)
- 주문서 불균형 (실시간 HTS 연동 필요)
- SNS/커뮤니티 감성 분석 (KoBERT 모델 + 스크래핑 인프라)
- 나스닥 고빈도 intraday (실시간 데이터 피드)

---

## 요약 및 다음 P61 구현 권고

**즉시 구현 (P61a — pykrx 전용):**
1. 3자 동시 매수 합의 (+12/-10 bonus)
2. PSY 군중심리선 (PSY < 25 = +8, PSY > 75 = -5)
3. 동학개미 써지 역이용 (retail_ratio > 0.65 = -8)

**단기 구현 (P61b — 무료 API 추가):**
4. KOSPI F&G 외부 지수 (feargreedchart.com — 이미 P49 설계 완료)
5. 52주 고가 앵커링 (OHLCV rolling 252d)

**중기 구현 (P61c — 구조 확장 필요):**
6. DART 공시 모멘텀 (dart-fss 연동)
7. 재벌 계열사 동조성 (그룹 매핑 테이블)
8. 공매도 잔고 쇼트스퀴즈 (2025-04+ 데이터 축적 후)

---
*Sources: 행동재무학: MDPI IJFS, Tandfonline JBF, ScienceDirect Pacific-Basin; 한국특수: Bloomberg/UPI 신용잔고, CNBC/Bloomberg 공매도재개, Securities Finance Times; 기술지표: ResearchGate VKOSPI, Investment Analysts Journal; DART: kfinancedecoded.com, arXiv 2510.03195; 동학개미: arXiv 2601.11602; TOM: ScienceDirect + Emerald JDQS; 재벌: Finance Research Letters 2024*
