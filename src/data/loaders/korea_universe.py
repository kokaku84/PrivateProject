"""
[STEP 4] Korea Market Universe  — expanded for AI Hedge Fund Reality Show

Static KRX sector classification dataset.
Maps Korean sectors to representative stock codes (KRX 6-digit tickers).

Universe size: ~200 unique tickers across 18 sectors.
Covers KOSPI blue-chips + KOSDAQ mid-small growth + theme stocks.

확장 이유:
  HunterAI 4필터(vol≥1.5×, +3%, RSI[60,85], 양봉) 기대 통과 종목
  117종목 → 0.20개/일 (MORNING 80%에서 신호 없음)
  ~200종목 → 0.35개/일+ (KOSDAQ 고변동 편입으로 개선)

PLATFORM·K_BEAUTY 섹터 해체 — US ETF 대응 불가 섹터 제거.
MATERIALS·CONSTRUCTION 신규 추가 — 소재·건설 섹터 커버리지 확대.
Sources: KRX sector classification, ETF holdings, KOSDAQ growth universe.
Update: seasonally as sector rotation shifts.
"""

from typing import Dict, List
from src.utils.logger import logger


# ---------------------------------------------------------------------------
# Expanded universe: sector -> list of KRX ticker codes
# ~200 unique tickers: KOSPI blue-chips + KOSDAQ volatile mid-caps + themes
# ---------------------------------------------------------------------------
UNIVERSE: Dict[str, List[str]] = {
    # ── 반도체 — Semiconductor ──────────────────────────────────────────────
    "SEMICONDUCTOR": [
        "005930",  # Samsung Electronics — KOSPI 1위 대장주
        "000660",  # SK Hynix — DRAM/HBM 글로벌 2위
        "000990",  # DB HiTek — 파운드리 중소형
        "042700",  # Hanmi Semiconductor — TC 본더 장비
        "066970",  # LG Innotek — 카메라모듈/기판
        "005290",  # Wonik IPS — CVD 증착 장비
        "102710",  # 이오테크닉스 — 레이저 장비 (KOSDAQ)
        "240810",  # 원익QnC — 쿼츠/세라믹 소모품
        "108320",  # LX세미콘 — 디스플레이/반도체 DDI
        "357780",  # Solus Advanced Materials — 반도체 소재
        # 확장: KOSDAQ 반도체 장비·소재 (HunterAI 거래량 폭발 빈번)
        "058470",  # 리노공업 — 반도체 테스트소켓 (KOSDAQ 고변동)
        "036830",  # 솔브레인 — 반도체 식각액·CMP (KOSDAQ)
        # 045290 상아프론테크 — yfinance 데이터 없음, 제거
        "094360",  # 칩스앤미디어 — 비디오 IP core (KOSDAQ)
        "036540",  # SFA반도체 — 후공정 패키징 (KOSDAQ)
        "191410",  # 에스앤에스텍 — 블랭크마스크 (KOSDAQ)
        "009150",  # 삼성전기 — MLCC/패키지기판
        # 추가 확장: 장비·소재 (yfinance 검증 통과 종목만)
        "096760",  # 이녹스첨단소재 — 반도체·OLED PKG 핵심소재 (KOSDAQ)
        "019570",  # 신성이엔지 — 반도체 클린룸·팬필터유닛 (KOSDAQ)
        # 109520 테크윙 — yfinance 데이터 없음(상폐/코드오류), 제거
        # 045290 상아프론테크 — yfinance 데이터 없음, 제거
    ],

    # ── 2차전지 — Battery / EV ─────────────────────────────────────────────
    "BATTERY": [
        "373220",  # LG에너지솔루션 — 배터리 대장
        "086520",  # 에코프로비엠 — 양극재 (KOSDAQ 고변동)
        "247540",  # 에코프로 — 에코프로비엠 모회사
        "003670",  # POSCO Future M — 전구체/음극재
        "006400",  # 삼성SDI — 전기차 배터리
        "051910",  # LG화학 — 분리막/배터리 원재료
        "361610",  # SK IE Technology — 분리막
        "278470",  # 에코프로HN — 전구체 소재
        "298040",  # 효성첨단소재 — 탄소섬유
        "009830",  # 한화솔루션 — 태양광/경량소재
        # 확장: 배터리 소재·부품
        "011790",  # SKC — 동박(전지용 구리박) 핵심 소재
        "241710",  # 코스모화학 — 황산코발트 (KOSDAQ)
        "093370",  # 후성 — PVDF·반도체가스·배터리 전해질 소재
        "047050",  # 포스코인터내셔널 — 리튬 원자재 트레이딩
    ],

    # ── AI 플랫폼 / 소프트웨어 ──────────────────────────────────────────────
    "AI_PLATFORM": [
        "035420",  # NAVER — 검색/AI
        "035720",  # 카카오 — 메신저/플랫폼
        "259960",  # 크래프톤 — 게임 AAA (PUBG)
        "181710",  # NHN — 클라우드/결제
        "036570",  # NCSoft — MMORPG
        "263750",  # 펄어비스 — 검은사막
        "112040",  # 위메이드 — P2E 게임 (고변동)
        "293490",  # 카카오게임즈 — 게임 퍼블리셔
        "323410",  # 카카오뱅크 — 인터넷은행
        "034220",  # LG디스플레이 — OLED 대형
    ],

    # ── 에너지 / 화학 ──────────────────────────────────────────────────────
    "ENERGY": [
        "096770",  # SK이노베이션 — 정유/배터리
        "010950",  # S-Oil — 정유
        "267250",  # HD현대중공업 — 조선/에너지
        "078930",  # GS홀딩스 — 정유/건설
        "011200",  # HMM — 해운 (고변동)
        "034730",  # SK Inc. — SK그룹 지주
        "097950",  # CJ제일제당 — 식품/바이오 소재
        "051600",  # 한국전력 — 유틸리티
    ],

    # PLATFORM 섹터 해체 — 이질적 혼합 섹터(게임+통신+여행)는 US ETF 단일 대응 불가
    # 각 티커는 경제적 성격에 따라 SOFTWARE / UTILITIES / CONSUMER_STAPLES / ENTERTAINMENT로 재분류

    # ── 바이오 / 헬스케어 ──────────────────────────────────────────────────
    "BIO": [
        "068270",  # 셀트리온 — 바이오시밀러 대장
        "207940",  # 삼성바이오로직스 — CDO
        "326030",  # SK바이오사이언스 — 백신
        "145020",  # 휴젤 — 보툴리눔 (K-뷰티 연계)
        # 091990 셀트리온헬스케어 — 2024년 셀트리온(068270) 합병 소멸, 제거
        "196170",  # 알테오젠 — 피하주사 플랫폼 (KOSDAQ 고변동)
        "000100",  # 유한양행 — 신약개발
        "285130",  # SK바이오팜 — CNS 신약
        "302440",  # SK바이오사이언스 (IPO) — 중복 주의
        "128940",  # 한미약품 — 신약
        # 확장: KOSDAQ 바이오 고변동 (HunterAI 최적 사냥터)
        "214150",  # 클래시스 — 의료미용기기 HIFU (KOSDAQ 강한 모멘텀)
        "204480",  # 에이치엘비 — 항암신약 리보세라닙 (KOSDAQ 초고변동)
        "069620",  # 대웅제약 — 신약·보툴리눔 (KOSPI 중형)
        "137310",  # 에스디바이오센서 — 체외진단·현장진단 (KOSDAQ)
        "041830",  # 인바디 — 체성분분석기·글로벌 No.1 (KOSDAQ)
        "319400",  # 현대바이오 — 항바이러스 신약 테마 (KOSDAQ 고변동)
        "086820",  # 바이넥스 — CDMO 위탁생산 (KOSDAQ)
        "200130",  # 콜마비앤에이치 — 건강기능식품·화장품 OEM
        "039200",  # 오스템임플란트 — 치과임플란트 글로벌 1위 (KOSDAQ)
        "298380",  # 에이비엘바이오 — 이중항체 ADC 항암 (KOSDAQ 고변동)
        "214370",  # 케어젠 — 보툴리눔·성장인자 (KOSDAQ)
        "086900",  # 메디톡스 — 보툴리눔 경쟁주 (KOSDAQ 고변동)
        # 051760 엔케이맥스 — yfinance 데이터 없음(상폐?), 제거
        "226950",  # 올릭스 — siRNA 유전자치료 신약 (KOSDAQ)
        "084110",  # 휴온스 — 점안액·주사제 CDMO (KOSDAQ)
        "140410",  # 메지온 — 우심실부전 FDA 희귀신약 (KOSDAQ)
        "096530",  # 씨젠 — 분자진단 멀티플렉스 PCR (KOSDAQ 고변동)
        "064850",  # 레이언스 — 디지털 X-ray 디텍터 의료기기 (KOSDAQ)
    ],

    # ── 금융 ──────────────────────────────────────────────────────────────
    "FINANCE": [
        "105560",  # KB금융 — 금융지주 1위
        "055550",  # 신한지주 — 금융지주 2위
        "086790",  # 하나금융지주
        "316140",  # 우리금융지주
        "032830",  # 삼성생명 — 보험
        "180640",  # 한진칼 — 항공지주 (고변동 테마)
        "139480",  # 이마트 — 유통 (변동성 낮)
        "377300",  # 카카오페이 — 핀테크 (고변동)
        # 확장: 증권·보험·인터넷금융
        "006800",  # 미래에셋증권 — 증권 대장
        "016360",  # 삼성증권 — 리테일 강자
        "005940",  # NH투자증권 — 농협 계열
        "024110",  # 기업은행(IBK) — 중소기업 특화
        "138040",  # 메리츠금융지주 — 손보·증권 통합
        # 추가 확장: 손보·증권 보강
        "000810",  # 삼성화재 — 손해보험 업계 1위 (KOSPI 대형)
        "071050",  # 한국금융지주 — 한국투자증권 모회사 (KOSPI)
        "003540",  # 대신증권 — 증권사 중형 (KOSPI)
    ],

    # ── 방산 / 항공우주 ────────────────────────────────────────────────────
    "DEFENSE": [
        "012450",  # 한화에어로스페이스 — 방산 대장
        "047810",  # 한국항공우주(KAI)
        "082740",  # 한화시스템 — 방산 전자
        "000880",  # 한화 — 방산 지주
        "042660",  # 한화오션 — 잠수함/해군함
        "009540",  # HD한국조선해양 — 조선 1위
        "010140",  # 삼성중공업 — LNG선 특화
        "329180",  # HD현대중공업
        # 확장: 방산 하위부품·항공
        "064350",  # 현대로템 — K2전차·수소전기버스 (테마 고변동)
        "272210",  # 한화정밀기계 — 방산 정밀부품
        "003490",  # 대한항공 — 항공우주·MRO
        "079550",  # LIG넥스원 — 유도무기·방산전자 시스템 (KOSPI)
    ],

    # ── 엔터테인먼트 / K-POP / 콘텐츠 (XLC 연동) ────────────────────────
    "ENTERTAINMENT": [
        "035900",  # JYP엔터테인먼트
        "352820",  # 하이브 — BTS
        "122870",  # YG엔터테인먼트
        "041510",  # SM엔터테인먼트
        "035760",  # CJ ENM — OTT/콘텐츠 (구 PLATFORM)
        "253450",  # 스튜디오드래곤 — K-드라마 IP (구 PLATFORM)
        # 확장: 미디어·광고·디지털 콘텐츠
        "036420",  # SBS — 지상파 방송 (선거/이벤트 모멘텀)
        "214680",  # 인크로스 — 디지털 광고·미디어렙 (KOSDAQ)
        "043200",  # 파라다이스 — 카지노·호텔·레저 (KOSPI, 외국인 방문객 모멘텀)
    ],

    # ── 자동차 / 모빌리티 ─────────────────────────────────────────────────
    "AUTOMOBILE": [
        "005380",  # 현대차 — 완성차 1위
        "000270",  # 기아 — 완성차 2위
        "012330",  # 현대모비스 — 자동차부품
        "086280",  # 현대글로비스 — 물류
        "064960",  # S&T모티브 — 전동화 부품 (소형 변동)
        "023810",  # 인지컨트롤스 — EV 부품
        "204320",  # 만도 — ADAS/전동화
        # 확장: 자동차 IT·모빌리티 서비스
        "048410",  # 현대오토에버 — 차량 OS/커넥티드카 SW
        # 068400 SK렌터카 — yfinance 데이터 없음(상폐), 제거
    ],

    # ── 조선 / 해양 ───────────────────────────────────────────────────────
    "SHIPBUILDING": [
        "009540",  # HD한국조선해양
        "010140",  # 삼성중공업
        "042660",  # 한화오션
        "329180",  # HD현대중공업
        "267260",  # HD현대일렉트릭 — 전력기기
        "011200",  # HMM — 해운 (ENERGY와 중복 허용)
        # 확장: 중형 조선·해운
        # 010620 현대미포조선 — yfinance 데이터 없음(HD현대미포 코드변경?), 제거
        "000120",  # CJ대한통운 — 물류·해운 연계 (KOSPI 대형)
    ],

    # ── 소프트웨어 / 게임 (IGV 연동) ────────────────────────────────────
    "SOFTWARE": [
        "259960",  # 크래프톤 (PUBG)
        "112040",  # 위메이드
        "036570",  # NCSoft
        "263750",  # 펄어비스
        "067160",  # 한빛소프트
        "251270",  # 넷마블 (구 PLATFORM → SOFTWARE)
        "293490",  # 카카오게임즈 (구 PLATFORM → SOFTWARE)
        "288330",  # 바이브컴퍼니 (AI) — 소형 KOSDAQ
        "095660",  # 네오위즈 — 게임 (KOSDAQ)
        # 확장: AI SaaS·보안·게임 KOSDAQ
        "030520",  # 한글과컴퓨터 — 한국형 오피스/AI문서 (KOSDAQ)
        "053800",  # 안랩 — 사이버보안 대장 (KOSDAQ)
        "076080",  # 웹젠 — 뮤온라인 IP (KOSDAQ, 고배당)
        "194480",  # 데브시스터즈 — 쿠키런:킹덤 (KOSDAQ 고변동)
        "108860",  # 셀바스AI — AI 음성인식·의료 (KOSDAQ)
        # 추가 확장: 모바일게임·핀테크
        "078340",  # 컴투스홀딩스 — 모바일게임 글로벌 퍼블리셔 (KOSDAQ)
        "067000",  # 조이시티 — 모바일 전략게임 (KOSDAQ)
        "060250",  # NHN한국사이버결제 — 결제·핀테크 플랫폼 (KOSDAQ)
    ],

    # K_BEAUTY 섹터 제거 — 중국 소비 심리 의존, 미국 뷰티 ETF와 구조 불일치
    # 아모레퍼시픽 등 핵심 종목은 CONSUMER_STAPLES에 편입

    # ── 리츠 / 부동산 ── (신규 섹터, VNQ 연동) ────────────────────────────
    "REIT": [
        "088980",  # 맥쿼리인프라 — 인프라 리츠 대장 (고배당, 금리 역상관)
        "365550",  # ESR켄달스퀘어리츠 — 물류센터 리츠
        "348950",  # 제이알글로벌리츠 — 해외 오피스 리츠
        "293940",  # 신한알파리츠 — 오피스 리츠
        "330590",  # 롯데리츠 — 유통/리테일 리츠
        "395400",  # SK리츠 — 통신탑/데이터센터 리츠
        "432430",  # 한화리츠 — 사무용 부동산
    ],

    # ── 유틸리티 / 에너지인프라 / 통신 (XLU 연동) ──────────────────────
    "UTILITIES": [
        "015760",  # 한국전력(KEPCO) — 전력 독점 공기업 (고배당, 금리 민감)
        "036460",  # 한국가스공사 — LNG 공급 독점
        "071320",  # 한국지역난방공사 — 집단에너지
        "052690",  # 한전기술 — 원전 설계 (KEPCO 자회사)
        "034020",  # 두산에너빌리티 — 원전 기자재 (테마 변동)
        "267260",  # HD현대일렉트릭 — 전력기기/변압기 (수출)
        "030200",  # KT — 통신/규제·배당·금리민감 (구 PLATFORM)
        "017670",  # SK텔레콤 — 통신 (구 PLATFORM)
        "032640",  # LG유플러스 — 통신 (구 PLATFORM)
        # 추가 확장: 전력기기·발전설비 서비스
        "009450",  # 한전KPS — 발전설비 정비·운전 (KEPCO 계열 자회사)
        "010120",  # LS ELECTRIC — 스마트그리드·배전기기·전력변환 (KOSPI)
    ],

    # ── 생활소비재 / 음식료 / 여행 (XLP 연동) ──────────────────────────
    "CONSUMER_STAPLES": [
        "097950",  # CJ제일제당 — 식품/사료/바이오 (방어적 대형주)
        "007310",  # 오뚜기 — 식품 (경기방어주)
        "033780",  # KT&G — 담배/부동산 (고배당 방어주)
        "023530",  # 롯데쇼핑 — 유통 (내수 소비 대표)
        "139480",  # 이마트 — 대형마트 (소비심리 직결)
        "004370",  # 농심 — 라면 (경기방어)
        "003230",  # 삼양식품 — 불닭볶음면 (수출 성장)
        "002690",  # 동아쏘시오홀딩스 — 제약/음료
        "004990",  # 롯데지주 — 소비재 지주
        "271560",  # 오리온 — 과자/중국 수출
        "039130",  # 하나투어 — 여행 소비 (구 PLATFORM)
        "090430",  # 아모레퍼시픽 — 화장품/뷰티 소비재 (구 K_BEAUTY)
        "192820",  # 코스맥스 — 화장품 OEM/ODM (구 K_BEAUTY)
        # 추가 확장: 백화점·편의점·식품
        "069960",  # 현대백화점 — 백화점·면세점 (내수 소비 대표)
        "007070",  # GS리테일 — 편의점 GS25·GS더프레시 (KOSPI)
        "005610",  # SPC삼립 — 빵·냉동식품 제조 (KOSPI)
    ],

    # ── 인버스 ETF ── 1배수만 허용 (하락장 헤지·베팅) ──────────────────────
    # BEAR_MARKET_LOCKDOWN 우회 + 확신도 1.5× 가중치 적용 대상.
    # 2배수 곱버스·채권·환율·섹터 인버스는 의도적 제외.
    "INVERSE": [
        "114800",  # KODEX 인버스       — KOSPI200 1× (거래량 1위)
        "123310",  # TIGER 인버스       — KOSPI200 1× (수수료 유리)
        "252710",  # RISE 200인버스     — KOSPI200 1×
        "251340",  # 코스닥150선물인버스 — KOSDAQ150 1× (성장주 하락 대응)
    ],

    # ── 로봇 / AI 하드웨어 (ROBO ETF 연동) ──────────────────────────────
    "ROBOT_AI_HW": [
        "277810",  # 레인보우로보틱스 — 협동로봇 테마 대장 (KOSDAQ 고변동)
        "454910",  # 두산로보틱스 — 산업용 협동로봇
        "090350",  # 뉴로메카 — 협동로봇 SW 플랫폼
        "348210",  # HD현대로보틱스 — 산업용 로봇 (대형주)
        "131890",  # 테스나 — 반도체 테스트 장비 (AI HW 연계)
        "305090",  # 마이크로디지탈 — 로봇 관련 KOSDAQ 소형
        # 확장: AI 엣지·의료로봇·스마트팩토리
        "336570",  # 원텍 — 의료미용 AI 레이저 (KOSDAQ 고변동)
        # 114120 엠플러스 — yfinance 데이터 없음, 제거
        # 019670 싸이맥스 — yfinance 데이터 없음, 제거
        # 추가 확장: 수술로봇·감속기
        "049950",  # 미래컴퍼니 — 복강경 수술로봇 (다빈치 경쟁주, KOSDAQ 고변동)
        "112610",  # 씨에스베어링 — 로봇 관절용 정밀 감속기 (KOSDAQ)
    ],

    # ── 소재 / 화학 / 철강 (XLB 연동) ──────────────────────────────────────
    "MATERIALS": [
        "011170",  # 롯데케미칼 — 석유화학 KOSPI 대형 (나프타→플라스틱)
        "004020",  # 현대제철 — 전기로 철강 (현대차 그룹 공급망)
        "002380",  # KCC — 도료·건자재·실리콘 (KOSPI)
        "010060",  # OCI홀딩스 — 폴리실리콘·화학 소재 (태양광 체인 연결)
        "004000",  # 롯데정밀화학 — 특수화학·HPMC·가성소다 (KOSPI)
        "005490",  # POSCO홀딩스 — 철강 대장·리튬 원자재 추진 (KOSPI 초대형)
        "010130",  # 고려아연 — 비철금속 아연·인듐·은 (KOSPI, 희소금속)
    ],

    # ── 건설 / 엔지니어링 (중동수주·인프라, ITB 연동) ──────────────────────
    "CONSTRUCTION": [
        "028260",  # 삼성물산 — 건설·상사·패션·리조트 (KOSPI 초대형)
        "000720",  # 현대건설 — 건설 KOSPI 대형 (중동 수주 1위)
        "047040",  # 대우건설 — 건설 (중동·플랜트 수주, KOSPI 중형)
        "006360",  # GS건설 — 주택·플랜트 (KOSPI 중형)
        "012630",  # HDC현대산업개발 — 아이파크 아파트·주택건설 (KOSPI)
    ],
}


