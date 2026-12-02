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

# CORINE tarim siniflari (211: Kuru tarim, 212: Sulu tarim, 221: Bag, 222: Meyve, 223: Zeytin, 242-243: Karisik tarim)
AGRI_CLC_CODES = {211, 212, 221, 222, 223, 242, 243}
ARABLE_CLC_CODES = {211, 212, 242, 243}


def build_training_dataset(max_samples_per_class: int = 1200, random_state: int = 42):
    if not os.path.exists(RASTER_PATH):
        raise FileNotFoundError(
            f"{RASTER_PATH} bulunamadi. Once 'python src/rs_pipeline/04_build_ml_feature_stack.py' calistirin."
        )

    with rasterio.open(RASTER_PATH) as src:
        data = src.read()  # (14, H, W)
        assert data.shape[0] == len(
            ALL_BANDS
        ), f"14 bant bekleniyordu, {data.shape[0]} bant bulundu."

    # (H * W, 14) tablosuna donustur
    pixels = data.reshape(len(ALL_BANDS), -1).T
    df = pd.DataFrame(pixels, columns=ALL_BANDS)

    # Gecersiz (-9999 / NaN) pikselleri ve tarim disi alanlari (orman, su, sehir) ele
    valid_mask = (df > -9000).all(axis=1) & (~df.isna().any(axis=1))
    df = df[valid_mask].copy()
    df["CLC_LandCover"] = df["CLC_LandCover"].round().astype(int)

    agri_df = df[df["CLC_LandCover"].isin(AGRI_CLC_CODES)].copy()
    print(f"[BILGI] Gecerli toplam tarim pikseli: {len(agri_df)}")

    # Mevsimsel fenoloji farklari
    agri_df["NDVI_Spring_Summer_Diff"] = agri_df["NDVI_Spring"] - agri_df["NDVI_Summer"]
    agri_df["crop_label"] = None

    # 1. Uzum (Bag) -> CORINE 221
    agri_df.loc[agri_df["CLC_LandCover"] == 221, "crop_label"] = "grape"

    # 2. Zeytin -> CORINE 223
    agri_df.loc[agri_df["CLC_LandCover"] == 223, "crop_label"] = "olive"

    # 3. Ekilebilir tarim alanlarinda mevsimsel fenoloji + ekolojik desen ile ayrim
    arable_mask = (
        agri_df["CLC_LandCover"].isin(ARABLE_CLC_CODES) & agri_df["crop_label"].isna()
    )

    # Aycicegi: Duz/sulu ova, yazin yuksek NDVI ve nem (NDMI), ilkbahardan yaza vejetasyon artisi
    sunflower_mask = (
        arable_mask
        & (agri_df["Slope_deg"] <= 7.0)
        & (
            agri_df["NDVI_Summer"]
            >= agri_df.loc[arable_mask, "NDVI_Summer"].quantile(0.72)
        )
        & (agri_df["NDVI_Summer"] > agri_df["NDVI_Spring"] - 0.02)
        & (agri_df["NDVI_Winter"] < 0.30)
    )
    agri_df.loc[sunflower_mask, "crop_label"] = "sunflower"

    # Nohut: Yuksek plato / yari kurak gecis kusagi (Kula-Demirci-Gordes-Selendi kusagi)
    chickpea_mask = (
        arable_mask
        & agri_df["crop_label"].isna()
        & (agri_df["Elevation_m"] >= 400)
        & (agri_df["Annual_Precip_mm"] <= 620)
        & (agri_df["Slope_deg"] <= 14.0)
        & (
            agri_df["NDVI_Summer"]
            <= agri_df.loc[arable_mask, "NDVI_Summer"].quantile(0.55)
        )
    )
    agri_df.loc[chickpea_mask, "crop_label"] = "chickpea"

    # Bugday: Kislik tahil - ilkbaharda yuksek NDVI, yazin hasat nedeniyle keskin NDVI dususu
    wheat_mask = (
        arable_mask
        & agri_df["crop_label"].isna()
        & (agri_df["Slope_deg"] <= 10.0)
        & (
            agri_df["NDVI_Spring_Summer_Diff"]
            >= agri_df.loc[arable_mask, "NDVI_Spring_Summer_Diff"].quantile(0.55)
        )
        & (agri_df["NDVI_Spring"] >= 0.28)
    )
    agri_df.loc[wheat_mask, "crop_label"] = "wheat"

    labeled_df = agri_df.dropna(subset=["crop_label"]).copy()
    print("\n[BILGI] Ham Sinif Dagilimi:")
    print(labeled_df["crop_label"].value_counts())

    # Sinif dengesizligini onlemek icin her siniftan dengeli orneklem al
    sampled_parts = []
    for crop, group in labeled_df.groupby("crop_label"):
        n = min(len(group), max_samples_per_class)
        sampled_parts.append(group.sample(n=n, random_state=random_state))

    final_df = pd.concat(sampled_parts, ignore_index=True)
    # Gecici yardimci kolonu cikar; CLC_LandCover referans olarak kalsin (egitimde X'e alinmayacak)
    final_df = final_df.drop(columns=["NDVI_Spring_Summer_Diff"])

    os.makedirs("data/processed", exist_ok=True)
    final_df.to_csv(OUTPUT_CSV, index=False)

    print("\n[OK] Dengelenmis Egitim Veri Seti Olusturuldu:")
    print(final_df["crop_label"].value_counts())
    print(f"[OK] Kayit Yeri: {OUTPUT_CSV} (Toplam {len(final_df)} ornek)")


if __name__ == "__main__":
    build_training_dataset()
