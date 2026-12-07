# Solar PV România — Analiză MCDA / AHP & Zone RAA

Aplicație GIS + Streamlit pentru identificarea **Zonelor de Accelerare a Energiei Regenerabile (RAA)** și estimarea potențialului tehnic și economic fotovoltaic la nivelul întregii Românii (42 județe, 3.186 UAT-uri), bazată pe metodologia **RENewLand (Decembrie 2025)**.

## Arhitectură Hibridă Multi-Rezoluție (Cloud-Ready)

- **Pre-procesare locală (`pipeline/build_romania_cache.py`)**:
  - Extrage datele brute naționale (OSM `.pbf` via GDAL/pyogrio, Corine Land Cover 2018, Arii Protejate, DEM, GHI, venituri și populație UAT) într-o singură trecere.
  - Generează straturi de scor compacte `uint8` (`1–10`, compresie `DEFLATE`, fără pierdere de precizie) în `data/precomputed/`:
    - `national_100m/` — grilă națională unitară la **100m** (`EPSG:3844`) pentru vedere de ansamblu și clasamente live.
    - `counties_30m/<MNEMONIC>/` — grile detaliate la **30m** pentru toate cele **42 de județe** (calculate cu buffer de 10 km pentru eliminarea efectelor de margine).
    - `boundaries/` — limite județene și UAT simplificate (`EPSG:4326`) cu date economice naționale.
- **Aplicație Streamlit (`app.py`)**:
  - Încarcă doar datele pre-procesate din `data/precomputed/` (optimizat pentru limita de 1 GB RAM a Streamlit Community Cloud).
  - Recalculare instantanee WLC din slidere sau din matricea interactivă **AHP Saaty** (cu verificare live `CR < 0.10`).
  - Hartă interactivă Folium cu reproiecție dinamică `EPSG:3844 → EPSG:4326`, comutare straturi, hover tooltip pe județe/UAT-uri și export **CSV + GeoTIFF**.

## Rulare locală

1. **Generare / regenerare date pre-procesate** (necesită folderul `raw_data/`):
   ```bash
   python -m pipeline.build_romania_cache
   ```
   Opțiuni utile: `--only-national`, `--counties BH CJ B`, `--skip-vectors`, `--force`.

2. **Pornire aplicație Streamlit**:
   ```bash
   streamlit run app.py
   ```

## Publicare pe Streamlit Community Cloud

1. Fă `git add` și `git push` pe GitHub (fișierul `.gitignore` ignoră automat `raw_data/` și `cache/`, dar include `data/precomputed/`).
2. Pe [share.streamlit.io](https://share.streamlit.io), selectează repository-ul, branch-ul și fișierul principal `app.py`.
3. Streamlit Cloud va instala automat dependențele ușoare din `requirements.txt`.
