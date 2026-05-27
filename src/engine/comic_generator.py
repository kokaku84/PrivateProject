"""
네컷 만화 생성기 — AI 트레이더 일일 성과를 1200×1200 PNG로 렌더링
각 패널 600×600, 2×2 그리드 레이아웃

의존성: Pillow (pip install Pillow)
외부 에셋 불필요 — 모든 캐릭터는 PIL 도형으로 생성
"""
from __future__ import annotations

import io
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# ─── 상수 ─────────────────────────────────────────────────────────────────────
CANVAS_SIZE = (1200, 1200)
PANEL_SIZE  = (600, 600)
BORDER_W    = 6          # 패널 경계선 두께

# ─── 색상 팔레트 ──────────────────────────────────────────────────────────────
_T = dict  # type alias for readability

THEMES: dict[str, _T] = {
    "emotional": {
        "bg":      (220,  40,  40),
        "bg_dark": (160,  20,  20),
        "deco":    (255,  90,  90),
        "panel":   (255, 210, 210),
        "text":    (255, 255, 255),
        "shadow":  (120,  10,  10),
        "face":    (255, 220, 185),
        "hair":    (200,  40,  20),
        "shirt":   (200,  40,  40),
        "detail":  (255, 200,   0),
        "label":   "EmotionalAI",
        "emoji":   "🔥",
    },
    "statistical": {
        "bg":      ( 40, 100, 220),
        "bg_dark": ( 20,  60, 160),
        "deco":    ( 90, 150, 255),
        "panel":   (210, 228, 255),
        "text":    (255, 255, 255),
        "shadow":  ( 10,  40, 120),
        "face":    (255, 220, 185),
        "hair":    ( 50,  50, 100),
        "shirt":   ( 40,  90, 200),
        "detail":  (180, 220, 255),
        "label":   "StatisticalAI",
        "emoji":   "📊",
    },
    "swing": {
        "bg":      ( 25, 170,  80),
        "bg_dark": ( 10, 110,  45),
        "deco":    ( 70, 210, 120),
        "panel":   (210, 255, 225),
        "text":    (255, 255, 255),
        "shadow":  (  5,  80,  30),
        "face":    (255, 220, 185),
        "hair":    ( 40,  70,  40),
        "shirt":   ( 20, 140,  60),
        "detail":  (255, 215,   0),
        "label":   "SwingAI",
        "emoji":   "📈",
    },
    "result": {
        "bg":      ( 18,  18,  40),
        "bg_dark": (  8,   8,  20),
        "deco":    ( 40,  40,  90),
        "panel":   ( 25,  30,  60),
        "text":    (255, 255, 255),
        "shadow":  (  0,   0,   0),
        "face":    (255, 220, 185),
        "hair":    ( 80,  80, 100),
        "shirt":   ( 60,  60,  80),
        "detail":  (255, 215,   0),
        "label":   "오늘의 결과",
        "emoji":   "🏆",
    },
}

RANK_MEDAL = ["🥇", "🥈", "🥉"]
RANK_COLOR = [
    (255, 215,   0),   # 1위 골드
    (192, 192, 192),   # 2위 실버
    (180, 110,  50),   # 3위 브론즈
]
LOSER_COLOR = (100, 100, 110)


# ─── 데이터 구조 ──────────────────────────────────────────────────────────────
@dataclass
class AIComicPanel:
    """단일 AI 패널 데이터"""
    ai_name:  str             # "EmotionalAI" | "StatisticalAI" | "SwingAI"
    dialogue: str             # 말풍선 대사 (한국어 OK)
    score:    float = 50.0    # 신호 점수 0–100
    pnl_pct:  float = 0.0     # 세션 수익률 %
    mood:     str   = "NEUTRAL"
    rank:     int   = 0       # 이번 세션 랭킹 (1=최고)
    streak:   int   = 0       # +n=연승 / -n=연패
    trades:   int   = 0       # 거래 횟수


@dataclass
class ComicData:
    """4컷 전체 데이터"""
    date:          str
    session:       str                       # "MORNING" | "AFTERNOON"
    panels:        list[AIComicPanel]        # 3개 (순서: Emotional, Statistical, Swing)
    rankings:      list[tuple[str, float]]   # [(ai_name, pnl_pct)] 내림차순 정렬
    quote:         str                   = ""
    prev_rankings: list[tuple[str, float]] = field(default_factory=list)


# ─── 폰트 로더 ────────────────────────────────────────────────────────────────
_FONT_CACHE: dict[tuple, ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

_KR_FONT_PATHS = [
    r"C:\Windows\Fonts\malgunbd.ttf",   # Malgun Gothic Bold (Windows 내장 한글)
    r"C:\Windows\Fonts\malgun.ttf",     # Malgun Gothic
    r"C:\Windows\Fonts\gulim.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJKkr-Bold.otf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
]
_EN_FONT_PATHS = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibrib.ttf",
]


def _load_font(size: int, bold: bool = True, mono: bool = False) -> ImageFont.ImageFont:
    key = (size, bold, mono)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    paths = _KR_FONT_PATHS + _EN_FONT_PATHS
    for p in paths:
        if Path(p).exists():
            try:
                font = ImageFont.truetype(p, size)
                _FONT_CACHE[key] = font
                return font
            except Exception:
                continue

    font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


# ─── 유틸리티 ─────────────────────────────────────────────────────────────────
def _hex(rgb: tuple) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def _blend(c1: tuple, c2: tuple, t: float) -> tuple:
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def _draw_rounded_rect(draw: ImageDraw.ImageDraw, box: list, radius: int,
                       fill=None, outline=None, width: int = 1):
    x0, y0, x1, y1 = box
    try:
        draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)
    except AttributeError:
        draw.rectangle(box, fill=fill, outline=outline, width=width)


def _wrap_text(text: str, font, max_width: int, draw: ImageDraw.ImageDraw) -> list[str]:
    """텍스트를 max_width 픽셀 이하로 줄 나누기 (공백 우선, 없으면 강제 분할)"""
    lines = []
    words = list(text)  # 한글은 글자 단위로 처리
    # 공백으로 분리 시도
    word_list = text.split()
    if len(word_list) > 1:
        line = ""
        for word in word_list:
            test = line + (" " if line else "") + word
            try:
                w = draw.textlength(test, font=font)
            except AttributeError:
                w = draw.textsize(test, font=font)[0]
            if w <= max_width:
                line = test
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
        return lines or [text]
    # 글자 단위 분할 (한글)
    line = ""
    for ch in text:
        test = line + ch
        try:
            w = draw.textlength(test, font=font)
        except AttributeError:
            w = draw.textsize(test, font=font)[0]
        if w <= max_width:
            line = test
        else:
            if line:
                lines.append(line)
            line = ch
    if line:
        lines.append(line)
    return lines or [text]


def _text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    try:
        bb = draw.textbbox((0, 0), text, font=font)
        return bb[2] - bb[0], bb[3] - bb[1]
    except AttributeError:
        return draw.textsize(text, font=font)


def _draw_centered_text(draw: ImageDraw.ImageDraw, cx: int, cy: int,
                        text: str, font, color: tuple,
                        shadow: Optional[tuple] = None):
    w, h = _text_size(draw, text, font)
    x, y = cx - w // 2, cy - h // 2
    if shadow:
        draw.text((x + 2, y + 2), text, font=font, fill=shadow)
    draw.text((x, y), text, font=font, fill=color)


