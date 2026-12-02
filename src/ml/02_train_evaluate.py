import json
import os
import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    cohen_kappa_score,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

DATASET_PATH = "data/processed/manisa_training_samples.csv"
ARTIFACTS_DIR = "src/ml/artifacts"

# Data leakage onlemi: CLC_LandCover girdi ozniteliklerine (X) dahil edilmez!
FEATURE_COLS = [
    "Elevation_m",
    "Slope_deg",
    "Aspect_deg",
    "Annual_Temp_C",
    "Annual_Precip_mm",
    "NDVI_Winter",
    "NDVI_Spring",
    "NDVI_Summer",
    "NDVI_Mean",
    "NDMI_Summer",
    "LST_Summer_C",
    "Soil_pH",
    "Soil_Clay_Pct",
]


def plot_confusion_matrices(results: dict, class_names: list, out_path: str):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5))

    for ax, (model_name, res) in zip(axes, results.items()):
        cm = np.array(res["confusion_matrix"])
        im = ax.imshow(cm, interpolation="nearest", cmap="YlGnBu")
        ax.set_title(
            f"{model_name}\nF1(Macro): {res['f1_macro']:.3f} | Kappa: {res['cohen_kappa']:.3f} | AUC: {res['roc_auc_ovr_macro']:.3f}",
            fontsize=10,
            fontweight="bold",
        )
        tick_marks = np.arange(len(class_names))
        ax.set_xticks(tick_marks)
        ax.set_xticklabels(class_names, rotation=30, ha="right")
        ax.set_yticks(tick_marks)
        ax.set_yticklabels(class_names)
        ax.set_xlabel("Tahmin Edilen Sinif")
        ax.set_ylabel("Gercek Sinif")

        thresh = cm.max() / 2.0
        for i in range(cm.shape[0]):
            for j in range(cm.shape[1]):
                ax.text(
                    j,
                    i,
                    format(cm[i, j], "d"),
                    ha="center",
                    va="center",
                    color="white" if cm[i, j] > thresh else "black",
                    fontsize=9,
                )

    fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.75)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close()


def plot_feature_importance(model, model_name: str, feature_names: list, out_path: str):
    importances = model.feature_importances_
    order = np.argsort(importances)

    plt.figure(figsize=(8.5, 5.5))
    plt.barh(np.array(feature_names)[order], importances[order], color="#2a9d8f")
    plt.xlabel("Oznitelik Onem Duzeyi (Feature Importance)")
    plt.title(f"En Iyi Model ({model_name}) - Uzaktan Algilama Parametre Onem Siralamasi")
    plt.grid(axis="x", linestyle="--", alpha=0.4)
    plt.tight_layout()
    plt.savefig(out_path, dpi=180)
    plt.close()


