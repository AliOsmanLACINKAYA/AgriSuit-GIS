import os
import joblib
import numpy as np
import rasterio

MODEL_PATH = "src/ml/artifacts/best_crop_model.joblib"
INPUT_STACK = "data/processed/manisa_ml_stack_300m.tif"
OUTPUT_PROBS_TIF = "data/processed/manisa_suitability_probs_300m.tif"

CROP_LABELS_TR = {
    "wheat": "Buğday",
    "grape": "Üzüm (Bağ)",
    "olive": "Zeytin",
    "sunflower": "Ayçiçeği",
    "chickpea": "Nohut",
}


def load_model_bundle(model_path: str = MODEL_PATH) -> dict:
    if not os.path.exists(model_path):
        raise FileNotFoundError(f"Model dosyasi bulunamadi: {model_path}")
    return joblib.load(model_path)


def predict_point_suitability(feature_dict: dict, bundle: dict = None) -> list[dict]:
    """
    FastAPI backend entegrasyonu icin tek bir arazi/poligon ortalama
    ozelliklerinden 5 urunun uygunluk yuzdelerini sirali olarak doner.
    """
    if bundle is None:
        bundle = load_model_bundle()

    model = bundle["model"]
    feature_names = bundle["feature_names"]
    class_names = bundle["class_names"]

    x_vec = np.array(
        [[float(feature_dict[col]) for col in feature_names]], dtype=np.float32
    )
    probs = model.predict_proba(x_vec)[0]

    ranked = [
        {
            "crop_code": code,
            "crop_name_tr": CROP_LABELS_TR.get(code, code),
            "suitability_pct": round(float(prob) * 100.0, 2),
        }
        for code, prob in zip(class_names, probs)
    ]
    return sorted(ranked, key=lambda item: item["suitability_pct"], reverse=True)


def generate_suitability_raster():
    bundle = load_model_bundle()
    model = bundle["model"]
    feature_names = bundle["feature_names"]
    class_names = bundle["class_names"]

    with rasterio.open(INPUT_STACK) as src:
        profile = src.profile.copy()
        # Ilk 13 bant model girdisi (14. bant CORINE referansi)
        features = src.read(list(range(1, len(feature_names) + 1)))  # (13, H, W)
        n_features, height, width = features.shape

    flat = features.reshape(n_features, -1).T
    valid_mask = (flat > -9000).all(axis=1) & (~np.isnan(flat).any(axis=1))

    n_classes = len(class_names)
    out_probs = np.full((flat.shape[0], n_classes), -9999.0, dtype=np.float32)

    print(
        f"[BILGI] {valid_mask.sum()} gecerli piksel uzerinde olasilik tahmini yapiliyor..."
    )
    # Bellek dostu parcali (batch) tahmin
    valid_indices = np.where(valid_mask)[0]
    batch_size = 50000
    for start in range(0, len(valid_indices), batch_size):
        idx = valid_indices[start : start + batch_size]
        probs = model.predict_proba(flat[idx]) * 100.0
        out_probs[idx] = probs.astype(np.float32)

    out_cube = out_probs.T.reshape(n_classes, height, width)

    profile.update(
        count=n_classes,
        dtype="float32",
        nodata=-9999.0,
        compress="lzw",
    )

    os.makedirs("data/processed", exist_ok=True)
    with rasterio.open(OUTPUT_PROBS_TIF, "w", **profile) as dst:
        dst.write(out_cube)
        for band_idx, crop_code in enumerate(class_names, start=1):
            dst.set_band_description(band_idx, f"{crop_code}_suitability_pct")

    size_mb = os.path.getsize(OUTPUT_PROBS_TIF) / (1024 * 1024)
    print(
        f"[OK] 5 bantli uygunluk olasilik haritasi uretildi: {OUTPUT_PROBS_TIF} ({size_mb:.2f} MB)"
    )
    print(
        "[OK] Bant Siralamasi:",
        [f"{i}: {c}" for i, c in enumerate(class_names, start=1)],
    )


if __name__ == "__main__":
    generate_suitability_raster()

    # FastAPI entegrasyonu icin ornek bir Salihli Ovasi nokta testi
    sample_plain = {
        "Elevation_m": 115.0,
        "Slope_deg": 2.1,
        "Aspect_deg": 180.0,
        "Annual_Temp_C": 16.8,
        "Annual_Precip_mm": 570.0,
        "NDVI_Winter": 0.22,
        "NDVI_Spring": 0.62,
        "NDVI_Summer": 0.35,
        "NDVI_Mean": 0.42,
        "NDMI_Summer": 0.12,
        "LST_Summer_C": 37.5,
        "Soil_pH": 7.4,
        "Soil_Clay_Pct": 28.0,
    }
    print("\n[TEST] Ornek Parsel Tahmin Ciktisi:")
    for row in predict_point_suitability(sample_plain):
        print(f"  - {row['crop_name_tr']:<12}: %{row['suitability_pct']:.2f}")
