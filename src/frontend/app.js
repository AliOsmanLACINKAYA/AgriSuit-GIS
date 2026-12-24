const API_BASE = "";

const FEATURE_LABELS_TR = {
    Elevation_m: "Yükseklik (m)",
    Slope_deg: "Eğim (°)",
    Aspect_deg: "Bakı (°)",
    Annual_Temp_C: "Yıllık Sıcaklık (°C)",
    Annual_Precip_mm: "Yıllık Yağış (mm)",
    NDVI_Winter: "Kış NDVI",
    NDVI_Spring: "İlkbahar NDVI",
    NDVI_Summer: "Yaz NDVI",
    NDVI_Mean: "Ortalama NDVI",
    NDMI_Summer: "Yaz Nem (NDMI)",
    LST_Summer_C: "Yaz Yüzey Sıc. (°C)",
    Soil_pH: "Toprak pH",
    Soil_Clay_Pct: "Toprak Kil (%)"
};

const BASIN_VIEW_BOUNDS = L.latLngBounds(
    [37.55, 26.45],
    [39.95, 29.80]
);

const map = L.map("map", {
    center: [38.74, 28.10],
    zoom: 9,
    minZoom: 8,
    maxBounds: BASIN_VIEW_BOUNDS,
    maxBoundsViscosity: 0.85
});

const baseLayers = {
    osm: L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors"
    }),
    satellite: L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
        attribution: "Tiles &copy; Esri"
    }),
    light: L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
        attribution: "&copy; OpenStreetMap &copy; CARTO"
    })
};

let activeBaseLayer = baseLayers.osm;
activeBaseLayer.addTo(map);

const activeWmsLayers = new Map();
const activeIntermediateLegends = new Map();
const boundaryLayers = new Map();
let suitabilityChart = null;
let studyAreaGeoJSON = null;
let isDrawing = false;

const drawnItems = new L.FeatureGroup();
map.addLayer(drawnItems);

const drawControl = new L.Control.Draw({
    position: "topleft",
    draw: {
        polygon: {
            allowIntersection: false,
            showArea: true,
            shapeOptions: {
                color: "#22c55e",
                weight: 2,
                fillOpacity: 0.25
            }
        },
        rectangle: {
            shapeOptions: {
                color: "#22c55e",
                weight: 2,
                fillOpacity: 0.25
            }
        },
        polyline: false,
        circle: false,
        circlemarker: false,
        marker: false
    },
    edit: {
        featureGroup: drawnItems,
        remove: true
    }
});

map.addControl(drawControl);

function isPointInRing(lng, lat, ring) {
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const xi = ring[i][0];
        const yi = ring[i][1];
        const xj = ring[j][0];
        const yj = ring[j][1];
        const intersect =
            (yi > lat) !== (yj > lat) &&
            lng < ((xj - xi) * (lat - yi)) / (yj - yi) + xi;
        if (intersect) {
            inside = !inside;
        }
    }
    return inside;
}

function isPointInPolygonCoords(lng, lat, polygonCoords) {
    if (!polygonCoords || polygonCoords.length === 0) {
        return false;
    }
    if (!isPointInRing(lng, lat, polygonCoords[0])) {
        return false;
    }
    for (let i = 1; i < polygonCoords.length; i++) {
        if (isPointInRing(lng, lat, polygonCoords[i])) {
            return false;
        }
    }
    return true;
}

function isPointInStudyArea(lat, lng) {
    if (!studyAreaGeoJSON || !studyAreaGeoJSON.features) {
        return true;
    }
    for (const feature of studyAreaGeoJSON.features) {
        const geom = feature.geometry;
        if (!geom) {
            continue;
        }
        if (geom.type === "Polygon" && isPointInPolygonCoords(lng, lat, geom.coordinates)) {
            return true;
        }
        if (geom.type === "MultiPolygon") {
            for (const polyCoords of geom.coordinates) {
                if (isPointInPolygonCoords(lng, lat, polyCoords)) {
                    return true;
                }
            }
        }
    }
    return false;
}

