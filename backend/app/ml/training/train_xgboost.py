"""
XGBoost primary model — proposal section 5.3:

"XGBoost trains on 23 features [...]. Training uses an 80/20 time-based
split with 5-fold walk-forward cross-validation to prevent data leakage."
And section 5.2: "XGBoost was selected based on direct empirical evidence:
it produced RMSE 0.147 on Indonesian MSW data in the most applicable
peer-reviewed benchmark (Prasetiyo et al., 2023)."

This module:
  1. Takes the 23-feature frame from build_features.py
  2. Merges in Prophet's `prophet_holiday_effect` as feature #24 (the
     "stacked" feature per the proposal's own phrasing — see
     build_features.py docstring for why it's not counted in the base 23)
  3. Performs a time-based 80/20 split (never random — random splitting on
     timeseries data leaks future information into training, which the
     proposal explicitly calls out avoiding)
  4. Runs 5-fold walk-forward CV on the training portion (each fold trains
     on an expanding window and validates on the immediately-following
     block — the standard walk-forward pattern, not k-fold shuffling)
  5. Fits a final model on the full training split and evaluates once on
     the held-out 20% test split for the headline RMSE/MAE/R2

IMPORTANT — about the 0.138 RMSE figure:
The proposal's RMSE 0.138 was obtained training on real 2018-2025 SIPSN /
data.jakarta.go.id records this system does not have access to (see
synthetic_generator.py docstring and docs/DATA_INTEGRATION.md). This module
will report whatever RMSE it actually achieves on the data it's given
(synthetic by default) — it does NOT hardcode or fabricate 0.138. Expect a
different number until this is retrained on verified live data; the
dashboard surfaces `training_data_source` precisely so nobody mistakes one
for the other.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from app.core.config import get_settings
from app.ml.features.build_features import FEATURE_COLUMNS

logger = logging.getLogger("wastewise.training.xgboost")
settings = get_settings()

STACKED_FEATURE_COLUMNS = FEATURE_COLUMNS + ["prophet_holiday_effect"]

DEFAULT_XGB_PARAMS = {
    "objective": "reg:squarederror",
    "max_depth": 6,
    "learning_rate": 0.05,
    "n_estimators": 400,
    "subsample": 0.85,
    "colsample_bytree": 0.85,
    "min_child_weight": 3,
    "reg_alpha": 0.1,
    "reg_lambda": 1.0,
    "random_state": 42,
    "n_jobs": -1,
}


@dataclass
class TrainingResult:
    model: xgb.XGBRegressor
    rmse: float
    mae: float
    r2: float
    n_features: int
    n_training_samples: int
    n_test_samples: int
    cv_fold_scores: list[dict] = field(default_factory=list)
    feature_importance: dict = field(default_factory=dict)
    trained_at: datetime = field(default_factory=datetime.utcnow)
    # Normalised RMSE: proposal's 0.138/0.147/0.15 figures are on a
    # normalised scale (RMSE / mean target), not raw tonnes — raw-tonne
    # RMSE would be tens of tonnes and not comparable to the benchmark.
    # We report both so the number is never ambiguous.
    rmse_raw_tonnes: float = 0.0
    mae_raw_tonnes: float = 0.0


def _normalize(rmse_raw: float, mae_raw: float, y_mean: float) -> tuple[float, float]:
    if y_mean <= 0:
        return rmse_raw, mae_raw
    return rmse_raw / y_mean, mae_raw / y_mean


def merge_prophet_effects(feature_df: pd.DataFrame, prophet_effects: pd.DataFrame) -> pd.DataFrame:
    merged = feature_df.merge(
        prophet_effects[["kecamatan_id", "record_date", "prophet_holiday_effect"]],
        on=["kecamatan_id", "record_date"],
        how="left",
    )
    missing = merged["prophet_holiday_effect"].isna().sum()
    if missing:
        logger.warning(
            "%d/%d rows missing Prophet effect after merge — filling with 0.0", missing, len(merged)
        )
        merged["prophet_holiday_effect"] = merged["prophet_holiday_effect"].fillna(0.0)
    return merged


def time_based_split(df: pd.DataFrame, test_fraction: float = 0.2) -> tuple[pd.DataFrame, pd.DataFrame]:
    """80/20 split by date, never by random row shuffling (proposal: 'time-based split')."""
    dates_sorted = sorted(df["record_date"].unique())
    split_idx = int(len(dates_sorted) * (1 - test_fraction))
    split_date = dates_sorted[split_idx]
    train = df[df["record_date"] < split_date].copy()
    test = df[df["record_date"] >= split_date].copy()
    return train, test


def walk_forward_cv(df: pd.DataFrame, n_folds: int = 5) -> list[dict]:
    """
    5-fold walk-forward CV on the training portion only (test set from
    time_based_split is never touched here). Each fold's validation block
    is strictly after its training block in time.
    """
    dates_sorted = sorted(df["record_date"].unique())
    n_dates = len(dates_sorted)
    fold_scores = []

    # Expanding window: fold i trains on the first (i+1)/(n_folds+1) of
    # dates and validates on the next 1/(n_folds+1) slice.
    segment = n_dates // (n_folds + 1)
    if segment < 5:
        logger.warning(
            "Training window too short (%d dates) for meaningful %d-fold walk-forward CV; "
            "results will be noisy. Needs a longer historical window.",
            n_dates,
            n_folds,
        )

    for fold in range(n_folds):
        train_end_idx = segment * (fold + 1)
        val_end_idx = min(segment * (fold + 2), n_dates)
        if train_end_idx >= val_end_idx or train_end_idx == 0:
            continue

        train_cutoff = dates_sorted[train_end_idx - 1]
        val_cutoff = dates_sorted[val_end_idx - 1]

        fold_train = df[df["record_date"] <= train_cutoff]
        fold_val = df[(df["record_date"] > train_cutoff) & (df["record_date"] <= val_cutoff)]

        if len(fold_train) < 50 or len(fold_val) < 10:
            continue

        X_train = fold_train[STACKED_FEATURE_COLUMNS]
        y_train = fold_train["target"]
        X_val = fold_val[STACKED_FEATURE_COLUMNS]
        y_val = fold_val["target"]

        model = xgb.XGBRegressor(**DEFAULT_XGB_PARAMS)
        model.fit(X_train, y_train)
        preds = model.predict(X_val)

        rmse_raw = float(np.sqrt(mean_squared_error(y_val, preds)))
        mae_raw = float(mean_absolute_error(y_val, preds))
        rmse_n, mae_n = _normalize(rmse_raw, mae_raw, float(y_val.mean()))

        fold_scores.append(
            {
                "fold": fold + 1,
                "train_end": str(train_cutoff),
                "val_end": str(val_cutoff),
                "n_train": len(fold_train),
                "n_val": len(fold_val),
                "rmse": round(rmse_n, 4),
                "mae": round(mae_n, 4),
                "rmse_raw_tonnes": round(rmse_raw, 3),
            }
        )
        logger.info(
            "Fold %d/%d: train<=%s val<=%s RMSE(norm)=%.4f",
            fold + 1, n_folds, train_cutoff, val_cutoff, rmse_n,
        )

    return fold_scores


def train_xgboost_ensemble(feature_df: pd.DataFrame) -> TrainingResult:
    """
    Full training routine: walk-forward CV report -> final fit on 80% ->
    single held-out evaluation on 20% test split. This mirrors exactly what
    the proposal describes as the validation methodology.
    """
    df = feature_df.dropna(subset=STACKED_FEATURE_COLUMNS + ["target"]).reset_index(drop=True)
    if df.empty:
        raise ValueError("Feature frame is empty after dropping NaNs — check upstream data.")

    train_df, test_df = time_based_split(df, test_fraction=0.2)
    logger.info("Time-based split: %d train rows, %d test rows", len(train_df), len(test_df))

    cv_scores = walk_forward_cv(train_df, n_folds=5)

    X_train = train_df[STACKED_FEATURE_COLUMNS]
    y_train = train_df["target"]
    X_test = test_df[STACKED_FEATURE_COLUMNS]
    y_test = test_df["target"]

    final_model = xgb.XGBRegressor(**DEFAULT_XGB_PARAMS)
    final_model.fit(X_train, y_train)

    preds = final_model.predict(X_test)
    rmse_raw = float(np.sqrt(mean_squared_error(y_test, preds)))
    mae_raw = float(mean_absolute_error(y_test, preds))
    r2 = float(r2_score(y_test, preds))
    rmse_n, mae_n = _normalize(rmse_raw, mae_raw, float(y_test.mean()))

    importance = dict(
        zip(STACKED_FEATURE_COLUMNS, [round(float(v), 5) for v in final_model.feature_importances_])
    )
    importance = dict(sorted(importance.items(), key=lambda kv: kv[1], reverse=True))

    result = TrainingResult(
        model=final_model,
        rmse=round(rmse_n, 4),
        mae=round(mae_n, 4),
        r2=round(r2, 4),
        n_features=len(STACKED_FEATURE_COLUMNS),
        n_training_samples=len(train_df),
        n_test_samples=len(test_df),
        cv_fold_scores=cv_scores,
        feature_importance=importance,
        rmse_raw_tonnes=round(rmse_raw, 3),
        mae_raw_tonnes=round(mae_raw, 3),
    )

    logger.info(
        "Final held-out eval: RMSE(norm)=%.4f RMSE(tonnes)=%.2f MAE(norm)=%.4f R2=%.4f "
        "[target<=%.3f, benchmark=%.3f]",
        result.rmse, result.rmse_raw_tonnes, result.mae, result.r2,
        settings.TARGET_RMSE, settings.BENCHMARK_RMSE,
    )
    if result.rmse > settings.TARGET_RMSE:
        logger.warning(
            "RMSE %.4f exceeds proposal target ceiling %.3f — model saved anyway "
            "(dashboard will display actual figure, not the target)",
            result.rmse, settings.TARGET_RMSE,
        )

    return result


def save_model_artifacts(result: TrainingResult, model_version: str, artifact_dir: str | None = None) -> Path:
    """
    Persists the fitted model + a metrics.json sidecar to ml_artifacts/.
    metrics.json is what the API reads to populate ForecastRun without
    needing to keep xgboost loaded in every process.
    """
    out_dir = Path(artifact_dir or settings.MODEL_ARTIFACT_DIR) / model_version
    out_dir.mkdir(parents=True, exist_ok=True)

    model_path = out_dir / "xgboost_model.json"
    result.model.save_model(str(model_path))

    metrics = {
        "model_version": model_version,
        "trained_at": result.trained_at.isoformat(),
        "rmse": result.rmse,
        "mae": result.mae,
        "r2": result.r2,
        "rmse_raw_tonnes": result.rmse_raw_tonnes,
        "mae_raw_tonnes": result.mae_raw_tonnes,
        "n_features": result.n_features,
        "n_training_samples": result.n_training_samples,
        "n_test_samples": result.n_test_samples,
        "cv_fold_scores": result.cv_fold_scores,
        "feature_importance": result.feature_importance,
        "feature_columns": STACKED_FEATURE_COLUMNS,
        "target_rmse": settings.TARGET_RMSE,
        "benchmark_rmse": settings.BENCHMARK_RMSE,
    }
    with open(out_dir / "metrics.json", "w") as f:
        json.dump(metrics, f, indent=2)

    logger.info("Saved model artifacts to %s", out_dir)
    return out_dir


def load_model(model_version: str, artifact_dir: str | None = None) -> tuple[xgb.XGBRegressor, dict]:
    out_dir = Path(artifact_dir or settings.MODEL_ARTIFACT_DIR) / model_version
    model = xgb.XGBRegressor()
    model.load_model(str(out_dir / "xgboost_model.json"))
    with open(out_dir / "metrics.json") as f:
        metrics = json.load(f)
    return model, metrics
