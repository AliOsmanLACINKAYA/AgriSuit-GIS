from functools import lru_cache
from pathlib import Path
import struct
from typing import Any, Dict, List, Optional, Tuple
import zlib

import numpy as np
import rasterio
from rasterio.crs import CRS
from rasterio.transform import array_bounds
from rasterio.warp import (
    Resampling,
    calculate_default_transform,
    reproject,
    transform_bounds,
)

SUITABILITY_RASTER_PATH = Path("data/processed/manisa_suitability_probs_300m.tif")
FEATURE_STACK_PATH = Path("data/processed/manisa_ml_stack_300m.tif")
COG_DIR = Path("data/cog")

SUITABILITY_CROPS = ["chickpea", "grape", "olive", "sunflower", "wheat"]

ALL_STACK_BANDS = [
    "Elevation_m",
    "Slope_deg",
    "Aspect_deg",
    "Annual_Temp_C",
    "Annual_Precip_mm",
    "NDVI_Winter",
    "NDVI_Spring",
    "NDVI_Summer",
    "NDVI_Mean",
    "NDMI_Summer",
    "LST_Summer_C",
    "Soil_pH",
    "Soil_Clay_Pct",
    "CLC_LandCover",
]

INTERMEDIATE_ALIASES: Dict[str, str] = {
    "dem": "Elevation_m",
    "elevation": "Elevation_m",
    "elevation_m": "Elevation_m",
    "manisa_dem": "Elevation_m",
    "slope": "Slope_deg",
    "slope_deg": "Slope_deg",
    "manisa_slope": "Slope_deg",
    "aspect": "Aspect_deg",
    "aspect_deg": "Aspect_deg",
    "manisa_aspect": "Aspect_deg",
    "temp": "Annual_Temp_C",
    "temperature": "Annual_Temp_C",
    "annual_temp": "Annual_Temp_C",
    "annual_temperature": "Annual_Temp_C",
    "annual_temp_c": "Annual_Temp_C",
    "mean_temp": "Annual_Temp_C",
    "era5_temp": "Annual_Temp_C",
    "temp_c": "Annual_Temp_C",
    "temp_annual": "Annual_Temp_C",
    "precip": "Annual_Precip_mm",
    "precipitation": "Annual_Precip_mm",
    "annual_precip": "Annual_Precip_mm",
    "annual_precipitation": "Annual_Precip_mm",
    "annual_precip_mm": "Annual_Precip_mm",
    "total_precip": "Annual_Precip_mm",
    "era5_precip": "Annual_Precip_mm",
    "precip_mm": "Annual_Precip_mm",
    "precip_annual": "Annual_Precip_mm",
    "rainfall": "Annual_Precip_mm",
    "ndvi": "NDVI_Mean",
    "ndvi_mean": "NDVI_Mean",
    "ndvi_winter": "NDVI_Winter",
    "ndvi_spring": "NDVI_Spring",
    "ndvi_summer": "NDVI_Summer",
    "ndmi": "NDMI_Summer",
    "ndmi_summer": "NDMI_Summer",
    "lst": "LST_Summer_C",
    "lst_summer": "LST_Summer_C",
    "lst_summer_c": "LST_Summer_C",
    "ph": "Soil_pH",
    "soil_ph": "Soil_pH",
    "clay": "Soil_Clay_Pct",
    "soil_clay": "Soil_Clay_Pct",
    "soil_clay_pct": "Soil_Clay_Pct",
    "clc": "CLC_LandCover",
    "corine": "CLC_LandCover",
    "landcover": "CLC_LandCover",
    "clc_landcover": "CLC_LandCover",
}

