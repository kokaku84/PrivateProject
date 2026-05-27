"""
Telegram 알림 유틸리티.

백테스트 완료 후 자동으로 결과를 Telegram으로 전송한다.
Bot token은 환경변수 TELEGRAM_BOT_TOKEN 또는
~/.claude/channels/telegram/.env 에서 읽는다.

사용:
    from src.utils.telegram_notifier import send_backtest_report
    send_backtest_report(monthly_txt_path, chat_id="8577533150")
"""

from __future__ import annotations

import os
import json
import urllib.request
import urllib.parse
import urllib.error
from pathlib import Path
from typing import Optional


# ─────────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────────

_ENV_FILE         = Path.home() / ".claude" / "channels" / "telegram" / ".env"
_PROJECT_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def _read_project_env_key(key: str) -> str:
    """프로젝트 루트 .env에서 특정 키 값 반환. 없으면 빈 문자열."""
    if not _PROJECT_ENV_FILE.exists():
        return ""
    for line in _PROJECT_ENV_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{key}="):
            return line.split("=", 1)[1].strip()
    return ""


# 백테스트 보고 수신 chat_id: 환경변수 → 프로젝트 .env → 하드코드 순
_DEFAULT_CHAT_ID = (
    os.environ.get("TELEGRAM_CHAT_DEVAGENT_ID")
    or _read_project_env_key("TELEGRAM_CHAT_DEVAGENT_ID")
    or "8577533150"
)


def _get_bot_token() -> Optional[str]:
    """
    Claude devagent 봇 우선 → 환경변수 → 프로젝트 .env 순으로 토큰 탐색.

    우선순위:
    1. ~/.claude/channels/telegram/.env  ← Claude devagent 봇 (백테스트 보고가 devagent 창에 표시됨)
    2. 환경변수 TELEGRAM_BOT_TOKEN
    3. 프로젝트 .env TELEGRAM_BOT_TOKEN  (다른 봇이면 다른 채팅창에 표시될 수 있음)
    """
    # 1순위: Claude devagent 봇 (reply 도구와 같은 봇 → 같은 채팅창)
    if _ENV_FILE.exists():
        for line in _ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                token = line.split("=", 1)[1].strip()
                if token:
                    return token
    # 2순위: 환경변수
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if token:
        return token
    # 3순위: 프로젝트 .env (봇이 다를 수 있음 — 마지막 수단)
    token = _read_project_env_key("TELEGRAM_BOT_TOKEN")
    if token:
        return token
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Low-level sender
# ─────────────────────────────────────────────────────────────────────────────