class KoreaMarketUniverse:
    """
    Provides Korean stock selection based on sector sentiment scores.

    Covers ~200 unique KRX tickers across 18 sectors.
    Includes KOSPI blue-chips and KOSDAQ volatile mid-small cap growth stocks.
    """

    def get_tickers_for_sector(self, sector: str) -> List[str]:
        """Return all tickers in a given Korean sector."""
        return UNIVERSE.get(sector, [])

    def get_all_sectors(self) -> List[str]:
        """Return the list of all available Korean sectors."""
        return list(UNIVERSE.keys())

    def get_all_tickers(self) -> List[str]:
        """Return deduplicated list of ALL tickers across all sectors."""
        seen: set = set()
        result: List[str] = []
        for tickers in UNIVERSE.values():
            for t in tickers:
                if t not in seen:
                    seen.add(t)
                    result.append(t)
        return result

    def get_tickers_for_top_sectors(
        self,
        sector_scores: Dict[str, float],
        n_sectors: int = 3,
    ) -> List[str]:
        """
        Select tickers from the highest-scoring Korean sectors.

        Args:
            sector_scores: {"SEMICONDUCTOR": 0.72, "AI_PLATFORM": 0.61, ...}
            n_sectors: How many top sectors to include.
        Returns:
            Deduplicated list of KRX ticker codes, ordered by sector rank.
        """
        if not sector_scores:
            # Fallback: return tickers from all sectors
            return self.get_all_tickers()

        sorted_sectors = sorted(sector_scores.items(), key=lambda x: x[1], reverse=True)
        top_sectors = [s for s, _ in sorted_sectors[:n_sectors]]

        tickers: List[str] = []
        seen: set = set()
        for sector in top_sectors:
            sector_tickers = self.get_tickers_for_sector(sector)
            if not sector_tickers:
                logger.warning(f"[KoreaUniverse] No tickers found for sector: {sector}")
                continue
            for ticker in sector_tickers:
                if ticker not in seen:
                    tickers.append(ticker)
                    seen.add(ticker)
                    logger.info(f"[KoreaUniverse] {sector} -> {ticker}")

        logger.info(
            f"[KoreaUniverse] Selected {len(tickers)} tickers from top "
            f"{len(top_sectors)} sectors: {top_sectors}"
        )
        return tickers