function updateZoneIndicator(inside) {
    const mapEl = document.getElementById("map");
    const indicator = document.getElementById("zone-indicator");
    if (!indicator) {
        return;
    }
    if (inside) {
        mapEl.classList.remove("outside-study-area");
        indicator.className = "zone-indicator zone-inside";
        indicator.textContent = "Aktif Çalışma Alanı: Manisa Gediz Havzası";
    } else {
        mapEl.classList.add("outside-study-area");
        indicator.className = "zone-indicator zone-outside";
        indicator.textContent = "Çalışma Alanı Dışı — Etkileşim Kapalı";
    }
}

map.on("mousemove", (event) => {
    if (!studyAreaGeoJSON) {
        return;
    }
    const inside = isPointInStudyArea(event.latlng.lat, event.latlng.lng);
    updateZoneIndicator(inside);
});

map.on("click", (event) => {
    if (isDrawing || !studyAreaGeoJSON) {
        return;
    }
    const inside = isPointInStudyArea(event.latlng.lat, event.latlng.lng);
    if (!inside) {
        const statusEl = document.getElementById("analysis-status");
        statusEl.className = "status-banner status-restricted";
        statusEl.textContent = "Yalnızca Manisa Gediz Havzası sınırları içindeki alanlarla etkileşime geçebilirsiniz.";
    }
});

map.on(L.Draw.Event.DRAWSTART, () => {
    isDrawing = true;
});

map.on(L.Draw.Event.DRAWSTOP, () => {
    isDrawing = false;
});

document.querySelectorAll('input[name="basemap"]').forEach((radio) => {
    radio.addEventListener("change", (event) => {
        const selected = event.target.value;
        if (baseLayers[selected]) {
            map.removeLayer(activeBaseLayer);
            activeBaseLayer = baseLayers[selected];
            activeBaseLayer.addTo(map);
            activeBaseLayer.bringToBack();
        }
    });
});

const opacitySlider = document.getElementById("wms-opacity");
const opacityValueLabel = document.getElementById("wms-opacity-value");

opacitySlider.addEventListener("input", () => {
    const pct = Number(opacitySlider.value);
    opacityValueLabel.textContent = `${pct}%`;
    const opacity = pct / 100;
    activeWmsLayers.forEach((layer) => {
        layer.setOpacity(opacity);
    });
});

function createBoundaryToggle(container, key, title, geojsonLayer, checkedByDefault) {
    const wrapper = document.createElement("label");
    wrapper.className = "layer-item";

    const left = document.createElement("span");
    left.className = "layer-label";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = checkedByDefault;

    checkbox.addEventListener("change", () => {
        if (checkbox.checked) {
            geojsonLayer.addTo(map);
        } else {
            map.removeLayer(geojsonLayer);
        }
    });

    const text = document.createElement("span");
    text.textContent = title;

    left.appendChild(checkbox);
    left.appendChild(text);
    wrapper.appendChild(left);
    container.appendChild(wrapper);

    boundaryLayers.set(key, geojsonLayer);
    if (checkedByDefault) {
        geojsonLayer.addTo(map);
    }
}

async function loadBoundaries() {
    const container = document.getElementById("boundary-layers-list");
    container.innerHTML = "";

    try {
        const provinceResp = await fetch(`${API_BASE}/api/boundaries/province`);
        if (provinceResp.ok) {
            const provinceData = await provinceResp.json();
            studyAreaGeoJSON = provinceData;
            const provinceLayer = L.geoJSON(provinceData, {
                interactive: false,
                style: {
                    color: "#22c55e",
                    weight: 2.5,
                    fillOpacity: 0.04
                }
            });
            createBoundaryToggle(container, "province", "Manisa Gediz Havzası Sınırı", provinceLayer, true);
            map.fitBounds(provinceLayer.getBounds(), { padding: [20, 20] });
        }
    } catch (err) {
        container.innerHTML = "<span class='muted-text'>İl sınırı yüklenemedi.</span>";
    }

    try {
        const districtsResp = await fetch(`${API_BASE}/api/boundaries/districts`);
        if (districtsResp.ok) {
            const districtsData = await districtsResp.json();
            const districtsLayer = L.geoJSON(districtsData, {
                style: {
                    color: "#94a3b8",
                    weight: 1.2,
                    dashArray: "4 4",
                    fillOpacity: 0.02
                },
                onEachFeature: (feature, layer) => {
                    const props = feature.properties || {};
                    const name = props.ADM2_NAME || props.name || props.NAME || props.ilce || "İlçe";
                    layer.bindTooltip(`${String(name)} — analiz için tıklayın`, { sticky: true });
                    layer.on("click", (ev) => {
                        if (isDrawing || !feature.geometry) {
                            return;
                        }
                        L.DomEvent.stopPropagation(ev);
                        replaceDrawnWithClippedGeometry(feature.geometry);
                        map.fitBounds(layer.getBounds(), { padding: [24, 24] });
                        analyzeGeometry(feature.geometry, `İlçe Analizi: ${String(name)}`);
                    });
                }
            });
            createBoundaryToggle(container, "districts", "Manisa İlçe Sınırları", districtsLayer, false);
        }
    } catch (err) {
    }
}

