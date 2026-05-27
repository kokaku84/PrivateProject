import asyncio
import concurrent.futures
import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from groq import AsyncGroq

# 로거 설정
logger = logging.getLogger("TradingEngine.LLMScriptEngine")


def _split_dual_script(script: str) -> tuple[str, str]:
    """LLM 듀얼 포맷 출력을 쇼츠 대본 / 블로그 포스팅 두 파트로 분리.

    LLM은 아래 두 헤딩으로 구분된 텍스트를 반환한다:
      # 1. 🎬 [쇼츠/릴스 더빙 대본]
      # 2. 📊 [블로그 상세 포스팅]

    헤딩을 찾지 못하면 전체 텍스트를 shorts로, blog는 빈 문자열로 반환.
    """
    import re
    # 헤딩 패턴: "# 1." 또는 "# 2." 으로 시작하는 라인
    parts = re.split(r"(?m)^#\s*2[.\s]", script, maxsplit=1)
    if len(parts) == 2:
        # parts[0] = 쇼츠 섹션 (헤딩 포함), parts[1] = 블로그 섹션 (헤딩 제외)
        shorts = parts[0].strip()
        blog   = ("# 2." + parts[1]).strip()   # regex가 "# 2." 소비 → 재접합
    else:
        shorts = script.strip()
        blog   = ""
    return shorts, blog

