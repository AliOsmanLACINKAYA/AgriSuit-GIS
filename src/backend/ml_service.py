import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import psycopg2
import rasterio
from rasterio.mask import mask
from shapely.geometry import mapping, shape

try:
    from src.backend.agronomic_analytics import (
        build_agronomic_explanation,
        calculate_parcel_area,
    )
except ImportError:
    from agronomic_analytics import (
        build_agronomic_explanation,
        calculate_parcel_area,
    )

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = PROJECT_ROOT / "src" / "ml" / "artifacts" / "best_crop_model.joblib"
FEATURE_STACK_PATH = PROJECT_ROOT / "data" / "processed" / "manisa_ml_stack_300m.tif"
COG_DIR = PROJECT_ROOT / "data" / "processed" / "cog"

INTERMEDIATE_LAYER_CATALOG = [
    {
        "layer_key": "slope",
        "title_tr": "Eğim (Derece)",
        "layer_name": "manisa_slope",
        "cog_filename": "manisa_slope_cog.tif",
        "style": "agrisuit_slope",
    },
    {
        "layer_key": "ndvi_mean",
        "title_tr": "Ortalama NDVI",
        "layer_name": "manisa_ndvi_mean",
        "cog_filename": "manisa_ndvi_mean_cog.tif",
        "style": "agrisuit_ndvi",
    },
    {
        "layer_key": "annual_temp",
        "title_tr": "Yıllık Ortalama Sıcaklık (°C)",
        "layer_name": "manisa_annual_temp",
        "cog_filename": "manisa_annual_temp_cog.tif",
        "style": "agrisuit_temp",
    },
    {
        "layer_key": "annual_precip",
        "title_tr": "Yıllık Toplam Yağış (mm)",
        "layer_name": "manisa_annual_precip",
        "cog_filename": "manisa_annual_precip_cog.tif",
        "style": "agrisuit_precip",
    },
]


SUITABILITY_RASTER_PATH = (
    PROJECT_ROOT / "data" / "processed" / "manisa_suitability_probs_300m.tif"
)
GEOSERVER_URL = os.getenv("GEOSERVER_URL", "http://localhost:8080/geoserver")
GEOSERVER_WORKSPACE = os.getenv("GEOSERVER_WORKSPACE", "agrisuit")
DEFAULT_MANISA_BBOX = [27.14, 38.07, 29.06, 39.42]

AGRI_CLC_CODES = {211, 212, 221, 222, 223, 242, 243}

CROP_ID_MAP = {
    "1": "wheat",
    "2": "grape",
    "3": "olive",
    "4": "sunflower",
    "5": "chickpea",
    "wheat": "wheat",
    "grape": "grape",
    "olive": "olive",
    "sunflower": "sunflower",
    "chickpea": "chickpea",
}

CROP_LABELS_TR = {
    "wheat": "Buğday",
    "grape": "Üzüm (Bağ)",
    "olive": "Zeytin",
    "sunflower": "Ayçiçeği",
    "chickpea": "Nohut",
}


@lru_cache(maxsize=1)
def get_model_bundle() -> Dict[str, Any]:
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model dosyasi bulunamadi: {MODEL_PATH}")
    return joblib.load(MODEL_PATH)


def resolve_crop_code(crop_id: str) -> str:
    key = str(crop_id).strip().lower()
    if key not in CROP_ID_MAP:
        raise ValueError(f"Gecersiz crop_id: {crop_id}")
    return CROP_ID_MAP[key]