BAND_STYLES: Dict[str, Dict[str, Any]] = {
    "Elevation_m": {
        "title_tr": "Yükseklik (DEM)",
        "unit": "m",
        "decimals": 0,
        "stops": [
            (0.00, (27, 120, 55)),
            (0.25, (166, 219, 160)),
            (0.50, (246, 232, 195)),
            (0.75, (191, 129, 45)),
            (0.90, (140, 81, 10)),
            (1.00, (229, 231, 235)),
        ],
    },
    "Slope_deg": {
        "title_tr": "Eğim",
        "unit": "°",
        "decimals": 1,
        "stops": [
            (0.00, (49, 54, 149)),
            (0.25, (44, 123, 182)),
            (0.50, (145, 191, 219)),
            (0.75, (253, 174, 97)),
            (1.00, (215, 48, 39)),
        ],
    },
    "Aspect_deg": {
        "title_tr": "Bakı Yönü",
        "unit": "°",
        "decimals": 0,
        "fixed_range": (0.0, 360.0),
        "custom_ticks": ["0° K", "90° D", "180° G", "270° B", "360° K"],
        "stops": [
            (0.00, (37, 99, 235)),
            (0.25, (16, 185, 129)),
            (0.50, (239, 68, 68)),
            (0.75, (168, 85, 247)),
            (1.00, (37, 99, 235)),
        ],
    },
    "Annual_Temp_C": {
        "title_tr": "Yıllık Ortalama Sıcaklık",
        "unit": "°C",
        "decimals": 1,
        "stops": [
            (0.00, (29, 78, 216)),
            (0.25, (56, 189, 248)),
            (0.50, (253, 224, 71)),
            (0.75, (249, 115, 22)),
            (1.00, (185, 28, 28)),
        ],
    },
    "Annual_Precip_mm": {
        "title_tr": "Yıllık Toplam Yağış",
        "unit": "mm",
        "decimals": 0,
        "stops": [
            (0.00, (254, 243, 199)),
            (0.25, (186, 230, 253)),
            (0.50, (56, 189, 248)),
            (0.75, (2, 132, 199)),
            (1.00, (30, 58, 138)),
        ],
    },
    "NDVI_Mean": {
        "title_tr": "Ortalama Vejetasyon (NDVI)",
        "unit": "",
        "decimals": 2,
        "stops": [
            (0.00, (49, 54, 149)),
            (0.25, (44, 123, 182)),
            (0.50, (145, 191, 219)),
            (0.75, (253, 174, 97)),
            (1.00, (215, 48, 39)),
        ],
    },
    "NDVI_Winter": {
        "title_tr": "Kış Vejetasyonu (NDVI)",
        "unit": "",
        "decimals": 2,
        "stops": [
            (0.00, (140, 81, 10)),
            (0.30, (216, 179, 101)),
            (0.65, (127, 191, 123)),
            (1.00, (27, 120, 55)),
        ],
    },
    "NDVI_Spring": {
        "title_tr": "İlkbahar Vejetasyonu (NDVI)",
        "unit": "",
        "decimals": 2,
        "stops": [
            (0.00, (140, 81, 10)),
            (0.30, (216, 179, 101)),
            (0.65, (127, 191, 123)),
            (1.00, (0, 104, 55)),
        ],
    },
    "NDVI_Summer": {
        "title_tr": "Yaz Vejetasyonu (NDVI)",
        "unit": "",
        "decimals": 2,
        "stops": [
            (0.00, (140, 81, 10)),
            (0.30, (223, 194, 125)),
            (0.65, (116, 196, 118)),
            (1.00, (0, 68, 27)),
        ],
    },
    "NDMI_Summer": {
        "title_tr": "Yaz Nem İndeksi (NDMI)",
        "unit": "",
        "decimals": 2,
        "stops": [
            (0.00, (180, 83, 9)),
            (0.25, (253, 230, 138)),
            (0.50, (153, 246, 228)),
            (0.75, (13, 148, 136)),
            (1.00, (30, 64, 175)),
        ],
    },
    "LST_Summer_C": {
        "title_tr": "Yaz Yüzey Sıcaklığı (LST)",
        "unit": "°C",
        "decimals": 1,
        "stops": [
            (0.00, (59, 7, 100)),
            (0.25, (147, 51, 234)),
            (0.50, (236, 72, 153)),
            (0.75, (249, 115, 22)),
            (1.00, (254, 240, 138)),
        ],
    },
    "Soil_pH": {
        "title_tr": "Toprak pH",
        "unit": "pH",
        "decimals": 2,
        "stops": [
            (0.00, (220, 38, 38)),
            (0.25, (250, 204, 21)),
            (0.50, (34, 197, 94)),
            (0.75, (6, 182, 212)),
            (1.00, (79, 70, 229)),
        ],
    },
    "Soil_Clay_Pct": {
        "title_tr": "Toprak Kil Oranı",
        "unit": "%",
        "decimals": 1,
        "stops": [
            (0.00, (254, 243, 199)),
            (0.30, (252, 211, 77)),
            (0.60, (217, 119, 6)),
            (0.85, (154, 52, 18)),
            (1.00, (69, 26, 3)),
        ],
    },
    "CLC_LandCover": {
        "title_tr": "CORINE Arazi Örtüsü",
        "unit": "kod",
        "decimals": 0,
        "stops": [
            (0.00, (230, 0, 77)),
            (0.33, (255, 255, 168)),
            (0.66, (77, 255, 0)),
            (1.00, (0, 204, 242)),
        ],
    },
}

