from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from src.backend.ml_service import (
        analyze_polygon_suitability,
        get_layers_catalog,
        get_suitability_layer_info,
    )
except ImportError:
    from ml_service import (
        analyze_polygon_suitability,
        get_layers_catalog,
        get_suitability_layer_info,
    )

router = APIRouter(prefix="/api", tags=["Suitability Analysis"])


class GeoJSONGeometry(BaseModel):
    type: str = Field(..., examples=["Polygon"])
    coordinates: Any


class AnalyzePolygonRequest(BaseModel):
    geometry: GeoJSONGeometry
    features: Optional[Dict[str, float]] = None


@router.get("/layers")
def list_layers() -> Dict[str, Any]:
    try:
        return get_layers_catalog()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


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
        return analyze_polygon_suitability(
            geometry_dict=payload.geometry.model_dump(),
            custom_features=payload.features,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))