# ─── 명대사 생성 (Groq LLM) ───────────────────────────────────────────────────
def generate_quote(
    context: str,
    fallback: str = "",
    max_chars: int = 40,
) -> str:
    """
    Groq LLM으로 한 줄 명대사 생성.
    GROQ_API_KEY 미설정 또는 실패 시 fallback 반환.

    context: 트레이딩 상황 요약 문자열 (예: "EmotionalAI +3.2% 1위, 나스닥 +0.8%")
    """
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return fallback

    prompt = (
        "당신은 AI 주식 트레이딩 리얼리티쇼의 작가입니다.\n"
        f"오늘의 상황: {context}\n\n"
        f"위 상황을 바탕으로 네컷 만화 하단에 들어갈 짧고 강렬한 한국어 명대사를 "
        f"딱 한 줄({max_chars}자 이내)만 써주세요. "
        "재치 있고 도파민이 터지는 문장이어야 합니다. "
        "따옴표 없이 텍스트만 출력하세요."
    )

    for attempt in range(1, 4):
        try:
            from groq import Groq
            client = Groq(api_key=api_key)
            resp = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[
                    {"role": "system", "content": "You are a witty Korean financial writer. Reply only in Korean."},
                    {"role": "user",   "content": prompt},
                ],
                temperature=0.85,
                max_tokens=80,
            )
            raw = resp.choices[0].message.content.strip()
            # 따옴표·줄바꿈 제거, max_chars 트림
            raw = raw.replace('"', '').replace("'", '').replace("\n", " ").strip()
            return raw[:max_chars] if raw else fallback
        except Exception as e:
            if attempt < 3:
                time.sleep(1)
    return fallback


# ─── 배경 그리기 ──────────────────────────────────────────────────────────────
def _draw_panel_bg(draw: ImageDraw.ImageDraw, px: int, py: int, theme: _T):
    """600×600 패널 배경 + 장식 요소"""
    w, h = PANEL_SIZE
    x1, y1 = px + w, py + h

    # 베이스 색
    draw.rectangle([px, py, x1, y1], fill=theme["bg"])

    # 상단 어두운 헤더 영역
    draw.rectangle([px, py, x1, py + 90], fill=theme["bg_dark"])

    # 대각선 줄무늬 장식 (우하단)
    stripe = _blend(theme["bg"], (255, 255, 255), 0.07)
    for i in range(0, 240, 28):
        draw.line([(x1 - i, y1), (x1, y1 - i)], fill=stripe, width=2)

    # 좌상단 원형 장식
    deco = theme["deco"]
    draw.ellipse([px - 60, py - 60, px + 100, py + 100], fill=_blend(deco, (0, 0, 0), 0.3))
    draw.ellipse([px - 30, py - 30, px + 60, py + 60], fill=deco)

    # 우하단 원형
    draw.ellipse([x1 - 80, y1 - 80, x1 + 30, y1 + 30], fill=_blend(deco, (0, 0, 0), 0.4))

    # 패널 테두리
    draw.rectangle([px, py, x1, y1], outline=(255, 255, 255), width=BORDER_W)


# ─── 캐릭터 공통 헬퍼 ─────────────────────────────────────────────────────────
OL = (25, 25, 35)   # 아웃라인 공통 색상
OW = 5              # 아웃라인 두께


def _oe(draw, x0, y0, x1, y1, fill, ol=OL, lw=OW):
    """아웃라인 원형 (ellipse with outline)"""
    draw.ellipse([x0 - lw, y0 - lw, x1 + lw, y1 + lw], fill=ol)
    draw.ellipse([x0, y0, x1, y1], fill=fill)


def _or(draw, x0, y0, x1, y1, fill, ol=OL, lw=OW, r=10):
    """아웃라인 둥근 사각형"""
    _draw_rounded_rect(draw, [x0 - lw, y0 - lw, x1 + lw, y1 + lw], r + lw, fill=ol)
    _draw_rounded_rect(draw, [x0, y0, x1, y1], r, fill=fill)


def _op(draw, pts, fill, ol=OL, lw=OW):
    """아웃라인 폴리곤"""
    exp = []
    cx_p = sum(p[0] for p in pts) / len(pts)
    cy_p = sum(p[1] for p in pts) / len(pts)
    for px, py in pts:
        dx, dy = px - cx_p, py - cy_p
        ln = math.hypot(dx, dy) or 1
        exp.append((px + dx / ln * lw, py + dy / ln * lw))
    draw.polygon(exp, fill=ol)
    draw.polygon(pts, fill=fill)


