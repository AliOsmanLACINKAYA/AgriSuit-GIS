import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import rasterio

RASTER_PATH = Path("data/processed/manisa_ml_stack_300m.tif")
MODEL_PATH = Path("src/ml/artifacts/best_crop_model.joblib")
OUTPUT_RASTER = Path("data/processed/manisa_suitability_probs_300m.tif")

ALL_BANDS = [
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
    "CLC_LandCover",
]


def resolve_feature_indices(
    src: rasterio.DatasetReader, feature_names: list[str]
) -> list[int]:
    descriptions = list(src.descriptions or ())
    indices = []
    for name in feature_names:
        if name in descriptions:
            indices.append(descriptions.index(name))
        elif name in ALL_BANDS:
            indices.append(ALL_BANDS.index(name))
        else:
            raise ValueError(f"Oznitelik bandi bulunamadi: {name}")
    return indices


def predict_suitability_raster(batch_size: int = 50000) -> None:
    if not RASTER_PATH.exists():
        raise FileNotFoundError(f"{RASTER_PATH} bulunamadi.")
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"{MODEL_PATH} bulunamadi.")

    bundle = joblib.load(MODEL_PATH)
    model = bundle["model"]
    class_names = list(bundle["class_names"])
    feature_names = list(bundle["feature_names"])
    task_type = bundle.get("task_type", "multiclass")

    with rasterio.open(RASTER_PATH) as src:
        band_indices = resolve_feature_indices(src, feature_names)
        raw_stack = src.read()
        height, width = src.height, src.width
        profile = src.profile.copy()

    selected = raw_stack[band_indices, :, :]
    flat = selected.reshape(len(feature_names), -1).T
    valid_mask = np.all(flat > -9000.0, axis=1) & (~np.isnan(flat).any(axis=1))

    n_pixels = flat.shape[0]
    out_flat = np.full((n_pixels, len(class_names)), -9999.0, dtype=np.float32)

    valid_idx = np.where(valid_mask)[0]
    for start in range(0, len(valid_idx), batch_size):
        chunk_idx = valid_idx[start : start + batch_size]
        chunk_df = pd.DataFrame(flat[chunk_idx], columns=feature_names)
        if task_type == "multi_output_suitability":
            preds = np.clip(model.predict(chunk_df), 0.0, 100.0)
        else:
            preds = model.predict_proba(chunk_df) * 100.0
        out_flat[chunk_idx] = preds.astype(np.float32)

    out_cube = out_flat.T.reshape(len(class_names), height, width)

    os.makedirs(OUTPUT_RASTER.parent, exist_ok=True)
    profile.update(
        driver="GTiff",
        count=len(class_names),
        dtype="float32",
        nodata=-9999.0,
        compress="deflate",
    )

    with rasterio.open(OUTPUT_RASTER, "w", **profile) as dst:
        for i, crop in enumerate(class_names, start=1):
            dst.write(out_cube[i - 1], i)
            dst.set_band_description(i, f"Suitability_{crop}")

    print(f"[OK] Uygunluk rasteri olusturuldu: {OUTPUT_RASTER}")
    for i, crop in enumerate(class_names):
        vals = out_cube[i][out_cube[i] > -9000.0]
        print(
            f"  - {crop}: ort=%{vals.mean():.2f}, >=75%: %{(vals >= 75).mean() * 100:.2f}, "
            f"45-75%: %{((vals >= 45) & (vals < 75)).mean() * 100:.2f}"
        )


if __name__ == "__main__":
    predict_suitability_raster()
