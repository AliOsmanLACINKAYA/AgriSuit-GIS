from pathlib import Path
import unittest

from fastapi.testclient import TestClient

from src.backend.main import app

FEATURE_STACK_PATH = Path("data/processed/manisa_ml_stack_300m.tif")

SALIHLI_POLYGON = {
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
    "Elevation_m": 105.0,
    "Slope_deg": 1.2,
    "Aspect_deg": 180.0,
    "Annual_Temp_C": 16.5,
    "Annual_Precip_mm": 555.0,
    "NDMI_Summer": 0.14,
    "LST_Summer_C": 43.0,
    "Soil_pH": 7.6,
    "Soil_Clay_Pct": 24.5,
}


class DetailedAnalysisTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_salihli_parcel_returns_area_stats_and_explanation(self) -> None:
        resp = self.client.post(
            "/api/analyze-polygon",
            json={"geometry": SALIHLI_POLYGON, "features": SAMPLE_FEATURES},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertIn("parcel_metrics", body)
        self.assertGreater(body["parcel_metrics"]["area_decare"], 5000.0)
        self.assertGreater(body["parcel_metrics"]["area_hectare"], 500.0)

        self.assertIn("feature_stats", body)
        self.assertGreater(len(body["feature_stats"]), 0)
        for stat in body["feature_stats"].values():
            self.assertLessEqual(stat["min"], stat["mean"])
            self.assertLessEqual(stat["mean"], stat["max"])

        self.assertIn("explanation", body)
        self.assertTrue(len(body["explanation"]["summary_tr"]) > 0)
        self.assertIsInstance(body["explanation"]["reasons"], list)
        self.assertIsInstance(body["explanation"]["risks"], list)

    def test_high_heat_and_alkaline_ph_produce_risk_warnings(self) -> None:
        risky_features = {
            "Elevation_m": 110.0,
            "Slope_deg": 14.0,
            "Aspect_deg": 180.0,
            "Annual_Temp_C": 16.5,
            "Annual_Precip_mm": 540.0,
            "NDMI_Summer": -0.15,
            "LST_Summer_C": 44.5,
            "Soil_pH": 8.1,
            "Soil_Clay_Pct": 25.0,
        }
        resp = self.client.post(
            "/api/analyze-polygon",
            json={"geometry": SALIHLI_POLYGON, "features": risky_features},
        )
        self.assertEqual(resp.status_code, 200)
        risks = resp.json()["explanation"]["risks"]
        self.assertGreaterEqual(len(risks), 3)

    @unittest.skipUnless(
        FEATURE_STACK_PATH.exists(),
        "Yerel raster dosyasi bulunamadigi icin CI ortaminda atlandi.",
    )
    def test_local_raster_returns_pixel_min_mean_max(self) -> None:
        resp = self.client.post(
            "/api/analyze-polygon",
            json={"geometry": SALIHLI_POLYGON},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertGreater(body["metadata"]["analyzed_pixel_count"], 1)
        for stat in body["feature_stats"].values():
            self.assertLessEqual(stat["min"], stat["mean"])
            self.assertLessEqual(stat["mean"], stat["max"])


if __name__ == "__main__":
    unittest.main()
