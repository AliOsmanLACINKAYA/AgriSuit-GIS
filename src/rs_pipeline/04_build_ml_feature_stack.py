import os
import ee
import requests

GEE_PROJECT_ID = "agrisuit-gis"


def init_gee():
    try:
        ee.Initialize(project=GEE_PROJECT_ID)
        print(f"[OK] GEE baglantisi kuruldu ({GEE_PROJECT_ID}).")
    except Exception:
        ee.Authenticate()
        ee.Initialize(project=GEE_PROJECT_ID)


def get_manisa_roi():
    admin1 = ee.FeatureCollection("FAO/GAUL/2015/level1")
    return admin1.filter(
        ee.Filter.And(
            ee.Filter.eq("ADM0_NAME", "Turkey"),
            ee.Filter.eq("ADM1_NAME", "Manisa"),
        )
    ).geometry()


def mask_landsat_sr(image):
    """Landsat 8/9 C2 L2 bulut maskelemesi + optik/termal olceklendirme."""
    qa = image.select("QA_PIXEL")
    mask = qa.bitwiseAnd(1 << 4).eq(0).And(qa.bitwiseAnd(1 << 3).eq(0))

    optical = image.select("SR_B.*").multiply(0.0000275).add(-0.2)
    thermal_c = (
        image.select("ST_B10")
        .multiply(0.00341802)
        .add(149.0)
        .subtract(273.15)
        .rename("LST_C")
    )
    return image.addBands(optical, None, True).addBands(thermal_c).updateMask(mask)


def create_14band_feature_stack(roi):
    # 1. Topografya (SRTM 30m): Rakim, Egim, Baki
    dem = ee.Image("USGS/SRTMGL1_003").clip(roi).rename("Elevation_m")
    terrain = ee.Terrain.products(dem)
    slope = terrain.select("slope").rename("Slope_deg")
    aspect = terrain.select("aspect").rename("Aspect_deg")

    # 2. Iklim (WorldClim BIO): Yillik Sicaklik ve Yagis
    bioclim = ee.Image("WORLDCLIM/V1/BIO").clip(roi)
    annual_temp = bioclim.select("bio01").multiply(0.1).rename("Annual_Temp_C")
    annual_precip = bioclim.select("bio12").rename("Annual_Precip_mm")

    # 3. Zamansal Landsat 8/9 (2023-2025): Mevsimsel & Ortalama NDVI, NDMI, LST
    l8_l9 = (
        ee.ImageCollection("LANDSAT/LC08/C02/T1_L2")
        .merge(ee.ImageCollection("LANDSAT/LC09/C02/T1_L2"))
        .filterBounds(roi)
        .filterDate("2023-01-01", "2025-12-31")
        .map(mask_landsat_sr)
    )

    def add_indices(img):
        ndvi = img.normalizedDifference(["SR_B5", "SR_B4"]).rename("NDVI")
        ndmi = img.normalizedDifference(["SR_B5", "SR_B6"]).rename("NDMI")
        return img.addBands([ndvi, ndmi])

    col = l8_l9.map(add_indices)

    ndvi_winter = (
        col.filter(ee.Filter.calendarRange(1, 2, "month"))
        .select("NDVI")
        .median()
        .rename("NDVI_Winter")
    )
    ndvi_spring = (
        col.filter(ee.Filter.calendarRange(4, 5, "month"))
        .select("NDVI")
        .median()
        .rename("NDVI_Spring")
    )
    ndvi_summer = (
        col.filter(ee.Filter.calendarRange(7, 8, "month"))
        .select("NDVI")
        .median()
        .rename("NDVI_Summer")
    )
    ndvi_mean = col.select("NDVI").mean().rename("NDVI_Mean")
    ndmi_summer = (
        col.filter(ee.Filter.calendarRange(7, 8, "month"))
        .select("NDMI")
        .median()
        .rename("NDMI_Summer")
    )
    lst_summer = (
        col.filter(ee.Filter.calendarRange(7, 8, "month"))
        .select("LST_C")
        .median()
        .rename("LST_Summer_C")
    )

    # 4. Toprak Ozellikleri (OpenLandMap 250m - Yuzey 0 cm): Toprak pH ve Kil Orani (%)
    soil_ph = (
        ee.Image("OpenLandMap/SOL/SOL_PH-H2O_USDA-4C1A2A_M/v02")
        .select("b0")
        .multiply(0.1)
        .clip(roi)
        .rename("Soil_pH")
    )
    soil_clay = (
        ee.Image("OpenLandMap/SOL/SOL_CLAY-WFRACTION_USDA-3A1A1A_M/v02")
        .select("b0")
        .clip(roi)
        .rename("Soil_Clay_Pct")
    )

    # 5. Arazi Ortusu Sinifi (Copernicus CORINE 2018 - 100m)
    corine = (
        ee.Image("COPERNICUS/CORINE/V20/100m/2018")
        .select("landcover")
        .clip(roi)
        .rename("CLC_LandCover")
    )

    # 14 Bantli Oznitelik Kupu
    stack = (
        ee.Image.cat(
            [
                dem,
                slope,
                aspect,
                annual_temp,
                annual_precip,
                ndvi_winter,
                ndvi_spring,
                ndvi_summer,
                ndvi_mean,
                ndmi_summer,
                lst_summer,
                soil_ph,
                soil_clay,
                corine,
            ]
        )
        .clip(roi)
        .unmask(-9999)
        .toFloat()
    )
    return stack


def download_ml_stack(stack, roi, scale=300):
    """300m cozunurlukte (~13 MB) 14 bantli ML oznitelik kupunu indirir."""
    os.makedirs("data/processed", exist_ok=True)
    out_path = f"data/processed/manisa_ml_stack_{scale}m.tif"

    print(
        f"[BILGI] 14 bantli ML oznitelik kupu ({scale}m) indiriliyor (yaklasik 25-45 sn)..."
    )
    url = stack.getDownloadURL(
        {
            "name": f"manisa_ml_stack_{scale}m",
            "scale": scale,
            "crs": "EPSG:4326",
            "region": roi,
            "format": "GEO_TIFF",
        }
    )
    resp = requests.get(url, timeout=300)
    resp.raise_for_status()

    with open(out_path, "wb") as f:
        f.write(resp.content)

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"[OK] Dosya kaydedildi: {out_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    init_gee()
    roi = get_manisa_roi()
    feature_stack = create_14band_feature_stack(roi)
    print("[OK] 14 Bant Siralamasi:", feature_stack.bandNames().getInfo())
    download_ml_stack(feature_stack, roi, scale=300)
