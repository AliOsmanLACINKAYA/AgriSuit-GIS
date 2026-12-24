import json
import os
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
)
from sklearn.model_selection import KFold, cross_val_score, train_test_split
from sklearn.multioutput import MultiOutputRegressor
from xgboost import XGBRegressor

DATA_CSV = "data/processed/manisa_training_samples.csv"
ARTIFACTS_DIR = Path("src/ml/artifacts")

FEATURE_NAMES = [
    "Elevation_m",
    "Slope_deg",
    "Aspect_deg",
    "Annual_Temp_C",
    "Annual_Precip_mm",
    "NDMI_Summer",
    "LST_Summer_C",
    "Soil_pH",
    "Soil_Clay_Pct",
]

CLASS_NAMES = ["chickpea", "grape", "olive", "sunflower", "wheat"]
TARGET_COLS = [f"suit_{c}" for c in CLASS_NAMES]


def score_to_band(values: np.ndarray) -> np.ndarray:
    return np.where(values >= 75.0, 2, np.where(values >= 45.0, 1, 0))


def save_confusion_matrix_plot(cm: np.ndarray, model_name: str, out_path: Path) -> None:
    labels = ["Uygun Degil\n(<45%)", "Orta Uygun\n(45-75%)", "Cok Uygun\n(>=75%)"]
    fig, ax = plt.subplots(figsize=(6.5, 5.5))
    im = ax.imshow(cm, cmap="Greens")
    ax.figure.colorbar(im, ax=ax)
    ax.set_xticks(np.arange(len(labels)))
    ax.set_yticks(np.arange(len(labels)))
    ax.set_xticklabels(labels)
    ax.set_yticklabels(labels)
    ax.set_xlabel("Tahmin Edilen Sinif")
    ax.set_ylabel("Gercek Sinif")
    ax.set_title(f"{model_name} - 3 Sinifli Uygunluk Karisiklik Matrisi")

    thresh = cm.max() / 2.0 if cm.max() > 0 else 1.0
    for i in range(cm.shape[0]):
        for j in range(cm.shape[1]):
            ax.text(
                j,
                i,
                f"{cm[i, j]}",
                ha="center",
                va="center",
                color="white" if cm[i, j] > thresh else "black",
            )

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def save_feature_importance_plot(
    importances: np.ndarray, model_name: str, out_path: Path
) -> None:
    order = np.argsort(importances)
    fig, ax = plt.subplots(figsize=(7.5, 5.0))
    ax.barh([FEATURE_NAMES[i] for i in order], importances[order], color="#16a34a")
    ax.set_xlabel("Ortalama Onem Skoru")
    ax.set_title(f"{model_name} - Arazi Potansiyeli Oznitelik Onemi")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def evaluate_model(
    name: str,
    estimator: MultiOutputRegressor,
    X_train: pd.DataFrame,
    y_train: pd.DataFrame,
    X_test: pd.DataFrame,
    y_test: pd.DataFrame,
) -> tuple[MultiOutputRegressor, dict]:
    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    cv_r2 = cross_val_score(estimator, X_train, y_train, cv=kf, scoring="r2", n_jobs=-1)

    estimator.fit(X_train, y_train)
    preds = np.clip(estimator.predict(X_test), 0.0, 100.0)
    y_true = y_test.to_numpy(dtype=np.float64)

    per_crop = {}
    for idx, crop in enumerate(CLASS_NAMES):
        c_true = y_true[:, idx]
        c_pred = preds[:, idx]
        per_crop[crop] = {
            "r2": round(float(r2_score(c_true, c_pred)), 4),
            "rmse": round(float(np.sqrt(mean_squared_error(c_true, c_pred))), 4),
            "mae": round(float(mean_absolute_error(c_true, c_pred)), 4),
        }

    true_bands = score_to_band(y_true.ravel())
    pred_bands = score_to_band(preds.ravel())
    cm = confusion_matrix(true_bands, pred_bands, labels=[0, 1, 2])

    metrics = {
        "cv_r2_mean": round(float(np.mean(cv_r2)), 4),
        "cv_r2_std": round(float(np.std(cv_r2)), 4),
        "r2_macro": round(
            float(r2_score(y_true, preds, multioutput="uniform_average")), 4
        ),
        "rmse_macro": round(float(np.sqrt(mean_squared_error(y_true, preds))), 4),
        "mae_macro": round(float(mean_absolute_error(y_true, preds)), 4),
        "band_accuracy": round(float(accuracy_score(true_bands, pred_bands)), 4),
        "band_f1_macro": round(
            float(f1_score(true_bands, pred_bands, average="macro")), 4
        ),
        "confusion_matrix_3class": cm.tolist(),
        "per_crop": per_crop,
    }
    return estimator, metrics


