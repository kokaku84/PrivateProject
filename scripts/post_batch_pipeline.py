"""
배치 백테스트 완료 감지 → 자동 후처리 파이프라인.

배치 완료를 감지하면 순서대로 실행:
  1. scripts/backfill_dart_features.py  — DART 재무 데이터 DB에 반영
  2. src/ml/retrain_monthly.py --ai all --months 24  — ML 모델 재훈련
  3. 완료 시 텔레그램 보고 (설정된 경우)

사용:
    py scripts/post_batch_pipeline.py              # 기본 실행
    py scripts/post_batch_pipeline.py --check-only  # 현재 진행상황만 확인
    py scripts/post_batch_pipeline.py --no-retrain  # backfill만 실행 (ML 재훈련 생략)
"""
from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv(override=True)
except ImportError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

_PROGRESS_FILE = Path("log/20260416/backtest/progress.json")
_POLL_INTERVAL = 300   # 5분마다 체크
_TELEGRAM_CHAT_ID = "8577533150"


def _load_progress() -> dict | None:
    """progress.json 로드. 없으면 None."""
    if not _PROGRESS_FILE.exists():
        # 다른 날짜 디렉토리에서 찾기
        for p in sorted(Path("log").glob("*/backtest/progress.json"), reverse=True):
            try:
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                continue
        return None
    try:
        with open(_PROGRESS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _is_complete(progress: dict) -> bool:
    """배치 완료 여부 확인."""
    return (
        progress.get("status") == "done"
        or progress.get("done", 0) >= progress.get("total_count", 9999)
    )


def _send_telegram(text: str) -> None:
    """텔레그램 보고 (DART 클라이언트 없이 requests 직접 사용)."""
    try:
        import urllib.request, urllib.parse, os
        token = os.getenv("TELEGRAM_BOT_TOKEN", "")
        if not token:
            logger.debug("TELEGRAM_BOT_TOKEN 없음 — 텔레그램 보고 생략")
            return
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        data = urllib.parse.urlencode({
            "chat_id": _TELEGRAM_CHAT_ID,
            "text": text,
        }).encode()
        req = urllib.request.Request(url, data=data, method="POST")
        urllib.request.urlopen(req, timeout=10)
        logger.info("텔레그램 보고 완료")
    except Exception as e:
        logger.debug(f"텔레그램 보고 실패 (무시): {e}")


def _run(cmd: list[str], description: str) -> int:
    """subprocess 실행. returncode 반환."""
    logger.info(f"▶ {description}")
    logger.info(f"  CMD: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=False, text=True)
    if result.returncode != 0:
        logger.error(f"  실패 (returncode={result.returncode})")
    else:
        logger.info(f"  완료 (returncode=0)")
    return result.returncode


def check_only() -> None:
    """현재 배치 진행상황만 출력."""
    p = _load_progress()
    if not p:
        print("progress.json 없음 — 배치가 시작되지 않았거나 경로 확인 필요")
        return

    done  = p.get("done", 0)
    total = p.get("total_count", 261)
    cur   = p.get("current_date", "?")
    stat  = p.get("status", "?")
    upd   = p.get("updated_at", "?")

    pct = done / total * 100 if total else 0
    remaining = total - done
    print(f"배치 진행: {done}/{total} ({pct:.1f}%)")
    print(f"  현재 날짜: {cur}")
    print(f"  상태: {stat}")
    print(f"  마지막 갱신: {upd}")

    if not _is_complete(p) and remaining > 0:
        # ~9분/날짜 추정
        eta_min = remaining * 9
        print(f"  잔여 {remaining}일 x 9min = ~{eta_min//60}h {eta_min%60}m")


def run(no_retrain: bool = False) -> None:
    """배치 완료 감지 루프 → 후처리 파이프라인 실행."""
    logger.info("=" * 55)
    logger.info("post_batch_pipeline 시작")
    logger.info(f"  poll interval: {_POLL_INTERVAL}초")
    logger.info(f"  ML 재훈련: {'생략' if no_retrain else '포함'}")

    first_check = True
    while True:
        p = _load_progress()
        if p is None:
            if first_check:
                logger.warning("progress.json 없음 — 배치가 시작되지 않았을 수 있음")
            time.sleep(_POLL_INTERVAL)
            first_check = False
            continue

        done  = p.get("done", 0)
        total = p.get("total_count", 261)
        cur   = p.get("current_date", "?")

        if first_check or done % 20 == 0:
            logger.info(f"배치 진행: {done}/{total} ({done/total*100:.1f}%) — {cur}")
        first_check = False

        if _is_complete(p):
            logger.info("=" * 55)
            logger.info("배치 백테스트 완료! 후처리 파이프라인 시작")
            break

        time.sleep(_POLL_INTERVAL)

    # ── Phase 0.5: 분기 캐시 수집 (look-ahead bias 최소화) ────────────────
    _run(
        [sys.executable, "scripts/collect_dart_quarterly.py",
         "--year", "2023", "2024", "2025",
         "--periods", "Q1", "H1", "Q3"],
        "Phase 0.5: DART 분기 캐시 수집 (2023-2025 Q1/H1/Q3)",
    )
    # 분기 수집 실패는 치명적이지 않음 — backfill이 연간 폴백 사용

    # ── Phase 1: DART backfill ─────────────────────────────────────────────
    rc = _run(
        [sys.executable, "scripts/backfill_dart_features.py"],
        "Phase 1: DART 재무 데이터 backfill",
    )
    if rc != 0:
        logger.error("backfill 실패 — 중단")
        _send_telegram("❌ post_batch_pipeline: backfill 실패")
        sys.exit(1)

    # ── Phase 2: ML 재훈련 (선택) ──────────────────────────────────────────
    if not no_retrain:
        rc = _run(
            [sys.executable, "src/ml/retrain_monthly.py", "--ai", "all", "--months", "24"],
            "Phase 2: ML 모델 재훈련 (--all --months 24)",
        )
        if rc != 0:
            logger.warning("ML 재훈련 실패 (기존 모델 유지)")
            _send_telegram("⚠️ post_batch_pipeline: ML 재훈련 실패 (기존 모델 유지)")
            return

    # ── 완료 보고 ──────────────────────────────────────────────────────────
    msg = (
        "✅ post_batch_pipeline 완료\n"
        f"  배치 완료: {total}일\n"
        "  backfill: 완료\n"
        f"  ML 재훈련: {'완료' if not no_retrain else '생략'}\n"
        "→ data/models/ 에서 신규 202605 모델 확인"
    )
    logger.info(msg)
    _send_telegram(msg)


def main() -> None:
    parser = argparse.ArgumentParser(description="배치 완료 후 자동 후처리")
    parser.add_argument("--check-only", action="store_true",
                        help="현재 진행상황만 확인")
    parser.add_argument("--no-retrain", action="store_true",
                        help="backfill만 실행 (ML 재훈련 생략)")
    args = parser.parse_args()

    if args.check_only:
        check_only()
    else:
        run(no_retrain=args.no_retrain)


if __name__ == "__main__":
    main()