def train_and_evaluate():
    if not os.path.exists(DATASET_PATH):
        raise FileNotFoundError("Egitim veri seti bulunamadi. Once 01_prepare_dataset.py calistirin.")

    os.makedirs(ARTIFACTS_DIR, exist_ok=True)
    df = pd.read_csv(DATASET_PATH)

    X = df[FEATURE_COLS].values
    le = LabelEncoder()
    y = le.fit_transform(df["crop_label"].values)
    class_names = list(le.classes_)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, stratify=y, random_state=42
    )

    models = {
        "RandomForest": RandomForestClassifier(
            n_estimators=250,
            max_depth=14,
            min_samples_leaf=2,
            class_weight="balanced",
            random_state=42,
            n_jobs=-1,
        ),
        "XGBoost": XGBClassifier(
            n_estimators=250,
            max_depth=6,
            learning_rate=0.08,
            subsample=0.8,
            colsample_bytree=0.8,
            objective="multi:softprob",
            eval_metric="mlogloss",
            random_state=42,
            n_jobs=-1,
        ),
    }

    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    results = {}
    trained_models = {}

    for name, model in models.items():
        print(f"\n{'=' * 60}\n[EGITIM] {name} modeli egitiliyor...\n{'=' * 60}")
        cv_f1 = cross_val_score(model, X_train, y_train, cv=cv, scoring="f1_macro", n_jobs=-1)
        model.fit(X_train, y_train)

        y_pred = model.predict(X_test)
        y_proba = model.predict_proba(X_test)

        acc = accuracy_score(y_test, y_pred)
        f1_mac = f1_score(y_test, y_pred, average="macro")
        f1_w = f1_score(y_test, y_pred, average="weighted")
        kappa = cohen_kappa_score(y_test, y_pred)
        roc_auc_mac = roc_auc_score(y_test, y_proba, multi_class="ovr", average="macro")
        roc_auc_w = roc_auc_score(y_test, y_proba, multi_class="ovr", average="weighted")
        cm = confusion_matrix(y_test, y_pred)
        cls_report = classification_report(y_test, y_pred, target_names=class_names, output_dict=True)

        print(f"5-Fold CV F1 (Macro) : {cv_f1.mean():.4f} (+/- {cv_f1.std():.4f})")
        print(f"Test Accuracy        : {acc:.4f}")
        print(f"Test F1 (Macro)      : {f1_mac:.4f}")
        print(f"Test F1 (Weighted)   : {f1_w:.4f}")
        print(f"ROC-AUC (OvR Macro)  : {roc_auc_mac:.4f}")
        print(f"Cohen's Kappa        : {kappa:.4f}\n")
        print(classification_report(y_test, y_pred, target_names=class_names))

        trained_models[name] = model
        results[name] = {
            "cv_f1_macro_mean": round(float(cv_f1.mean()), 4),
            "cv_f1_macro_std": round(float(cv_f1.std()), 4),
            "accuracy": round(float(acc), 4),
            "f1_macro": round(float(f1_mac), 4),
            "f1_weighted": round(float(f1_w), 4),
            "roc_auc_ovr_macro": round(float(roc_auc_mac), 4),
            "roc_auc_ovr_weighted": round(float(roc_auc_w), 4),
            "cohen_kappa": round(float(kappa), 4),
            "confusion_matrix": cm.tolist(),
            "classification_report": cls_report,
        }

    # En iyi modeli F1 (Macro) ve Kappa ortalamasina gore sec
    best_model_name = max(
        results.keys(),
        key=lambda m: (results[m]["f1_macro"] + results[m]["cohen_kappa"]) / 2.0,
    )
    best_model = trained_models[best_model_name]

    # Backend (FastAPI) entegrasyonuna hazir tek paket olarak kaydet
    bundle = {
        "model_name": best_model_name,
        "model": best_model,
        "feature_names": FEATURE_COLS,
        "class_names": class_names,
    }
    model_path = os.path.join(ARTIFACTS_DIR, "best_crop_model.joblib")
    joblib.dump(bundle, model_path, compress=3)

    # Metrikleri ve grafikleri kaydet
    metrics_payload = {
        "best_model": best_model_name,
        "class_names": class_names,
        "feature_names": FEATURE_COLS,
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "models": results,
    }
    metrics_path = os.path.join(ARTIFACTS_DIR, "evaluation_metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics_payload, f, indent=2, ensure_ascii=False)

    cm_plot_path = os.path.join(ARTIFACTS_DIR, "confusion_matrix.png")
    fi_plot_path = os.path.join(ARTIFACTS_DIR, "feature_importance.png")
    plot_confusion_matrices(results, class_names, cm_plot_path)
    plot_feature_importance(best_model, best_model_name, FEATURE_COLS, fi_plot_path)

    model_size_mb = os.path.getsize(model_path) / (1024 * 1024)
    print(f"\n[OK] Secilen En Iyi Model: {best_model_name}")
    print(f"[OK] Model Paketi   : {model_path} ({model_size_mb:.2f} MB)")
    print(f"[OK] Metrik JSON    : {metrics_path}")
    print(f"[OK] Grafikler      : {cm_plot_path}, {fi_plot_path}")


if __name__ == "__main__":
    train_and_evaluate()