def _cute_eye(draw, cx, cy, rx=20, ry=24,
              iris=(60, 120, 220), mode="normal"):
    """
    치비 스타일 큰 눈.
    mode: "normal" | "angry" | "sleepy" | "sparkle"
    """
    # ─ 흰자 + 아웃라인 ─
    _oe(draw, cx - rx, cy - ry, cx + rx, cy + ry, (255, 255, 255))

    if mode == "sleepy":
        # 반쯤 감긴 눈꺼풀 (위쪽 절반을 피부색으로 덮음)
        mid_y = cy - ry // 3
        draw.ellipse([cx - rx - OW, cy - ry - OW, cx + rx + OW, mid_y + OW], fill=OL)
        draw.ellipse([cx - rx, cy - ry, cx + rx, mid_y], fill=(255, 220, 185))

    # ─ 홍채 ─
    ir = int(min(rx, ry) * 0.68)
    draw.ellipse([cx - ir, cy - ir + 3, cx + ir, cy + ir + 3], fill=iris)

    # ─ 동공 ─
    pr = int(ir * 0.52)
    draw.ellipse([cx - pr, cy - pr + 3, cx + pr, cy + pr + 3], fill=(15, 15, 22))

    # ─ 하이라이트 (큰 것 + 작은 것) ─
    hw = int(rx * 0.42)
    hh = int(ry * 0.30)
    draw.ellipse([cx + rx // 6, cy - ry // 2 - 1,
                  cx + rx // 6 + hw, cy - ry // 2 - 1 + hh], fill=(255, 255, 255))
    sw = int(rx * 0.22)
    draw.ellipse([cx - rx // 2, cy + ry // 5,
                  cx - rx // 2 + sw, cy + ry // 5 + sw], fill=(255, 255, 255))

    if mode == "sparkle":
        # 눈 속 별 반짝임
        for ang in [45, 135, 225, 315]:
            rad = math.radians(ang)
            sx = int(cx + ir * 0.45 * math.cos(rad))
            sy = int(cy + ir * 0.45 * math.sin(rad))
            draw.line([(sx - 3, sy), (sx + 3, sy)], fill=(255, 255, 200), width=2)
            draw.line([(sx, sy - 3), (sx, sy + 3)], fill=(255, 255, 200), width=2)

    if mode == "angry":
        # 화난 눈꺼풀 (안쪽 방향으로 내려옴)
        draw.polygon([
            (cx - rx - OW, cy - ry - OW),
            (cx + rx + OW, cy - ry - OW),
            (cx + rx + OW, cy - ry // 2),
            (cx - rx - OW, cy),
        ], fill=OL)
        draw.polygon([
            (cx - rx, cy - ry),
            (cx + rx, cy - ry),
            (cx + rx, cy - ry // 2 + OW),
            (cx - rx, cy - OW),
        ], fill=(255, 220, 185))


def _blush(draw, cx, cy, r=18, col=(255, 150, 150)):
    """볼 홍조 (반투명 원 3겹)"""
    for scale, alpha in [(1.0, 60), (0.65, 90), (0.35, 110)]:
        sr = int(r * scale)
        # PIL RGBA 레이어 방식 대신 밝은 색으로 근사
        bc = tuple(min(255, int(c + (255 - c) * (1 - alpha / 255))) for c in col)
        draw.ellipse([cx - sr, cy - sr, cx + sr, cy + sr], fill=bc)


def _sparkle(draw, cx, cy, size=12, col=(255, 230, 80)):
    """★ 작은 별 장식"""
    pts = []
    for i in range(8):
        ang = math.radians(i * 45 - 90)
        r   = size if i % 2 == 0 else size * 0.45
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=col, outline=OL)


# ─── EmotionalAI 치비 캐릭터 ──────────────────────────────────────────────────
def _draw_emotional_ai(draw: ImageDraw.ImageDraw, cx: int, cy: int, mood: str, theme: _T):
    """
    EmotionalAI — 얼굴: 동그랗고 뺨이 양쪽으로 빵빵하게 부풀어 있음
    눈: 아랫쪽 흰자 드러난 충격 눈 / 눈썹: 굵은 V자로 분노
    입: 가로로 넓게 벌린 입 + 혀 / 미간 青筋
    """
    face  = (255, 210, 175)
    hair  = (220, 60, 20)
    shirt = (210, 40, 40)
    HY = cy - 72
    HR = 80
    BY = HY + HR + 6

    # ── 배경 불꽃 ──
    flame_data = [(-40,-28,-52,-70,-28,-48), (-10,-32,-14,-82,10,-56),
                  (32,-28,50,-68,22,-50), (-22,-30,-30,-60,-6,-44), (18,-30,28,-62,6,-46)]
    for i, f in enumerate(flame_data):
        col = (255, 140 + i * 14, 20) if i % 2 == 0 else (255, 90, 0)
        draw.polygon([(cx+f[0],HY+f[1]),(cx+f[2],HY+f[3]),(cx+f[4],HY+f[5])], fill=col)

    # ── 머리카락 (스파이크) ──
    for sx, sy in [(-50,-26),(-28,-42),(0,-48),(28,-42),(50,-26)]:
        _op(draw, [(cx+sx-18, HY+4),(cx+sx, HY+sy),(cx+sx+18, HY+4)], fill=hair)
    _oe(draw, cx-HR-12, HY-HR+14, cx-HR+20, HY+HR-8, hair)
    _oe(draw, cx+HR-20, HY-HR+14, cx+HR+12, HY+HR-8, hair)

    # ── 뺨 빵빵 (얼굴보다 먼저) ──
    cheek_col = _blend(face, (255, 130, 100), 0.25)
    _oe(draw, cx-HR-22, HY+4, cx-HR+30, HY+52, cheek_col)
    _oe(draw, cx+HR-30, HY+4, cx+HR+22, HY+52, cheek_col)

    # ── 머리 ──
    _oe(draw, cx-HR, HY-HR, cx+HR, HY+HR, face)

    # ── 귀 ──
    for ex_off in [-HR+2, HR-2]:
        _oe(draw, cx+ex_off-14, HY-14, cx+ex_off+14, HY+14, face)
        draw.ellipse([cx+ex_off-7, HY-7, cx+ex_off+7, HY+7], fill=(240,165,145))

    # ── 눈: 아랫 흰자가 드러난 충격눈 ──
    eye_y = HY - 16
    for ex in [cx-28, cx+28]:
        # 흰자 (크게, 위아래 모두 보임)
        draw.ellipse([ex-OW-24, eye_y-OW-26, ex+OW+24, eye_y+OW+26], fill=OL)
        draw.ellipse([ex-24, eye_y-26, ex+24, eye_y+26], fill=(255,255,255))
        # 홍채 (위로 치우침 — 아랫 흰자 노출)
        draw.ellipse([ex-15, eye_y-22, ex+15, eye_y+8], fill=(200,45,20))
        # 동공
        draw.ellipse([ex-8, eye_y-18, ex+8, eye_y+2], fill=(12,4,4))
        # 반짝임
        draw.ellipse([ex+3, eye_y-18, ex+12, eye_y-9], fill=(255,255,255))
        draw.ellipse([ex-11, eye_y-6, ex-5, eye_y], fill=(255,255,255))
        # 아랫 흰자 (공포/충격 라인)
        draw.arc([ex-24, eye_y+2, ex+24, eye_y+30], start=0, end=180, fill=OL, width=3)

    # ── 눈썹: 굵고 두꺼운 V자 (안쪽이 아래로) ──
    brow_col = (130, 18, 5)
    draw.polygon([(cx-54, eye_y-50), (cx-12, eye_y-28),
                  (cx-12, eye_y-38), (cx-54, eye_y-60)], fill=OL)
    draw.polygon([(cx-52, eye_y-48), (cx-14, eye_y-30),
                  (cx-14, eye_y-38), (cx-52, eye_y-56)], fill=brow_col)
    draw.polygon([(cx+12, eye_y-28), (cx+54, eye_y-50),
                  (cx+54, eye_y-60), (cx+12, eye_y-38)], fill=OL)
    draw.polygon([(cx+14, eye_y-30), (cx+52, eye_y-48),
                  (cx+52, eye_y-56), (cx+14, eye_y-38)], fill=brow_col)

    # ── 코 (작은 콧구멍 두 개) ──
    draw.ellipse([cx-10, HY+8, cx-3, HY+16], fill=(210,150,125))
    draw.ellipse([cx+3,  HY+8, cx+10, HY+16], fill=(210,150,125))

    # ── 입: 가로로 넓은 O + 이빨 + 혀 ──
    mouth_y = HY + 34
    draw.ellipse([cx-OW-36, mouth_y-OW-4, cx+OW+36, mouth_y+OW+32], fill=OL)
    draw.ellipse([cx-36, mouth_y-4, cx+36, mouth_y+32], fill=(150,18,18))
    draw.ellipse([cx-30, mouth_y, cx+30, mouth_y+28], fill=(70,5,5))
    # 이빨
    for tx in [cx-22, cx-11, cx, cx+11, cx+22]:
        draw.rectangle([tx-5, mouth_y, tx+5, mouth_y+14], fill=(255,255,255))
    # 혀
    draw.ellipse([cx-18, mouth_y+14, cx+18, mouth_y+30], fill=(210,70,90))
    draw.line([(cx, mouth_y+14), (cx, mouth_y+30)], fill=(180,50,70), width=3)

    # ── 홍조 ──
    _blush(draw, cx-HR+16, HY+30, r=20, col=(255,120,100))
    _blush(draw, cx+HR-16, HY+30, r=20, col=(255,120,100))

    # ── 미간 青筋 (분노 핏줄) ──
    vx, vy = cx - 8, HY - HR + 28
    draw.line([(vx,vy),(vx+8,vy-8)], fill=(200,40,40), width=3)
    draw.line([(vx+8,vy-8),(vx+16,vy)], fill=(200,40,40), width=3)
    draw.line([(vx+8,vy-8),(vx+8,vy-18)], fill=(200,40,40), width=3)

    # ── 몸통 ──
    _or(draw, cx-48, BY, cx+48, BY+85, shirt, r=12)
    draw.polygon([(cx-48,BY),(cx-16,BY),(cx,BY+28),(cx-48,BY+45)],
                 fill=_blend(shirt,(0,0,0),0.40))
    draw.polygon([(cx+48,BY),(cx+16,BY),(cx,BY+28),(cx+48,BY+45)],
                 fill=_blend(shirt,(0,0,0),0.40))
    _op(draw, [(cx,BY+2),(cx-9,BY+32),(cx,BY+80),(cx+9,BY+32)], fill=(255,200,0))
    draw.ellipse([cx-14, BY-2, cx+14, BY+28], fill=(255,255,255))

    # ── 팔 ──
    _op(draw, [(cx-48,BY+14),(cx-48,BY+42),(cx-88,BY-14),(cx-72,BY-22)], fill=shirt)
    _oe(draw, cx-98, BY-32, cx-66, BY, face)
    _op(draw, [(cx+48,BY+14),(cx+48,BY+42),(cx+88,BY-14),(cx+72,BY-22)], fill=shirt)
    _oe(draw, cx+66, BY-32, cx+98, BY, face)

    # ── 다리 ──
    for lx in [cx-22, cx+22]:
        _or(draw, lx-16, BY+85, lx+16, BY+128, _blend(shirt,(0,0,0),0.5), r=8)
    for lx in [cx-22, cx+22]:
        _oe(draw, lx-20, BY+118, lx+20, BY+140, (35,35,35))

    _sparkle(draw, cx-HR-10, HY-HR-5, size=11, col=(255,210,30))
    _sparkle(draw, cx+HR+8, HY-HR+4, size=8, col=(255,180,20))


# ─── StatisticalAI 치비 캐릭터 ────────────────────────────────────────────────
def _draw_statistical_ai(draw: ImageDraw.ImageDraw, cx: int, cy: int, mood: str, theme: _T):
    """
    StatisticalAI — 얼굴: 세로로 긴 달걀형 (다른 둘보다 좁고 길쭉)
    눈: 금테 둥근 안경이 얼굴 절반 차지 — 눈 자체는 작고 정밀
    코: 뾰족하게 솟은 콧등 / 입: 작게 오므린 O자
    """
    face  = (255, 218, 180)
    hair  = (45, 45, 100)
    shirt = (40, 90, 210)
    HY = cy - 72
    HRX = 64       # 가로 반지름 (좁음)
    HRY = 82       # 세로 반지름 (길쭉)
    HR  = HRX
    BY  = HY + HRY + 4

    # ── 머리카락 ──
    _oe(draw, cx-HRX-6, HY-HRY+6, cx+HRX+6, HY+12, hair)
    for bx, by2, br in [(-26,-HRY+2,24),(-7,-HRY-6,20),(8,-HRY-6,20),(26,-HRY+2,20)]:
        _oe(draw, cx+bx-br, HY+by2-8, cx+bx+br, HY+by2+24, hair)
    _oe(draw, cx-HRX-4, HY-22, cx-HRX+16, HY+28, hair)
    _oe(draw, cx+HRX-16, HY-22, cx+HRX+4, HY+28, hair)

    # ── 달걀형 머리 ──
    draw.ellipse([cx-HRX-OW, HY-HRY-OW, cx+HRX+OW, HY+HRY+OW], fill=OL)
    draw.ellipse([cx-HRX, HY-HRY, cx+HRX, HY+HRY], fill=face)

    # ── 귀 ──
    for ex_off in [-HRX+2, HRX-2]:
        _oe(draw, cx+ex_off-12, HY-12, cx+ex_off+12, HY+12, face)
        draw.ellipse([cx+ex_off-6, HY-6, cx+ex_off+6, HY+6], fill=(240,168,148))

    # ── 눈 (작고 정밀, 안경 뒤에 숨음) ──
    eye_y = HY - 10
    for ex in [cx-24, cx+24]:
        draw.ellipse([ex-OW-13, eye_y-OW-15, ex+OW+13, eye_y+OW+15], fill=OL)
        draw.ellipse([ex-13, eye_y-15, ex+13, eye_y+15], fill=(255,255,255))
        draw.ellipse([ex-8,  eye_y-10, ex+8,  eye_y+10], fill=(30,55,185))
        draw.ellipse([ex-4,  eye_y-6,  ex+4,  eye_y+6],  fill=(10,10,18))
        draw.ellipse([ex+2,  eye_y-9,  ex+7,  eye_y-5],  fill=(255,255,255))

    # ── 금테 안경 (얼굴 절반 차지, 두꺼운 프레임) ──
    eye_y = HY - 10
    gc    = (175, 138, 30)   # 골드 색상
    gr    = 26               # 렌즈 반지름
    for gx in [cx-24, cx+24]:
        # 두꺼운 골드 테두리
        draw.ellipse([gx-gr-6, eye_y-gr-6, gx+gr+6, eye_y+gr+6], fill=gc)
        # 렌즈 (옅은 청색 틴트)
        draw.ellipse([gx-gr, eye_y-gr, gx+gr, eye_y+gr], fill=(210,228,255))
        # 안쪽 얇은 금 테
        draw.ellipse([gx-gr+2, eye_y-gr+2, gx+gr-2, eye_y+gr-2], outline=gc, width=2)
        # 렌즈 빛 반사
        draw.ellipse([gx-gr+6, eye_y-gr+6, gx-gr+18, eye_y-gr+14], fill=(240,245,255))
    # 코 다리
    draw.line([(cx-4, eye_y+2), (cx+4, eye_y+2)], fill=gc, width=5)
    # 안경 다리
    draw.line([(cx-50, eye_y-2), (cx-68, eye_y+14)], fill=gc, width=4)
    draw.line([(cx+50, eye_y-2), (cx+68, eye_y+14)], fill=gc, width=4)

    # ── 눈썹 (안경 위, 얇고 수평) ──
    brow_y = eye_y - gr - 10
    for bx0, bx1 in [(cx-44, cx-10), (cx+10, cx+44)]:
        draw.line([(bx0, brow_y), (bx1, brow_y)], fill=hair, width=4)

    # ── 코 (뾰족하게 솟은 콧등) ──
    nose_top = HY + 18
    draw.polygon([(cx-3, nose_top), (cx+3, nose_top), (cx, nose_top+22)],
                 fill=_blend(face, (190,138,110), 0.38))
    draw.line([(cx-3, nose_top), (cx, nose_top+22)], fill=_blend(face,(180,120,100),0.4), width=2)
    draw.line([(cx+3, nose_top), (cx, nose_top+22)], fill=_blend(face,(180,120,100),0.4), width=2)

    # ── 입 (작게 오므린 동그란 O) ──
    mouth_cx, mouth_cy = cx + 4, HY + 52
    draw.ellipse([mouth_cx-OW-10, mouth_cy-OW-9, mouth_cx+OW+10, mouth_cy+OW+9], fill=OL)
    draw.ellipse([mouth_cx-10, mouth_cy-9, mouth_cx+10, mouth_cy+9], fill=(175,90,90))
    draw.ellipse([mouth_cx-6,  mouth_cy-5, mouth_cx+6,  mouth_cy+5], fill=(90,25,25))

    # ── 몸통 ──
    _or(draw, cx-46, BY, cx+46, BY+85, shirt, r=12)
    draw.polygon([(cx-46,BY),(cx-14,BY),(cx,BY+26),(cx-46,BY+42)],
                 fill=_blend(shirt,(0,0,0),0.30))
    draw.polygon([(cx+46,BY),(cx+14,BY),(cx,BY+26),(cx+46,BY+42)],
                 fill=_blend(shirt,(0,0,0),0.30))
    _op(draw, [(cx,BY+2),(cx-8,BY+28),(cx,BY+72),(cx+8,BY+28)], fill=(190,215,255))
    draw.ellipse([cx-12, BY-2, cx+12, BY+26], fill=(245,245,255))

    # ── 태블릿 ──
    tab_x, tab_y = cx+58, BY+10
    _or(draw, tab_x, tab_y, tab_x+42, tab_y+56, (28,28,48), r=6)
    draw.rectangle([tab_x+4, tab_y+4, tab_x+38, tab_y+52], fill=(178,210,255))
    pts_g = [(tab_x+8,tab_y+44),(tab_x+16,tab_y+32),(tab_x+24,tab_y+38),(tab_x+34,tab_y+18)]
    draw.line(pts_g, fill=(55,115,255), width=3)
    for gp in pts_g:
        draw.ellipse([gp[0]-3,gp[1]-3,gp[0]+3,gp[1]+3], fill=(95,175,255))

    # ── 팔 ──
    _op(draw, [(cx-46,BY+12),(cx-46,BY+40),(cx-76,BY+64),(cx-60,BY+68)], fill=shirt)
    _oe(draw, cx-86, BY+58, cx-56, BY+80, face)
    _op(draw, [(cx+46,BY+12),(cx+46,BY+36),(cx+58,BY+28),(cx+62,BY+10)], fill=shirt)
    _oe(draw, cx+52, BY+4, cx+74, BY+28, face)

    # ── 다리 ──
    for lx in [cx-20, cx+20]:
        _or(draw, lx-15, BY+85, lx+15, BY+126, _blend(shirt,(0,0,0),0.45), r=8)
    for lx in [cx-20, cx+20]:
        _oe(draw, lx-18, BY+116, lx+18, BY+138, (22,22,48))

    # ── HUD 데이터 ──
    hud = _load_font(13)
    for i, (txt, col) in enumerate([("σ=1.2",(128,188,255)),("99.7%",(178,228,255)),("BUY▲",(78,218,118))]):
        hx = cx-HR-46
        hy = HY-HRY+8 + i*26
        _draw_rounded_rect(draw, [hx, hy, hx+52, hy+20], radius=4,
                           fill=(18,28,68), outline=(75,118,198), width=1)
        draw.text((hx+4, hy+2), txt, font=hud, fill=col)


# ─── SwingAI 치비 캐릭터 ──────────────────────────────────────────────────────
def _draw_swing_ai(draw: ImageDraw.ImageDraw, cx: int, cy: int, mood: str, theme: _T):
    """
    SwingAI — 얼굴: 아래로 살짝 각진 턱선 (다각형 하턱)
    눈: 다른 캐릭터와 완전히 다른 날카로운 아몬드형 폴리곤 눈
    눈썹: 비대칭 — 오른쪽이 더 높게 치켜올림 (쿨한 표정)
    입: 왼쪽은 평평, 오른쪽만 올라가는 비대칭 스머크
    코: 콧등 라인 선으로 표현
    """
    face  = (252, 215, 178)
    hair  = (28, 55, 32)
    shirt = (18, 135, 62)
    HY = cy - 72
    HR = 78
    BY = HY + HR + 6

    # ── 캔들차트 (배경 좌측) ──
    chart_ox, chart_oy = cx-HR-52, HY-30
    for bx_off, lo, op_, cl in [(0,30,48,55),(18,52,60,68),(36,58,46,64),(54,44,62,70),(72,60,50,74)]:
        bx = chart_ox + bx_off
        col = (55,195,95) if cl > op_ else (195,65,65)
        draw.line([(bx+4, chart_oy-lo),(bx+4, chart_oy)], fill=(150,150,150), width=2)
        draw.rectangle([bx, chart_oy-cl, bx+8, chart_oy-op_], fill=col)

    # ── 머리카락 (슬릭백) ──
    _oe(draw, cx-HR-6, HY-HR+10, cx+HR+6, HY-10, _blend(hair,(0,0,0),0.08))
    for ox, oy in [(-24,-HR+2),(0,-HR-4),(24,-HR+2)]:
        _oe(draw, cx+ox-10, HY+oy-6, cx+ox+10, HY+oy+28, hair)
    _oe(draw, cx-HR-4, HY-22, cx-HR+16, HY+28, hair)
    _oe(draw, cx+HR-16, HY-22, cx+HR+4, HY+28, hair)

    # ── 머리 (원형 베이스 + 각진 턱 다각형) ──
    _oe(draw, cx-HR, HY-HR, cx+HR, HY+HR, face)
    # 각진 하턱 오버레이
    jaw_pts = [(cx-HR+10, HY+HR//3), (cx+HR-10, HY+HR//3),
               (cx+HR-26, HY+HR+2), (cx-HR+26, HY+HR+2)]
    draw.polygon(jaw_pts, fill=face)
    # 턱선 라인 (각도 살짝 강조)
    draw.line([(cx-HR+10, HY+HR//3+2), (cx-HR+26, HY+HR+2)], fill=OL, width=3)
    draw.line([(cx+HR-10, HY+HR//3+2), (cx+HR-26, HY+HR+2)], fill=OL, width=3)

    # ── 귀 ──
    for ex_off in [-HR+4, HR-4]:
        _oe(draw, cx+ex_off-13, HY-14, cx+ex_off+13, HY+14, face)
        draw.ellipse([cx+ex_off-6, HY-6, cx+ex_off+6, HY+6], fill=(238,165,142))

    # ── 눈: 날카로운 아몬드형 폴리곤 (핵심 차별점!) ──
    eye_y = HY - 14
    for ex in [cx-28, cx+28]:
        # 아몬드 외곽 (얇고 길쭉한 고양이눈)
        almond_ol = [(ex-24,eye_y+1),(ex-8,eye_y-15),(ex+10,eye_y-15),
                     (ex+24,eye_y+3),(ex+8,eye_y+13),(ex-8,eye_y+13)]
        draw.polygon(almond_ol, fill=OL)
        # 흰자
        almond_wh = [(ex-22,eye_y+1),(ex-7,eye_y-12),(ex+9,eye_y-12),
                     (ex+22,eye_y+3),(ex+7,eye_y+11),(ex-7,eye_y+11)]
        draw.polygon(almond_wh, fill=(255,255,255))
        # 홍채 (초록)
        draw.ellipse([ex-11, eye_y-10, ex+11, eye_y+10], fill=(28,148,62))
        draw.ellipse([ex-6,  eye_y-5,  ex+6,  eye_y+5],  fill=(8,10,10))
        draw.ellipse([ex+2,  eye_y-8,  ex+8,  eye_y-3],  fill=(255,255,255))
        # 눈꺼풀 (위 60% 덮어 반 감긴 효과)
        lid_pts = [(ex-22,eye_y+1),(ex-7,eye_y-12),(ex+9,eye_y-12),
                   (ex+22,eye_y+3),(ex+10,eye_y-2),(ex-8,eye_y-2)]
        draw.polygon(lid_pts, fill=face)
        # 눈꺼풀 라인
        draw.line([(ex-22,eye_y+1),(ex-7,eye_y-12),(ex+9,eye_y-12),(ex+22,eye_y+3)],
                  fill=OL, width=3)

    # ── 눈썹: 비대칭 — 오른쪽이 더 높음 ──
    # 왼쪽 눈썹 (보통 아치)
    draw.arc([cx-52, eye_y-46, cx-14, eye_y-22], start=210, end=340, fill=hair, width=5)
    # 오른쪽 눈썹 (6px 더 높음 — 치켜올림)
    draw.arc([cx+14, eye_y-60, cx+54, eye_y-30], start=210, end=330, fill=hair, width=5)

    # ── 코 (콧등 선으로만 표현) ──
    draw.line([(cx-4, HY-4), (cx-8, HY+22)], fill=_blend(face,(170,120,100),0.36), width=3)
    draw.line([(cx+4, HY-4), (cx+8, HY+22)], fill=_blend(face,(170,120,100),0.36), width=3)
    draw.arc([cx-10, HY+16, cx+10, HY+28], start=0, end=180, fill=_blend(face,(170,120,100),0.36), width=2)

    # ── 입: 비대칭 스머크 (왼쪽 평평 + 오른쪽만 올라감) ──
    # 왼쪽 (수평)
    draw.line([(cx-22, HY+42),(cx+2, HY+42)], fill=OL, width=4)
    draw.line([(cx-20, HY+40),(cx+2, HY+40)], fill=(105,50,40), width=3)
    # 오른쪽 (올라감)
    draw.arc([cx-4, HY+26, cx+28, HY+46], start=300, end=10, fill=OL, width=4)
    draw.arc([cx-2, HY+28, cx+26, HY+44], start=302, end=8, fill=(105,50,40), width=3)
    # 오른쪽 보조개
    draw.ellipse([cx+22, HY+34, cx+30, HY+42], fill=_blend(face,(195,148,125),0.25))

    # ── 몸통 ──
    _or(draw, cx-46, BY, cx+46, BY+85, shirt, r=12)
    draw.polygon([(cx-46,BY),(cx-14,BY),(cx,BY+26),(cx-46,BY+42)],
                 fill=_blend(shirt,(0,0,0),0.32))
    draw.polygon([(cx+46,BY),(cx+14,BY),(cx,BY+26),(cx+46,BY+42)],
                 fill=_blend(shirt,(0,0,0),0.32))
    _op(draw, [(cx,BY+2),(cx-8,BY+28),(cx,BY+74),(cx+8,BY+28)], fill=(175,238,195))
    draw.ellipse([cx-12, BY-2, cx+12, BY+26], fill=(238,255,242))

    # ── 팔짱 ──
    _op(draw, [(cx-46,BY+18),(cx+46,BY+18),(cx+46,BY+44),(cx-46,BY+44)],
        fill=_blend(shirt,face,0.35))
    _op(draw, [(cx-46,BY+14),(cx-46,BY+46),(cx-80,BY+36),(cx-68,BY+14)], fill=shirt)
    _oe(draw, cx-90, BY+28, cx-62, BY+52, face)
    _op(draw, [(cx+46,BY+14),(cx+46,BY+46),(cx+80,BY+36),(cx+68,BY+14)], fill=shirt)
    _oe(draw, cx+62, BY+28, cx+90, BY+52, face)

    # ── 다리 ──
    for lx in [cx-20, cx+20]:
        _or(draw, lx-15, BY+85, lx+15, BY+126, _blend(shirt,(0,0,0),0.42), r=8)
    for lx in [cx-20, cx+20]:
        _oe(draw, lx-18, BY+116, lx+18, BY+138, (15,33,18))

    # ── 추세선 장식 ──
    trend_pts = [(cx+HR+8,HY+30),(cx+HR+28,HY+5),(cx+HR+48,HY-10),(cx+HR+68,HY-30)]
    draw.line(trend_pts, fill=(75,235,125), width=3)
    for tp in trend_pts:
        draw.ellipse([tp[0]-4,tp[1]-4,tp[0]+4,tp[1]+4], fill=(115,252,155))


def _draw_character(draw: ImageDraw.ImageDraw, cx: int, cy: int,
                    ai_name: str, mood: str, theme: _T):
    """AI 이름에 따라 해당 캐릭터 그리기"""
    name_lower = ai_name.lower()
    if "emotional" in name_lower:
        _draw_emotional_ai(draw, cx, cy, mood, theme)
    elif "statistical" in name_lower:
        _draw_statistical_ai(draw, cx, cy, mood, theme)
    elif "swing" in name_lower:
        _draw_swing_ai(draw, cx, cy, mood, theme)


# ─── 말풍선 ────────────────────────────────────────────────────────────────────
def _draw_speech_bubble(draw: ImageDraw.ImageDraw, px: int, py: int,
                        dialogue: str, theme: _T):
    """패널 하단 말풍선 영역 (py=패널 내 y 시작)"""
    margin = 22
    bx0, by0 = px + margin, py
    bx1, by1 = px + PANEL_SIZE[0] - margin, py + 90

    # 말풍선 배경
    _draw_rounded_rect(draw, [bx0, by0, bx1, by1], radius=14,
                       fill=(255, 255, 255), outline=theme["bg_dark"], width=3)

    # 말풍선 꼬리
    tip_x = px + 90
    draw.polygon([(tip_x - 12, by0), (tip_x + 12, by0), (tip_x, by0 - 20)],
                 fill=(255, 255, 255))
    draw.line([(tip_x - 12, by0), (tip_x, by0 - 20)], fill=theme["bg_dark"], width=3)
    draw.line([(tip_x + 12, by0), (tip_x, by0 - 20)], fill=theme["bg_dark"], width=3)

    # 텍스트 (줄 나누기)
    font_sm  = _load_font(17)
    max_w    = (bx1 - bx0) - 20
    lines    = _wrap_text(dialogue, font_sm, max_w, draw)[:3]  # 최대 3줄
    line_h   = 22
    total_h  = len(lines) * line_h
    y_start  = (by0 + by1) // 2 - total_h // 2

    for i, ln in enumerate(lines):
        lw, lh = _text_size(draw, ln, font_sm)
        x = bx0 + (bx1 - bx0 - lw) // 2
        draw.text((x, y_start + i * line_h), ln, font=font_sm, fill=(30, 30, 30))


# ─── 스탯 바 ──────────────────────────────────────────────────────────────────
def _draw_stats_bar(draw: ImageDraw.ImageDraw, px: int, py: int,
                    panel: AIComicPanel, theme: _T):
    """패널 최하단 스탯 바"""
    bx0, bx1 = px + 10, px + PANEL_SIZE[0] - 10
    _draw_rounded_rect(draw, [bx0, py, bx1, py + 42], radius=8,
                       fill=theme["bg_dark"], outline=theme["detail"], width=2)

    font = _load_font(15)

    # 수익률
    sign    = "+" if panel.pnl_pct >= 0 else ""
    pnl_str = f"{sign}{panel.pnl_pct:.2f}%"
    pnl_col = (80, 255, 120) if panel.pnl_pct >= 0 else (255, 100, 100)

    # 스코어 바
    score_w = int((bx1 - bx0 - 130) * panel.score / 100)
    draw.rectangle([bx0 + 10, py + 10, bx0 + 10 + score_w, py + 32],
                   fill=theme["detail"])
    draw.rectangle([bx0 + 10 + score_w, py + 10, bx0 + 10 + (bx1 - bx0 - 130), py + 32],
                   fill=_blend(theme["bg_dark"], (255, 255, 255), 0.1))

    score_str = f"Score {panel.score:.0f}"
    draw.text((bx0 + 14, py + 12), score_str, font=font, fill=(255, 255, 255))

    # 수익률 + 연승
    streak_str = ""
    if panel.streak > 1:
        streak_str = f" 🔥{panel.streak}연승"
    elif panel.streak < -1:
        streak_str = f" 💀{abs(panel.streak)}연패"
    right_txt = pnl_str + streak_str
    rw, _ = _text_size(draw, right_txt, font)
    draw.text((bx1 - rw - 10, py + 12), right_txt, font=font, fill=pnl_col)


# ─── 단일 AI 패널 ─────────────────────────────────────────────────────────────
def _draw_ai_panel(draw: ImageDraw.ImageDraw, panel_x: int, panel_y: int,
                   panel: AIComicPanel, theme_key: str):
    """600×600 AI 패널 완성"""
    theme = THEMES[theme_key]
    pw, ph = PANEL_SIZE

    # 배경
    _draw_panel_bg(draw, panel_x, panel_y, theme)

    # ── 헤더 (패널 상단 90px) ──
    font_lg  = _load_font(26)
    font_sm  = _load_font(16)
    header_y = panel_y + 18

    # AI 이름
    _draw_centered_text(draw, panel_x + pw // 2, header_y + 16,
                        theme["label"], font_lg, theme["text"],
                        shadow=theme["shadow"])

    # 랭킹 (있으면)
    if 1 <= panel.rank <= 3:
        medal = RANK_MEDAL[panel.rank - 1]
        draw.text((panel_x + pw - 55, header_y + 4), medal, font=_load_font(28), fill=(255, 255, 255))

    # 무드 태그
    mood_map = {"AGGRESSIVE": "😡", "CONFIDENT": "😏", "NEUTRAL": "😐", "FEARFUL": "😨"}
    mood_emoji = mood_map.get(panel.mood, "😐")
    draw.text((panel_x + 10, header_y + 4), mood_emoji, font=_load_font(26), fill=(255, 255, 255))

    # ── 캐릭터 (패널 중앙 영역 90–400px) ──
    char_cx = panel_x + pw // 2
    char_cy = panel_y + 270
    _draw_character(draw, char_cx, char_cy, panel.ai_name, panel.mood, theme)

    # ── 말풍선 (400–500px) ──
    bubble_y = panel_y + 405
    _draw_speech_bubble(draw, panel_x, bubble_y, panel.dialogue, theme)

    # ── 스탯 바 (최하단) ──
    stats_y = panel_y + ph - 50
    _draw_stats_bar(draw, panel_x, stats_y, panel, theme)


# ─── 결과 패널 ────────────────────────────────────────────────────────────────
def _draw_result_panel(draw: ImageDraw.ImageDraw, px: int, py: int,
                       comic: ComicData):
    """600×600 결과/랭킹 패널"""
    theme = THEMES["result"]
    pw, ph = PANEL_SIZE

    _draw_panel_bg(draw, px, py, theme)

    # 헤더
    font_lg  = _load_font(28)
    font_md  = _load_font(22)
    font_sm  = _load_font(17)
    font_xs  = _load_font(14)

    _draw_centered_text(draw, px + pw // 2, py + 46,
                        "오늘의 결과 🏆", font_lg, theme["text"], shadow=(0, 0, 0))

    # 날짜 + 세션
    session_kr = "오전장" if comic.session == "MORNING" else "오후장"
    sub_txt = f"{comic.date} {session_kr}"
    _draw_centered_text(draw, px + pw // 2, py + 80, sub_txt, font_xs, (180, 180, 220))

    # ── 포디움 (순위 시각화) ──
    podium_top = py + 100
    col_w      = pw // 3   # 200px 씩

    heights = [160, 120, 90]   # 1·2·3등 포디움 높이
    for rank_idx, (ai_name, pnl) in enumerate(comic.rankings[:3]):
        col_cx = px + col_w * rank_idx + col_w // 2
        bar_h  = heights[rank_idx]
        bar_y  = podium_top + 170 - bar_h
        color  = RANK_COLOR[rank_idx]

        # 포디움 기둥
        _draw_rounded_rect(draw, [col_cx - 60, bar_y, col_cx + 60, podium_top + 170],
                           radius=8, fill=color,
                           outline=_blend(color, (0, 0, 0), 0.35), width=3)

        # 등수
        rank_txt = ["1", "2", "3"][rank_idx]
        _draw_centered_text(draw, col_cx, bar_y + 24, rank_txt,
                            _load_font(32), theme["bg_dark"])

        # AI 이름 (짧게)
        short = ai_name.replace("AI", "")
        _draw_centered_text(draw, col_cx, podium_top + 188, short, font_xs,
                            color, shadow=(0, 0, 0))

        # 수익률
        sign = "+" if pnl >= 0 else ""
        pnl_txt = f"{sign}{pnl:.2f}%"
        pnl_col = (80, 255, 120) if pnl >= 0 else (255, 100, 100)
        _draw_centered_text(draw, col_cx, podium_top + 210, pnl_txt, font_sm, pnl_col)

        # 승자/패자 미니 캐릭터 얼굴
        face_y = bar_y - 44
        fcolor = theme["face"]
        if rank_idx == 0:   # 1등: 웃음
            draw.ellipse([col_cx - 24, face_y - 24, col_cx + 24, face_y + 24], fill=fcolor)
            draw.arc([col_cx - 14, face_y + 2, col_cx + 14, face_y + 20], 0, 180, fill=(80, 40, 40), width=3)
            # 왕관
            draw.polygon([(col_cx - 20, face_y - 28), (col_cx - 10, face_y - 42),
                           (col_cx, face_y - 34), (col_cx + 10, face_y - 42),
                           (col_cx + 20, face_y - 28)], fill=(255, 215, 0))
        elif rank_idx == 2:  # 3등: 울상
            draw.ellipse([col_cx - 20, face_y - 20, col_cx + 20, face_y + 20], fill=fcolor)
            draw.arc([col_cx - 12, face_y + 4, col_cx + 12, face_y + 18], 180, 360, fill=(80, 40, 40), width=3)
        else:                # 2등: 무표정
            draw.ellipse([col_cx - 22, face_y - 22, col_cx + 22, face_y + 22], fill=fcolor)
            draw.line([(col_cx - 10, face_y + 8), (col_cx + 10, face_y + 8)], fill=(80, 40, 40), width=3)

    # ── 어제 vs 오늘 비교 ──
    if comic.prev_rankings:
        sep_y = podium_top + 240
        draw.line([(px + 20, sep_y), (px + pw - 20, sep_y)],
                  fill=(80, 80, 120), width=2)
        _draw_centered_text(draw, px + pw // 2, sep_y + 20,
                            "어제 vs 오늘", font_xs, (160, 160, 200))

        prev_map = {n: p for n, p in comic.prev_rankings}
        y_cmp = sep_y + 38
        for ai_name, pnl in comic.rankings[:3]:
            prev = prev_map.get(ai_name)
            if prev is None:
                continue
            diff = pnl - prev
            arrow = "▲" if diff >= 0 else "▼"
            col   = (80, 255, 120) if diff >= 0 else (255, 100, 100)
            short = ai_name.replace("AI", "")
            txt   = f"{short}: {arrow}{abs(diff):.2f}%"
            _draw_centered_text(draw, px + pw // 2, y_cmp, txt, font_xs, col)
            y_cmp += 22

    # ── 오늘의 명대사 ──
    if comic.quote:
        q_y = py + ph - 80
        draw.line([(px + 18, q_y - 8), (px + pw - 18, q_y - 8)],
                  fill=(80, 80, 120), width=1)
        qlines = _wrap_text(f'"{comic.quote}"', font_xs, pw - 40, draw)[:2]
        for i, ql in enumerate(qlines):
            qw, _ = _text_size(draw, ql, font_xs)
            draw.text((px + (pw - qw) // 2, q_y + i * 20),
                      ql, font=font_xs, fill=(200, 200, 240))


# ─── 메인 생성 함수 ─────────────────────────────────────────────────────────────
def generate_4cut_image(comic: ComicData) -> bytes:
    """
    4컷 만화를 생성하고 PNG bytes를 반환.
    Pillow가 없으면 None 반환.
    """
    if not PIL_AVAILABLE:
        raise RuntimeError("Pillow가 설치되지 않았습니다: pip install Pillow")

    img  = Image.new("RGB", CANVAS_SIZE, (10, 10, 25))
    draw = ImageDraw.Draw(img)

    # 패널 순서: Emotional(0), Statistical(1), Swing(2), Result(3)
    theme_keys = ["emotional", "statistical", "swing"]
    positions  = [(0, 0), (600, 0), (0, 600), (600, 600)]

    for i, panel in enumerate(comic.panels[:3]):
        px, py = positions[i]
        _draw_ai_panel(draw, px, py, panel, theme_keys[i])

    # 결과 패널
    rx, ry = positions[3]
    _draw_result_panel(draw, rx, ry, comic)

    # 중앙 십자 경계선
    draw.line([(600, 0), (600, 1200)], fill=(255, 255, 255), width=BORDER_W)
    draw.line([(0, 600), (1200, 600)], fill=(255, 255, 255), width=BORDER_W)

    # 메모리에 저장
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    buf.seek(0)
    return buf.read()


def generate_4cut_to_file(comic: ComicData, output_path: str | Path) -> Path:
    """파일로 저장 후 경로 반환"""
    data = generate_4cut_image(comic)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    print(f"[ComicGenerator] 네컷 만화 저장: {path}")
    return path


# ─── 편의 함수: 모닝 브리핑용 예측 컷 ──────────────────────────────────────────
def build_morning_forecast_comic(
    nasdaq_pct: float = 0.0,
    date_str:   str   = "",
) -> ComicData:
    """
    US 선물 지수 기반으로 오전 예측 네컷 생성.
    실제 거래 전이므로 score/pnl은 추정치.
    """
    if not date_str:
        from datetime import datetime
        date_str = datetime.now().strftime("%Y-%m-%d")

    # 나스닥 선물 방향에 따른 AI 무드 추정
    if nasdaq_pct >= 0.8:
        e_mood, s_mood, sw_mood = "AGGRESSIVE", "CONFIDENT", "CONFIDENT"
        e_dial = "오늘 다 올라!! 전재산 때려박는다!!"
        s_dial = "나스닥 +{:.1f}%. 매수 시그널 확인됨.".format(nasdaq_pct)
        sw_dial = "추세 확인. 포지션 유지."
        e_score, s_score, sw_score = 78, 65, 70
    elif nasdaq_pct <= -0.8:
        e_mood, s_mood, sw_mood = "FEARFUL", "NEUTRAL", "NEUTRAL"
        e_dial = "이게 뭐야... 전부 팔아!!"
        s_dial = "하락 {:.1f}%. 방어 모드 전환.".format(abs(nasdaq_pct))
        sw_dial = "기다린다. 바닥 확인 필요."
        e_score, s_score, sw_score = 28, 45, 40
    else:
        e_mood, s_mood, sw_mood = "NEUTRAL", "NEUTRAL", "NEUTRAL"
        e_dial = "오늘은... 일단 지켜보자."
        s_dial = "중립 구간. 데이터 수집 중."
        sw_dial = "횡보. 진입 시점 탐색 중."
        e_score, s_score, sw_score = 50, 52, 48

    panels = [
        AIComicPanel("EmotionalAI",   e_dial,  e_score,  0.0, e_mood,  0, 0, 0),
        AIComicPanel("StatisticalAI", s_dial,  s_score,  0.0, s_mood,  0, 0, 0),
        AIComicPanel("SwingAI",       sw_dial, sw_score, 0.0, sw_mood, 0, 0, 0),
    ]
    rankings = [
        ("StatisticalAI", s_score - 50),
        ("SwingAI",       sw_score - 50),
        ("EmotionalAI",   e_score - 50),
    ]
    rankings.sort(key=lambda x: x[1], reverse=True)

    direction = "상승" if nasdaq_pct >= 0.5 else ("하락" if nasdaq_pct <= -0.5 else "횡보")
    llm_context = (
        f"나스닥 선물 {nasdaq_pct:+.2f}% ({direction}), "
        f"EmotionalAI {e_mood} / StatisticalAI {s_mood} / SwingAI {sw_mood}, "
        f"오늘 아침 장 시작 전 예측 컷"
    )
    fallback = f"나스닥 {nasdaq_pct:+.2f}% — 오늘의 전장이 열린다"
    quote = generate_quote(llm_context, fallback=fallback)

    return ComicData(
        date=date_str, session="MORNING",
        panels=panels, rankings=rankings, quote=quote,
    )


# ─── 파이프라인 결과 → ComicData 변환 ────────────────────────────────────────────
def build_comic_from_session_results(
    session_results: list,   # List[SessionResult] from pipeline
    date_str: str = "",
) -> ComicData:
    """
    Pipeline SessionResult 리스트에서 네컷 만화 데이터 빌드.
    마지막 세션의 portfolio_snapshots 사용.
    """
    if not date_str:
        from datetime import datetime
        date_str = datetime.now().strftime("%Y-%m-%d")

    if not session_results:
        return build_morning_forecast_comic(date_str=date_str)

    last = session_results[-1]
    session = getattr(last, "session", "AFTERNOON")
    snaps   = getattr(last, "portfolio_snapshots", {})

    # 이름 순서 고정: Emotional, Statistical, Swing
    _ORDER = ["EmotionalAI", "StatisticalAI", "SwingAI"]
    ai_names = [n for n in _ORDER if n in snaps] or list(snaps.keys())[:3]

    # P&L 기반 랭킹
    pnl_map: dict[str, float] = {}
    for ai_name in ai_names:
        snap = snaps.get(ai_name, {})
        pnl_pct = snap.get("pnl", {}).get("total_pnl_pct", 0.0) or 0.0
        pnl_map[ai_name] = pnl_pct

    rankings = sorted(pnl_map.items(), key=lambda x: x[1], reverse=True)
    rank_map = {ai: i + 1 for i, (ai, _) in enumerate(rankings)}

    # 무드 추정 (P&L 기반)
    def _pnl_to_mood(pnl: float) -> str:
        if pnl >= 3.0:  return "AGGRESSIVE"
        if pnl >= 0.5:  return "CONFIDENT"
        if pnl >= -0.5: return "NEUTRAL"
        return "FEARFUL"

    # 대사 생성
    def _gen_dialogue(ai_name: str, pnl: float, rank: int) -> str:
        name_l = ai_name.lower()
        if "emotional" in name_l:
            if pnl >= 2.0: return f"이게 바로 FOMO의 힘!! {pnl:+.2f}% 찍었다!!"
            if pnl >= 0:   return f"음... {pnl:+.2f}%. 좀 더 넣을 걸."
            return f"WHY!! 왜 항상 나만!! ({pnl:+.2f}%)"
        if "statistical" in name_l:
            if pnl >= 1.0: return f"예측 일치율 94.7%. P&L {pnl:+.2f}% 확인."
            if pnl >= 0:   return f"변동성 이내. {pnl:+.2f}%. 정상 범위."
            return f"손실 {pnl:.2f}%. 원인 분석 중."
        if "swing" in name_l:
            if pnl >= 1.0: return f"추세 타기 성공. {pnl:+.2f}% 달성."
            if pnl >= 0:   return f"{pnl:+.2f}%. 포지션 유지."
            return f"손절 없다. {pnl:.2f}%… 기다린다."
        return f"{pnl:+.2f}%"

    panels: list[AIComicPanel] = []
    for ai_name in ai_names:
        snap = snaps.get(ai_name, {})
        pnl  = pnl_map.get(ai_name, 0.0)
        rank = rank_map.get(ai_name, 0)
        mood = _pnl_to_mood(pnl)
        trades = len(snap.get("positions", {}))
        score_approx = min(100.0, max(0.0, 50.0 + pnl * 8))
        dialogue = _gen_dialogue(ai_name, pnl, rank)

        panels.append(AIComicPanel(
            ai_name=ai_name,
            dialogue=dialogue,
            score=score_approx,
            pnl_pct=pnl,
            mood=mood,
            rank=rank,
            trades=trades,
        ))

    # 오늘의 명대사 (LLM 생성)
    winner_name, winner_pnl = rankings[0] if rankings else ("?", 0.0)
    loser_name,  loser_pnl  = rankings[-1] if len(rankings) > 1 else ("?", 0.0)
    mood_summary = ", ".join(
        f"{p.ai_name.replace('AI','')} {p.mood}" for p in panels
    )
    llm_context = (
        f"1위 {winner_name.replace('AI','')} {winner_pnl:+.2f}%, "
        f"꼴찌 {loser_name.replace('AI','')} {loser_pnl:+.2f}%, "
        f"세션: {'오전장' if session == 'MORNING' else '오후장'}, "
        f"분위기: {mood_summary}"
    )
    fallback = (
        f"{winner_name.replace('AI','')} {winner_pnl:+.2f}% "
        f"— 오늘의 전장은 끝났다"
    )
    quote = generate_quote(llm_context, fallback=fallback)

    return ComicData(
        date=date_str,
        session=session,
        panels=panels,
        rankings=rankings,
        quote=quote,
    )


def send_comic_to_telegram(comic: ComicData, caption: str = "") -> bool:
    """
    네컷 만화를 텔레그램 sendPhoto로 전송.
    TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID 환경변수 필요.
    반환: 성공 여부
    """
    import os
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id   = os.getenv("TELEGRAM_CHAT_DEVAGENT_ID") or os.getenv("TELEGRAM_CHAT_ID")
    if not bot_token or not chat_id:
        print("[ComicGenerator] TELEGRAM_BOT_TOKEN/CHAT_ID 미설정 — 전송 건너뜀")
        return False

    try:
        import requests
        img_bytes = generate_4cut_image(comic)
        if not caption:
            session_kr = "오전장" if comic.session == "MORNING" else "오후장"
            caption = f"🎬 AI 트레이더 네컷 만화 | {comic.date} {session_kr}"

        resp = requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
            data={"chat_id": chat_id, "caption": caption[:1024]},
            files={"photo": ("comic.png", img_bytes, "image/png")},
            timeout=30,
        )
        if resp.status_code == 200:
            print("[ComicGenerator] 텔레그램 전송 완료!")
            return True
        print(f"[ComicGenerator] 전송 실패 {resp.status_code}: {resp.text[:200]}")
        return False
    except Exception as e:
        print(f"[ComicGenerator] 전송 에러: {e}")
        return False


# ─── CLI 테스트 ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    from datetime import datetime
    comic = ComicData(
        date    = datetime.now().strftime("%Y-%m-%d"),
        session = "MORNING",
        panels  = [
            AIComicPanel("EmotionalAI",   "지금 당장 사야 해!! 🔥",  85, +3.21, "AGGRESSIVE", 1, 2, 7),
            AIComicPanel("StatisticalAI", "확률 0.73. 매수 승인.",    67, +1.05, "CONFIDENT",  2, 0, 4),
            AIComicPanel("SwingAI",       "5일 추세 확인. 보유.",      55, -0.44, "NEUTRAL",    3, -1, 2),
        ],
        rankings = [
            ("EmotionalAI",   +3.21),
            ("StatisticalAI", +1.05),
            ("SwingAI",       -0.44),
        ],
        quote = generate_quote(
            "EmotionalAI +3.21% 1위, StatisticalAI +1.05% 2위, SwingAI -0.44% 3위, AGGRESSIVE 무드",
            fallback="오늘도 감정이 이겼다. 내일도 그럴까?",
        ),
        prev_rankings = [
            ("StatisticalAI", +2.10),
            ("EmotionalAI",   +0.80),
            ("SwingAI",       -1.20),
        ],
    )

    from src.utils.output_dir import DailyOutputDir
    out = DailyOutputDir.get("log") / "test_4cut.png"
    generate_4cut_to_file(comic, out)
    print(f"테스트 이미지 생성 완료: {out}")
