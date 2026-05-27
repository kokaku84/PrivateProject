"""
Purged K-Fold Cross-Validation (López de Prado, "Advances in Financial ML")

금융 시계열 특유의 겹침(overlap) 문제 해결:
  - 홀딩 기간(hold_days) > 0인 거래는 훈련셋/검증셋이 동시에 열린 포지션을 포함할 수 있음
  - 일반 TimeSeriesSplit은 이 overlap을 무시 → CV AUC 과대 추정
  - Purged CV: 검증셋 시작일 이후에 exit하는 훈련 샘플을 제거(purge)
  - Embargo: 검증셋 직후 일정 기간도 훈련셋에서 제거 (추가 누수 차단)

사용 예:
    from src.ml.purged_cv import purged_kfold_splits
    splits = purged_kfold_splits(train_df, n_splits=5, embargo_days=10)
    for tr_idx, val_idx in splits:
        X_tr, X_val = X_train.iloc[tr_idx], X_train.iloc[val_idx]
        ...
"""
from __future__ import annotations

import logging
from typing import Iterator

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


def purged_kfold_splits(
    df: pd.DataFrame,
    n_splits: int = 5,
    embargo_days: int = 10,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """
    Purged K-Fold split. df는 entry_date 순으로 정렬돼 있어야 한다.

    Args:
        df:            entry_date, exit_date (또는 hold_days) 포함 DataFrame
        n_splits:      폴드 수 (기본 5)
        embargo_days:  검증셋 종료 후 훈련셋 제외 기간 (기본 10일)

    Returns:
        [(train_indices, val_indices), ...] — 유효 폴드만 포함
    """
    n = len(df)
    if n < n_splits * 4:
        logger.warning(
            f"[PurgedCV] 샘플 {n}개 < 최소 권장 {n_splits*4}개 — "
            "일반 TimeSeriesSplit 사용 권장"
        )

    # entry_date / exit_date 준비
    entry_dt = pd.to_datetime(df["entry_date"]).values  # numpy datetime64

    if "exit_date" in df.columns and df["exit_date"].notna().all():
        exit_dt = pd.to_datetime(df["exit_date"]).values
    elif "hold_days" in df.columns:
        hold = df["hold_days"].fillna(0).values.astype(int)
        exit_dt = entry_dt + hold.astype("timedelta64[D]")
    else:
        # hold 정보 없음 → exit = entry (당일 청산 가정, purge 없음)
        exit_dt = entry_dt.copy()
        logger.warning("[PurgedCV] exit_date/hold_days 없음 — purge 미적용")

    fold_size = n // n_splits
    splits: list[tuple[np.ndarray, np.ndarray]] = []
    purged_counts: list[int] = []

    for i in range(n_splits):
        test_start = i * fold_size
        test_end   = test_start + fold_size if i < n_splits - 1 else n

        val_idx = np.arange(test_start, test_end)

        test_t0      = entry_dt[test_start]                         # 검증셋 첫 날
        test_t1      = entry_dt[test_end - 1]                       # 검증셋 마지막 날
        embargo_end  = test_t1 + np.timedelta64(embargo_days, "D")  # embargo 종료일

        # ── 훈련 마스크 ────────────────────────────────────────────────────────
        keep = np.ones(n, dtype=bool)
        keep[test_start:test_end] = False                   # 검증셋 제외

        # Purge: 검증셋 시작일 이전 샘플 중 exit_date >= test_t0인 것 제거
        pre_mask = np.arange(test_start)
        if len(pre_mask) > 0:
            purge_mask = exit_dt[:test_start] >= test_t0
            keep[:test_start] &= ~purge_mask
            purged_counts.append(int(purge_mask.sum()))

        # Embargo: 검증셋 종료 이후 embargo 기간 내 샘플 제거
        if test_end < n:
            keep[test_end:] &= (entry_dt[test_end:] > embargo_end)

        train_idx = np.where(keep)[0]

        if len(train_idx) < 5:
            logger.warning(
                f"[PurgedCV] 폴드 {i+1}: 훈련 샘플 {len(train_idx)}개 — 건너뜀"
            )
            continue

        splits.append((train_idx, val_idx))

    if purged_counts:
        logger.debug(
            f"[PurgedCV] purge 통계: 폴드당 평균 {np.mean(purged_counts):.1f}개 제거 "
            f"(최대 {max(purged_counts)}개)"
        )

    return splits


def purge_stats(df: pd.DataFrame, n_splits: int = 5, embargo_days: int = 10) -> dict:
    """
    Purged CV 적용 시 각 폴드의 purge/embargo 통계 반환.
    모델 훈련 없이 통계만 확인할 때 사용.
    """
    n = len(df)
    entry_dt = pd.to_datetime(df["entry_date"]).values

    if "exit_date" in df.columns and df["exit_date"].notna().all():
        exit_dt = pd.to_datetime(df["exit_date"]).values
    elif "hold_days" in df.columns:
        hold    = df["hold_days"].fillna(0).values.astype(int)
        exit_dt = entry_dt + hold.astype("timedelta64[D]")
    else:
        exit_dt = entry_dt.copy()

    fold_size = n // n_splits
    rows = []

    for i in range(n_splits):
        test_start = i * fold_size
        test_end   = test_start + fold_size if i < n_splits - 1 else n
        test_t0    = entry_dt[test_start]
        test_t1    = entry_dt[test_end - 1]
        embargo_end = test_t1 + np.timedelta64(embargo_days, "D")

        purged  = int((exit_dt[:test_start] >= test_t0).sum()) if test_start > 0 else 0
        embargo = int((entry_dt[test_end:] <= embargo_end).sum()) if test_end < n else 0
        train_n = test_start - purged

        rows.append({
            "fold":       i + 1,
            "test_n":     test_end - test_start,
            "train_raw":  test_start,
            "purged":     purged,
            "embargo":    embargo,
            "train_final": train_n,
            "purge_pct":  round(purged / test_start * 100, 1) if test_start > 0 else 0.0,
        })

    return {"n_splits": n_splits, "embargo_days": embargo_days, "folds": rows}