DEFAULT_CONTINUOUS_STYLE: Dict[str, Any] = {
    "title_tr": "Çevresel Katman",
    "unit": "",
    "decimals": 2,
    "stops": [
        (0.00, (49, 54, 149)),
        (0.25, (44, 123, 182)),
        (0.50, (145, 191, 219)),
        (0.75, (253, 174, 97)),
        (1.00, (215, 48, 39)),
    ],
}


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def encode_rgba_png(rgba: np.ndarray) -> bytes:
    rgba_u8 = np.ascontiguousarray(rgba, dtype=np.uint8)
    height, width, channels = rgba_u8.shape
    if channels != 4:
        raise ValueError("RGBA dizisi 4 kanalli olmalidir.")

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    scanlines = np.concatenate(
        [np.zeros((height, 1), dtype=np.uint8), rgba_u8.reshape(height, width * 4)],
        axis=1,
    )
    compressed = zlib.compress(scanlines.tobytes(), level=6)

    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )


def _stops_to_gradient_css(stops: List[Tuple[float, Tuple[int, int, int]]]) -> str:
    parts = [
        f"rgb({r}, {g}, {b}) {int(round(pos * 100))}%"
        for pos, (r, g, b) in stops
    ]
    return f"linear-gradient(to right, {', '.join(parts)})"


def _format_tick(val: float, decimals: int, unit: str) -> str:
    num = f"{val:.{decimals}f}" if decimals > 0 else f"{int(round(val))}"
    if not unit:
        return num
    if unit == "°":
        return f"{num}°"
    if unit == "%":
        return f"%{num}"
    return f"{num} {unit}"


def colorize_suitability(arr: np.ndarray) -> np.ndarray:
    height, width = arr.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    valid = ~np.isnan(arr)
    if not np.any(valid):
        return rgba

    vals = np.clip(arr[valid], 0.0, 100.0)
    stops = np.array([0.0, 35.0, 55.0, 72.0, 80.0, 100.0], dtype=np.float64)
    r_vals = np.array([185.0, 215.0, 253.0, 230.0, 102.0, 26.0], dtype=np.float64)
    g_vals = np.array([28.0, 25.0, 174.0, 245.0, 189.0, 150.0], dtype=np.float64)
    b_vals = np.array([28.0, 28.0, 97.0, 152.0, 99.0, 65.0], dtype=np.float64)

    rgba[valid, 0] = np.interp(vals, stops, r_vals).astype(np.uint8)
    rgba[valid, 1] = np.interp(vals, stops, g_vals).astype(np.uint8)
    rgba[valid, 2] = np.interp(vals, stops, b_vals).astype(np.uint8)
    rgba[valid, 3] = 255
    return rgba


def build_suitability_legend() -> Dict[str, Any]:
    stops = [
        (0.00, (185, 28, 28)),
        (0.35, (215, 25, 28)),
        (0.55, (253, 174, 97)),
        (0.75, (102, 189, 99)),
        (1.00, (26, 150, 65)),
    ]
    return {
        "mode": "suitability",
        "title_tr": "Ürün Uygunluk Skalası",
        "unit": "%",
        "gradient_css": _stops_to_gradient_css(stops),
        "ticks": ["%0", "%45", "%75", "%100"],
        "min_val": 0.0,
        "max_val": 100.0,
    }


