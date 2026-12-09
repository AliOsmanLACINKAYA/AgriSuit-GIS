from fastapi.testclient import TestClient

from src.backend.main import app

client = TestClient(app)

SAMPLE_POLYGON = {
    "type": "Polygon",
    "coordinates": [
        [
            [28.10, 38.47],
            [28.14, 38.47],
            [28.14, 38.50],
            [28.10, 38.50],
            [28.10, 38.47],
        ]
    ],
}

SAMPLE_FEATURES = {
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


def test_suitability_layer_by_code():
    resp = client.get("/api/suitability-layer/wheat")
    assert resp.status_code == 200
    body = resp.json()
    assert body["crop_code"] == "wheat"
    assert body["crop_name_tr"] == "Buğday"
    assert "wms" in body


def test_suitability_layer_by_numeric_id():
    resp = client.get("/api/suitability-layer/3")
    assert resp.status_code == 200
    assert resp.json()["crop_code"] == "olive"


def test_suitability_layer_invalid_crop():
    resp = client.get("/api/suitability-layer/banana")
    assert resp.status_code == 404


def test_analyze_polygon_eligible_with_features():
    resp = client.post(
        "/api/analyze-polygon",
        json={"geometry": SAMPLE_POLYGON, "features": SAMPLE_FEATURES},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_agricultural_eligible"] is True
    assert body["recommended_crop"] is not None
    assert len(body["predictions"]) == 5


def test_analyze_polygon_steep_slope_restriction():
    steep_features = dict(SAMPLE_FEATURES)
    steep_features["Slope_deg"] = 28.5
    resp = client.post(
        "/api/analyze-polygon",
        json={"geometry": SAMPLE_POLYGON, "features": steep_features},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_agricultural_eligible"] is False
    assert "ASIRI_EGIM" in body["restrictions"]
    assert body["recommended_crop"] is None