def main() -> None:
    if not os.path.exists(DATA_CSV):
        raise FileNotFoundError(
            f"{DATA_CSV} bulunamadi. Once 'python src/ml/01_prepare_dataset.py' calistirin."
        )

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(DATA_CSV)

    X = df[FEATURE_NAMES].copy()
    y = df[TARGET_COLS].copy()
    stratify_col = df["dominant_crop"] if "dominant_crop" in df.columns else None

    X_train, X_test, y_train, y_test = train_test_split(
        X,
        y,
        test_size=0.20,
        random_state=42,
        stratify=stratify_col,
    )

    candidates = {
        "RandomForest": MultiOutputRegressor(
            RandomForestRegressor(
                n_estimators=180,
                max_depth=16,
                min_samples_leaf=3,
                random_state=42,
                n_jobs=-1,
            )
        ),
        "XGBoost": MultiOutputRegressor(
            XGBRegressor(
                n_estimators=220,
                max_depth=6,
                learning_rate=0.07,
                subsample=0.85,
                colsample_bytree=0.85,
                random_state=42,
                n_jobs=-1,
                objective="reg:squarederror",
            )
        ),
    }

    trained_models = {}
    all_metrics = {}
    for name, est in candidates.items():
        fitted, metrics = evaluate_model(name, est, X_train, y_train, X_test, y_test)
        trained_models[name] = fitted
        all_metrics[name] = metrics
        print(
            f"[SONUC] {name}: R2={metrics['r2_macro']} | RMSE={metrics['rmse_macro']} | "
            f"MAE={metrics['mae_macro']} | 3-Sinif F1={metrics['band_f1_macro']}"
        )

    best_name = max(all_metrics, key=lambda k: all_metrics[k]["r2_macro"])
    best_model = trained_models[best_name]

    bundle = {
        "model": best_model,
        "model_name": best_name,
        "task_type": "multi_output_suitability",
        "class_names": CLASS_NAMES,
        "feature_names": FEATURE_NAMES,
    }
    joblib.dump(bundle, ARTIFACTS_DIR / "best_crop_model.joblib")

    summary = {
        "best_model": best_name,
        "task_type": "multi_output_suitability",
        "class_names": CLASS_NAMES,
        "feature_names": FEATURE_NAMES,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "models": all_metrics,
    }
    (ARTIFACTS_DIR / "evaluation_metrics.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    cm = np.asarray(all_metrics[best_name]["confusion_matrix_3class"])
    save_confusion_matrix_plot(cm, best_name, ARTIFACTS_DIR / "confusion_matrix.png")

    importances = np.mean(
        [est.feature_importances_ for est in best_model.estimators_], axis=0
    )
    save_feature_importance_plot(
        importances, best_name, ARTIFACTS_DIR / "feature_importance.png"
    )

    print(
        f"[OK] En iyi model kaydedildi: {best_name} -> {ARTIFACTS_DIR / 'best_crop_model.joblib'}"
    )


if __name__ == "__main__":
    main()
