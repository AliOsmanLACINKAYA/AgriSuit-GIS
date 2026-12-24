import os
import numpy as np
import pandas as pd
import rasterio

RASTER_PATH = "data/processed/manisa_ml_stack_300m.tif"
OUTPUT_CSV = "data/processed/manisa_training_samples.csv"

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

POTENTIAL_FEATURES = [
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
AGRI_CLC_CODES = {211, 212, 221, 222, 223, 242, 243}


def trapezoid_score(
    values: np.ndarray,
    low_zero: float,
    opt_low: float,
    opt_high: float,
    high_zero: float,
) -> np.ndarray:
    arr = np.asarray(values, dtype=np.float64)
    scores = np.zeros_like(arr, dtype=np.float64)
    in_opt = (arr >= opt_low) & (arr <= opt_high)
    scores[in_opt] = 100.0
    if opt_low > low_zero:
        rising = (arr > low_zero) & (arr < opt_low)
        scores[rising] = 100.0 * (arr[rising] - low_zero) / (opt_low - low_zero)
    if high_zero > opt_high:
        falling = (arr > opt_high) & (arr < high_zero)
        scores[falling] = 100.0 * (high_zero - arr[falling]) / (high_zero - opt_high)
    return np.clip(scores, 0.0, 100.0)


def south_aspect_score(aspect_deg: np.ndarray, slope_deg: np.ndarray) -> np.ndarray:
    rad = np.deg2rad(np.asarray(aspect_deg, dtype=np.float64) - 180.0)
    sloped_score = 68.0 + 32.0 * ((np.cos(rad) + 1.0) / 2.0)
    return np.where(slope_deg < 2.5, 90.0, sloped_score)


def normalize_units_for_scoring(df: pd.DataFrame) -> dict[str, np.ndarray]:
    elev = df["Elevation_m"].to_numpy(dtype=np.float64)
    slope = df["Slope_deg"].to_numpy(dtype=np.float64)
    aspect = df["Aspect_deg"].to_numpy(dtype=np.float64)
    temp = df["Annual_Temp_C"].to_numpy(dtype=np.float64)
    precip = df["Annual_Precip_mm"].to_numpy(dtype=np.float64)
    ndmi = df["NDMI_Summer"].to_numpy(dtype=np.float64)
    lst = df["LST_Summer_C"].to_numpy(dtype=np.float64)
    ph = df["Soil_pH"].to_numpy(dtype=np.float64)
    clay = df["Soil_Clay_Pct"].to_numpy(dtype=np.float64)

    if np.nanmedian(temp) > 100.0:
        temp = temp - 273.15
    if np.nanmedian(lst) > 100.0:
        lst = lst - 273.15
    if np.nanmedian(ph) > 14.0:
        ph = ph / 10.0
    if np.nanmedian(clay) > 100.0:
        clay = clay / 10.0

    return {
        "elev": elev,
        "slope": slope,
        "aspect": aspect,
        "temp": temp,
        "precip": precip,
        "ndmi": ndmi,
        "lst": lst,
        "ph": ph,
        "clay": clay,
    }


def compute_crop_suitability_scores(df: pd.DataFrame) -> pd.DataFrame:
    u = normalize_units_for_scoring(df)
    clc = df["CLC_LandCover"].to_numpy(dtype=int)
    aspect_s = south_aspect_score(u["aspect"], u["slope"])

    grape_elev = trapezoid_score(u["elev"], 0.0, 60.0, 380.0, 820.0)
    grape_slope = trapezoid_score(u["slope"], -1.0, 0.0, 8.0, 20.0)
    grape_temp = trapezoid_score(u["temp"], 12.0, 15.2, 18.0, 21.0)
    grape = (
        0.20 * grape_elev
        + 0.16 * grape_slope
        + 0.20 * grape_temp
        + 0.12 * trapezoid_score(u["precip"], 320.0, 460.0, 650.0, 900.0)
        + 0.12 * trapezoid_score(u["ndmi"], -0.22, -0.02, 0.22, 0.48)
        + 0.08 * trapezoid_score(u["ph"], 5.5, 6.6, 7.8, 8.5)
        + 0.06 * trapezoid_score(u["clay"], 8.0, 16.0, 32.0, 50.0)
        + 0.06 * aspect_s
    )
    grape = (
        grape
        * (0.50 + 0.50 * (grape_slope / 100.0))
        * (0.72 + 0.28 * (grape_temp / 100.0))
        * 0.91
        + np.where(clc == 221, 3.5, 0.0)
    )

    olive_elev = trapezoid_score(u["elev"], 0.0, 120.0, 500.0, 860.0)
    olive_slope = trapezoid_score(u["slope"], -2.5, 3.5, 17.0, 29.0)
    olive_temp = trapezoid_score(u["temp"], 11.5, 14.8, 18.2, 21.5)
    olive_ndmi = trapezoid_score(u["ndmi"], -0.35, -0.18, 0.04, 0.26)
    olive = (
        0.16 * olive_elev
        + 0.22 * olive_slope
        + 0.20 * olive_temp
        + 0.10 * trapezoid_score(u["precip"], 280.0, 440.0, 720.0, 1000.0)
        + 0.14 * olive_ndmi
        + 0.06 * trapezoid_score(u["ph"], 5.5, 6.6, 8.0, 8.7)
        + 0.06 * trapezoid_score(u["clay"], 8.0, 15.0, 32.0, 52.0)
        + 0.06 * aspect_s
    )
    olive = (
        olive
        * (0.55 + 0.45 * (olive_temp / 100.0))
        * (0.70 + 0.30 * (olive_slope / 100.0))
        * 0.92
        + np.where(clc == 223, 3.5, 0.0)
    )

    wheat_elev = trapezoid_score(u["elev"], -20.0, 120.0, 780.0, 1250.0)
    wheat_slope = trapezoid_score(u["slope"], -1.0, 0.0, 7.0, 17.0)
    wheat_temp = trapezoid_score(u["temp"], 8.5, 12.0, 15.6, 19.5)
    wheat_ndmi = trapezoid_score(u["ndmi"], -0.30, -0.15, 0.08, 0.35)
    wheat = (
        0.15 * wheat_elev
        + 0.22 * wheat_slope
        + 0.20 * wheat_temp
        + 0.15 * trapezoid_score(u["precip"], 300.0, 450.0, 680.0, 960.0)
        + 0.10 * wheat_ndmi
        + 0.09 * trapezoid_score(u["ph"], 5.4, 6.2, 7.7, 8.5)
        + 0.09 * trapezoid_score(u["clay"], 10.0, 24.0, 42.0, 60.0)
    )
    wheat = (
        wheat
        * (0.45 + 0.55 * (wheat_slope / 100.0))
        * 0.90
        + np.where(np.isin(clc, [211, 212]), 3.0, 0.0)
    )

    sunflower_elev = trapezoid_score(u["elev"], -20.0, 20.0, 360.0, 780.0)
    sunflower_slope = trapezoid_score(u["slope"], -1.0, 0.0, 5.0, 14.0)
    sunflower_ndmi = trapezoid_score(u["ndmi"], -0.18, 0.04, 0.28, 0.55)
    sunflower = (
        0.16 * sunflower_elev
        + 0.22 * sunflower_slope
        + 0.14 * trapezoid_score(u["temp"], 12.0, 15.0, 18.2, 21.0)
        + 0.10 * trapezoid_score(u["precip"], 320.0, 460.0, 700.0, 960.0)
        + 0.18 * sunflower_ndmi
        + 0.08 * trapezoid_score(u["lst"], 24.0, 31.0, 41.0, 47.0)
        + 0.06 * trapezoid_score(u["ph"], 5.6, 6.3, 7.6, 8.4)
        + 0.06 * trapezoid_score(u["clay"], 10.0, 20.0, 36.0, 54.0)
    )
    sunflower = (
        sunflower
        * (0.45 + 0.55 * (sunflower_slope / 100.0))
        * (0.60 + 0.40 * (sunflower_ndmi / 100.0))
        * 0.90
        + np.where(clc == 212, 3.5, 0.0)
    )

    chickpea_elev = trapezoid_score(u["elev"], 50.0, 350.0, 950.0, 1380.0)
    chickpea_slope = trapezoid_score(u["slope"], -1.0, 0.0, 11.0, 21.0)
    chickpea_temp = trapezoid_score(u["temp"], 8.5, 11.5, 15.2, 18.8)
    chickpea_ndmi = trapezoid_score(u["ndmi"], -0.45, -0.24, -0.02, 0.20)
    chickpea = (
        0.24 * chickpea_elev
        + 0.14 * chickpea_slope
        + 0.20 * chickpea_temp
        + 0.14 * trapezoid_score(u["precip"], 260.0, 380.0, 560.0, 820.0)
        + 0.16 * chickpea_ndmi
        + 0.06 * trapezoid_score(u["ph"], 5.6, 6.5, 7.9, 8.6)
        + 0.06 * trapezoid_score(u["clay"], 8.0, 14.0, 30.0, 48.0)
    )
    chickpea = (
        chickpea
        * (0.55 + 0.45 * (chickpea_slope / 100.0))
        * (0.72 + 0.28 * (chickpea_elev / 100.0))
        * 0.92
        + np.where(clc == 211, 3.5, 0.0)
    )

    scores_df = pd.DataFrame(
        {
            "suit_chickpea": np.round(np.clip(chickpea, 5.0, 96.0), 2),
            "suit_grape": np.round(np.clip(grape, 5.0, 96.0), 2),
            "suit_olive": np.round(np.clip(olive, 5.0, 96.0), 2),
            "suit_sunflower": np.round(np.clip(sunflower, 5.0, 96.0), 2),
            "suit_wheat": np.round(np.clip(wheat, 5.0, 96.0), 2),
        },
        index=df.index,
    )
    return scores_df


def build_training_dataset(max_samples_per_dominant: int = 1500, random_state: int = 42) -> None:
    if not os.path.exists(RASTER_PATH):
        raise FileNotFoundError(
            f"{RASTER_PATH} bulunamadi. Once 'python src/rs_pipeline/04_build_ml_feature_stack.py' calistirin."
        )

    with rasterio.open(RASTER_PATH) as src:
        data = src.read()
        assert data.shape[0] == len(ALL_BANDS), f"14 bant bekleniyordu, {data.shape[0]} bant bulundu."

    pixels = data.reshape(len(ALL_BANDS), -1).T
    df = pd.DataFrame(pixels, columns=ALL_BANDS)

    valid_mask = (df > -9000).all(axis=1) & (~df.isna().any(axis=1))
    df = df[valid_mask].copy()
    df["CLC_LandCover"] = df["CLC_LandCover"].round().astype(int)

    agri_df = df[df["CLC_LandCover"].isin(AGRI_CLC_CODES)].copy()
    scores_df = compute_crop_suitability_scores(agri_df)
    target_cols = [f"suit_{c}" for c in CLASS_NAMES]
    agri_df = pd.concat([agri_df[POTENTIAL_FEATURES + ["CLC_LandCover"]], scores_df], axis=1)

    dominant_idx = np.argmax(agri_df[target_cols].to_numpy(), axis=1)
    agri_df["dominant_crop"] = [CLASS_NAMES[i] for i in dominant_idx]

    print(f"[BILGI] Gecerli toplam tarim pikseli: {len(agri_df)}")
    print("[BILGI] Ham Baskin Urun Dagilimi:")
    print(agri_df["dominant_crop"].value_counts())

    sampled_parts = []
    for _, group in agri_df.groupby("dominant_crop"):
        n = min(len(group), max_samples_per_dominant)
        sampled_parts.append(group.sample(n=n, random_state=random_state))

    final_df = pd.concat(sampled_parts, ignore_index=True)
    final_df = final_df.sample(frac=1.0, random_state=random_state).reset_index(drop=True)

    os.makedirs("data/processed", exist_ok=True)
    final_df.to_csv(OUTPUT_CSV, index=False)

    print("[OK] Cok Ciktili Bagimsiz Uygunluk Veri Seti Olusturuldu:")
    print(final_df["dominant_crop"].value_counts())
    print("[BILGI] Ortalama Uygunluk Skorlari (%):")
    print(final_df[target_cols].mean().round(2))
    print(f"[OK] Kayit Yeri: {OUTPUT_CSV} (Toplam {len(final_df)} ornek)")


if __name__ == "__main__":
    build_training_dataset()