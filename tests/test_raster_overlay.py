from pathlib import Path
import unittest

from fastapi.testclient import TestClient
import numpy as np

from src.backend.main import app
from src.backend.raster_overlay import (
    _infer_band_from_key,
    colorize_continuous_with_legend,
    colorize_suitability,
    encode_rgba_png,
)

SUITABILITY_RASTER_PATH = Path("data/processed/manisa_suitability_probs_300m.tif")
FEATURE_STACK_PATH = Path("data/processed/manisa_ml_stack_300m.tif")


class RasterOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_colorize_and_encode_png_header(self) -> None:
        sample = np.array([[np.nan, 20.0], [60.0, 90.0]], dtype=np.float32)
        rgba = colorize_suitability(sample)
        self.assertEqual(rgba[0, 0, 3], 0)
        self.assertEqual(rgba[1, 1, 3], 255)
        png_bytes = encode_rgba_png(rgba)
        self.assertTrue(png_bytes.startswith(b"\x89PNG\r\n\x1a\n"))

    def test_temp_and_precip_key_variants_resolve_distinct_legends(self) -> None:
        self.assertEqual(_infer_band_from_key("annual_temp"), "Annual_Temp_C")
        self.assertEqual(_infer_band_from_key("era5_temp"), "Annual_Temp_C")
        self.assertEqual(_infer_band_from_key("annual_precip"), "Annual_Precip_mm")
        self.assertEqual(_infer_band_from_key("total_precip"), "Annual_Precip_mm")

        sample = np.array([[10.0, 15.0], [18.0, 22.0]], dtype=np.float32)
        _, temp_legend = colorize_continuous_with_legend(sample, "Annual_Temp_C")
        _, precip_legend = colorize_continuous_with_legend(sample, "Annual_Precip_mm")
        _, slope_legend = colorize_continuous_with_legend(sample, "Slope_deg")

        self.assertNotEqual(temp_legend["gradient_css"], precip_legend["gradient_css"])
        self.assertNotEqual(temp_legend["gradient_css"], slope_legend["gradient_css"])
        self.assertEqual(temp_legend["unit"], "°C")
        self.assertEqual(precip_legend["unit"], "mm")

    def test_unknown_overlay_returns_404(self) -> None:
        resp = self.client.get("/api/overlay/nonexistent_layer/meta")
        self.assertEqual(resp.status_code, 404)

    @unittest.skipUnless(
        SUITABILITY_RASTER_PATH.exists(),
        "Yerel uygunluk rasteri CI ortaminda bulunmadigi icin atlandi.",
    )
    def test_wheat_overlay_meta_and_png(self) -> None:
        meta_resp = self.client.get("/api/overlay/wheat/meta")
        self.assertEqual(meta_resp.status_code, 200)
        meta = meta_resp.json()
        self.assertEqual(len(meta["bounds"]), 2)
        self.assertIn("legend", meta)

        png_resp = self.client.get(meta["image_url"])
        self.assertEqual(png_resp.status_code, 200)
        self.assertEqual(png_resp.headers["content-type"], "image/png")
        self.assertTrue(png_resp.content.startswith(b"\x89PNG\r\n\x1a\n"))

    @unittest.skipUnless(
        FEATURE_STACK_PATH.exists(),
        "Yerel feature stack rasteri CI ortaminda bulunmadigi icin atlandi.",
    )
    def test_temp_and_precip_overlay_endpoints(self) -> None:
        for key, expected_unit in [("annual_temp", "°C"), ("annual_precip", "mm")]:
            meta_resp = self.client.get(f"/api/overlay/{key}/meta")
            self.assertEqual(meta_resp.status_code, 200)
            body = meta_resp.json()
            self.assertEqual(body["legend"]["unit"], expected_unit)
            png_resp = self.client.get(body["image_url"])
            self.assertEqual(png_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
