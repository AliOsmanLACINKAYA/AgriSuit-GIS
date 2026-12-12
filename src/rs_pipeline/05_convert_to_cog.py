import argparse
import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import rasterio
from rio_cogeo.cogeo import cog_translate, cog_validate
from rio_cogeo.profiles import cog_profiles

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = PROJECT_ROOT / "src" / "ml" / "artifacts" / "best_crop_model.joblib"
DEFAULT_SUITABILITY_RASTER = PROJECT_ROOT / "data" / "processed" / "manisa_suitability_probs_300m.tif"
DEFAULT_FEATURE_STACK = PROJECT_ROOT / "data" / "processed" / "manisa_ml_stack_300m.tif"
DEFAULT_COG_DIR = PROJECT_ROOT / "data" / "processed" / "cog"

DEFAULT_CLASS_NAMES = ["chickpea", "grape", "olive", "sunflower", "wheat"]

INTERMEDIATE_LAYERS: Dict[str, Tuple[str, int]] = {
    "slope": ("Slope_deg", 2),
    "ndvi_mean": ("NDVI_Mean", 9),
    "annual_temp": ("Annual_Temp_C", 4),
    "annual_precip": ("Annual_Precip_mm", 5),
}


def load_class_names(model_path: Path) -> List[str]:
    if model_path.exists():
        bundle = joblib.load(model_path)
        if "class_names" in bundle:
            return list(bundle["class_names"])
    return list(DEFAULT_CLASS_NAMES)


def resolve_band_index(src: rasterio.DatasetReader, band_name: str, fallback_index: int) -> int:
    descriptions = src.descriptions or ()
    if band_name in descriptions:
        return descriptions.index(band_name) + 1
    return fallback_index


def convert_band_to_cog(
    src_path: Path,
    band_index: int,
    dst_path: Path,
    blocksize: int = 256,
    overview_level: int = 3,
) -> Dict[str, Any]:
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(src_path) as src:
        if band_index < 1 or band_index > src.count:
            raise ValueError(f"Gecersiz bant indeksi: {band_index} (toplam bant: {src.count})")
        data = src.read(band_index).astype(np.float32)
        nodata = float(src.nodata) if src.nodata is not None else -9999.0
        temp_profile = {
            "driver": "GTiff",
            "height": src.height,
            "width": src.width,
            "count": 1,
            "dtype": "float32",
            "crs": src.crs,
            "transform": src.transform,
            "nodata": nodata,
        }

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_tif = Path(tmp_dir) / "single_band.tif"
        with rasterio.open(tmp_tif, "w", **temp_profile) as dst:
            dst.write(data, 1)

        dst_profile = cog_profiles.get("deflate")
        dst_profile.update({"blockxsize": blocksize, "blockysize": blocksize})

        cog_translate(
            str(tmp_tif),
            str(dst_path),
            dst_profile,
            overview_level=overview_level,
            overview_resampling="average",
            quiet=True,
        )

    is_valid, errors, warnings = cog_validate(str(dst_path), quiet=True)
    return {
        "file": str(dst_path),
        "band_index": band_index,
        "valid_cog": bool(is_valid),
        "errors": list(errors),
        "warnings": list(warnings),
        "size_bytes": dst_path.stat().st_size,
    }


def build_all_cogs(
    suitability_raster: Path = DEFAULT_SUITABILITY_RASTER,
    feature_stack: Path = DEFAULT_FEATURE_STACK,
    output_dir: Path = DEFAULT_COG_DIR,
    model_path: Path = DEFAULT_MODEL_PATH,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    report: Dict[str, Any] = {"suitability_layers": {}, "intermediate_layers": {}}

    if suitability_raster.exists():
        class_names = load_class_names(model_path)
        for idx, crop_code in enumerate(class_names, start=1):
            out_file = output_dir / f"manisa_suitability_{crop_code}_cog.tif"
            report["suitability_layers"][crop_code] = convert_band_to_cog(
                suitability_raster, idx, out_file
            )

    if feature_stack.exists():
        with rasterio.open(feature_stack) as src:
            resolved = {
                key: resolve_band_index(src, band_name, fallback_idx)
                for key, (band_name, fallback_idx) in INTERMEDIATE_LAYERS.items()
            }
        for layer_key, band_idx in resolved.items():
            out_file = output_dir / f"manisa_{layer_key}_cog.tif"
            report["intermediate_layers"][layer_key] = convert_band_to_cog(
                feature_stack, band_idx, out_file
            )

    manifest_path = output_dir / "cog_manifest.json"
    manifest_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--suitability-raster", type=Path, default=DEFAULT_SUITABILITY_RASTER)
    parser.add_argument("--feature-stack", type=Path, default=DEFAULT_FEATURE_STACK)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_COG_DIR)
    parser.add_argument("--model-path", type=Path, default=DEFAULT_MODEL_PATH)
    args = parser.parse_args()

    result = build_all_cogs(
        suitability_raster=args.suitability_raster,
        feature_stack=args.feature_stack,
        output_dir=args.output_dir,
        model_path=args.model_path,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()