import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Tuple

import requests

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_COG_DIR = PROJECT_ROOT / "data" / "processed" / "cog"

STYLE_RAMPS: Dict[str, List[Tuple[float, str, float, str]]] = {
    "agrisuit_suitability": [
        (-9999.0, "#000000", 0.0, "NoData"),
        (0.0, "#d7191c", 1.0, "Uygun Degil"),
        (45.0, "#fdae61", 1.0, "Orta Uygun"),
        (75.0, "#a6d96a", 1.0, "Yuksek Uygun"),
        (100.0, "#1a9641", 1.0, "Cok Uygun"),
    ],
    "agrisuit_slope": [
        (-9999.0, "#000000", 0.0, "NoData"),
        (0.0, "#1a9641", 1.0, "Duz"),
        (10.0, "#ffffbf", 1.0, "Orta Egim"),
        (22.0, "#fdae61", 1.0, "Yuksek Egim"),
        (45.0, "#d7191c", 1.0, "Asiri Egim"),
    ],
    "agrisuit_ndvi": [
        (-9999.0, "#000000", 0.0, "NoData"),
        (0.0, "#8c510a", 1.0, "Bitkisiz"),
        (0.25, "#f6e8c3", 1.0, "Seyrek"),
        (0.5, "#80cdc1", 1.0, "Orta Bitki"),
        (0.8, "#01665e", 1.0, "Yogun Bitki"),
    ],
    "agrisuit_temp": [
        (-9999.0, "#000000", 0.0, "NoData"),
        (8.0, "#2c7bb6", 1.0, "Serin"),
        (14.0, "#ffffbf", 1.0, "Iliman"),
        (18.0, "#fdae61", 1.0, "Sicak"),
        (22.0, "#d7191c", 1.0, "Cok Sicak"),
    ],
    "agrisuit_precip": [
        (-9999.0, "#000000", 0.0, "NoData"),
        (350.0, "#fdae61", 1.0, "Kurak"),
        (550.0, "#abd9e9", 1.0, "Yari Nemli"),
        (750.0, "#2c7bb6", 1.0, "Nemli"),
        (1000.0, "#08306b", 1.0, "Yagisli"),
    ],
}

LAYER_SPECS: List[Dict[str, str]] = [
    {"layer_name": "manisa_suitability_wheat", "filename": "manisa_suitability_wheat_cog.tif", "style": "agrisuit_suitability"},
    {"layer_name": "manisa_suitability_grape", "filename": "manisa_suitability_grape_cog.tif", "style": "agrisuit_suitability"},
    {"layer_name": "manisa_suitability_olive", "filename": "manisa_suitability_olive_cog.tif", "style": "agrisuit_suitability"},
    {"layer_name": "manisa_suitability_sunflower", "filename": "manisa_suitability_sunflower_cog.tif", "style": "agrisuit_suitability"},
    {"layer_name": "manisa_suitability_chickpea", "filename": "manisa_suitability_chickpea_cog.tif", "style": "agrisuit_suitability"},
    {"layer_name": "manisa_slope", "filename": "manisa_slope_cog.tif", "style": "agrisuit_slope"},
    {"layer_name": "manisa_ndvi_mean", "filename": "manisa_ndvi_mean_cog.tif", "style": "agrisuit_ndvi"},
    {"layer_name": "manisa_annual_temp", "filename": "manisa_annual_temp_cog.tif", "style": "agrisuit_temp"},
    {"layer_name": "manisa_annual_precip", "filename": "manisa_annual_precip_cog.tif", "style": "agrisuit_precip"},
]


def build_sld_xml(style_name: str) -> str:
    if style_name not in STYLE_RAMPS:
        raise ValueError(f"Bilinmeyen stil adi: {style_name}")

    entries = "\n".join(
        f'              <ColorMapEntry color="{color}" quantity="{qty}" opacity="{opacity}" label="{label}"/>'
        for qty, color, opacity, label in STYLE_RAMPS[style_name]
    )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<StyledLayerDescriptor version="1.0.0"\n'
        '    xmlns="http://www.opengis.net/sld"\n'
        '    xmlns:ogc="http://www.opengis.net/ogc"\n'
        '    xmlns:xlink="http://www.w3.org/1999/xlink"\n'
        '    xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
        "  <NamedLayer>\n"
        f"    <Name>{style_name}</Name>\n"
        "    <UserStyle>\n"
        f"      <Title>{style_name}</Title>\n"
        "      <FeatureTypeStyle>\n"
        "        <Rule>\n"
        "          <RasterSymbolizer>\n"
        '            <ColorMap type="ramp">\n'
        f"{entries}\n"
        "            </ColorMap>\n"
        "          </RasterSymbolizer>\n"
        "        </Rule>\n"
        "      </FeatureTypeStyle>\n"
        "    </UserStyle>\n"
        "  </NamedLayer>\n"
        "</StyledLayerDescriptor>\n"
    )