async function fetchLayerStatistics(cropKey) {
    const statsContainer = document.getElementById("layer-stats-content");
    statsContainer.innerHTML = "İstatistikler yükleniyor...";
    try {
        const resp = await fetch(`${API_BASE}/api/suitability-layer/${cropKey}`);
        if (!resp.ok) {
            statsContainer.innerHTML = "Katman istatistiği alınamadı.";
            return;
        }
        const data = await resp.json();
        const stats = data.statistics;
        if (!stats) {
            statsContainer.innerHTML = `<strong>${data.crop_name_tr}</strong> için yerel raster istatistiği bulunamadı.`;
            return;
        }
        statsContainer.innerHTML = `
      <div class="stat-row"><span>Ürün / Model</span><strong>${data.crop_name_tr} (${data.model_name})</strong></div>
      <div class="stat-row"><span>Ortalama Uygunluk</span><strong>%${stats.mean_pct}</strong></div>
      <div class="stat-row"><span>Çok Uygun Alan</span><strong>%${stats.high_suitability_area_ratio_pct}</strong></div>
      <div class="stat-row"><span>Orta Uygun Alan</span><strong>%${stats.medium_suitability_area_ratio_pct}</strong></div>
      <div class="stat-row"><span>Uygun Değil</span><strong>%${stats.low_suitability_area_ratio_pct}</strong></div>
      <div class="stat-row"><span>Geçerli Piksel</span><strong>${stats.valid_pixel_count.toLocaleString("tr-TR")}</strong></div>
    `;
    } catch (err) {
        statsContainer.innerHTML = "İstatistik servisine bağlanılamadı.";
    }
}

function renderIntermediateLegends() {
    const container = document.getElementById("intermediate-legends-container");
    if (!container) {
        return;
    }

    if (activeIntermediateLegends.size === 0) {
        container.classList.add("hidden");
        container.innerHTML = "";
        return;
    }

    container.classList.remove("hidden");
    container.innerHTML = "";

    activeIntermediateLegends.forEach((legend) => {
        const card = document.createElement("div");
        card.className = "intermediate-legend-card";

        const header = document.createElement("div");
        header.className = "intermediate-legend-header";

        const titleSpan = document.createElement("span");
        titleSpan.textContent = legend.title_tr || "Ara Katman Skalası";
        header.appendChild(titleSpan);

        if (legend.unit) {
            const unitSpan = document.createElement("span");
            unitSpan.className = "intermediate-legend-unit";
            unitSpan.textContent = legend.unit;
            header.appendChild(unitSpan);
        }

        const bar = document.createElement("div");
        bar.className = "intermediate-legend-bar";
        bar.style.background = legend.gradient_css;

        const ticksRow = document.createElement("div");
        ticksRow.className = "intermediate-legend-ticks";
        (legend.ticks || []).forEach((tickText) => {
            const tick = document.createElement("span");
            tick.textContent = tickText;
            ticksRow.appendChild(tick);
        });

        card.appendChild(header);
        card.appendChild(bar);
        card.appendChild(ticksRow);
        container.appendChild(card);
    });
}

function createWmsToggle(container, item, isSuitability) {
    const wrapper = document.createElement("label");
    wrapper.className = "layer-item";

    const left = document.createElement("span");
    left.className = "layer-label";

    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";

    checkbox.addEventListener("change", async () => {
        const layerId = item.layer_key;
        if (checkbox.checked) {
            const opacity = Number(opacitySlider.value) / 100;
            try {
                const metaResp = await fetch(
                    `${API_BASE}/api/overlay/${encodeURIComponent(layerId)}/meta`
                );
                if (!metaResp.ok) {
                    checkbox.checked = false;
                    const statsContainer = document.getElementById("layer-stats-content");
                    if (statsContainer) {
                        statsContainer.innerHTML = `<strong>${item.title_tr}</strong> katmanı yüklenemedi.`;
                    }
                    return;
                }
                const meta = await metaResp.json();
                if (!checkbox.checked) {
                    return;
                }

                const existing = activeWmsLayers.get(layerId);
                if (existing) {
                    map.removeLayer(existing);
                }

                const overlayLayer = L.imageOverlay(
                    `${API_BASE}${meta.image_url}?v=${Date.now()}`,
                    meta.bounds,
                    {
                        opacity: opacity,
                        interactive: false
                    }
                );
                overlayLayer.addTo(map);
                overlayLayer.bringToBack();
                activeWmsLayers.set(layerId, overlayLayer);

                if (isSuitability) {
                    fetchLayerStatistics(item.layer_key);
                } else if (meta.legend) {
                    activeIntermediateLegends.set(layerId, {
                        ...meta.legend,
                        title_tr: item.title_tr || meta.legend.title_tr
                    });
                    renderIntermediateLegends();
                }
            } catch (err) {
                checkbox.checked = false;
            }
        } else {
            const existing = activeWmsLayers.get(layerId);
            if (existing) {
                map.removeLayer(existing);
                activeWmsLayers.delete(layerId);
            }
            if (!isSuitability) {
                activeIntermediateLegends.delete(layerId);
                renderIntermediateLegends();
            }
        }
    });

    const title = document.createElement("span");
    title.textContent = item.title_tr;

    const badge = document.createElement("span");
    badge.className = "badge-cog";
    badge.textContent = "API";

    left.appendChild(checkbox);
    left.appendChild(title);
    wrapper.appendChild(left);
    wrapper.appendChild(badge);
    container.appendChild(wrapper);
}

async function loadLayerCatalog() {
    const suitContainer = document.getElementById("suitability-layers-list");
    const interContainer = document.getElementById("intermediate-layers-list");
    suitContainer.innerHTML = "<span class='muted-text'>Katmanlar yükleniyor...</span>";
    interContainer.innerHTML = "";

    try {
        const resp = await fetch(`${API_BASE}/api/layers`);
        if (!resp.ok) {
            suitContainer.innerHTML = "<span class='muted-text'>Katman kataloğu alınamadı.</span>";
            return;
        }
        const catalog = await resp.json();
        suitContainer.innerHTML = "";
        interContainer.innerHTML = "";

        catalog.suitability_layers.forEach((item) => {
            createWmsToggle(suitContainer, item, true);
        });

        catalog.intermediate_layers.forEach((item) => {
            createWmsToggle(interContainer, item, false);
        });
    } catch (err) {
        suitContainer.innerHTML = "<span class='muted-text'>API bağlantısı kurulamadı.</span>";
    }
}

function getSuitabilityColor(score) {
    if (score >= 75) {
        return "#1a9641";
    }
    if (score >= 45) {
        return "#fdae61";
    }
    return "#d7191c";
}

function renderSuitabilityChart(predictions) {
    const ctx = document.getElementById("suitability-chart").getContext("2d");
    const labels = predictions.map((item) => item.crop_name_tr);
    const values = predictions.map((item) => item.suitability_pct);
    const colors = values.map((val) => getSuitabilityColor(val));

    if (suitabilityChart) {
        suitabilityChart.destroy();
    }

    suitabilityChart = new Chart(ctx, {
        type: "bar",
        data: {
            labels: labels,
            datasets: [
                {
                    label: "Uygunluk (%)",
                    data: values,
                    backgroundColor: colors,
                    borderRadius: 6
                }
            ]
        },
        options: {
            indexAxis: "y",
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    min: 0,
                    max: 100,
                    ticks: {
                        color: "#cbd5e1",
                        callback: (val) => `%${val}`
                    },
                    grid: {
                        color: "#334155"
                    }
                },
                y: {
                    ticks: {
                        color: "#f8fafc"
                    },
                    grid: {
                        display: false
                    }
                }
            },
            plugins: {
                legend: {
                    display: false
                },
                tooltip: {
                    callbacks: {
                        label: (context) => `Uygunluk: %${context.parsed.x}`
                    }
                }
            }
        }
    });
}



function renderExplanation(explanation) {
    const box = document.getElementById("explanation-box");
    if (!box) {
        return;
    }
    if (!explanation) {
        box.classList.add("hidden");
        box.innerHTML = "";
        return;
    }

    const reasonsHtml = (explanation.reasons || [])
        .map((item) => `<li>${item}</li>`)
        .join("");
    const risksList = explanation.risks || [];
    const risksHtml = risksList.length > 0
        ? risksList.map((item) => `<li>${item}</li>`).join("")
        : "<li>Önemli tarımsal risk tespit edilmedi.</li>";

    box.classList.remove("hidden");
    box.innerHTML = `
    <h4>Neden Bu Ürün Önerildi?</h4>
    <p class="explanation-summary">${explanation.summary_tr || ""}</p>
    ${reasonsHtml ? `<ul class="explanation-list reason-list">${reasonsHtml}</ul>` : ""}
    <h4>Tarımsal Risk & Dikkat Notları</h4>
    <ul class="explanation-list risk-list">${risksHtml}</ul>
  `;
}

function renderExtractedFeatures(features, featureStats) {
    const container = document.getElementById("features-grid");
    container.classList.remove("muted-text");
    container.innerHTML = "";

    Object.entries(features).forEach(([key, value]) => {
        const cell = document.createElement("div");
        cell.className = "feature-cell";

        const label = document.createElement("span");
        label.textContent = FEATURE_LABELS_TR[key] || key;

        const strong = document.createElement("strong");
        strong.textContent = Number(value).toFixed(2);

        cell.appendChild(label);
        cell.appendChild(strong);

        const stat = featureStats && featureStats[key];
        if (stat && stat.min !== undefined && stat.max !== undefined) {
            const rangeEl = document.createElement("small");
            rangeEl.className = "feature-range";
            rangeEl.textContent = `Min: ${Number(stat.min).toFixed(2)} | Maks: ${Number(stat.max).toFixed(2)}`;
            cell.appendChild(rangeEl);
        }

        container.appendChild(cell);
    });
}

function resetAnalysisPanel() {
    const statusEl = document.getElementById("analysis-status");
    statusEl.className = "status-banner status-idle";
    statusEl.textContent = "Haritadaki poligon veya dikdörtgen aracını kullanarak Manisa Gediz Havzası içinde analiz etmek istediğiniz alanı çizin.";

    const recBox = document.getElementById("recommended-box");
    recBox.classList.add("hidden");
    recBox.innerHTML = "";

    renderExplanation(null);

    const featuresGrid = document.getElementById("features-grid");
    featuresGrid.classList.add("muted-text");
    featuresGrid.textContent = "Henüz analiz yapılmadı.";

    if (suitabilityChart) {
        suitabilityChart.destroy();
        suitabilityChart = null;
    }
}

function replaceDrawnWithClippedGeometry(geometry) {
    drawnItems.clearLayers();
    const clippedLayer = L.geoJSON(geometry, {
        style: {
            color: "#22c55e",
            weight: 2,
            fillOpacity: 0.25
        }
    });
    clippedLayer.eachLayer((subLayer) => {
        drawnItems.addLayer(subLayer);
    });
}

async function analyzeGeometry(geometry, analysisLabel = "Seçilen Parsel") {
    const statusEl = document.getElementById("analysis-status");
    const recBox = document.getElementById("recommended-box");
    renderExplanation(null);

    statusEl.className = "status-banner status-loading";
    statusEl.textContent = `${analysisLabel} doğrulanıyor ve ML uygunluk analizi hesaplanıyor...`;
    recBox.classList.add("hidden");

    try {
        const resp = await fetch(`${API_BASE}/api/analyze-polygon`, {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({ geometry: geometry })
        });

        const data = await resp.json();
        if (!resp.ok) {
            drawnItems.clearLayers();
            resetAnalysisPanel();
            statusEl.className = "status-banner status-restricted";
            statusEl.textContent = data.detail || "Seçilen alan Manisa Gediz Havzası çalışma sınırı dışındadır.";
            return;
        }

        const studyInfo = data.study_area || {};
        if (studyInfo.was_clipped && studyInfo.analyzed_geometry) {
            replaceDrawnWithClippedGeometry(studyInfo.analyzed_geometry);
        }

        const clipNote = studyInfo.was_clipped
            ? ` (Sınır dışındaki alan devre dışı bırakıldı; havza içi %${studyInfo.in_basin_ratio_pct} analiz edildi.)`
            : "";

        const area = data.parcel_metrics;
        const areaText = area
            ? `${area.area_decare.toLocaleString("tr-TR")} dekar (${area.area_hectare.toLocaleString("tr-TR")} ha)`
            : "-";

        if (data.is_agricultural_eligible) {
            statusEl.className = "status-banner status-eligible";
            statusEl.textContent = `Tarıma Uygun Alan: Kısıt tespit edilmedi.${clipNote}`;
            if (data.recommended_crop) {
                const samplingLabel = data.metadata.sampling_mode === "all_touched"
                    ? " (küçük parsel)"
                    : "";
                recBox.classList.remove("hidden");
                recBox.innerHTML = `
          <div><strong>Analiz Alanı:</strong> ${analysisLabel}</div>
          <div><strong>Önerilen Birincil Ürün:</strong> ${data.recommended_crop.crop_name_tr} (%${data.recommended_crop.suitability_pct})</div>
          <div><strong>Parsel Alanı:</strong> ${areaText}</div>
          <div><strong>Model:</strong> ${data.metadata.model_name} | <strong>Piksel:</strong> ${data.metadata.analyzed_pixel_count ?? "-"}${samplingLabel}</div>
          <div><strong>Merkez:</strong> ${data.metadata.centroid.lat}, ${data.metadata.centroid.lon}</div>
        `;
            }
        } else {
            statusEl.className = "status-banner status-restricted";
            statusEl.textContent = `Tarıma Kapalı Alan — Tespit Edilen Kısıtlar: ${data.restrictions.join(", ")}${clipNote}`;
            recBox.classList.remove("hidden");
            recBox.innerHTML = `
        <div><strong>Analiz Alanı:</strong> ${analysisLabel}</div>
        <div><strong>Parsel Alanı:</strong> ${areaText}</div>
      `;
        }

        renderExplanation(data.explanation);
        renderSuitabilityChart(data.predictions);
        renderExtractedFeatures(data.extracted_features, data.feature_stats);
    } catch (err) {
        statusEl.className = "status-banner status-restricted";
        statusEl.textContent = "Sunucu ile bağlantı kurulamadı.";
    }
}

map.on(L.Draw.Event.CREATED, (event) => {
    drawnItems.clearLayers();
    const layer = event.layer;
    drawnItems.addLayer(layer);
    const geojson = layer.toGeoJSON();
    analyzeGeometry(geojson.geometry, "Seçilen Parsel");
});

map.on(L.Draw.Event.EDITED, (event) => {
    event.layers.eachLayer((layer) => {
        const geojson = layer.toGeoJSON();
        analyzeGeometry(geojson.geometry, "Düzenlenen Parsel");
    });
});

map.on(L.Draw.Event.DELETED, () => {
    if (drawnItems.getLayers().length === 0) {
        resetAnalysisPanel();
    }
});

document.getElementById("btn-clear-draw").addEventListener("click", () => {
    drawnItems.clearLayers();
    resetAnalysisPanel();
});

document.getElementById("btn-sample-parcel").addEventListener("click", () => {
    const sampleCoords = [
        [38.47, 28.10],
        [38.47, 28.14],
        [38.50, 28.14],
        [38.50, 28.10]
    ];
    drawnItems.clearLayers();
    const polygon = L.polygon(sampleCoords, {
        color: "#22c55e",
        weight: 2,
        fillOpacity: 0.25
    });
    drawnItems.addLayer(polygon);
    map.fitBounds(polygon.getBounds(), { maxZoom: 12 });
    analyzeGeometry(polygon.toGeoJSON().geometry, "Örnek Parsel (Salihli)");
});

loadBoundaries();
loadLayerCatalog();