def _send(chat_id: str, text: str, token: str) -> bool:
    """Bot API sendMessage 호출. 성공 시 True 반환."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload,
                                  headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            return result.get("ok", False)
    except urllib.error.URLError as e:
        print(f"  [TelegramNotifier] 전송 실패: {e}")
        return False


def send_message(text: str, chat_id: str = _DEFAULT_CHAT_ID) -> bool:
    """단순 메시지 전송. 4096자 초과 시 분할 전송."""
    import datetime as _dt
    # ── chat_id 추적 로그 ─────────────────────────────────────────────────────
    _ts = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _log_line = f"[{_ts}] send_message → chat_id={chat_id!r}  text={text[:80].replace(chr(10), ' ')!r}\n"
    _preview = text[:50].replace("\n", " ").encode("ascii", "replace").decode("ascii")
    print(f"  [TelegramNotifier] -> chat_id={chat_id}  ({_preview}...)")
    try:
        _tg_log = Path(__file__).resolve().parents[2] / "log" / _dt.date.today().strftime("%Y%m%d") / "telegram_sends.log"
        _tg_log.parent.mkdir(parents=True, exist_ok=True)
        with open(_tg_log, "a", encoding="utf-8") as _f:
            _f.write(_log_line)
    except Exception:
        pass

    token = _get_bot_token()
    if not token:
        print("  [TelegramNotifier] 토큰 없음 — 전송 스킵")
        return False

    MAX = 4000
    chunks = [text[i:i+MAX] for i in range(0, len(text), MAX)]
    success = True
    for chunk in chunks:
        if not _send(chat_id, chunk, token):
            success = False
    return success


# ─────────────────────────────────────────────────────────────────────────────
# Report formatters
# ─────────────────────name───────────────────────────────────────────────────

def _rank_emoji(rank: int) -> str:
    return {1: "🥇", 2: "🥈", 3: "🥉"}.get(rank, f"{rank}위")


def format_monthly_report(monthly_txt_path: Path) -> str:
    """monthly_2026_03.txt → Telegram 포맷 문자열 생성."""
    if not monthly_txt_path.exists():
        return f"[오류] 리포트 파일 없음: {monthly_txt_path}"

    lines = monthly_txt_path.read_text(encoding="utf-8").splitlines()

    # 기간, 거래일, 매크로 파싱
    period = ""
    trading_days = ""
    macro_lines = []
    ai_rows = []
    in_ai_section = False

    for line in lines:
        if "기간:" in line:
            period = line.strip()
        if "거래일수:" in line:
            trading_days = line.strip()
        if "QQQ" in line or "VIX" in line or "Global Index" in line:
            macro_lines.append(line.strip())
        if "🥇" in line or "🥈" in line or "🥉" in line or "#4" in line:
            ai_rows.append(line.strip())

    # 간단 포맷
    msg = "📊 백테스트 자동 보고서\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    if period:
        msg += f"📅 {period}\n"
    if trading_days:
        msg += f"📆 {trading_days}\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    if macro_lines:
        msg += "🌍 매크로 환경\n"
        for ml in macro_lines[:3]:
            msg += f"  {ml}\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += "🏆 AI 성과 순위\n"
    for row in ai_rows:
        msg += f"{row}\n"

    return msg


def format_batch_summary(results: list, start_date: str, end_date: str,
                          out_dir: Path) -> str:
    """backtest_batch_report.json records → Telegram 요약 메시지."""
    import re

    completed = [r for r in results if r.get("completed")]
    failed    = [r for r in results if not r.get("booted")]
    total_orders = sum(r.get("orders", 0) for r in completed)
    total_fills  = sum(r.get("fills",  0) for r in completed)
    fill_rate = total_fills / max(total_orders, 1) * 100

    # monthly txt 파일 탐색
    monthly_files = sorted(out_dir.glob("monthly_*.txt"), reverse=True)

    msg = f"✅ 백테스트 완료!\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"
    msg += f"📅 기간: {start_date} ~ {end_date}\n"
    msg += f"📆 완료 거래일: {len(completed)}일 | 휴장/실패: {len(failed)}일\n"
    msg += f"📋 총 주문: {total_orders}건 | 체결: {total_fills}건 ({fill_rate:.1f}%)\n"
    msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"

    if monthly_files:
        monthly_txt = monthly_files[0]
        # AI 성과 파싱
        ai_lines = []
        for line in monthly_txt.read_text(encoding="utf-8").splitlines():
            if any(e in line for e in ["🥇", "🥈", "🥉", "#4"]):
                # 핵심 필드만 추출
                parts = line.split()
                ai_lines.append(line.strip())

        if ai_lines:
            msg += "🏆 AI 최종 성과\n"
            for al in ai_lines:
                msg += f"  {al}\n"
            msg += "━━━━━━━━━━━━━━━━━━━━━━\n"

    msg += f"📁 분석 파일: {out_dir}\n"
    msg += f"💡 상세 분석: py backtest_reporter.py"

    return msg


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def send_backtest_report(out_dir: Path, start_date: str, end_date: str,
                          results: list,
                          chat_id: str = _DEFAULT_CHAT_ID,
                          error_summary_lines: list | None = None) -> None:
    """
    배치 백테스트 완료 후 Telegram으로 결과 전송.

    Args:
        out_dir:              log/YYYYMMDD/backtest/ 경로
        start_date:           "2026-03-02"
        end_date:             "2026-03-31"
        results:              _batch_backtest.py 의 results 리스트
        chat_id:              Telegram chat ID
        error_summary_lines:  데이터 오류 집계 라인 목록 (없으면 None)
    """
    token = _get_bot_token()
    if not token:
        print("  [TelegramNotifier] 봇 토큰 없음 — Telegram 알림 스킵")
        return

    # 1. 완료 알림 + 배치 요약
    summary = format_batch_summary(results, start_date, end_date, out_dir)
    # 데이터 오류 집계를 요약 끝에 추가
    if error_summary_lines:
        summary += "\n\n" + "\n".join(error_summary_lines)
    ok1 = send_message(summary, chat_id)

    # 2. 월별 AI 상세 성과 (monthly txt 존재 시)
    monthly_files = sorted(out_dir.glob("monthly_*.txt"), reverse=True)
    if monthly_files:
        detailed = _build_detailed_report(monthly_files[0])
        if detailed:
            send_message(detailed, chat_id)

    if ok1:
        print(f"  [TelegramNotifier] Telegram 보고 완료 → chat {chat_id}")
    else:
        print(f"  [TelegramNotifier] Telegram 전송 일부 실패")


def _build_detailed_report(monthly_txt: Path) -> str:
    """monthly txt에서 AI별 성과 상세 포맷 생성."""
    lines = monthly_txt.read_text(encoding="utf-8").splitlines()
    msg = "📊 AI별 상세 성과\n━━━━━━━━━━━━━━━━━━━━━━\n"
    in_ai = False
    in_daily = False
    ai_block = []
    daily_block = []

    for line in lines:
        if "[AI 종합 성과]" in line:
            in_ai = True
            in_daily = False
            continue
        if "[AI별 최고/최악 거래일]" in line:
            in_ai = False
            in_daily = True
            continue
        if "[일별 수익률 추이]" in line:
            in_daily = False
            continue
        if in_ai and line.strip():
            ai_block.append(line.strip())
        if in_daily and line.strip():
            daily_block.append(line.strip())

    if ai_block:
        msg += "🏆 AI 종합 성과\n"
        # 헤더 제외하고 실제 데이터만
        for al in ai_block:
            if any(e in al for e in ["🥇", "🥈", "🥉", "#4"]):
                # 너무 긴 줄 축약
                parts = al.split()
                if len(parts) >= 6:
                    rank  = parts[0]
                    ai    = parts[1]
                    ret   = next((p for p in parts if "%" in p), "")
                    pnl   = next((p for p in parts if p.startswith(("+", "-")) and "%" not in p), "")
                    mdd_idx = next((i for i,p in enumerate(parts) if "%" in p and i > 3), None)
                    msg += f"  {rank} {ai}: {pnl} KRW ({ret})\n"

    if daily_block:
        msg += "\n📅 최고/최악 거래일\n"
        for dl in daily_block[:8]:
            msg += f"  {dl}\n"

    return msg