def get_suitability_layer_info(crop_id: str) -> Dict[str, Any]:
    crop_code = resolve_crop_code(crop_id)
    bundle = get_model_bundle()
    class_names: List[str] = list(bundle["class_names"])

    if crop_code not in class_names:
        raise ValueError(f"Urun model siniflarinda bulunamadi: {crop_code}")

    band_index = class_names.index(crop_code) + 1
    layer_name = f"{GEOSERVER_WORKSPACE}:manisa_suitability_{crop_code}"

    cog_filename = f"manisa_suitability_{crop_code}_cog.tif"
    response: Dict[str, Any] = {
        "crop_code": crop_code,
        "crop_name_tr": CROP_LABELS_TR.get(crop_code, crop_code),
        "model_name": bundle.get("model_name", "Unknown"),
        "band_index": band_index,
        "cog_file": cog_filename,
        "cog_available": (COG_DIR / cog_filename).exists(),
        "wms": {
            "url": f"{GEOSERVER_URL}/{GEOSERVER_WORKSPACE}/wms",
            "layers": layer_name,
            "service": "WMS",
            "version": "1.1.1",
            "format": "image/png",
            "transparent": True,
            "crs": "EPSG:4326",
        },
        "wmts": {
            "url": f"{GEOSERVER_URL}/gwc/service/wmts",
            "layer": layer_name,
            "service": "WMTS",
            "version": "1.0.0",
            "tile_matrix_set": "EPSG:900913",
            "format": "image/png",
        },
        "bbox": DEFAULT_MANISA_BBOX,
        "legend": [
            {"label": "Çok Uygun", "min_pct": 75.0, "max_pct": 100.0},
            {"label": "Orta Uygun", "min_pct": 45.0, "max_pct": 74.99},
            {"label": "Uygun Değil", "min_pct": 0.0, "max_pct": 44.99},
        ],
        "raster_available": False,
        "statistics": None,
    }

    if SUITABILITY_RASTER_PATH.exists():
        with rasterio.open(SUITABILITY_RASTER_PATH) as src:
            band = src.read(band_index)
            valid = band[(band > -9000) & (~np.isnan(band))]
            bounds = src.bounds
            response["bbox"] = [
                round(float(bounds.left), 5),
                round(float(bounds.bottom), 5),
                round(float(bounds.right), 5),
                round(float(bounds.top), 5),
            ]
            response["raster_available"] = True
            if valid.size > 0:
                total = float(valid.size)
                response["statistics"] = {
                    "min_pct": round(float(valid.min()), 2),
                    "mean_pct": round(float(valid.mean()), 2),
                    "max_pct": round(float(valid.max()), 2),
                    "high_suitability_area_ratio_pct": round(
                        float((valid >= 75.0).sum()) / total * 100.0, 2
                    ),
                    "medium_suitability_area_ratio_pct": round(
                        float(((valid >= 45.0) & (valid < 75.0)).sum()) / total * 100.0,
                        2,
                    ),
                    "low_suitability_area_ratio_pct": round(
                        float((valid < 45.0).sum()) / total * 100.0, 2
                    ),
                    "valid_pixel_count": int(valid.size),
                }

    return response


def check_postgis_constraints(geometry_dict: Dict[str, Any]) -> Dict[str, Any]:
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        return {"checked": False, "constraints": []}

    try:
        conn = psycopg2.connect(db_url, connect_timeout=3)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT constraint_type FROM land_constraints "
                    "WHERE ST_Intersects(geom, ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326))",
                    (json.dumps(geometry_dict),),
                )
                rows = cur.fetchall()
                return {"checked": True, "constraints": [row[0] for row in rows]}
        finally:
            conn.close()
    except Exception:
        return {"checked": False, "constraints": []}