def colorize_continuous_with_legend(
    arr: np.ndarray, band_name: Optional[str] = None
) -> Tuple[np.ndarray, Dict[str, Any]]:
    style = BAND_STYLES.get(band_name or "", DEFAULT_CONTINUOUS_STYLE)
    stops: List[Tuple[float, Tuple[int, int, int]]] = style["stops"]
    decimals: int = int(style.get("decimals", 2))
    unit: str = str(style.get("unit", ""))

    height, width = arr.shape
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    valid = ~np.isnan(arr)

    if not np.any(valid):
        legend = {
            "mode": "continuous",
            "band_name": band_name,
            "title_tr": style["title_tr"],
            "unit": unit,
            "gradient_css": _stops_to_gradient_css(stops),
            "ticks": ["-", "-", "-"],
            "min_val": None,
            "max_val": None,
        }
        return rgba, legend

    valid_vals = arr[valid]
    if "fixed_range" in style:
        vmin, vmax = float(style["fixed_range"][0]), float(style["fixed_range"][1])
    else:
        vmin, vmax = [float(v) for v in np.percentile(valid_vals, [2, 98])]
        if vmax <= vmin:
            vmax = vmin + 1.0

    norm = np.clip((valid_vals - vmin) / (vmax - vmin), 0.0, 1.0)
    pos_arr = np.array([s[0] for s in stops], dtype=np.float64)
    r_arr = np.array([s[1][0] for s in stops], dtype=np.float64)
    g_arr = np.array([s[1][1] for s in stops], dtype=np.float64)
    b_arr = np.array([s[1][2] for s in stops], dtype=np.float64)

    rgba[valid, 0] = np.interp(norm, pos_arr, r_arr).astype(np.uint8)
    rgba[valid, 1] = np.interp(norm, pos_arr, g_arr).astype(np.uint8)
    rgba[valid, 2] = np.interp(norm, pos_arr, b_arr).astype(np.uint8)
    rgba[valid, 3] = 255

    if "custom_ticks" in style:
        ticks = list(style["custom_ticks"])
    else:
        vmid = (vmin + vmax) / 2.0
        ticks = [
            _format_tick(vmin, decimals, unit),
            _format_tick(vmid, decimals, unit),
            _format_tick(vmax, decimals, unit),
        ]

    legend = {
        "mode": "continuous",
        "band_name": band_name,
        "title_tr": style["title_tr"],
        "unit": unit,
        "gradient_css": _stops_to_gradient_css(stops),
        "ticks": ticks,
        "min_val": round(vmin, decimals),
        "max_val": round(vmax, decimals),
    }
    return rgba, legend


def colorize_continuous(arr: np.ndarray, band_name: Optional[str] = None) -> np.ndarray:
    rgba, _ = colorize_continuous_with_legend(arr, band_name=band_name)
    return rgba


def _infer_band_from_key(key_norm: str) -> Optional[str]:
    if key_norm in INTERMEDIATE_ALIASES:
        return INTERMEDIATE_ALIASES[key_norm]

    for band in ALL_STACK_BANDS:
        if band.lower() == key_norm:
            return band

    # Keyword bazli eslestirme (orn: "era5_annual_temp", "manisa_precip", "worldclim_temp")
    if "lst" in key_norm or "surface_temp" in key_norm:
        return "LST_Summer_C"
    if "precip" in key_norm or "rain" in key_norm or "yagis" in key_norm:
        return "Annual_Precip_mm"
    if "temp" in key_norm or "sicak" in key_norm or "tmean" in key_norm:
        return "Annual_Temp_C"
    if "ndmi" in key_norm or "moisture" in key_norm:
        return "NDMI_Summer"
    if "ndvi" in key_norm:
        if "winter" in key_norm or "kis" in key_norm:
            return "NDVI_Winter"
        if "spring" in key_norm or "ilkbahar" in key_norm:
            return "NDVI_Spring"
        if "summer" in key_norm or "yaz" in key_norm:
            return "NDVI_Summer"
        return "NDVI_Mean"
    if "slope" in key_norm or "egim" in key_norm:
        return "Slope_deg"
    if "aspect" in key_norm or "baki" in key_norm:
        return "Aspect_deg"
    if "elev" in key_norm or "dem" in key_norm or "yuksek" in key_norm:
        return "Elevation_m"
    if "clay" in key_norm or "kil" in key_norm:
        return "Soil_Clay_Pct"
    if key_norm == "ph" or "_ph" in key_norm or "ph_" in key_norm or "soilph" in key_norm:
        return "Soil_pH"
    if "clc" in key_norm or "corine" in key_norm or "landcover" in key_norm:
        return "CLC_LandCover"
    return None


