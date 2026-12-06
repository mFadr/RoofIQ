# ☀️ Roof-IQ – AI Solar Potential Analyzer

Webová aplikace (postavená na frameworku Django), která pro libovolnou budovu v ČR najde půdorys v registru **RÚIAN**, z digitálního modelu povrchu **DMP OK** (ČÚZK) rozpozná jednotlivé střešní plochy, spočítá jejich sklon, orientaci a zastínění, navrhne optimální rozmístění solárních panelů a pomocí nástroje **PVGIS** (EK, JRC) odhadne instalovaný výkon a roční výrobu elektřiny.

🌐 **Živá aplikace:** [Spustit RoofIQ online](https://roofiq.icymushroom-d4c91f72.belgiumcentral.azurecontainerapps.io/)

> ⚠️ **Upozornění:** Výsledky jsou pouze **orientační** (jedná se o modelový výpočet z veřejných dat) a nenahrazují odborný technický posudek ani projektovou dokumentaci.

---

## 🚀 Rychlý start (lokální spuštění)

Aplikaci lze snadno spustit lokálně na systémech Windows, Linux i macOS:

```bash
# 1. Vytvoření a aktivace virtuálního prostředí
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

# 2. Instalace závislostí a nastavení prostředí
pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env

# 3. Migrace databáze a spuštění vývojového serveru
python manage.py migrate
python manage.py runserver
```

Po spuštění otevřete v prohlížeči adresu [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Vyhledejte libovolnou adresu (např. *„Náměstí Míru 10, Praha“*), nebo přibližte mapu, klikněte na vybranou budovu a zvolte **Analyzovat střechu**.

### Užitečné poznámky k provozu
* **Bez složitých závislostí:** Není nutná systémová instalace GDAL ani PostGIS – knihovna `rasterio` obsahuje vlastní GDAL, geometrie se zpracovávají v `Shapely`/`pyproj` a v databázi se ukládají jako GeoJSON (SQLite).
* **Testování:** `python manage.py test` (běží plně offline na syntetických datech, obsahuje 28 testů).
* **Administrace:** Vytvoření správce pomocí `python manage.py createsuperuser` → rozhraní dostupné na `/admin/`.

---

## 🏗️ Architektura projektu

Výpočetní logika je striktně oddělena do samostatných modulů. Vrstvy `views.py` a `api.py` slouží pouze k validaci vstupů a volání příslušných služeb.

| Modul | Popis a hlavní součásti |
| :--- | :--- |
| **`geodata/`** | Integrační vrstva: `clients/http.py` (retry, timeouty, cache, offline režim), `clients/cuzk.py` (RÚIAN, DMP OK, DMR 5G, Ortofoto), `clients/geocoder.py` (Nominatim), `crs.py` (převody WGS84 ↔ S-JTSK `EPSG:5514`). |
| **`buildings/`** | Model `Building`, vyhledání budovy v bodě, podle adresy či parcely, ručně zakreslené oblasti, API endpointy `/api/geocode/` a `/api/building/`. |
| **`roof_analysis/`** | `segmentation.py` (segmentace střešních rovin z DSM), `shading.py` (analýza horizontu), `pipeline.py` (orchestrace + DEMO režim), `segmenters.py` (rozhraní pro neuronový model). |
| **`solar_analysis/`** | `irradiance.py` (poloha Slunce, ozáření roviny), `scoring.py` (výpočet RoofIQ Score), `panels.py` (rozmístění panelů), `pvgis.py` (klient PVGIS), `service.py`, `explain.py`. |
| **`ai_assistant/`** | Příprava kontextu z výsledků, napojení na poskytovatele LLM (Anthropic / OpenAI přes `.env`), záložní pravidlové odpovědi bez LLM. |
| **`reports/`** | Model `Analysis` (výsledek jako JSON), detail analýzy, historie, mazání, PDF export, API analýzy. |
| **`accounts/`** | Registrace a přihlášení uživatelů; analýzy z anonymní relace se po přihlášení automaticky přiřadí k účtu. |
| **`core/`** | Hlavní dashboard, stránka „Data a metodika“, HTML šablony, styly CSS a klientský JS. |

---

## 🗺️ Datové zdroje a API (ověřeno 12/2026)

### Služby ČÚZK
Všechny URL adresy lze v případě potřeby přepsat v souboru `.env` (proměnné s prefixem `CUZK_*`). Používaný souřadnicový systém je **S-JTSK / Křovák East-North** (`EPSG:5514`, ArcGIS WKID `102067`).

| Datová sada | Endpoint služby | Technická poznámka |
| :--- | :--- | :--- |
| **RÚIAN** | `https://ags.cuzk.gov.cz/arcgis/rest/services/RUIAN/MapServer` | Vrstvy: `1` AdresniMisto, `3` StavebniObjekt, `5` Parcela, `7` KatastralniUzemi (`f=geojson`, `outSR=5514`). |
| **DMP OK** | `https://ags.cuzk.gov.cz/arcgis2/rest/services/dmp/ImageServer` | `exportImage?format=tiff&pixelType=F32` vrací **skutečné nadmořské výšky** (Float32 GeoTIFF), rozlišení pixelu 0,5 m. |
| **DMR 5G** | `https://ags.cuzk.gov.cz/arcgis2/rest/services/dmr5g/ImageServer` | Stejný formát jako DMP OK, rozlišení pixelu 2 m (digitální model reliéfu / terénu). |
| **Ortofoto** | `…/arcgis1/rest/services/ORTOFOTO_WM/MapServer/tile/{z}/{y}/{x}` | Mapové dlaždice pro UI; pro PDF export se využívá `…/ORTOFOTO/MapServer/export` (pouze obrazová data). |
| **Katastrální mapa** | `https://services.cuzk.gov.cz/wms/local-km-wms.asp` | Volitelná mapová vrstva přes WMS (vrstva `KN`). |

> 💡 **Tip pro hromadné zpracování:** WMS/WMTS služby poskytují pouze rastrové obrazy – pro výpočty se používá `ImageServer`. Pro offline nebo hromadné analýzy lze místo REST API stáhnout dlaždice DMP OK / DMR 5G přímo z [ČÚZK OpenData](https://ags.cuzk.gov.cz/opendata/) (GeoTIFF/LAZ) a nahradit funkci `cuzk.export_elevation`.

### Další externí služby a licence
* **Geokódování:** ČÚZK neposkytuje veřejné REST fulltextové hledání adres. Volný text se proto převádí přes OpenStreetMap Nominatim (`GEOCODER_URL`, limit max. 1 požadavek/s – nezapomeňte nastavit identifikující `GEOCODER_USER_AGENT`). Samotná budova a oficiální adresa se poté vždy dohledají v RÚIAN.
* **PVGIS:** `https://re.jrc.ec.europa.eu/api/v5_3/PVcalc` (bez nutnosti API klíče). Službě se předává zeměpisná šířka, délka, výkon, sklon, azimut, systémové ztráty a **horizont spočtený přímo z DMP OK** (`userhorizon`).
* **Licence:** Data ČÚZK jsou otevřená data pod licencí **CC BY 4.0** (nutno uvádět *„© ČÚZK“*); PVGIS **© EU**; OSM **© přispěvatelé OpenStreetMap (ODbL)**. Aktuální licenční podmínky vždy ověřte na [geoportal.cuzk.cz](https://geoportal.cuzk.cz).

---

## ⚙️ Konfigurace (`.env`)

| Proměnná | Význam a výchozí chování |
| :--- | :--- |
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | Standardní bezpečnostní a provozní nastavení frameworku Django. |
| `DATABASE_ENGINE=postgresql` + `DATABASE_*` | Přepnutí na PostgreSQL (ve výchozím stavu se používá SQLite). |
| `ROOFIQ_OFFLINE=1` | Vypne veškerá volání externích služeb – aplikace běží v demonstračním režimu (využijí se pouze data z lokální cache). |
| `PVGIS_ENABLED=0` | Vypne dotazy na PVGIS (odhad výroby se spočítá interním DEMO modelem). |
| `AI_PROVIDER`, `AI_MODEL`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | Konfigurace LLM vrstvy asistenta (`anthropic` / `openai` / `none`). Bez zadaného klíče se použijí pravidlové odpovědi. |
| `PDF_FONT_PATH` | Cesta k TTF fontu s podporou české diakritiky (jinak se použije `DejaVu` z matplotlib nebo systémový `Arial`). |
| `ROOFIQ_TORCH_MODEL` | Cesta k volitelnému TorchScript modelu pro segmentaci ortofota (viz `roof_analysis/segmenters.py`). |

* Váhy pro výpočet **RoofIQ Score**, výchozí parametry solárních panelů a dosah analýzy stínění jsou definovány v `roofiq/settings.py` pod slovníkem `ROOFIQ`.
* 🔒 **Bezpečnost:** Veškeré API klíče se čtou výhradně na straně serveru a do klientského JavaScriptu se nikdy nepropisují.

---

## 🧮 Postup výpočtu (krok za krokem)

1. **Identifikace budovy:** Vyhledání stavebního objektu v RÚIAN v místě kliknutí (nebo nejbližšího do 25 m); případně zpracování ručně zakresleného polygonu.
2. **Získání výškových dat:** Stažení rastrů DMP OK (krok 0,5 m) a DMR 5G (krok 2 m) pro okolí budovy s rezervou 62 m.
3. **Segmentace střechy:** Výpočet sklonu a orientace z vyhlazeného DSM → rozdělení do tříd (plochá střecha / 8 světových sektorů) → modální filtr a morfologické operace (OpenCV) → identifikace souvislých oblastí → proložení roviny (metoda nejmenších čtverců s odstraněním odlehlých bodů) → výsledný sklon, azimut a chyba RMSE.
4. **Analýza zastínění:** Výpočet profilu horizontu ve 36 směrech do vzdálenosti 60 m z DMP OK, rozlišení okolních budov a vegetace pomocí dat RÚIAN, výpočet ztrát přímého i difúzního záření na základě dráhy Slunce během reprezentativních dnů v roce.
5. **Návrh rozmístění panelů:** Vygenerování mřížky v rovině daného střešního segmentu (testuje se orientace na výšku i na šířku); na plochých střechách se navrhují jižně orientované řady s optimalizovaným rozestupem proti vzájemnému stínění.
6. **Výpočet RoofIQ Score:** Vážený součet dílčích metrik: `0,45 × ozáření` + `0,25 × zastínění` + `0,20 × využitelná plocha` + `0,10 × vhodnost pro montáž`. Celkové skóre střechy tvoří vážený průměr jejích segmentů.
7. **Odhad výroby elektřiny:** Volání API PVGIS pro každý vybraný segment (včetně vypočteného horizontu); při nedostupnosti služby se aktivuje záložní DEMO model.

---

## 🧪 Demonstrační režimy

Aby aplikace zůstala funkční i při výpadku externích státních či evropských API, obsahuje dva záložní režimy:

* **Nedostupná data DMP OK** → geometrie střechy je nahrazena předpokládanou sedlovou střechou se sklonem 35° (v aplikaci označeno štítkem `DEMONSTRAČNÍ GEOMETRIE`).
* **Nedostupné API PVGIS** → roční výroba se odhadne pomocí zjednodušeného interního modelu RoofIQ (označeno štítkem `DEMONSTRAČNÍ VÝROBA`).

Oba stavy jsou vždy zřetelně komunikovány v uživatelském rozhraní, v exportovaném PDF reportu i v odpovědích AI asistenta.

---

## ⚠️ Známá omezení

* **Stáří a přesnost výškových dat:** DMP OK (vzniklý obrazovou korelací) zachycuje stav území k datu leteckého snímkování. Na některých typech krytin může být povrch zašuměný a drobné prvky pod 0,5–1 m (střešní okna, menší komíny, hromosvody) model nerozpozná.
* **Model stínění:** Pracuje jako 2,5D model s dosahem 60 m a uvažuje vzrostlou vegetaci pouze ve stavu, v jakém byla v době snímkování.
* **Geometrické odchylky:** Půdorys budovy z RÚIAN a data z DMP OK se mohou o desítky centimetrů lišit; přesahy střech nejsou v katastrálním půdorysu budovy zahrnuty.
* **Technická a legislativní hlediska:** Výpočet nezohledňuje statickou únosnost krovu, typ střešní krytiny, požární odstupy, omezení památkové ochrany ani volnou kapacitu distribuční sítě pro připojení.
* **Neuronová segmentace:** Rozhraní pro segmentaci ortofota pomocí neuronové sítě je v kódu připraveno, ale repozitář neobsahuje předtrénovaný model.
* **Synchronní běh:** Celá analýza aktuálně běží synchronně v rámci HTTP požadavku (typicky trvá 1–10 s). Pro nasazení s vysokou zátěží se doporučuje přesunout funkci `run_analysis` do asynchronní fronty úloh (např. Celery nebo RQ).
