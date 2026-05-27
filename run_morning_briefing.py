"""
US Market Morning Briefing Bot (Two-Tier Layout)
- 🚀 도파민 섹션: 밈 코인/주식 팩트 및 레딧 화제글 크롤링 적용
- 🚨 무중단 로직: AI 서버(Groq) 통신 에러 시 3회 재시도 및 폴백(Fallback) 안전장치 탑재
- 🛠️ 복구/개선: 원자재/환율 지표 복구, DATA/Log 디렉토리 출력물 파일 로깅 추가
- 🧠 프롬프트 고도화: 밈 화제글 원문 전체 주입 및 '사건의 원인(Catalyst)' 추론 애널리스트 역할 부여
"""

import io
import os
import re
import requests
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import List

from dotenv import load_dotenv
load_dotenv()

try:
    from src.engine.comic_generator import (
        generate_4cut_image, build_morning_forecast_comic,
    )
    _COMIC_AVAILABLE = True
except Exception:
    _COMIC_AVAILABLE = False

from src.data.live_crawler import USLiveCrawler
from src.data.data_crawler import SentimentCrawler, Headline
from groq import Groq

KRX_SECTOR_MAP = {
    "SEMICONDUCTOR": ["삼성전자", "SK하이닉스", "한미반도체"],
    "AI_PLATFORM":   ["NAVER", "카카오", "크래프톤"],
    "BATTERY":       ["LG에너지솔루션", "에코프로비엠", "포스코퓨처엠"],
    "ENERGY":        ["SK이노베이션", "S-Oil", "HD현대중공업"],
    "FINANCE":       ["KB금융", "신한지주", "하나금융지주"],
    "BIO":           ["셀트리온", "삼성바이오로직스", "SK바이오사이언스"],
    "ENTERTAINMENT": ["하이브", "JYP Ent.", "에스엠"],
    "AUTOMOBILE":    ["현대차", "기아", "현대모비스"],
    "DEFENSE":       ["한화에어로스페이스", "LIG넥스원", "현대로템"],
    "REITS":         ["삼성FN리츠", "SK리츠", "신한서부티엔디리츠"],
    "UTILITY":       ["한국전력", "한국가스공사"],
    "MATERIALS":     ["포스코홀딩스", "현대제철", "고려아연"]
}

YIELD_ETF_LABELS = {
    "SCHD": "슈왑 고배당 ETF", "TSLY": "테슬라 커버드콜", "NVDY": "엔비디아 커버드콜",
    "CONY": "코인베이스 커버드콜", "MSFO": "마이크로소프트 커버드콜", "AMZY": "아마존 커버드콜",
}

NOISE_PATTERNS = [
    re.compile(r"What Are Your Moves Tomorrow", re.IGNORECASE),
    re.compile(r"Weekly.*?Thread",              re.IGNORECASE),
    re.compile(r"Daily Discussion",             re.IGNORECASE),
    re.compile(r"Weekend Discussion",           re.IGNORECASE),
    re.compile(r"Earnings Thread",              re.IGNORECASE)
]

MEME_KEYWORDS = ["moon", "lfg", "diamond hands", "yolo", "hodl", "ape", "stonks", "gme", "amc", "doge", "pepe"]

def is_noise(text: str) -> bool:
    return any(pattern.search(text) for pattern in NOISE_PATTERNS)

