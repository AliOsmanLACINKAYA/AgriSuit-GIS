import unittest

from fastapi.testclient import TestClient

from src.backend.main import app


class StudyAreaLockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_study_area_metadata_endpoint(self) -> None:
        resp = self.client.get("/api/study-area")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["interaction_locked"])
        self.assertEqual(len(body["bbox"]), 4)

    def test_polygon_outside_manisa_is_rejected(self) -> None:
        ankara_polygon = {
            "type": "Polygon",
            "coordinates": [
                [
                    [32.70, 39.85],
                    [32.90, 39.85],
                    [32.90, 40.00],
                    [32.70, 40.00],
                    [32.70, 39.85],
                ]
            ],
        }
        resp = self.client.post(
            "/api/analyze-polygon", json={"geometry": ankara_polygon}
        )
        self.assertEqual(resp.status_code, 400)

    def test_polygon_inside_manisa_succeeds_without_clipping(self) -> None:
        salihli_polygon = {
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
        resp = self.client.post(
            "/api/analyze-polygon", json={"geometry": salihli_polygon}
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertFalse(body["study_area"]["was_clipped"])
        self.assertEqual(body["study_area"]["in_basin_ratio_pct"], 100.0)

    def test_polygon_partially_outside_manisa_is_clipped(self) -> None:
        straddling_polygon = {
            "type": "Polygon",
            "coordinates": [
                [
                    [27.00, 38.45],
                    [27.40, 38.45],
                    [27.40, 38.75],
                    [27.00, 38.75],
                    [27.00, 38.45],
                ]
            ],
        }
        resp = self.client.post(
            "/api/analyze-polygon", json={"geometry": straddling_polygon}
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertTrue(body["study_area"]["was_clipped"])
        self.assertGreater(body["study_area"]["in_basin_ratio_pct"], 0.0)
        self.assertLess(body["study_area"]["in_basin_ratio_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
