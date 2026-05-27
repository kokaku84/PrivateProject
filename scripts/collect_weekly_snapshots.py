"""
주봉 스냅샷 선행 수집 스크립트.

Phase 1 전체 백테스트 기간(2025-04-09 ~ 2026-04-08) 동안
SwingAI가 월봉 TF 스코어(_monthly_tf_signal)를 제대로 계산하려면
각 날짜의 weekly 캐시 디렉토리에 manifest.json이 있어야 합니다.

전략:
  ① 최신 기준일로 전 종목 주봉 2년치 parquet을 한 번만 다운로드 (yfinance)
  ② 동일 parquet 파일을 모든 날짜 캐시 디렉토리에 복사
     (slicing은 read 시점에 ref_date 기준 수행 → 같은 파일 재활용 가능)
  ③ 각 날짜에 맞는 manifest.json 생성
  ④ manifest.json이 이미 있는 날짜는 스킵 (--force 로 강제 재수집)

사용:
  py scripts/collect_weekly_snapshots.py
  py scripts/collect_weekly_snapshots.py --start 2025-04-09 --end 2026-04-08
  py scripts/collect_weekly_snapshots.py --ref-date 2026-04-14 --force
  py scripts/collect_weekly_snapshots.py --dry-run
"""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import sys
from pathlib import Path

# ── sys.path 설정 ──────────────────────────────────────────────────────────────
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT))


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Phase 1 주봉 스냅샷 선행 수집")
    p.add_argument("--start",    default="2025-04-09", help="수집 시작 날짜 YYYY-MM-DD")
    p.add_argument("--end",      default="2026-04-08", help="수집 종료 날짜 YYYY-MM-DD")
    p.add_argument("--ref-date", default=None,         help="다운로드 기준일 YYYY-MM-DD (기본: 오늘)")
    p.add_argument("--force",    action="store_true",  help="manifest 존재해도 재다운로드·재복사")
    p.add_argument("--dry-run",  action="store_true",  help="실제 변경 없이 수행할 작업만 출력")
    return p.parse_args()


def _get_trading_dates(start: datetime.date, end: datetime.date) -> list[str]:
    """data/snapshots/daily_bars/ 에서 범위 내 날짜 폴더를 수집."""
    bars_root = _ROOT / "data" / "snapshots" / "daily_bars"
    dates: list[str] = []
    if not bars_root.exists():
        print(f"[WARNING] daily_bars 폴더 없음: {bars_root}")
        return dates

    for d in sorted(bars_root.iterdir()):
        if not d.is_dir():
            continue
        try:
            dt = datetime.date.fromisoformat(d.name)
        except ValueError:
            continue
        if start <= dt <= end:
            dates.append(d.name)  # YYYY-MM-DD

    return dates


def _get_all_tickers() -> list[str]:
    """Korea universe 전 종목 중복 없이 반환."""
    try:
        from src.data.loaders.korea_universe import UNIVERSE
        seen: set[str] = set()
        result: list[str] = []
        for tickers in UNIVERSE.values():
            for t in tickers:
                if t not in seen:
                    seen.add(t)
                    result.append(t)
        return result
    except Exception as e:
        print(f"[ERROR] Korea universe 로드 실패: {e}")
        sys.exit(1)


def _write_manifest_for_date(
    cache_dir: Path,
    ref_date_str: str,
    tickers_requested: int,
    saved: list[str],
    failed: list[str],
    dry_run: bool,
) -> None:
    manifest = {
        "ref_date": ref_date_str,
        "built_at": datetime.datetime.utcnow().isoformat(),
        "tickers_requested": tickers_requested,
        "tickers_saved": len(saved),
        "failed": failed,
        "period": "2y",
        "interval": "1wk",
        "note": "copied_from_ref_snapshot",
    }
    manifest_path = cache_dir / "manifest.json"
    if dry_run:
        print(f"    [DRY-RUN] manifest 작성 예정: {manifest_path}")
        return
    try:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=4), encoding="utf-8"
        )
    except Exception as e:
        print(f"    [WARNING] manifest 저장 실패 ({ref_date_str}): {e}")


