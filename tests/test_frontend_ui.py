import unittest

from fastapi.testclient import TestClient

from src.backend.main import app


class FrontendUITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_root_serves_web_gis_html(self) -> None:
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/html", resp.headers.get("content-type", ""))
        self.assertIn("AgriSuit-GIS", resp.text)
        self.assertIn("leaflet.draw.js", resp.text)
        self.assertIn("chart.umd.min.js", resp.text)

    def test_static_assets_are_served(self) -> None:
        js_resp = self.client.get("/static/app.js")
        self.assertEqual(js_resp.status_code, 200)
        self.assertIn("/api/analyze-polygon", js_resp.text)

        css_resp = self.client.get("/static/styles.css")
        self.assertEqual(css_resp.status_code, 200)
        self.assertIn("#map", css_resp.text)

    def test_boundaries_endpoints(self) -> None:
        prov_resp = self.client.get("/api/boundaries/province")
        self.assertEqual(prov_resp.status_code, 200)
        self.assertEqual(prov_resp.json().get("type"), "FeatureCollection")

        dist_resp = self.client.get("/api/boundaries/districts")
        self.assertEqual(dist_resp.status_code, 200)
        self.assertEqual(dist_resp.json().get("type"), "FeatureCollection")

        bad_resp = self.client.get("/api/boundaries/unknown")
        self.assertEqual(bad_resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()