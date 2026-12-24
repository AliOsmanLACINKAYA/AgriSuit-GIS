import math
from typing import Any, Dict, List, Optional

from rasterio.warp import transform_geom
from shapely.geometry import shape

CROP_PROFILES: Dict[str, Dict[str, Any]] = {
    "grape": {
        "name_tr": "Üzüm (Bağ)",
        "elev": (60.0, 380.0),
        "slope": (0.0, 8.0),
        "temp": (15.2, 18.0),
        "precip": (460.0, 650.0),
        "ndmi": (-0.02, 0.22),
        "ph": (6.6, 7.8),
        "clay": (16.0, 32.0),
    },
    "olive": {
        "name_tr": "Zeytin",
        "elev": (120.0, 500.0),
        "slope": (3.5, 17.0),
        "temp": (14.8, 18.2),
        "precip": (440.0, 720.0),
        "ndmi": (-0.18, 0.04),
        "ph": (6.6, 8.0),
        "clay": (15.0, 32.0),
    },
    "wheat": {
        "name_tr": "Buğday",
        "elev": (120.0, 780.0),
        "slope": (0.0, 7.0),
        "temp": (12.0, 15.6),
        "precip": (450.0, 680.0),
        "ndmi": (-0.15, 0.08),
        "ph": (6.2, 7.7),
        "clay": (24.0, 42.0),
    },
    "sunflower": {
        "name_tr": "Ayçiçeği",
        "elev": (20.0, 360.0),
        "slope": (0.0, 5.0),
        "temp": (15.0, 18.2),
        "precip": (460.0, 700.0),
        "ndmi": (0.04, 0.28),
        "ph": (6.3, 7.6),
        "clay": (20.0, 36.0),
    },
    "chickpea": {
        "name_tr": "Nohut",
        "elev": (350.0, 950.0),
        "slope": (0.0, 11.0),
        "temp": (11.5, 15.2),
        "precip": (380.0, 560.0),
        "ndmi": (-0.24, -0.02),
        "ph": (6.5, 7.9),
        "clay": (14.0, 30.0),
    },
}


def calculate_parcel_area(geometry_dict: Dict[str, Any]) -> Dict[str, Any]:
    area_m2 = 0.0
    crs_used = "EPSG:32635"
    try:
        projected = transform_geom("EPSG:4326", "EPSG:32635", geometry_dict)
        proj_geom = shape(projected)
        area_m2 = float(abs(proj_geom.area))
    except Exception:
        geom = shape(geometry_dict)
        lat_rad = math.radians(float(geom.centroid.y))
        m_per_deg_lat = 111132.92
        m_per_deg_lon = 111319.49 * math.cos(lat_rad)
        area_m2 = float(abs(geom.area) * m_per_deg_lat * m_per_deg_lon)
        crs_used = "WGS84_APPROX"

    return {
        "area_m2": round(area_m2, 2),
        "area_decare": round(area_m2 / 1000.0, 2),
        "area_hectare": round(area_m2 / 10000.0, 2),
        "crs": crs_used,
    }


def _in_range(val: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] <= val <= bounds[1]


def build_agronomic_explanation(
    recommended_crop: Optional[Dict[str, Any]],
    features: Dict[str, float],
    restrictions: List[str],
) -> Dict[str, Any]:
    elev = float(features.get("Elevation_m", 0.0))
    slope = float(features.get("Slope_deg", 0.0))
    temp = float(features.get("Annual_Temp_C", 0.0))
    precip = float(features.get("Annual_Precip_mm", 0.0))
    ndmi = float(features.get("NDMI_Summer", 0.0))
    lst = float(features.get("LST_Summer_C", 0.0))
    ph = float(features.get("Soil_pH", 7.0))
    clay = float(features.get("Soil_Clay_Pct", 25.0))

    reasons: List[str] = []
    risks: List[str] = []

    if restrictions:
        risks.append(f"Alan kısıtı tespit edildi: {', '.join(restrictions)}.")

    if slope >= 12.0:
        risks.append(
            f"Yüksek eğim ({slope:.1f}°): mekanizasyon güçlüğü ve yüzey erozyonu riski mevcut."
        )
    if lst >= 41.0:
        risks.append(
            f"Yüksek yaz yüzey sıcaklığı ({lst:.1f} °C): yaz aylarında ısı stresi ve buharlaşma kaybı görülebilir."
        )
    if ndmi <= -0.10:
        risks.append(
            f"Düşük yaz nem indeksi (NDMI: {ndmi:.2f}): kuraklık stresi yüksek, sulama planlaması kritik."
        )
    if ph >= 7.8:
        risks.append(
            f"Hafif-orta alkali toprak (pH {ph:.2f}): demir ve çinko gibi mikro besin alımında düşüş olabilir."
        )
    elif ph <= 6.0:
        risks.append(
            f"Asidik toprak eğilimi (pH {ph:.2f}): kireçleme ve toprak düzenleyici ihtiyacı değerlendirilmeli."
        )
    if clay >= 40.0:
        risks.append(
            f"Yüksek kil oranı (%{clay:.1f}): ağır bünyeli toprakta drenaj ve taban suyu kontrolü önerilir."
        )

    if recommended_crop is None:
        return {
            "summary_tr": "Parseldeki tarımsal kısıtlar nedeniyle birincil ürün önerisi üretilmedi.",
            "reasons": [],
            "risks": risks,
        }

    crop_code = recommended_crop["crop_code"]
    crop_name = recommended_crop["crop_name_tr"]
    score = float(recommended_crop["suitability_pct"])
    profile = CROP_PROFILES.get(crop_code)

    if profile:
        if _in_range(elev, profile["elev"]):
            reasons.append(
                f"Rakım ({elev:.0f} m), {crop_name} için ideal yükselti kuşağında ({profile['elev'][0]:.0f}–{profile['elev'][1]:.0f} m)."
            )
        if _in_range(slope, profile["slope"]):
            reasons.append(
                f"Eğim ({slope:.1f}°), {crop_name} tarımı ve drenaj/işleme koşullarına uygun."
            )
        if _in_range(temp, profile["temp"]):
            reasons.append(
                f"Yıllık ortalama sıcaklık ({temp:.1f} °C), ürünün iklim isteğiyle örtüşüyor."
            )
        if _in_range(precip, profile["precip"]):
            reasons.append(
                f"Yıllık yağış ({precip:.0f} mm), bölgedeki su dengesi açısından destekleyici."
            )
        if _in_range(ndmi, profile["ndmi"]):
            reasons.append(
                f"Yaz nem durumu (NDMI: {ndmi:.2f}), {crop_name} için dengeli vejetasyon nemi gösteriyor."
            )
        if _in_range(ph, profile["ph"]) and _in_range(clay, profile["clay"]):
            reasons.append(
                f"Toprak pH ({ph:.2f}) ve kil oranı (%{clay:.1f}), kök gelişimi için elverişli."
            )

        if not _in_range(elev, profile["elev"]):
            risks.append(
                f"Rakım ({elev:.0f} m), {crop_name} için optimum aralığın ({profile['elev'][0]:.0f}–{profile['elev'][1]:.0f} m) dışında."
            )

    if not reasons:
        reasons.append(
            f"Topoğrafya, iklim ve toprak kombinasyonu değerlendirildiğinde en yüksek uyumu {crop_name} (%{score:.1f}) sağladı."
        )

    summary_tr = f"Seçilen parselde çevresel koşullar {crop_name} için %{score:.1f} uygunluk skoruyla öne çıkıyor."

    return {
        "summary_tr": summary_tr,
        "reasons": reasons[:4],
        "risks": risks[:4],
    }