ALL_STACK_BANDS = [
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


def _mask_feature_pixels(
    src: rasterio.DatasetReader,
    geom: Any,
    band_indices: List[int],
    all_touched: bool,
):
    out_image, _ = mask(
        src,
        [mapping(geom)],
        crop=True,
        nodata=-9999.0,
        filled=True,
        all_touched=all_touched,
    )
    selected_bands = out_image[band_indices]
    flat_features = selected_bands.reshape(len(band_indices), -1).T
    valid_mask = (flat_features > -9000).all(axis=1) & (
        ~np.isnan(flat_features).any(axis=1)
    )
    return out_image, flat_features, valid_mask


def extract_polygon_features(
    geometry_dict: Dict[str, Any], feature_names: List[str]
) -> Dict[str, Any]:
    if not FEATURE_STACK_PATH.exists():
        raise FileNotFoundError(
            "manisa_ml_stack_300m.tif bulunamadi. Lutfen raster dosyasini uretin veya istekte features gonderin."
        )

    geom = shape(geometry_dict)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("Gecersiz veya bos GeoJSON geometrisi.")

    with rasterio.open(FEATURE_STACK_PATH) as src:
        descriptions = list(src.descriptions or ())
        band_count = src.count
        band_indices: List[int] = []
        for name in feature_names:
            if name in descriptions:
                band_indices.append(descriptions.index(name))
            elif name in ALL_STACK_BANDS:
                band_indices.append(ALL_STACK_BANDS.index(name))
            else:
                raise ValueError(f"Rasterda oznitelik bandi bulunamadi: {name}")

        if band_count <= max(band_indices):
            raise ValueError(f"Raster bant sayisi yetersiz: {band_count}")

        sampling_mode = "pixel_center"
        out_image = None
        flat_features = None
        valid_mask = np.array([], dtype=bool)

        try:
            out_image, flat_features, valid_mask = _mask_feature_pixels(
                src, geom, band_indices, all_touched=False
            )
        except ValueError:
            pass

        if int(np.sum(valid_mask)) < 4:
            try:
                touched_img, touched_flat, touched_valid = _mask_feature_pixels(
                    src, geom, band_indices, all_touched=True
                )
                if int(np.sum(touched_valid)) > int(np.sum(valid_mask)):
                    out_image, flat_features, valid_mask = (
                        touched_img,
                        touched_flat,
                        touched_valid,
                    )
                    sampling_mode = "all_touched"
            except ValueError:
                pass

    if out_image is None or flat_features is None or not np.any(valid_mask):
        raise ValueError(
            "Secilen poligon Manisa calisma alani disinda veya gecerli piksel icermiyor."
        )

    valid_pixels = flat_features[valid_mask]
    mins = valid_pixels.min(axis=0)
    means = valid_pixels.mean(axis=0)
    maxs = valid_pixels.max(axis=0)
    extracted = {name: round(float(val), 4) for name, val in zip(feature_names, means)}
    feature_stats = {
        name: {
            "min": round(float(mn), 2),
            "mean": round(float(me), 2),
            "max": round(float(mx), 2),
        }
        for name, mn, me, mx in zip(feature_names, mins, means, maxs)
    }

    clc_index: Optional[int] = None
    if "CLC_LandCover" in descriptions:
        clc_index = descriptions.index("CLC_LandCover")
    elif band_count == len(ALL_STACK_BANDS):
        clc_index = ALL_STACK_BANDS.index("CLC_LandCover")
    elif band_count > max(band_indices) + 1:
        clc_index = band_count - 1

    dominant_clc: Optional[int] = None
    if clc_index is not None and clc_index < band_count:
        clc_flat = out_image[clc_index].reshape(-1)[valid_mask]
        clc_valid = clc_flat[(clc_flat > 0) & (~np.isnan(clc_flat))].round().astype(int)
        if clc_valid.size > 0:
            values, counts = np.unique(clc_valid, return_counts=True)
            dominant_clc = int(values[np.argmax(counts)])

    return {
        "features": extracted,
        "feature_stats": feature_stats,
        "dominant_clc": dominant_clc,
        "pixel_count": int(valid_pixels.shape[0]),
        "sampling_mode": sampling_mode,
    }


def analyze_polygon_suitability(
    geometry_dict: Dict[str, Any],
    custom_features: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    geom = shape(geometry_dict)
    if geom.is_empty or not geom.is_valid:
        raise ValueError("Gecersiz GeoJSON geometrisi.")

    bundle = get_model_bundle()
    model = bundle["model"]
    feature_names: List[str] = list(bundle["feature_names"])
    class_names: List[str] = list(bundle["class_names"])

    postgis_result = check_postgis_constraints(geometry_dict)
    restrictions: List[str] = list(postgis_result["constraints"])

    dominant_clc: Optional[int] = None
    pixel_count: Optional[int] = None
    sampling_mode = "request_payload"

    if custom_features is not None:
        missing = [col for col in feature_names if col not in custom_features]
        if missing:
            raise ValueError(f"Eksik oznitelik alanlari: {', '.join(missing)}")
        features_dict = {col: float(custom_features[col]) for col in feature_names}
        feature_stats = {
            col: {
                "min": round(float(val), 2),
                "mean": round(float(val), 2),
                "max": round(float(val), 2),
            }
            for col, val in features_dict.items()
        }
        data_source = "request_payload"
    else:
        extracted_info = extract_polygon_features(geometry_dict, feature_names)
        features_dict = extracted_info["features"]
        feature_stats = extracted_info.get("feature_stats", {})
        dominant_clc = extracted_info["dominant_clc"]
        pixel_count = extracted_info["pixel_count"]
        sampling_mode = extracted_info.get("sampling_mode", "pixel_center")
        data_source = "manisa_ml_stack_300m.tif"

    if features_dict["Slope_deg"] > 22.0 and "ASIRI_EGIM" not in restrictions:
        restrictions.append("ASIRI_EGIM")

    if dominant_clc is not None and dominant_clc not in AGRI_CLC_CODES:
        if "TARIM_DISI_ARAZI" not in restrictions:
            restrictions.append("TARIM_DISI_ARAZI")

    is_eligible = len(restrictions) == 0

    x_vec = np.asarray(
        [[float(features_dict[col]) for col in feature_names]], dtype=np.float64
    )
    if bundle.get("task_type") == "multi_output_suitability":
        scores = np.clip(
            np.asarray(model.predict(x_vec), dtype=np.float64)[0], 0.0, 100.0
        )
    else:
        scores = np.asarray(model.predict_proba(x_vec), dtype=np.float64)[0] * 100.0

    predictions = sorted(
        [
            {
                "crop_code": code,
                "crop_name_tr": CROP_LABELS_TR.get(code, code),
                "suitability_pct": round(float(score), 2),
            }
            for code, score in zip(class_names, scores)
        ],
        key=lambda item: item["suitability_pct"],
        reverse=True,
    )

    centroid = geom.centroid
    recommended_crop = predictions[0] if is_eligible else None
    parcel_metrics = calculate_parcel_area(geometry_dict)
    explanation = build_agronomic_explanation(
        recommended_crop=recommended_crop,
        features=features_dict,
        restrictions=restrictions,
    )

    return {
        "is_agricultural_eligible": is_eligible,
        "restrictions": restrictions,
        "postgis_checked": postgis_result["checked"],
        "dominant_clc_code": dominant_clc,
        "recommended_crop": recommended_crop,
        "predictions": predictions,
        "extracted_features": features_dict,
        "feature_stats": feature_stats,
        "parcel_metrics": parcel_metrics,
        "explanation": explanation,
        "metadata": {
            "model_name": bundle.get("model_name", "Unknown"),
            "feature_source": data_source,
            "analyzed_pixel_count": pixel_count,
            "sampling_mode": sampling_mode,
            "centroid": {
                "lon": round(float(centroid.x), 6),
                "lat": round(float(centroid.y), 6),
            },
        },
    }


def get_layers_catalog() -> Dict[str, Any]:
    bundle = get_model_bundle()
    class_names: List[str] = list(bundle["class_names"])

    suitability_layers = []
    for crop_code in class_names:
        layer_name = f"{GEOSERVER_WORKSPACE}:manisa_suitability_{crop_code}"
        cog_filename = f"manisa_suitability_{crop_code}_cog.tif"
        suitability_layers.append(
            {
                "layer_key": crop_code,
                "title_tr": f"{CROP_LABELS_TR.get(crop_code, crop_code)} Uygunluk Haritası",
                "cog_file": cog_filename,
                "cog_available": (COG_DIR / cog_filename).exists(),
                "style": f"{GEOSERVER_WORKSPACE}:agrisuit_suitability",
                "wms": {
                    "url": f"{GEOSERVER_URL}/{GEOSERVER_WORKSPACE}/wms",
                    "layers": layer_name,
                    "format": "image/png",
                    "transparent": True,
                },
                "wmts": {
                    "url": f"{GEOSERVER_URL}/gwc/service/wmts",
                    "layer": layer_name,
                    "tile_matrix_set": "EPSG:900913",
                    "format": "image/png",
                },
            }
        )

    intermediate_layers = []
    for item in INTERMEDIATE_LAYER_CATALOG:
        layer_name = f"{GEOSERVER_WORKSPACE}:{item['layer_name']}"
        cog_filename = item["cog_filename"]
        intermediate_layers.append(
            {
                "layer_key": item["layer_key"],
                "title_tr": item["title_tr"],
                "cog_file": cog_filename,
                "cog_available": (COG_DIR / cog_filename).exists(),
                "style": f"{GEOSERVER_WORKSPACE}:{item['style']}",
                "wms": {
                    "url": f"{GEOSERVER_URL}/{GEOSERVER_WORKSPACE}/wms",
                    "layers": layer_name,
                    "format": "image/png",
                    "transparent": True,
                },
                "wmts": {
                    "url": f"{GEOSERVER_URL}/gwc/service/wmts",
                    "layer": layer_name,
                    "tile_matrix_set": "EPSG:900913",
                    "format": "image/png",
                },
            }
        )

    return {
        "workspace": GEOSERVER_WORKSPACE,
        "bbox": DEFAULT_MANISA_BBOX,
        "suitability_layers": suitability_layers,
        "intermediate_layers": intermediate_layers,
    }
