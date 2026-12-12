import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_bounds

from src.backend.main import app

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def load_module(module_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cog_mod = load_module("convert_to_cog", PROJECT_ROOT / "src" / "rs_pipeline" / "05_convert_to_cog.py")
pub_mod = load_module("publish_geoserver", PROJECT_ROOT / "src" / "rs_pipeline" / "06_publish_geoserver_layers.py")
client = TestClient(app)


def test_convert_band_to_valid_cog(tmp_path: Path):
    src_tif = tmp_path / "synthetic_stack.tif"
    out_cog = tmp_path / "synthetic_band1_cog.tif"
    data = np.linspace(0.0, 100.0, 512 * 512, dtype=np.float32).reshape((1, 512, 512))
    transform = from_bounds(27.14, 38.07, 29.06, 39.42, 512, 512)

    with rasterio.open(
        src_tif,
        "w",
        driver="GTiff",
        height=512,
        width=512,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
        nodata=-9999.0,
    ) as dst:
        dst.write(data)

    result = cog_mod.convert_band_to_cog(src_tif, 1, out_cog, blocksize=256, overview_level=2)
    assert out_cog.exists()
    assert result["valid_cog"] is True
    assert result["errors"] == []


def test_all_sld_styles_are_valid_xml():
    for style_name in pub_mod.STYLE_RAMPS:
        xml_str = pub_mod.build_sld_xml(style_name)
        root = ET.fromstring(xml_str)
        assert root.tag.endswith("StyledLayerDescriptor")


def test_publish_geoserver_dry_run(tmp_path: Path):
    summary = pub_mod.publish_all_layers(
        cog_dir=tmp_path,
        geoserver_url="http://localhost:8080/geoserver",
        workspace="agrisuit",
        dry_run=True,
    )
    assert summary["dry_run"] is True
    assert len(summary["layers"]) == 9
    for item in summary["layers"]:
        assert item["wms_url"].endswith("/agrisuit/wms")
        assert item["wmts_url"].endswith("/gwc/service/wmts")


def test_api_layers_catalog_and_wmts():
    resp = client.get("/api/layers")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["suitability_layers"]) == 5
    assert len(body["intermediate_layers"]) == 4

    wheat_resp = client.get("/api/suitability-layer/wheat")
    assert wheat_resp.status_code == 200
    wheat_body = wheat_resp.json()
    assert "wmts" in wheat_body
    assert wheat_body["wmts"]["service"] == "WMTS"