class MorningBriefingBot:
    def __init__(self):
        self.us_crawler        = USLiveCrawler()
        self.sentiment_crawler = SentimentCrawler()
        self.llm_client        = Groq(api_key=os.getenv("GROQ_API_KEY")) if os.getenv("GROQ_API_KEY") else None
        self.kst               = timezone(timedelta(hours=9))

    def get_daily_calendar(self) -> str:
        return "오늘 밤 10시 30분, 미국 신규 실업수당 청구건수 발표 대기 중!"

    def fetch_clean_headlines(self) -> List[Headline]:
        raw_headlines = self.sentiment_crawler.fetch_all_headlines(session="PRE_MARKET")
        return [h for h in raw_headlines if not is_noise(h.text)]

    def fetch_meme_headlines(self, headlines: List[Headline], max_count: int = 5) -> List[Headline]:
        meme_posts = []
        for h in headlines:
            text_lower = h.text.lower()
            if any(k in text_lower for k in MEME_KEYWORDS):
                meme_posts.append(h)
        meme_posts.sort(
            key=lambda x: (1 if "reddit" in x.source.lower() else 0, getattr(x, 'score', 0) + getattr(x, 'comments', 0)), 
            reverse=True
        )
        return meme_posts[:max_count]

    def _calculate_k_coupling(self, snapshot) -> dict:
        nasdaq_chg = abs(snapshot.nasdaq_change_pct)
        vix = snapshot.vix
        base_prob = 50 + (nasdaq_chg * 10)
        if vix > 22: base_prob -= (vix - 22) * 2 
        prob = max(10, min(95, base_prob))
        status = "따라가기" if prob > 60 else "각자도생" if prob < 40 else "눈치싸움"
        return {"prob": prob, "status": status}

    def _get_diverse_posts(self, headlines: List[Headline], target_sources: List[str], max_count: int) -> List[Headline]:
        sorted_headlines = sorted(headlines, key=lambda x: getattr(x, 'score', 0) + getattr(x, 'comments', 0), reverse=True)
        grouped = {src.lower(): [] for src in target_sources}
        unmatched = []
        for h in sorted_headlines:
            matched = False
            for src in target_sources:
                if src.lower() in h.source.lower():
                    grouped[src.lower()].append(h)
                    matched = True
                    break
            if not matched: unmatched.append(h)

        per_source_cap = max(2, max_count // 2)
        source_counts  = {src.lower(): 0 for src in target_sources}
        diverse_posts  = []

        def _can_add(src_key: str) -> bool: return source_counts[src_key] < per_source_cap

        for src in target_sources:
            key = src.lower()
            if grouped[key] and len(diverse_posts) < max_count:
                diverse_posts.append(grouped[key].pop(0))
                source_counts[key] += 1

        while len(diverse_posts) < max_count:
            added_in_round = False
            for src in target_sources:
                key = src.lower()
                if grouped[key] and _can_add(key) and len(diverse_posts) < max_count:
                    diverse_posts.append(grouped[key].pop(0))
                    source_counts[key] += 1
                    added_in_round = True
            if not added_in_round: break
        return diverse_posts

    def _translate_titles(self, posts: List[Headline]) -> List[str]:
        if not posts or not self.llm_client: return [p.text for p in posts]
        block = "\n".join([f"{i+1}. {p.text}" for i, p in enumerate(posts)])
        
        translated_text = None
        for attempt in range(1, 4):
            try:
                resp = self.llm_client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[{"role": "system", "content": "Translate the following stock headlines to Korean. Return ONLY the translated list. Keep it concise."}, {"role": "user", "content": block}],
                    temperature=0.3
                )
                translated_text = resp.choices[0].message.content.strip()
                break
            except Exception as e:
                print(f"[번역 LLM] {attempt}차 시도 실패: {e}")
                if attempt < 3: time.sleep(2)
                
        if not translated_text:
            print("[번역 LLM] 3회 통신 실패 — 원문으로 반환합니다.")
            return [p.text for p in posts]
            
        translated = []
        for line in translated_text.splitlines():
            line = line.strip()
            if not line: continue
            line = re.sub(r"^\d+[\.\)]\s*", "", line)
            if line: translated.append(line)
            
        if len(translated) >= len(posts): return translated[:len(posts)]
        translated += [p.text for p in posts[len(translated):]]
        return translated

    @staticmethod
    def _normalize_url(url: str) -> str:
        if not url or not url.strip(): return None
        url = url.strip()
        if not re.match(r"https?://", url): url = "https://" + url.lstrip("/")
        return url

    def _build_link_section(self, posts: List[Headline], titles_kr: list, style: str = "") -> str:
        if not posts: return ""
        lines = []
        for h, kr in zip(posts, titles_kr):
            url = self._normalize_url(h.url)
            if url: lines.append(f"👉 <a href=\"{url}\">{kr}</a> ({h.source})")
            else: lines.append(f"👉 {kr} ({h.source})")
        return "\n\n".join(lines)

    @staticmethod
    def _to_html(text: str) -> str:
        text = text.replace("&", "&amp;")
        text = re.sub(r"\[([^\]]+)\]\((https?://[^\)]+)\)", r'<a href="\2">\1</a>', text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        return text

    def _save_data_log(self, prefix: str, content: str):
        log_dir = os.path.join(os.getcwd(), "DATA", "Log")
        os.makedirs(log_dir, exist_ok=True)
        timestamp = datetime.now(self.kst).strftime("%Y%m%d%H%M%S")
        filepath = os.path.join(log_dir, f"{timestamp}_{prefix}.txt")
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"[데이터 저장] 대본 및 번역 링크 저장 완료: {filepath}")
        except Exception as e:
            print(f"[데이터 저장 에러] {e}")

    def send_telegram_message(self, text: str):
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_DEVAGENT_ID") or os.getenv("TELEGRAM_CHAT_ID")
        if not bot_token or not chat_id: return
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {"chat_id": chat_id, "text": self._to_html(text), "parse_mode": "HTML", "disable_web_page_preview": True}
        try:
            resp = requests.post(url, json=payload)
            if resp.status_code == 200:
                print("텔레그램 브리핑 발송 완료! 🚀")
                return
            print(f"[텔레그램] 1차 발송 실패 {resp.status_code}: {resp.text[:200]}")
            payload["text"] = text[:4000]
            payload.pop("parse_mode", None)
            resp2 = requests.post(url, json=payload)
            if resp2.status_code == 200:
                print("텔레그램 브리핑 발송 완료 (플레인텍스트 폴백)! 🚀")
            else:
                print(f"[텔레그램] 2차 발송 실패 {resp2.status_code}: {resp2.text[:200]}")
        except Exception as e: print(f"[발송 에러] 텔레그램 API 통신 중단: {e}")

    def send_telegram_photo(self, image_bytes: bytes, caption: str = ""):
        """PNG/JPEG bytes를 텔레그램 sendPhoto로 전송"""
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id   = os.getenv("TELEGRAM_CHAT_DEVAGENT_ID") or os.getenv("TELEGRAM_CHAT_ID")
        if not bot_token or not chat_id:
            return
        url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
        try:
            resp = requests.post(
                url,
                data={"chat_id": chat_id, "caption": caption[:1024]},
                files={"photo": ("comic.png", image_bytes, "image/png")},
                timeout=30,
            )
            if resp.status_code == 200:
                print("텔레그램 네컷 만화 발송 완료! 🎨")
            else:
                print(f"[텔레그램 사진] 발송 실패 {resp.status_code}: {resp.text[:200]}")
        except Exception as e:
            print(f"[발송 에러] 사진 전송 실패: {e}")

    def _send_morning_comic(self, snapshot):
        """모닝 브리핑 네컷 만화 생성 및 전송"""
        if not _COMIC_AVAILABLE:
            print("[네컷 만화] Pillow 미설치 — 건너뜀 (pip install Pillow)")
            return
        try:
            nasdaq_pct = getattr(snapshot, "nasdaq_futures_pct", 0.0) or 0.0
            date_str   = datetime.now(self.kst).strftime("%Y-%m-%d")
            comic      = build_morning_forecast_comic(nasdaq_pct, date_str)
            img_bytes  = generate_4cut_image(comic)

            # 파일로도 저장
            from src.utils.output_dir import DailyOutputDir
            log_dir = DailyOutputDir.get("log")
            ts_tag = datetime.now(self.kst).strftime("%Y%m%d_%H%M%S")
            img_path = log_dir / f"{ts_tag}_morning_comic.png"
            img_path.write_bytes(img_bytes)
            print(f"[네컷 만화] 저장: {img_path}")

            caption = f"🎬 AI 트레이더 오늘의 예측 네컷\n나스닥 선물 {nasdaq_pct:+.2f}% | {date_str}"
            self.send_telegram_photo(img_bytes, caption)
        except Exception as e:
            print(f"[네컷 만화 에러] {e}")

    # ==========================================
    # 월요일 전용: 위클리 전망 (+도파민 섹션 분석 로직)
    # ==========================================
    def run_monday_briefing(self, headlines: List[Headline], snapshot):
        today_date = datetime.now(self.kst).strftime("%Y년 %m월 %d일")
        print("📅 [월요일 모드] 위클리 브리핑 생성을 시작합니다...")

        comm_posts = self._get_diverse_posts(headlines, ["Reddit", "StockTwits", "X", "Twitter"], 10)
        news_posts = self._get_diverse_posts(headlines, ["Yahoo", "Google", "CNBC", "Bloomberg", "WSJ", "MarketWatch", "Reuters"], 10)
        meme_posts = self.fetch_meme_headlines(headlines, max_count=3)

        comm_kr    = self._translate_titles(comm_posts)
        news_kr    = self._translate_titles(news_posts)
        meme_kr    = self._translate_titles(meme_posts)

        comm_links = self._build_link_section(comm_posts, comm_kr)
        news_links = self._build_link_section(news_posts, news_kr)
        meme_links = self._build_link_section(meme_posts, meme_kr)

        weekly_calendar = (
            "📅 **이번 주 핵심 관전 포인트**\n"
            "- 화요일: S&P 글로벌 PMI\n"
            "- 목요일: 미 4분기 GDP 확정치\n"
            "- 금요일: 2월 PCE 물가지수\n"
            "- 실적발표: 게임스탑(화), 핀둬둬(수), 카니발(금)"
        )

        time_str = datetime.now(self.kst).strftime("%m/%d %H:%M")
        
        def _arrow(v: float) -> str: return "▲" if v >= 0 else "▼"

        futures_fact = (
            f"📈 **현재 미 지수 선물 (한국시간 {time_str} 기준)**\n"
            f"🇺🇸 나스닥 100 선물: {_arrow(snapshot.nasdaq_futures_pct)} {snapshot.nasdaq_futures_pct:+.2f}%\n"
            f"🇺🇸 S&P 500 선물:   {_arrow(snapshot.sp500_futures_pct)} {snapshot.sp500_futures_pct:+.2f}%\n"
            f"(※ 실시간 거래 데이터 반영)"
        )

        best_meme = max(snapshot.meme_assets.items(), key=lambda x: x[1]) if snapshot.meme_assets else ("없음", 0.0)
        meme_assets_txt = ", ".join([f"{k} {v:+.2f}%" for k, v in snapshot.meme_assets.items() if v != 0])
        
        # 🚨 [핵심 개선] 밈 화제글 원문 리스트 전체를 문자열로 조립
        meme_post_texts = "\n".join([f"- {kr}" for kr in meme_kr]) if meme_kr else "주말 간 밈판은 조용했습니다."

        prompt = f"""
        당신은 주식 예능 프로그램 'AI 트레이딩 서바이벌'의 메인 작가이자 온체인/밈 주식 전문 애널리스트입니다.
        대본은 전문가가 아니라 '일반인' 대상입니다. 절대 전문 용어를 남발하거나 근거를 딱딱한 수치로 제시하지 마세요. 반드시 이해하기 쉽게 썰(Story)을 푸는 식으로 재밌게 작성해야 합니다.

        [작성 템플릿]
        📅 **{today_date} AI 트레이딩 위클리 전망**

        ---
        💡 **이번 주 시장 요약 (출근길 1분 컷)**
        (주말 사이의 분위기와 이번 주 주요 일정을 도파민 넘치는 3문장으로 요약)

        {futures_fact}

        {weekly_calendar}

        ---
        💬 **주말 미장 커뮤니티 핫 토픽**
        (주말 동안 미국 커뮤니티 화제글 [{" | ".join(comm_kr[:3])}]을 기반으로 어떤 주제가 핫했는지 1~2줄로 썰을 풀고, "관련 글들 보시죠!"라고 마무리)

        ---
        🚀 **[오늘의 도파민: 밈&하이프]**
        (투권유가 아닌 주말 시장의 광기를 관전하는 섹션입니다.)
        (팩트: 밈 자산 최대 상승 {best_meme[0]} ({best_meme[1]:+.2f}%) / 전체 변동 [{meme_assets_txt}])
        (주말 밈 화제글 원본 데이터:
        {meme_post_texts})
        (지시: 위 원본 데이터를 분석해서, 단순히 '핫하다'가 아니라 **'구체적으로 어떤 사건/이슈/인물 때문에 폭등/화제가 되었는지(촉매제, Catalyst)'**를 추론해 2줄로 찰지게 썰을 풀어주세요. 작성 후 "광기의 현장 보시죠!"라고 마무리하세요.)
        """

        llm_body = None
        for attempt in range(1, 4):
            try:
                resp = self.llm_client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[{"role": "system", "content": "You are a witty Korean financial writer."}, {"role": "user", "content": prompt}],
                    temperature=0.7,
                )
                llm_body = resp.choices[0].message.content.strip()
                break
            except Exception as e:
                print(f"[월요일 LLM] {attempt}차 시도 실패: {e}")
                if attempt < 3:
                    time.sleep(2)
        if not llm_body:
            print("[대본 에러] 월요일 대본 생성 3회 모두 실패 — 기본 지표로 폴백합니다.")
            llm_body = f"🚨 대본 AI 통신 장애가 발생했습니다.\n\n{futures_fact}\n{weekly_calendar}"
            
        final_script = f"{llm_body}\n\n{meme_links}\n\n📰 **주말 월스트리트 헤드라인 Top 10**\n\n{news_links}\n\n💬 **주말 미장 커뮤니티 핫 토픽 Top 10**\n\n{comm_links}"
        
        self._save_data_log("WeeklyBriefing", final_script)
        self.send_telegram_message(final_script)
        self._send_morning_comic(snapshot)

    # ==========================================
    # 화~토요일 전용: 데일리 팩트체크 (+도파민 섹션 분석 로직)
    # ==========================================
    def run_daily_briefing(self, headlines: List[Headline], snapshot):
        today_date = datetime.now(self.kst).strftime("%Y년 %m월 %d일")
        print("📅 [데일리 모드] 팩트체크 브리핑 생성을 시작합니다...")

        comm_posts = self._get_diverse_posts(headlines, ["Reddit", "StockTwits", "X", "Twitter"], 3)
        news_posts = self._get_diverse_posts(headlines, ["Yahoo", "Google", "CNBC", "Bloomberg", "WSJ", "MarketWatch", "Reuters"], 3)
        meme_posts = self.fetch_meme_headlines(headlines, max_count=3)
        
        comm_kr    = self._translate_titles(comm_posts)
        news_kr    = self._translate_titles(news_posts)
        meme_kr    = self._translate_titles(meme_posts)

        comm_links = self._build_link_section(comm_posts, comm_kr)
        news_links = self._build_link_section(news_posts, news_kr)
        meme_links = self._build_link_section(meme_posts, meme_kr)

        top_sector = max(snapshot.sector_scores, key=snapshot.sector_scores.get)
        kr_stocks  = KRX_SECTOR_MAP.get(top_sector, ["종목 확인 중"])
        score      = snapshot.global_index * 100
        market_temp = f"{score:.0f}점 🔥 불장" if score >= 65 else f"{score:.0f}점 😐 관망" if score >= 50 else f"{score:.0f}점 🐻 하락장"

        time_str = datetime.now(self.kst).strftime("%m/%d %H:%M")
        
        def _arrow(v: float) -> str: return "▲" if v >= 0 else "▼"

        macro_sheet = (
            f"📊 **매크로 & 센티먼트 지표 (한국시간 {time_str} 실시간)**\n"
            f"🌡 시장 온도  {market_temp}\n\n"
            f"📈 주요 지수\n"
            f"🇺🇸 나스닥   {_arrow(snapshot.nasdaq_change_pct)} {snapshot.nasdaq_change_pct:+.2f}%\n"
            f"🇺🇸 S&P500  {_arrow(snapshot.sp500_change_pct)} {snapshot.sp500_change_pct:+.2f}%\n"
            f"😱 VIX      {snapshot.vix:.2f}pt  {_arrow(snapshot.vix_change_pct)} {snapshot.vix_change_pct:+.2f}%\n\n"
            f"🪙 원자재 & 환율\n"
            f"🥇 금        {_arrow(snapshot.gold_change_pct)} {snapshot.gold_change_pct:+.2f}%  ({snapshot.gold_price:,.0f}달러/oz)\n"
            f"🛢 WTI유가  {_arrow(snapshot.oil_change_pct)} {snapshot.oil_change_pct:+.2f}%  ({snapshot.oil_price:.1f}달러/배럴)\n"
            f"💵 원달러   {snapshot.usdkrw:,.0f}원  {_arrow(snapshot.usdkrw_change_pct)} {snapshot.usdkrw_change_pct:+.2f}%\n"
        )

        yield_lines = [f"  {t} ({YIELD_ETF_LABELS.get(t, '')})  {_arrow(snapshot.yield_etf_changes.get(t, 0.0))} {snapshot.yield_etf_changes.get(t, 0.0):+.2f}%" for t in USLiveCrawler._YIELD_ETFS]
        yield_section = "💰 **밤사이 배당/인컴 ETF 동향**\n" + "\n".join(yield_lines)

        best_meme = max(snapshot.meme_assets.items(), key=lambda x: x[1]) if snapshot.meme_assets else ("없음", 0.0)
        meme_assets_txt = ", ".join([f"{k} {v:+.2f}%" for k, v in snapshot.meme_assets.items() if v != 0])
        
        # 🚨 [핵심 개선] 밈 화제글 원문 리스트 전체를 문자열로 조립
        meme_post_texts = "\n".join([f"- {kr}" for kr in meme_kr]) if meme_kr else "간밤엔 조용했습니다."

        tonight_calendar = self.get_daily_calendar()
        coupling = self._calculate_k_coupling(snapshot)

        prompt = f"""
        당신은 주식 예능 프로그램 'AI 트레이딩 서바이벌'의 메인 작가이자 온체인/밈 주식 전문 애널리스트입니다.
        대본은 전문가가 아니라 '일반인' 대상입니다. 절대 전문 용어를 남발하거나 근거를 딱딱한 수치로 제시하지 마세요. 반드시 이해하기 쉽게 썰(Story)을 푸는 식으로 재밌게 작성해야 합니다.

        [작성 템플릿]
        📅 **{today_date} AI 트레이딩 모닝 브리핑**

        ---
        💡 **출근길 1분 요약**
        (간밤 미장 분위기를 일반인이 이해하기 쉬운 비유를 섞어 3줄로 요약)

        ⏰ **오늘 밤 미장 관전 포인트**
        {tonight_calendar}

        🎯 **AI가 째려보는 오늘 국장 종목 (K-커플링: {coupling['prob']}%)**
        - 강세 테마 [{top_sector}] 연동: {', '.join(kr_stocks)}

        ---
        🔬 **딥다이브 팩트체크**
        {macro_sheet}

        ---
        {yield_section}

        ---
        💬 **미장 커뮤니티 핫 토픽 Top 3**
        (간밤 화제글 [{" | ".join(comm_kr[:3])}]을 1~2줄로 재밌게 설명하고, "관련 글들 보시죠!"라고 마무리)

        ---
        🚀 **[오늘의 도파민: 밈&하이프]**
        (투권유가 아닌 관전용입니다.)
        (팩트: 가장 핫한 밈 자산 {best_meme[0]} ({best_meme[1]:+.2f}%) / 전체 변동 [{meme_assets_txt}])
        (수집된 밈 화제글 원문 데이터:
        {meme_post_texts})
        (지시: 위 화제글 원문 데이터를 분석해서, 단순히 '오른다/핫하다'가 아니라 **구체적으로 어떤 사건/이슈/인물 때문에 폭등/화제가 되었는지(촉매제, Catalyst)**를 추론해 2줄로 찰지게 설명하세요. 작성 후 "광기의 현장 보시죠!"라고 마무리하세요.)
        """

        llm_body = None
        for attempt in range(1, 4):
            try:
                resp = self.llm_client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[{"role": "system", "content": "You are a witty Korean financial writer."}, {"role": "user", "content": prompt}],
                    temperature=0.7,
                )
                llm_body = resp.choices[0].message.content.strip()
                break
            except Exception as e:
                print(f"[데일리 LLM] {attempt}차 시도 실패: {e}")
                if attempt < 3:
                    time.sleep(2)
        if not llm_body:
            print("[대본 에러] 데일리 대본 생성 3회 모두 실패 — 기본 지표로 폴백합니다.")
            llm_body = f"🚨 대본 AI 통신 장애가 발생했습니다.\n\n{macro_sheet}\n{yield_section}"
            
        final_script = f"{llm_body}\n\n{meme_links}\n\n📰 **월스트리트 모닝 헤드라인 Top 3**\n\n{news_links}\n\n💬 **미장 커뮤니티 핫 토픽 Top 3**\n\n{comm_links}"
        
        self._save_data_log("DailyBriefing", final_script)
        self.send_telegram_message(final_script)
        self._send_morning_comic(snapshot)

    # ==========================================
    # 메인 실행 컨트롤러
    # ==========================================
    def run(self):
        now       = datetime.now(self.kst)
        is_monday = (now.weekday() == 0)

        print(f"[{now.strftime('%Y-%m-%d %H:%M:%S')}] 모닝 브리핑 생성 시작...")

        snapshot = self.us_crawler.fetch_snapshot()
        if snapshot is None:
            print(f"📢 [FACT] {now.strftime('%Y-%m-%d')} 미장 데이터가 확인되지 않습니다. (휴장)")
            sys.exit(0)

        headlines = self.fetch_clean_headlines()

        if is_monday:
            self.run_monday_briefing(headlines, snapshot) 
        else:
            self.run_daily_briefing(headlines, snapshot)

if __name__ == "__main__":
    MorningBriefingBot().run()