def _resolve_layer_source(layer_key: str) -> Tuple[Path, int, str, Optional[str]]:
    key_norm = layer_key.strip().lower()

    if key_norm in SUITABILITY_CROPS:
        if not SUITABILITY_RASTER_PATH.exists():
            raise FileNotFoundError(f"{SUITABILITY_RASTER_PATH} bulunamadi.")
        with rasterio.open(SUITABILITY_RASTER_PATH) as src:
            descriptions = [str(d or "").lower() for d in (src.descriptions or ())]
            target_desc = f"suitability_{key_norm}"
            if target_desc in descriptions:
                band_idx = descriptions.index(target_desc) + 1
            else:
                band_idx = SUITABILITY_CROPS.index(key_norm) + 1
        return SUITABILITY_RASTER_PATH, band_idx, "suitability", key_norm

    mapped_band = _infer_band_from_key(key_norm)
    if mapped_band is not None:
        if not FEATURE_STACK_PATH.exists():
            raise FileNotFoundError(f"{FEATURE_STACK_PATH} bulunamadi.")
        with rasterio.open(FEATURE_STACK_PATH) as src:
            descriptions = list(src.descriptions or ())
            if mapped_band in descriptions:
                band_idx = descriptions.index(mapped_band) + 1
            else:
                band_idx = ALL_STACK_BANDS.index(mapped_band) + 1
        return FEATURE_STACK_PATH, band_idx, "continuous", mapped_band

    if COG_DIR.exists():
        for tif_path in sorted(COG_DIR.glob("*.tif")):
            stem_low = tif_path.stem.lower()
            if key_norm in stem_low:
                mode = "suitability" if "suitability" in stem_low else "continuous"
                inferred = _infer_band_from_key(stem_low) if mode == "continuous" else None
                return tif_path, 1, mode, inferred

    raise KeyError(f"Bilinmeyen katman anahtari: {layer_key}")


@lru_cache(maxsize=32)
def render_layer_overlay(layer_key: str) -> Tuple[bytes, List[List[float]], Dict[str, Any]]:
    raster_path, band_idx, mode, band_name = _resolve_layer_source(layer_key)

    with rasterio.open(raster_path) as src:
        band_data = src.read(band_idx).astype(np.float32)
        if src.nodata is not None:
            band_data[band_data == src.nodata] = np.nan
        band_data[band_data <= -9000.0] = np.nan

        dst_crs = CRS.from_epsg(3857)
        if src.crs == dst_crs:
            dst_arr = band_data
            dst_transform = src.transform
            dst_height, dst_width = band_data.shape
        else:
            dst_transform, dst_width, dst_height = calculate_default_transform(
                src.crs,
                dst_crs,
                src.width,
                src.height,
                *src.bounds,
            )
            dst_arr = np.full((dst_height, dst_width), np.nan, dtype=np.float32)
            reproject(
                source=band_data,
                destination=dst_arr,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=np.nan,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                dst_nodata=np.nan,
                resampling=Resampling.nearest,
            )

        minx, miny, maxx, maxy = array_bounds(dst_height, dst_width, dst_transform)
        west, south, east, north = transform_bounds(
            dst_crs, "EPSG:4326", minx, miny, maxx, maxy, densify_pts=21
        )

    if mode == "suitability":
        rgba = colorize_suitability(dst_arr)
        legend = build_suitability_legend()
    else:
        rgba, legend = colorize_continuous_with_legend(dst_arr, band_name=band_name)

    png_bytes = encode_rgba_png(rgba)
    bounds_latlng = [
        [round(float(south), 6), round(float(west), 6)],
        [round(float(north), 6), round(float(east), 6)],
    ]
    return png_bytes, bounds_latlng, legend