def ensure_workspace(base_url: str, workspace: str, auth: Tuple[str, str]) -> None:
    check_url = f"{base_url}/rest/workspaces/{workspace}.json"
    resp = requests.get(check_url, auth=auth, timeout=15)
    if resp.status_code == 404:
        create_resp = requests.post(
            f"{base_url}/rest/workspaces",
            auth=auth,
            json={"workspace": {"name": workspace}},
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        create_resp.raise_for_status()
    else:
        resp.raise_for_status()


def publish_style(base_url: str, workspace: str, style_name: str, auth: Tuple[str, str]) -> None:
    sld_xml = build_sld_xml(style_name)
    check_url = f"{base_url}/rest/workspaces/{workspace}/styles/{style_name}.json"
    resp = requests.get(check_url, auth=auth, timeout=15)
    if resp.status_code == 404:
        create_resp = requests.post(
            f"{base_url}/rest/workspaces/{workspace}/styles",
            auth=auth,
            json={"style": {"name": style_name, "filename": f"{style_name}.sld"}},
            headers={"Content-Type": "application/json"},
            timeout=15,
        )
        create_resp.raise_for_status()

    upload_resp = requests.put(
        f"{base_url}/rest/workspaces/{workspace}/styles/{style_name}",
        auth=auth,
        data=sld_xml.encode("utf-8"),
        headers={"Content-Type": "application/vnd.ogc.sld+xml"},
        timeout=15,
    )
    upload_resp.raise_for_status()


def publish_cog_layer(
    base_url: str,
    workspace: str,
    layer_name: str,
    style_name: str,
    cog_path: Path,
    auth: Tuple[str, str],
) -> None:
    upload_url = (
        f"{base_url}/rest/workspaces/{workspace}/coveragestores/{layer_name}/file.geotiff"
        f"?configure=first&coverageName={layer_name}"
    )
    with open(cog_path, "rb") as fh:
        resp = requests.put(
            upload_url,
            auth=auth,
            data=fh,
            headers={"Content-Type": "image/tiff"},
            timeout=60,
        )
    resp.raise_for_status()

    layer_url = f"{base_url}/rest/layers/{workspace}:{layer_name}"
    style_resp = requests.put(
        layer_url,
        auth=auth,
        json={"layer": {"defaultStyle": {"name": f"{workspace}:{style_name}"}}},
        headers={"Content-Type": "application/json"},
        timeout=15,
    )
    style_resp.raise_for_status()


def publish_all_layers(
    cog_dir: Path = DEFAULT_COG_DIR,
    geoserver_url: str = "http://localhost:8080/geoserver",
    workspace: str = "agrisuit",
    username: str = "admin",
    password: str = "geoserver",
    dry_run: bool = False,
) -> Dict[str, Any]:
    base_url = geoserver_url.rstrip("/")
    auth = (username, password)
    results: List[Dict[str, Any]] = []

    if not dry_run:
        ensure_workspace(base_url, workspace, auth)
        for style_name in STYLE_RAMPS:
            publish_style(base_url, workspace, style_name, auth)

    for spec in LAYER_SPECS:
        layer_name = spec["layer_name"]
        style_name = spec["style"]
        cog_path = cog_dir / spec["filename"]
        full_layer = f"{workspace}:{layer_name}"
        exists = cog_path.exists()

        entry: Dict[str, Any] = {
            "layer": full_layer,
            "style": f"{workspace}:{style_name}",
            "cog_file": str(cog_path),
            "cog_exists": exists,
            "wms_url": f"{base_url}/{workspace}/wms",
            "wmts_url": f"{base_url}/gwc/service/wmts",
            "published": False,
        }

        if not dry_run and exists:
            publish_cog_layer(base_url, workspace, layer_name, style_name, cog_path, auth)
            entry["published"] = True

        results.append(entry)

    return {
        "geoserver_url": base_url,
        "workspace": workspace,
        "dry_run": dry_run,
        "layers": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cog-dir", type=Path, default=DEFAULT_COG_DIR)
    parser.add_argument("--geoserver-url", default=os.getenv("GEOSERVER_URL", "http://localhost:8080/geoserver"))
    parser.add_argument("--workspace", default=os.getenv("GEOSERVER_WORKSPACE", "agrisuit"))
    parser.add_argument("--username", default=os.getenv("GEOSERVER_ADMIN_USER", "admin"))
    parser.add_argument("--password", default=os.getenv("GEOSERVER_ADMIN_PASSWORD", "geoserver"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    summary = publish_all_layers(
        cog_dir=args.cog_dir,
        geoserver_url=args.geoserver_url,
        workspace=args.workspace,
        username=args.username,
        password=args.password,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()