def main() -> None:
    args = _parse_args()

    start = datetime.date.fromisoformat(args.start)
    end   = datetime.date.fromisoformat(args.end)
    ref_date_str = args.ref_date or datetime.date.today().isoformat()  # 기본: 오늘

    print(f"{'='*65}")
    print(f"  주봉 스냅샷 선행 수집")
    print(f"  범위: {args.start} ~ {args.end}  ({(end - start).days + 1}일)")
    print(f"  기준일: {ref_date_str}  (parquet 다운로드 기준)")
    print(f"  force={args.force}  dry-run={args.dry_run}")
    print(f"{'='*65}\n")

    # ── ① 전 종목 목록 ─────────────────────────────────────────────────────────
    all_tickers = _get_all_tickers()
    print(f"[STEP 1] Korea universe 종목 수: {len(all_tickers)}")

    # ── ② 기준일 parquet 다운로드 (1회) ────────────────────────────────────────
    from src.data.weekly_snapshot import (
        build_snapshot,
        snapshot_exists,
        _CACHE_ROOT,    # type: ignore[attr-defined]
    )

    ref_cache_dir = _CACHE_ROOT / datetime.date.fromisoformat(ref_date_str).strftime("%Y%m%d")

    if not args.dry_run:
        if args.force or not snapshot_exists(ref_date_str):
            print(f"\n[STEP 2] 기준일({ref_date_str}) parquet 다운로드 시작...")
            build_snapshot(all_tickers, ref_date_str, force=args.force)
        else:
            print(f"\n[STEP 2] 기준일({ref_date_str}) 캐시 이미 존재 — 스킵")
    else:
        status = "있음" if snapshot_exists(ref_date_str) else "없음 → 다운로드 예정"
        print(f"\n[STEP 2] [DRY-RUN] 기준일 캐시: {status}")

    # 다운로드된 parquet 파일 목록 수집
    parquet_files = sorted(ref_cache_dir.glob("*.parquet")) if ref_cache_dir.exists() else []
    saved_tickers = [p.stem for p in parquet_files]
    failed_tickers = [t for t in all_tickers if t not in set(saved_tickers)]

    print(f"  → 기준일 parquet: {len(parquet_files)}개 저장됨, 실패: {len(failed_tickers)}개")
    if not parquet_files and not args.dry_run:
        print("[ERROR] 기준일 parquet 파일 없음. 다운로드가 실패했을 수 있습니다.")
        sys.exit(1)

    # ── ③ 날짜 목록 수집 ──────────────────────────────────────────────────────
    trading_dates = _get_trading_dates(start, end)
    print(f"\n[STEP 3] 거래일 날짜 폴더: {len(trading_dates)}개 ({args.start} ~ {args.end})")

    if not trading_dates:
        print("[WARNING] 날짜 폴더가 없습니다. daily_bars 스냅샷을 먼저 수집하세요.")
        sys.exit(1)

    # ── ④ 각 날짜에 parquet 복사 + manifest 작성 ──────────────────────────────
    print(f"\n[STEP 4] 각 날짜에 복사 + manifest 작성 중...")

    skipped  = 0
    created  = 0
    error_dates: list[str] = []

    for date_str in trading_dates:
        date_cache_dir = _CACHE_ROOT / datetime.date.fromisoformat(date_str).strftime("%Y%m%d")
        manifest_path  = date_cache_dir / "manifest.json"

        # 이미 완료된 날짜 스킵
        if not args.force and manifest_path.exists():
            skipped += 1
            continue

        if args.dry_run:
            print(f"  [DRY-RUN] {date_str} → 복사·manifest 예정")
            created += 1
            continue

        # 디렉토리 생성
        date_cache_dir.mkdir(parents=True, exist_ok=True)

        # parquet 복사 (기준일 → 대상 날짜)
        copied: list[str] = []
        copy_failed: list[str] = []
        for pf in parquet_files:
            dst = date_cache_dir / pf.name
            if dst.exists() and not args.force:
                copied.append(pf.stem)
                continue
            try:
                shutil.copy2(pf, dst)
                copied.append(pf.stem)
            except Exception as e:
                copy_failed.append(pf.stem)
                print(f"    [WARNING] {pf.name} 복사 실패 ({date_str}): {e}")

        # manifest 작성
        _write_manifest_for_date(
            cache_dir=date_cache_dir,
            ref_date_str=date_str,
            tickers_requested=len(all_tickers),
            saved=copied,
            failed=failed_tickers + copy_failed,
            dry_run=False,
        )

        created += 1
        if created % 20 == 0 or created == 1:
            print(f"  진행: {created}/{len(trading_dates) - skipped} 날짜 완료...")

    # ── ⑤ 최종 보고 ───────────────────────────────────────────────────────────
    print(f"\n{'='*65}")
    print(f"  완료!")
    print(f"  생성: {created}개 날짜  |  스킵(이미 존재): {skipped}개")
    print(f"  오류: {len(error_dates)}개")
    if error_dates:
        print(f"  오류 날짜: {error_dates[:10]}")
    print(f"")
    print(f"  이제 Phase 1 배치 백테스트를 실행하세요:")
    print(f"    py _batch_backtest.py {args.start} {args.end} --skip-weekends")
    print(f"{'='*65}")


if __name__ == "__main__":
    main()