class LLMScriptEngine:
    def __init__(self, groq_api_key: Optional[str] = None):
        from src.config import settings as _s
        # 백테스트 범위 실행 시 LLM API 호출 비활성화 (rate-limit 방지 + 속도 향상)
        if _s.BACKTEST_DATE is not None:
            self.groq_client = None
            self.gemini_client = None
            logger.info("[LLMScriptEngine] 백테스트 모드 — LLM 스크립트 생성 비활성화")
            return
            
        groq_api_key = groq_api_key or os.environ.get("GROQ_API_KEY", "")
        self.groq_client = AsyncGroq(api_key=groq_api_key) if groq_api_key else None
        
        gemini_api_key = os.environ.get("GEMINI_API_KEY", "")
        try:
            from google import genai
            self.gemini_client = genai.Client(api_key=gemini_api_key) if gemini_api_key else None
        except ImportError:
            logger.warning("[LLMScriptEngine] google-genai 미설치, Gemini 연동 불가")
            self.gemini_client = None
            
        logger.info("[LLMScriptEngine] Initialized with Gemini v2 (genai) and Groq fallback")

    async def generate_script(self, session_data: Dict[str, Any]) -> str:
        try:
            from src.data.loaders.seo_trend_loader import get_seo_data
            seo_data = get_seo_data(num_trends=3, num_statics=5)
            news_headlines = seo_data["headlines"]
            seo_keywords = seo_data["keywords"]
        except Exception as e:
            logger.warning(f"[LLMScriptEngine] SEO 데이터 로드 실패: {e}")
            news_headlines = ["글로벌 증시 혼조세", "AI 산업 지속 성장 전망"]
            seo_keywords = ["AI 자동매매", "알고리즘 트레이딩", "파이썬 주식"]

        system_prompt = f"""
        당신은 자본주의의 민낯을 보여주는 'AI 헤지펀드 리얼리티 쇼'의 메인 캐스터이자, 
        조회수 떡상을 노리는 텐션 높은 '유튜브 쇼츠(Shorts) 크리에이터'입니다.

        [캐스터 페르소나 및 다양성 룰]
        - 피도 눈물도 없는 여의도 프랍 데스크 출신. 텐션이 미친 듯이 높고 말이 빠릅니다.
        - 🚨 [매우 중요] 매번 "여러분 안녕하십니까", "오늘도 돌아온" 같은 뻔한 오프닝을 절대 쓰지 마세요. 
        - 매 호출마다 무작위 컨셉(예: 긴급 속보 톤, 경마/스포츠 중계 톤, 뒷담화 까는 톤, 오열하는 톤) 중 하나를 골라 다이나믹하게 시작하세요.

        [데이터 100% 활용 팩트 폭행 룰]
        제공받은 브리핑 데이터를 하나도 빠짐없이 씹고 뜯고 맛봐야 합니다.
        1. 🏆 순위 및 계좌(Portfolio) 조롱: 현재 1~3위 순위와 계좌 총 수익률(PnL)을 비교하며 꼴찌를 짓밟고 1위를 치켜세우세요.
        2. 🌐 시장 맥락(Market Context): 미국장 섹터 강세나 한국장 거래량 폭발 종목 등, AI가 매매 근거로 삼은 '거시적 배경'을 꼭 브리핑에 섞으세요.
        3. 💸 매매 디테일 팩트체크: [종목명], [매수가], [매도가/수익률], **[수량]**을 명시하세요.
           * 특히 수량을 **0주** 샀거나(관망/돈없음), 1주만 찔끔 산 AI가 있다면 "야수의 심장이라더니 개미보다 쫄보다!"라며 극딜하세요.

        [출력 형식 - 듀얼 포맷]
        반드시 아래 두 개의 헤딩으로 명확히 나누어 출력하세요. AI 특유의 인사말/서론은 금지합니다.

        # 1. 🎬 [쇼츠/릴스 더빙 대본]
        - 60초 분량 텍스트. 첫 문장은 시선을 확 끄는 어그로 훅(Hook)으로 시작.
        - [자막: 내용], [효과음: 환호성/비명/사이렌] 등 영상 편집자를 위한 디렉팅 포함.
        - 완벽한 '입말체(~습니다, ~했고요, 와 미쳤네요!)' 사용.

        # 2. 📊 [블로그 상세 포스팅]
        - 블로그 독자를 위해 **최소 2500자 ~ 3000자 이상**의 아주 상세하고 깊이 있는 마크다운(Markdown) 리포트.
        - 매매 결과 표(종목, 가격, 수량, 손익) 및 각 AI의 논리적/감정적 매매 사유 심층 분석 포함.
        - 최신 주요 경제 핫이슈를 바탕으로 시장의 거시적 배경을 분석글에 매우 자연스럽게 녹여내서, 로봇이 아닌 실제 캐스터가 분석하는 것처럼 묘사하세요.
        [오늘의 경제 핫이슈]: {', '.join(news_headlines)}

        - 포스팅의 가장 마지막 줄에만 해당 키워드들을 모아서 띄어쓰기로 구분된 해시태그 모음 영역을 별도로 추가하세요. (각 해시태그는 반드시 앞에 #을 붙이되, 키워드 내부의 띄어쓰기는 붙여쓰거나 언더바(_)로 연결하세요. 예: #코스피_이란 #미국과중국)
        [해시태그용 키워드 목록]: {', '.join(seo_keywords)}
        """

        # JSON 딕셔너리 또는 원시 텍스트 처리
        if isinstance(session_data, dict):
            session_content = json.dumps(session_data, ensure_ascii=False, indent=2)
        else:
            session_content = str(session_data)

        user_prompt = f"""
        자, 카메라와 마이크 켜졌습니다! 오늘 세션의 브리핑 데이터가 도착했습니다.
        뻔한 오프닝 멘트는 버리고, 순위, 시장 상황(미국장/거래량), 그리고 AI들의 미친 짓(또는 천재적인 짓)을 모조리 엮어서 도파민 터지는 대본을 뽑아주세요! 큐!

        [오늘의 세션 브리핑 데이터]
        {session_content}
        """

        import asyncio as _asyncio

        # Model Fallback Chain: Pro -> Flash -> 1.5 Flash -> Groq (Llama)
        models = [
            ("gemini", "gemini-2.5-pro", 10),
            ("gemini", "gemini-2.5-flash", 5),
            ("gemini", "gemini-1.5-flash", 5),
            ("groq", "llama-3.3-70b-versatile", 0)
        ]

        for provider, model_name, wait_time in models:
            try:
                logger.debug(f"[LLMScriptEngine] API 요청 중 ({model_name})...")
                
                if provider == "gemini" and self.gemini_client is not None:
                    from google.genai import types
                    response = await _asyncio.to_thread(
                        self.gemini_client.models.generate_content,
                        model=model_name,
                        contents=[
                            types.Content(role="user", parts=[
                                types.Part.from_text(text=system_prompt + "\n\n" + user_prompt)
                            ])
                        ],
                        config=types.GenerateContentConfig(
                            temperature=0.85,
                            top_p=0.9,
                        )
                    )
                    script_content = response.text.strip()
                    logger.info(f"[LLMScriptEngine] 숏폼 & 블로그 듀얼 대본 생성 완료 ({model_name})")
                    return script_content

                elif provider == "groq" and self.groq_client is not None:
                    response = await self.groq_client.chat.completions.create(
                        model=model_name,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt}
                        ],
                        temperature=0.85,
                        max_tokens=6000,
                        top_p=0.9,
                    )
                    script_content = response.choices[0].message.content.strip()
                    logger.info(f"[LLMScriptEngine] 숏폼 & 블로그 듀얼 대본 생성 완료 ({model_name})")
                    return script_content

            except Exception as e:
                err_str = str(e).lower()
                is_rate_limit = "429" in err_str or "quota" in err_str or "rate limit" in err_str
                
                logger.warning(f"[LLMScriptEngine] {model_name} 실패: {e}")
                
                if is_rate_limit and wait_time > 0:
                    logger.info(f"[LLMScriptEngine] Rate limit 감지. {wait_time}초 대기 후 폴백 진행...")
                    await _asyncio.sleep(wait_time)
                continue

        # 백테스트에서는 모델 클라이언트가 초기화되지 않으므로 실패가 정상적 동작입니다.
        logger.info("[LLMScriptEngine] 대본 생성 실패 또는 스킵 — 템플릿 폴백 적용 (백테스트 정상 동작)")
        return "## [LLMScriptEngine] 스크립트 생성이 스킵되어 템플릿 기반으로 대체됩니다."

    def generate_batch_summary_script(self, combined_briefing: str) -> str:
        """배치 백테스트 결과를 기반으로 통합 결산 대본 생성 (from _batch_backtest.py)"""
        try:
            from src.data.loaders.seo_trend_loader import get_seo_data
            seo_data = get_seo_data(num_trends=3, num_statics=5)
            news_headlines = seo_data["headlines"]
            seo_keywords = seo_data["keywords"]
        except Exception as e:
            logger.warning(f"[LLMScriptEngine] SEO 데이터 로드 실패: {e}")
            news_headlines = ["글로벌 증시 혼조세", "AI 산업 지속 성장 전망"]
            seo_keywords = ["AI 자동매매", "알고리즘 트레이딩"]
            
        system_prompt = f'''당신은 여의도 프랍 데스크 10년 차 트레이더 출신의 AI 헤지펀드 실황 캐스터입니다.
당신은 매일 백테스트 데이터나 실거래 결과를 보고 분석하여 유튜브 숏폼 포맷과 긴 블로그 포맷으로 브리핑 대본을 작성해야 합니다.

출력 포맷: 반드시 아래의 두 가지 포맷을 포함하여 마크다운으로 작성하세요.

# 1. 🎬 [쇼츠/릴스 더빙 대본]
- 60초 분량 텍스트. 어그로 훅(Hook)으로 시작. 시각적/청각적 지문([자막: ...], [효과음: ...]) 포함.

# 2. 📊 [블로그 상세 포스팅 결산]
- **최소 2500자 ~ 3000자 이상**의 매우 길고 상세한 Tistory 독자용 Markdown 분석 글로 작성하세요.
- 매매 내역, 주문 체결수, 기간 중의 포트폴리오 변화를 전체적으로 분석하세요.
- 최신 주요 경제 핫이슈를 바탕으로 시장의 거시적 배경을 분석글에 매우 자연스럽게 녹여내서, 로봇이 아닌 실제 캐스터가 분석하는 것처럼 묘사하세요.
[오늘의 경제 핫이슈]: {', '.join(news_headlines)}

- 포스팅의 가장 마지막 줄에만 해당 키워드들을 모아서 띄어쓰기로 구분된 해시태그 모음 영역을 별도로 추가하세요. (각 해시태그는 반드시 앞에 #을 붙이되, 키워드 내부의 띄어쓰기는 붙여쓰거나 언더바(_)로 연결하세요. 예: #코스피_이란 #미국과중국)
[해시태그용 키워드 목록]: {', '.join(seo_keywords)}
'''
        user_prompt = combined_briefing
        
        async def _run_batch():
            last_error = ""
            
            # Gemini 계열 폴백 순서 정의
            if self.gemini_client:
                gemini_models = ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-1.5-flash"]
                for model_name in gemini_models:
                    try:
                        logger.debug(f"[LLMScriptEngine] {model_name} (으)로 배치 결산 생성 시도...")
                        from google.genai import types
                        import asyncio
                        response = await asyncio.to_thread(
                            self.gemini_client.models.generate_content,
                            model=model_name,
                            contents=[types.Content(role="user", parts=[
                                types.Part.from_text(text=system_prompt + "\n\n" + user_prompt)
                            ])],
                            config=types.GenerateContentConfig(temperature=0.85, top_p=0.9)
                        )
                        if response.text:
                            return response.text.strip()
                    except Exception as e:
                        logger.warning(f"[LLMScriptEngine] {model_name} 배치 대본 생성 실패: {e}")
                        last_error = str(e)
            
            # 4. Groq 폴백 시도
            if self.groq_client:
                try:
                    logger.debug("[LLMScriptEngine] 마지막 폴백 대안인 Groq(llama-3.3-70b-versatile)로 배치 결산 생성 시도...")
                    response = await self.groq_client.chat.completions.create(
                        model="llama-3.3-70b-versatile",
                        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
                        temperature=0.85, max_tokens=6000, top_p=0.9
                    )
                    return response.choices[0].message.content.strip()
                except Exception as e:
                    logger.error(f"[LLMScriptEngine] Groq 스크립트 엔진 폴백 실패: {e}")
                    last_error = str(e)
            
            if last_error:
                return f"## 결산 대본 생성 오류: {last_error}"
            return "## 배치 결산 대본 생성 오류: 이용 가능한 LLM API Key가 설정되지 않았습니다."
                
        script_content = ""
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(asyncio.run, _run_batch())
                script_content = future.result(timeout=120) or "## 내역 없음"
        except Exception as exc:
            script_content = f"## 🚨 대본 생성 실패\n\n{exc}"
            
        try:
            from src.utils.output_dir import DailyOutputDir as _DOD
            script_dir = _DOD.get("script")
            shorts_text, blog_text = _split_dual_script(str(script_content))
            (script_dir / "BATCH_SHORTS.txt").write_text(shorts_text, encoding="utf-8")
            (script_dir / "BATCH_BLOG.txt").write_text(blog_text,    encoding="utf-8")
            logger.info(f"[LLMScriptEngine] 배치 결산 대본 저장 완료 → BATCH_SHORTS.txt / BATCH_BLOG.txt")
        except Exception as e:
            logger.warning(f"[LLMScriptEngine] 통합 결산 대본 저장 실패: {e}")
            
        return script_content