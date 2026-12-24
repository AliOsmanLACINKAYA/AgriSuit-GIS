from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Dict

from shapely.geometry import GeometryCollection, mapping, shape
from shapely.ops import unary_union

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STUDY_AREA_PATH = PROJECT_ROOT / "data" / "sample" / "manisa_boundary.geojson"
STUDY_AREA_NAME = "Manisa Gediz Havzası"


def _extract_polygonal(geom: Any) -> Any:
    if geom.is_empty:
        return geom
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    if geom.geom_type == "GeometryCollection":
        polys = [
            part
            for part in geom.geoms
            if part.geom_type in ("Polygon", "MultiPolygon") and not part.is_empty
        ]
        if not polys:
            return GeometryCollection()
        return unary_union(polys)
    return GeometryCollection()


@lru_cache(maxsize=1)
def get_study_area_geometry() -> Any:
    if not STUDY_AREA_PATH.exists():
        raise FileNotFoundError(
            f"Calisma alani sinir dosyasi bulunamadi: {STUDY_AREA_PATH}"
        )
    raw = json.loads(STUDY_AREA_PATH.read_text(encoding="utf-8"))
    raw_type = raw.get("type")
    if raw_type == "FeatureCollection":
        geoms = [
            shape(feat["geometry"])
            for feat in raw.get("features", [])
            if feat.get("geometry")
        ]
        combined = unary_union(geoms)
    elif raw_type == "Feature":
        combined = shape(raw["geometry"])
    else:
        combined = shape(raw)
    if not combined.is_valid:
        combined = combined.buffer(0)
    return combined


def get_study_area_metadata() -> Dict[str, Any]:
    study_geom = get_study_area_geometry()
    minx, miny, maxx, maxy = study_geom.bounds
    return {
        "name": STUDY_AREA_NAME,
        "bbox": [round(minx, 5), round(miny, 5), round(maxx, 5), round(maxy, 5)],
        "interaction_locked": True,
    }


def validate_and_clip_to_study_area(geometry_dict: Dict[str, Any]) -> Dict[str, Any]:
    try:
        user_geom = shape(geometry_dict)
    except Exception as exc:
        raise ValueError(f"Gecersiz GeoJSON geometrisi: {exc}") from exc

    if user_geom.is_empty:
        raise ValueError("Bos geometri analiz edilemez.")

    if not user_geom.is_valid:
        user_geom = user_geom.buffer(0)

    if user_geom.geom_type not in ("Polygon", "MultiPolygon") or user_geom.area <= 0:
        raise ValueError(
            "Yalnizca gecerli Polygon veya MultiPolygon geometrileri analiz edilebilir."
        )

    study_geom = get_study_area_geometry()
    if not user_geom.intersects(study_geom):
        raise ValueError(
            "Secilen alan Manisa Gediz Havzasi calisma siniri disindadir. "
            "Yalnizca sinir icindeki alanlar analiz edilebilir."
        )

    clipped_geom = _extract_polygonal(user_geom.intersection(study_geom))
    if clipped_geom.is_empty or clipped_geom.area <= 0:
        raise ValueError(
            "Secilen alan Manisa Gediz Havzasi calisma siniri disindadir. "
            "Yalnizca sinir icindeki alanlar analiz edilebilir."
        )

    in_basin_ratio = (clipped_geom.area / user_geom.area) * 100.0
    was_clipped = in_basin_ratio < 99.9
    final_geom = clipped_geom if was_clipped else user_geom
    in_basin_ratio_pct = round(min(100.0, in_basin_ratio), 2) if was_clipped else 100.0

    return {
        "name": STUDY_AREA_NAME,
        "within_study_area": True,
        "was_clipped": was_clipped,
        "in_basin_ratio_pct": in_basin_ratio_pct,
        "analyzed_geometry": mapping(final_geom),
    }
