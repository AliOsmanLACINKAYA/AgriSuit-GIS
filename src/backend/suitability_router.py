import json
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from fastapi.responses import Response

try:
    from src.backend.raster_overlay import render_layer_overlay
except ImportError:
    from raster_overlay import render_layer_overlay

try:
    from src.backend.ml_service import (
        analyze_polygon_suitability,
        get_layers_catalog,
        get_suitability_layer_info,
    )
    from src.backend.study_area import (
        get_study_area_metadata,
        validate_and_clip_to_study_area,
    )
except ImportError:
    from ml_service import (
        analyze_polygon_suitability,
        get_layers_catalog,
        get_suitability_layer_info,
    )
    from study_area import (
        get_study_area_metadata,
        validate_and_clip_to_study_area,
    )

router = APIRouter(prefix="/api", tags=["Suitability Analysis"])

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BOUNDARY_FILES = {
    "province": PROJECT_ROOT / "data" / "sample" / "manisa_boundary.geojson",
    "districts": PROJECT_ROOT / "data" / "sample" / "manisa_districts.geojson",
}


class GeoJSONGeometry(BaseModel):
    type: str = Field(..., examples=["Polygon"])
    coordinates: Any


class AnalyzePolygonRequest(BaseModel):
    geometry: GeoJSONGeometry
    features: Optional[Dict[str, float]] = None


@router.get("/study-area")
def study_area_info() -> Dict[str, Any]:
    try:
        return get_study_area_metadata()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/layers")
def list_layers() -> Dict[str, Any]:
    try:
        return get_layers_catalog()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/boundaries/{boundary_name}")
def get_boundary_geojson(boundary_name: str) -> Dict[str, Any]:
    key = boundary_name.strip().lower()
    if key not in BOUNDARY_FILES:
        raise HTTPException(
            status_code=404, detail=f"Gecersiz sinir adi: {boundary_name}"
        )
    file_path = BOUNDARY_FILES[key]
    if not file_path.exists():
        raise HTTPException(
            status_code=404, detail=f"Sinir dosyasi bulunamadi: {file_path.name}"
        )
    return json.loads(file_path.read_text(encoding="utf-8"))


@router.get("/suitability-layer/{crop_id}")
def get_suitability_layer(crop_id: str) -> Dict[str, Any]:
    try:
        return get_suitability_layer_info(crop_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/analyze-polygon")
def analyze_polygon(payload: AnalyzePolygonRequest) -> Dict[str, Any]:
    try:
        validation = validate_and_clip_to_study_area(payload.geometry.model_dump())
        result = analyze_polygon_suitability(
            geometry_dict=validation["analyzed_geometry"],
            custom_features=payload.features,
        )
        result["study_area"] = validation
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.get("/overlay/{layer_key}/meta")
def get_layer_overlay_meta(layer_key: str):
    try:
        _, bounds, legend = render_layer_overlay(layer_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return {
        "layer_key": layer_key,
        "bounds": bounds,
        "image_url": f"/api/overlay/{layer_key}.png",
        "legend": legend,
    }


@router.get("/overlay/{layer_key}.png")
def get_layer_overlay_png(layer_key: str):
    try:
        png_bytes, _, _ = render_layer_overlay(layer_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )