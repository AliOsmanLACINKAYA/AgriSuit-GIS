# AgriSuit-GIS — Manisa Gediz Havzası Tarımsal Uygunluk Analizi

**AgriSuit-GIS**, Manisa Gediz Havzası'nda parsel ve ilçe ölçeğinde tarımsal ürün uygunluk analizi yapan etkileşimli bir Web GIS ve Makine Öğrenmesi (ML) uygulamasıdır. Uydu tabanlı çevresel öznitelikler, arazi örtüsü kısıtları ve çok çıktılı uygunluk modelleri birleştirilerek **Buğday**, **Üzüm (Bağ)**, **Zeytin**, **Ayçiçeği** ve **Nohut** için bağımsız uygunluk yüzdeleri hesaplanır.

---

## Öne Çıkan Özellikler

* **Bağımsız Çok Çıktılı ML Modeli (XGBoost):** Her ürün için ekolojik eşikler ve Liebig'in minimum yasası mantığıyla kalibre edilmiş %0–%100 arası bağımsız uygunluk skorları üretir.
* **Docker/GeoServer Gerektirmeyen Raster Gösterimi:** Ürün uygunluk haritaları ve çevresel ara katmanlar (DEM, Eğim, Bakı, Sıcaklık, Yağış, NDVI, NDMI, LST, Toprak pH, Toprak Kil, CORINE) doğrudan FastAPI üzerinden `EPSG:3857` projeksiyonunda şeffaf PNG katmanı olarak servis edilir.
* **Dinamik Renk Skalaları:** Açılan her ara katman için ilgili bandın gerçek Manisa değer aralığına (min–ort–maks) ve birimine göre katmana özel renk rehberi sunulur.
* **Manisa Gediz Havzası Çalışma Alanı Kilidi:** Havza dışındaki poligonlar reddedilir; sınırdan taşan çizimler otomatik olarak havza sınırına kırpılarak analiz edilir.
* **Akıllı Küçük Parsel Örneklemesi:** 300 m çözünürlüklü rasterda 4'ten az piksel merkezi yakalayan küçük parsellerde otomatik olarak `all_touched` örneklemesine geçilir.
* **Metrik Parsel Alanı ve Öznitelik Dağılımı:** Seçilen alanın yüzölçümü `EPSG:32635` (UTM 35N) projeksiyonunda **dekar (dönüm)** ve **hektar** olarak hesaplanır; 9 çevresel özniteliğin ortalama değerinin yanında parsel içi **Min | Maks** aralığı gösterilir.
* **İlçe Bazlı Tıklama Analizi:** Haritada *Manisa İlçe Sınırları* katmanı açıkken herhangi bir ilçeye tıklanarak tüm ilçe için anlık uygunluk analizi çalıştırılabilir.
* **Tarımsal Kısıt Kontrolü:** CORINE arazi örtüsü, aşırı eğim (>22°) ve (yapılandırılmışsa) PostGIS kısıt katmanları üzerinden tarıma kapalı alanlar tespit edilir.

---

## Kullanılan Çevresel Öznitelikler (300 m Raster Yığını)

| Öznitelik | Açıklama | Birim |
| :--- | :--- | :--- |
| `Elevation_m` | Sayısal Yükseklik Modeli (DEM) | m |
| `Slope_deg` | Arazi Eğimi | ° |
| `Aspect_deg` | Bakı Yönü | ° |
| `Annual_Temp_C` | Yıllık Ortalama Sıcaklık | °C |
| `Annual_Precip_mm` | Yıllık Toplam Yağış | mm |
| `NDMI_Summer` | Yaz Nem İndeksi | - |
| `LST_Summer_C` | Yaz Arazi Yüzey Sıcaklığı | °C |
| `Soil_pH` | Toprak pH Değeri | pH |
| `Soil_Clay_Pct` | Toprak Kil Oranı | % |

*(Kısıt doğrulaması ve referans katmanlar için `CLC_LandCover` ve mevsimsel `NDVI` bantları da raster yığınında yer alır.)*

---

## Teknoloji Yığını

* **Backend:** FastAPI, Uvicorn, Rasterio, Shapely, NumPy, Pandas, Scikit-learn, XGBoost
* **Frontend:** HTML5, CSS3, ES6+ JavaScript, Leaflet, Leaflet.Draw, Chart.js (OSM & Esri Uydu altlık haritaları)
* **Veritabanı (Opsiyonel / CI):** PostgreSQL + PostGIS (kısıt katmanı entegrasyonu için)
* **Test & CI:** `pytest`, `unittest`, GitHub Actions

---

## Proje Yapısı

```text
AgriSuit-GIS/
├── data/
│   ├── processed/                 # 300m ML raster yığını ve uygunluk olasılık rasterları (.tif)
│   └── cog/                       # Cloud Optimized GeoTIFF çıktıları
├── src/
│   ├── backend/
│   │   ├── main.py                # FastAPI uygulama giriş noktası ve statik sunum
│   │   ├── suitability_router.py  # Analiz, katman, sınır ve raster overlay API uç noktaları
│   │   ├── ml_service.py          # Raster örnekleme, kısıt kontrolü ve ML tahmin servisi
│   │   ├── raster_overlay.py      # Doğrudan FastAPI PNG katman üretimi ve renk skalaları
│   │   ├── agronomic_analytics.py # UTM alan hesabı ve tarımsal gerekçe/risk analizi
│   │   └── study_area.py          # Manisa Gediz Havzası sınır doğrulama ve kırpma
│   ├── frontend/
│   │   ├── index.html             # Web GIS arayüzü
│   │   ├── styles.css             # Koyu tema arayüz stilleri
│   │   └── app.js                 # Harita etkileşimi, çizim, katmanlar ve grafikler
│   ├── ml/
│   │   ├── 01_prepare_dataset.py  # Ekolojik kalibrasyonlu çok çıktılı eğitim veri seti üretimi
│   │   ├── 02_train_evaluate.py   # Model eğitimi, değerlendirme ve artefakt kaydı
│   │   ├── 03_predict_suitability.py # Havza geneli ürün uygunluk rasterlarının üretimi
│   │   └── artifacts/             # Eğitilmiş model (.joblib), metrikler ve grafikler
│   └── rs_pipeline/
│       ├── 04_build_ml_feature_stack.py # 14 bantlı raster öznitelik yığını oluşturma
│       └── 05_convert_to_cog.py         # Rasterları COG formatına dönüştürme
├── tests/                         # Birim, API, arayüz, raster overlay ve PostGIS testleri
├── requirements-api.txt           # Backend & ML Python bağımlılıkları
└── run_agrisuit.bat               # Windows tek tık başlatıcı