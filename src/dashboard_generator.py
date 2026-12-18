"""Generador de visor web (output/dashboard.html) en tema claro con mapa OpenStreetMap, filtro fuente y fecha de publicación."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from .config_loader import OUTPUT_DIR
from .deduplicator import compute_strong_dedup_key
from .normalizer import get_comuna_reference_coords, strip_accents_lower


def _jitter_coords(lat: float, lon: float, seed_text: str) -> tuple[float, float]:
    """Desplazamiento determinista pequeño (~400-800m) para no apilar pines referenciales de una misma comuna."""
    digest = hashlib.sha1(seed_text.encode("utf-8")).digest()
    angle = (digest[0] / 255.0) * 2.0 * math.pi
    radius = 0.002 + (digest[1] / 255.0) * 0.006
    return round(lat + radius * math.cos(angle), 6), round(lon + radius * math.sin(angle), 6)


def generate_dashboard_html(
    propiedades: list[dict[str, Any]],
    fuentes: list[dict[str, Any]],
    assisted_links: dict[str, Any],
    ultima_corrida: dict[str, Any] | None,
    perfil: dict[str, Any],
    output_path: Path = OUTPUT_DIR / "dashboard.html",
    email_history: list[dict[str, Any]] | None = None,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ultima_corrida_id = ultima_corrida.get("id") if ultima_corrida else None

    enriched_props = []
    for p in propiedades:
        item = dict(p)
        item["es_nueva_corrida"] = bool(ultima_corrida_id and p.get("primera_corrida_id") == ultima_corrida_id)
        item["strong_dedup_key"] = compute_strong_dedup_key(item)
        t_low = strip_accents_lower(item.get("titulo") or "")
        item["es_amoblado"] = "amoblad" in t_low
        item["es_compromiso_compra"] = (
            "compromiso" in t_low or "opcion a compra" in t_low or "opcion de compra" in t_low
        )
        if item.get("lat") is not None and item.get("lon") is not None:
            item["map_lat"] = item["lat"]
            item["map_lon"] = item["lon"]
            item["map_exacta"] = True
        else:
            rlat, rlon = get_comuna_reference_coords(item.get("comuna"))
            if rlat is not None and rlon is not None:
                jlat, jlon = _jitter_coords(rlat, rlon, f"{item.get('id')}-{item.get('url')}")
                item["map_lat"] = jlat
                item["map_lon"] = jlon
                item["map_exacta"] = False
            else:
                item["map_lat"] = None
                item["map_lon"] = None
                item["map_exacta"] = False
        enriched_props.append(item)

    payload = {
        "generado_en": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "ultima_corrida": ultima_corrida or {},
        "comunas_prioritarias": perfil.get("comunas_prioritarias", []),
        "caminos": perfil.get("caminos", {}),
        "propiedades": enriched_props,
        "fuentes": fuentes,
        "email_history": email_history or [],
        "assisted_links": assisted_links,
    }
    data_json = json.dumps(payload, ensure_ascii=False).replace("</script>", "<\\/script>")

    html = f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="referrer" content="strict-origin-when-cross-origin" />
  <title>Búsqueda Propiedades RM — Panel & Mapa</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.min.js"></script>
  <style>
    :root {{
      --bg: #f1f5f9;
      --surface: #ffffff;
      --surface-2: #f8fafc;
      --border: #e2e8f0;
      --border-strong: #cbd5e1;
      --text: #0f172a;
      --muted: #475569;
      --accent: #0284c7;
      --accent-hover: #0369a1;
      --green: #059669;
      --amber: #d97706;
      --red: #dc2626;
      --purple: #7c3aed;
      --shadow: 0 1px 3px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.45;
    }}
    header {{
      background: var(--surface);
      border-bottom: 1px solid var(--border-strong);
      padding: 18px 24px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      box-shadow: var(--shadow);
    }}
    header h1 {{ margin: 0; font-size: 1.38rem; letter-spacing: -0.02em; color: var(--text); }}
    .meta-bar {{ font-size: 0.86rem; color: var(--muted); }}
    .container {{ max-width: 1440px; margin: 0 auto; padding: 18px 24px 48px; }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
      gap: 12px;
      margin-bottom: 18px;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 13px 15px;
      box-shadow: var(--shadow);
    }}
    .kpi .label {{ font-size: 0.74rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; font-weight: 600; }}
    .kpi .val {{ font-size: 1.5rem; font-weight: 800; margin-top: 2px; color: var(--text); }}
    .kpi .sub {{ font-size: 0.78rem; color: var(--muted); }}
    .tabs {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      border-bottom: 1px solid var(--border-strong);
      margin-bottom: 16px;
      padding-bottom: 10px;
    }}
    .tab-btn {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border-strong);
      padding: 8px 16px;
      border-radius: 8px;
      cursor: pointer;
      font-weight: 600;
      font-size: 0.9rem;
      transition: all 0.15s;
    }}
    .tab-btn:hover {{ background: var(--surface-2); color: var(--text); }}
    .tab-btn.active {{
      background: var(--accent);
      color: #ffffff;
      border-color: var(--accent);
    }}
    .tab-panel {{ display: none; }}
    .tab-panel.active {{ display: block; }}
    .filters {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: flex-end;
      margin-bottom: 16px;
      box-shadow: var(--shadow);
    }}
    .filter-group {{ display: flex; flex-direction: column; gap: 4px; min-width: 150px; }}
    .filter-group label {{ font-size: 0.76rem; color: var(--muted); font-weight: 600; }}
    input, select, textarea {{
      background: #ffffff;
      color: var(--text);
      border: 1px solid var(--border-strong);
      border-radius: 6px;
      padding: 7px 10px;
      font-size: 0.88rem;
    }}
    input:focus, select:focus {{ outline: 2px solid rgba(2, 132, 199, 0.25); border-color: var(--accent); }}
    .check-inline {{ display: flex; align-items: center; gap: 6px; padding-bottom: 6px; font-size: 0.88rem; color: var(--text); cursor: pointer; }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(365px, 1fr));
      gap: 14px;
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 15px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      box-shadow: var(--shadow);
      transition: border-color 0.15s, box-shadow 0.15s;
    }}
    .card:hover {{ border-color: var(--border-strong); box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08); }}
    .card.prioritaria {{ border-left: 4px solid var(--green); }}
    .card.nueva {{ box-shadow: 0 0 0 2px rgba(217, 119, 6, 0.45); }}
    .card.descartada {{ opacity: 0.58; background: #f8fafc; }}
    .card-top {{ display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; }}
    .badges {{ display: flex; flex-wrap: wrap; gap: 5px; }}
    .badge {{
      font-size: 0.72rem;
      padding: 2px 8px;
      border-radius: 999px;
      font-weight: 600;
      background: #e2e8f0;
      color: #334155;
    }}
    .b-prio {{ background: #dcfce7; color: #166534; }}
    .b-new {{ background: #fef3c7; color: #92400e; }}
    .b-casa {{ background: #ede9fe; color: #5b21b6; }}
    .b-depto {{ background: #e0f2fe; color: #075985; }}
    .b-warn {{ background: #ffedd5; color: #9a3412; }}
    .b-drop {{ background: #d1fae5; color: #065f46; }}
    .b-err {{ background: #fee2e2; color: #991b1b; }}
    .b-ok {{ background: #ecfeff; color: #155e75; }}
    .title {{ font-size: 1rem; font-weight: 700; margin: 0; color: var(--text); }}
    .price-box {{
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 12px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .price-main {{ font-size: 1.24rem; font-weight: 800; color: var(--accent); }}
    .price-sub {{ font-size: 0.8rem; color: var(--muted); }}
    .price-total {{ font-size: 0.88rem; font-weight: 600; color: var(--text); }}
    .specs {{ display: flex; flex-wrap: wrap; gap: 10px; font-size: 0.84rem; color: #334155; }}
    .spec-missing {{ color: #b45309; font-style: italic; }}
    .meta-row {{
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 6px;
      font-size: 0.8rem;
      color: var(--muted);
    }}
    .pub-date {{ font-weight: 600; color: #334155; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: auto; padding-top: 6px; }}
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 6px 12px;
      border-radius: 7px;
      text-decoration: none;
      font-size: 0.82rem;
      font-weight: 600;
      border: 1px solid var(--border-strong);
      background: var(--surface-2);
      color: var(--text);
      cursor: pointer;
    }}
    .btn:hover {{ background: #e2e8f0; }}
    .btn-primary {{ background: var(--accent); color: #ffffff; border-color: var(--accent); }}
    .btn-primary:hover {{ background: var(--accent-hover); }}
    .btn-maps {{ background: #ecfdf5; color: #065f46; border-color: #6ee7b7; }}
    .btn-maps:hover {{ background: #d1fae5; }}
    .user-ctrl {{
      display: flex;
      gap: 6px;
      align-items: center;
      border-top: 1px solid var(--border);
      padding-top: 8px;
      font-size: 0.8rem;
    }}
    #map {{
      height: 620px;
      width: 100%;
      border-radius: 12px;
      border: 1px solid var(--border-strong);
      background: #e2e8f0;
    }}
    .map-legend {{
      display: flex;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 10px;
      font-size: 0.86rem;
      color: var(--muted);
    }}
    table {{ width: 100%; border-collapse: collapse; background: var(--surface); border-radius: 10px; overflow: hidden; box-shadow: var(--shadow); }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; font-size: 0.86rem; }}
    th {{ background: var(--surface-2); color: var(--muted); font-weight: 700; }}
    .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }}
    .panel-box {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px; box-shadow: var(--shadow); }}
    .panel-box h3 {{ margin: 0 0 10px; font-size: 1rem; color: var(--text); }}
    .link-pills {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 10px; }}
    .pill {{
      font-size: 0.8rem;
      padding: 5px 10px;
      border-radius: 6px;
      background: var(--surface-2);
      border: 1px solid var(--border-strong);
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }}
    .pill:hover {{ border-color: var(--accent); background: #e0f2fe; }}
    .empty-state {{
      background: var(--surface);
      border: 1px dashed var(--border-strong);
      border-radius: 12px;
      padding: 28px;
      text-align: center;
      color: var(--muted);
    }}
    .toast {{
      position: fixed;
      bottom: 20px;
      right: 20px;
      background: var(--green);
      color: #ffffff;
      padding: 10px 16px;
      border-radius: 8px;
      font-weight: 700;
      display: none;
      z-index: 9999;
      box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    }}
    code {{ background: #e2e8f0; padding: 1px 5px; border-radius: 4px; font-size: 0.84em; color: #0f172a; }}
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      background: rgba(15, 23, 42, 0.45);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 9998;
      padding: 16px;
    }}
    .modal-backdrop.open {{ display: flex; }}
    .modal-card {{
      background: #ffffff;
      border: 1px solid var(--border-strong);
      border-radius: 12px;
      padding: 20px;
      width: 100%;
      max-width: 480px;
      box-shadow: 0 20px 40px rgba(15, 23, 42, 0.18);
    }}
    .modal-card h3 {{ margin: 0 0 8px; font-size: 1.05rem; }}
    .modal-field {{ display: flex; flex-direction: column; gap: 4px; margin-bottom: 12px; }}
    .modal-field label {{ font-size: 0.8rem; font-weight: 600; color: var(--muted); }}
    .pill-sync-on {{ background: #dcfce7 !important; color: #166534 !important; border-color: #86efac !important; }}
    .alt-sources {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px;
      font-size: 0.78rem;
      color: var(--muted);
      padding-top: 6px;
      border-top: 1px dashed var(--border);
    }}
    .alt-sources a {{
      display: inline-flex;
      align-items: center;
      padding: 4px 9px;
      border-radius: 6px;
      background: #f1f5f9;
      border: 1px solid var(--border-strong);
      color: var(--accent);
      text-decoration: none;
      font-weight: 600;
    }}
    .alt-sources a:hover {{ background: #e0f2fe; border-color: var(--accent); }}
    .b-amob {{ background: #fef9c3; color: #854d0e; border: 1px solid #fde047; }}
    .b-comp {{ background: #e0e7ff; color: #3730a3; border: 1px solid #c7d2fe; }}
    /* Optimización móvil (celular 360px - 768px) */
    @media (max-width: 768px) {{
      header {{ padding: 12px 14px; flex-direction: column; align-items: stretch; gap: 10px; }}
      header h1 {{ font-size: 1.15rem; }}
      header > div:last-child {{ align-items: flex-start !important; }}
      .container {{ padding: 10px 12px 32px; }}
      .kpis {{ grid-template-columns: repeat(2, 1fr); gap: 8px; }}
      .kpi {{ padding: 10px; }}
      .kpi .val {{ font-size: 1.25rem; }}
      .tabs {{ flex-wrap: nowrap; overflow-x: auto; -webkit-overflow-scrolling: touch; padding-bottom: 4px; }}
      .tab-btn {{ white-space: nowrap; flex-shrink: 0; padding: 9px 13px; font-size: 0.85rem; }}
      .filters {{ padding: 12px; gap: 10px; }}
      .filter-group {{ min-width: 100%; flex: 1 1 100%; }}
      select, input[type="text"], input[type="number"] {{ font-size: 16px; min-height: 40px; padding: 8px 10px; }}
      .check-inline {{ width: 100%; padding: 6px 4px; font-size: 0.9rem; }}
      .check-inline input {{ width: 18px; height: 18px; }}
      .cards {{ grid-template-columns: 1fr; gap: 12px; }}
      .card {{ padding: 13px; }}
      .price-box {{ flex-direction: column; align-items: flex-start; gap: 4px; }}
      .price-total {{ text-align: left !important; }}
      .actions {{ display: flex; flex-wrap: wrap; gap: 8px; }}
      .btn {{ min-height: 40px; padding: 8px 13px; font-size: 0.86rem; flex: 1 1 auto; justify-content: center; }}
      .alt-sources a {{ min-height: 34px; padding: 6px 11px; font-size: 0.82rem; }}
      .user-ctrl {{ flex-direction: column; align-items: stretch; }}
      .user-ctrl select, .user-ctrl input {{ width: 100%; }}
      #map {{ height: 460px; }}
      .grid-2 {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>Búsqueda de Propiedades RM (Arriendo)</h1>
      <div class="meta-bar" id="metaBar"></div>
    </div>
    <div style="display:flex; flex-direction:column; align-items:flex-end; gap:8px;">
      <div class="meta-bar">
        Casas máx. <strong>$1.300.000</strong> · Deptos máx. <strong>$1.100.000</strong> (+~$200.000 GC ref.) · <strong>3+ dorms · 75+ m²</strong>
      </div>
      <div style="display:flex; gap:6px; flex-wrap:wrap;">
        <button id="syncCloudBtn" class="pill" style="cursor:pointer;" onclick="openSyncModal()">☁️ Sync Nube</button>
        <button id="syncRefreshBtn" class="pill" style="cursor:pointer; display:none;" title="Traer últimos cambios de tu esposa / otros dispositivos" onclick="pullCloudStates(false)">🔄 Actualizar notas</button>
        <a class="pill" href="./propiedades.xlsx" download>⬇ Excel (.xlsx)</a>
        <a class="pill" href="./propiedades.csv" download>⬇ CSV</a>
        <button class="pill" style="cursor:pointer;" onclick="exportUserNotes()">💾 Exportar mis notas</button>
        <label class="pill" style="cursor:pointer;">📂 Importar notas<input type="file" accept=".json" style="display:none" onchange="importUserNotes(event)" /></label>
      </div>
    </div>
  </header>

  <div class="container">
    <div class="kpis" id="kpis"></div>

    <div class="tabs">
      <button class="tab-btn active" data-tab="tab-props">Propiedades</button>
      <button class="tab-btn" data-tab="tab-map">Mapa Interactivo</button>
      <button class="tab-btn" data-tab="tab-assisted">Accesos Rápidos & Descubrimiento</button>
      <button class="tab-btn" data-tab="tab-census">Censo & Log de Correos</button>
    </div>

    <!-- TAB 1: PROPIEDADES -->
    <section id="tab-props" class="tab-panel active">
      <div class="filters">
        <div class="filter-group">
          <label>Camino / Tipo</label>
          <select id="fTipo">
            <option value="all">Todas (Casas + Deptos)</option>
            <option value="casa">Solo Casas (máx. $1.3M)</option>
            <option value="departamento">Solo Deptos (máx. $1.1M)</option>
            <option value="desconocido">Tipo no informado</option>
          </select>
        </div>
        <div class="filter-group">
          <label>Comuna</label>
          <select id="fComuna"><option value="all">Todas las comunas RM</option></select>
        </div>
        <div class="filter-group">
          <label>Fuente</label>
          <select id="fFuente"><option value="all">Todas las fuentes</option></select>
        </div>
        <div class="filter-group">
          <label>Ordenar por</label>
          <select id="fOrden">
            <option value="precio_prio">Prioridad comunas + Menor a mayor precio</option>
            <option value="precio_asc">Menor a mayor precio (todas las comunas)</option>
            <option value="fecha_desc">Fecha publicación (más recientes primero)</option>
            <option value="fecha_prio">Prioridad comunas + Más recientes primero</option>
            <option value="m2_desc">Mayor superficie (m²)</option>
          </select>
        </div>
        <div class="filter-group">
          <label>Estado seguimiento</label>
          <select id="fEstado">
            <option value="activas">Activas (ocultar descartadas)</option>
            <option value="all">Todos los estados</option>
            <option value="nueva">Solo nuevas</option>
            <option value="interesante">Interesantes</option>
            <option value="contactada">Contactadas</option>
            <option value="visitada">Visitadas</option>
            <option value="descartada">Descartadas</option>
          </select>
        </div>
        <div class="filter-group" style="min-width:130px;">
          <label>Arriendo máx. (CLP)</label>
          <input type="number" id="fPrecioMax" placeholder="Ej. 1100000" step="50000" />
        </div>
        <div class="filter-group" style="flex:1; min-width: 180px;">
          <label>Buscar texto / calle / sector</label>
          <input type="text" id="fTexto" placeholder="Ej. Ñuñoa, metro, patio..." />
        </div>
        <label class="check-inline"><input type="checkbox" id="fSoloPrio" /> Solo 6 comunas prioritarias</label>
        <label class="check-inline"><input type="checkbox" id="fSoloNuevas" /> Solo novedades</label>
        <label class="check-inline"><input type="checkbox" id="fAgruparRepetidos" checked /> Agrupar repetidos</label>
        <label class="check-inline"><input type="checkbox" id="fOcultarAmoblados" /> Ocultar amoblados</label>
        <label class="check-inline"><input type="checkbox" id="fMostrarFuera" /> Ver fuera de filtro</label>
      </div>
      <div id="propsCount" style="margin-bottom:10px; color:var(--muted); font-size:0.88rem; font-weight:500;"></div>
      <div class="cards" id="cardsContainer"></div>
    </section>

    <!-- TAB 2: MAPA -->
    <section id="tab-map" class="tab-panel">
      <div class="map-legend">
        <span>🟢 <strong>Pin verde:</strong> Ubicación exacta (coordenadas del aviso)</span>
        <span>🟡 <strong>Pin ámbar:</strong> Ubicación referencial (centro aproximado de comuna — usa el botón Google Maps en cada ficha)</span>
        <span id="mapCounter"></span>
      </div>
      <div id="map"></div>
    </section>

    <!-- TAB 3: ACCESOS RAPIDOS & DESCUBRIMIENTO -->
    <section id="tab-assisted" class="tab-panel">
      <div class="panel-box" style="margin-bottom:14px;">
        <h3>1. Búsquedas Pre-filtradas en 1 Clic (Fuentes Asistidas por Comuna Prioritaria)</h3>
        <p style="margin:0 0 12px; color:var(--muted); font-size:0.86rem;">
          Si encuentras una buena propiedad en Instagram, Houm, Yapo u otro portal, puedes agregarla en <code>data/inbox/manual.csv</code> (incluso directo en GitHub) o por consola con:<br/>
          <code>.\\.venv\\Scripts\\python.exe src/main.py add-url "URL_DEL_AVISO" --precio 1050000 --comuna "Ñuñoa" --tipo departamento --dorms 3</code>
        </p>
        <div class="grid-2" id="assistedComunas"></div>
      </div>
      <div class="grid-2">
        <div class="panel-box">
          <h3>2. Corredoras Boutique e Instagram</h3>
          <div id="assistedBoutique"></div>
        </div>
        <div class="panel-box">
          <h3>3. Corredoras Tradicionales (Web Directa)</h3>
          <div id="assistedCorredoras"></div>
        </div>
      </div>
      <div class="panel-box" style="margin-top:14px;">
        <h3>4. Descubrimiento de Nuevas Fuentes RM</h3>
        <p style="margin:0 0 10px; color:var(--muted); font-size:0.86rem;">
          Usa estos accesos periódicamente para descubrir nuevas corredoras locales o cuentas boutique e incorporarlas al censo con <code>src/main.py add-source</code>.
        </p>
        <div id="discoveryBox"></div>
      </div>
    </section>

    <!-- TAB 4: CENSO Y LOG DE CORREOS -->
    <section id="tab-census" class="tab-panel">
      <div class="panel-box" style="margin-bottom:16px;">
        <h3>📧 Registro de Correos Diarios Enviados</h3>
        <p style="margin:0 0 10px; font-size:0.84rem; color:var(--muted);">
          Programado para la mañana (~08:17–08:45 AM hora Chile, cron <code>17 11 * * *</code>). Aquí queda registrado cada envío real con hora de Chile.
        </p>
        <table>
          <thead>
            <tr>
              <th>Fecha / Hora (Chile)</th>
              <th>Asunto</th>
              <th>Deptos</th>
              <th>Casas</th>
              <th>Bajadas</th>
              <th>Estado</th>
            </tr>
          </thead>
          <tbody id="emailLogBody"></tbody>
        </table>
      </div>

      <h3 style="margin:0 0 10px;">🗂️ Censo de Fuentes RM</h3>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Fuente</th>
            <th>Categoría</th>
            <th>Estado Censo</th>
            <th>Método</th>
            <th>Última Corrida</th>
            <th>Avisos</th>
            <th>Web / IG</th>
          </tr>
        </thead>
        <tbody id="censusBody"></tbody>
      </table>
    </section>
  </div>

  <div class="toast" id="toast">Guardado</div>

  <!-- MODAL SYNC GOOGLE SHEETS -->
  <div class="modal-backdrop" id="syncModal">
    <div class="modal-card">
      <h3>☁️ Sincronización PC ↔ Celular (Google Sheets)</h3>
      <div id="magicShareBox" style="display:none; background:#f0fdf4; border:1px solid #86efac; border-radius:10px; padding:12px; margin-bottom:14px;">
        <div style="font-weight:700; color:#166534; font-size:0.88rem; margin-bottom:6px;">
          📲 Conectar tu celular o el de tu esposa en 1 clic (sin escribir nada)
        </div>
        <p style="margin:0 0 10px; font-size:0.8rem; color:#15803d;">
          Escanea este QR con la cámara del celular o envía el enlace mágico por WhatsApp. Al abrirlo, queda conectado automáticamente para siempre.
        </p>
        <div style="display:flex; gap:12px; align-items:center; flex-wrap:wrap;">
          <div id="magicQrContainer" style="background:#ffffff; padding:8px; border-radius:8px; border:1px solid #bbf7d0; line-height:0;"></div>
          <div style="display:flex; flex-direction:column; gap:8px; flex:1; min-width:170px;">
            <button class="btn btn-primary" onclick="copyMagicLink()">📋 Copiar enlace mágico</button>
            <button class="btn btn-maps" onclick="shareMagicWhatsApp()">💬 Enviar por WhatsApp</button>
          </div>
        </div>
      </div>
      <details id="manualSyncDetails" open>
        <summary style="cursor:pointer; font-size:0.84rem; font-weight:600; color:var(--muted); margin-bottom:10px;">
          Configuración manual (solo en el primer dispositivo)
        </summary>
        <div class="modal-field">
          <label>URL Google Apps Script (termina en /exec)</label>
          <input type="url" id="syncUrlInput" placeholder="https://script.google.com/macros/s/.../exec" />
        </div>
        <div class="modal-field">
          <label>PIN secreto (SECRET_TOKEN)</label>
          <input type="password" id="syncTokenInput" placeholder="Tu PIN privado" />
        </div>
      </details>
      <div id="syncStatusMsg" style="font-size:0.8rem; color:var(--muted); margin-bottom:12px;"></div>
      <div style="display:flex; gap:8px; justify-content:flex-end; flex-wrap:wrap;">
        <button class="btn" onclick="disconnectCloudSync()">Desconectar</button>
        <button class="btn" onclick="closeSyncModal()">Cerrar</button>
        <button class="btn btn-primary" onclick="saveAndTestCloudSync()">Guardar y sincronizar</button>
      </div>
    </div>
  </div>

  <script>
    const DATA = {data_json};
    const isLocalApi = (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost');
    const STORAGE_KEY = 'busqueda_propiedades_rm_estados_v1';
    const CLOUD_CFG_KEY = 'busqueda_propiedades_rm_cloud_cfg_v1';
    let mapInstance = null;
    let markersLayer = null;

    function propKey(p) {{ return `${{p.fuente_id}}:${{p.external_id}}`; }}

    function getCloudConfig() {{
      try {{
        const cfg = JSON.parse(localStorage.getItem(CLOUD_CFG_KEY) || '{{}}');
        if (cfg && cfg.url && cfg.token) return cfg;
      }} catch (e) {{}}
      return null;
    }}

    function updateSyncButtonUI() {{
      const btn = document.getElementById('syncCloudBtn');
      const refBtn = document.getElementById('syncRefreshBtn');
      if (!btn) return;
      const cfg = getCloudConfig();
      if (cfg) {{
        btn.textContent = '☁️ Sync Nube ✓';
        btn.classList.add('pill-sync-on');
        if (refBtn) refBtn.style.display = 'inline-block';
      }} else {{
        btn.textContent = '☁️ Sync Nube';
        btn.classList.remove('pill-sync-on');
        if (refBtn) refBtn.style.display = 'none';
      }}
    }}

    function buildMagicSyncUrl() {{
      const cfg = getCloudConfig();
      if (!cfg) return null;
      const jsonStr = JSON.stringify({{ u: cfg.url, t: cfg.token }});
      const b64 = btoa(unescape(encodeURIComponent(jsonStr)))
        .replace(/\\+/g, '-').replace(/\\//g, '_').replace(/=+$/, '');
      const base = window.location.origin + window.location.pathname;
      return `${{base}}#sync=${{b64}}`;
    }}

    function consumeMagicSyncHash() {{
      const h = window.location.hash || '';
      if (!h.startsWith('#sync=')) return false;
      try {{
        let b64 = h.slice(6).replace(/-/g, '+').replace(/_/g, '/');
        while (b64.length % 4) b64 += '=';
        const decoded = JSON.parse(decodeURIComponent(escape(atob(b64))));
        if (decoded && decoded.u && decoded.t) {{
          localStorage.setItem(CLOUD_CFG_KEY, JSON.stringify({{ url: decoded.u, token: decoded.t }}));
          // Limpiar inmediatamente el hash sensible de la barra de dirección
          if (window.history && window.history.replaceState) {{
            window.history.replaceState(null, '', window.location.pathname + window.location.search);
          }}
          return true;
        }}
      }} catch (e) {{}}
      return false;
    }}

    function renderMagicShareUI() {{
      const box = document.getElementById('magicShareBox');
      const qrBox = document.getElementById('magicQrContainer');
      const details = document.getElementById('manualSyncDetails');
      const magicUrl = buildMagicSyncUrl();
      if (!magicUrl || !window.location.protocol.startsWith('http')) {{
        if (box) box.style.display = 'none';
        if (details) details.open = true;
        return;
      }}
      box.style.display = 'block';
      if (details) details.open = false;
      qrBox.innerHTML = '';
      if (typeof qrcode === 'function') {{
        try {{
          const qr = qrcode(0, 'M');
          qr.addData(magicUrl);
          qr.make();
          qrBox.innerHTML = qr.createSvgTag({{ cellSize: 3, margin: 2 }});
        }} catch (e) {{
          qrBox.innerHTML = '<span style="font-size:11px;color:#475569">Usa el botón Copiar</span>';
        }}
      }}
    }}

    async function copyMagicLink() {{
      const magicUrl = buildMagicSyncUrl();
      if (!magicUrl) return;
      try {{
        await navigator.clipboard.writeText(magicUrl);
        showToast('📋 Enlace mágico copiado (pégalo en WhatsApp)');
      }} catch (e) {{
        prompt('Copia este enlace mágico y envíalo por WhatsApp:', magicUrl);
      }}
    }}

    function shareMagicWhatsApp() {{
      const magicUrl = buildMagicSyncUrl();
      if (!magicUrl) return;
      const msg = `Abre este enlace 1 sola vez para conectar el buscador de propiedades RM sincronizado: ${{magicUrl}}`;
      window.open(`https://wa.me/?text=${{encodeURIComponent(msg)}}`, '_blank', 'noopener');
    }}

    function openSyncModal() {{
      const cfg = getCloudConfig() || {{}};
      document.getElementById('syncUrlInput').value = cfg.url || '';
      document.getElementById('syncTokenInput').value = cfg.token || '';
      document.getElementById('syncStatusMsg').textContent = cfg.url
        ? 'Conectado en este dispositivo. Usa el QR o el botón de WhatsApp arriba para conectar tu celular o el de tu esposa en 1 clic.'
        : 'Aún no conectado en este dispositivo.';
      renderMagicShareUI();
      document.getElementById('syncModal').classList.add('open');
    }}

    function closeSyncModal() {{
      document.getElementById('syncModal').classList.remove('open');
    }}

    function disconnectCloudSync() {{
      localStorage.removeItem(CLOUD_CFG_KEY);
      updateSyncButtonUI();
      closeSyncModal();
      showToast('Sincronización desconectada en este dispositivo');
    }}

    async function pullCloudStates(silent = true) {{
      const cfg = getCloudConfig();
      if (!cfg) return false;
      try {{
        const url = `${{cfg.url}}?token=${{encodeURIComponent(cfg.token)}}&action=get_states`;
        const res = await fetch(url);
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Error de autenticación');
        const remote = data.states || {{}};
        const merged = Object.assign(loadLocalStates(), remote);
        localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
        mergeLocalStates();
        renderCards();
        if (!silent) showToast(`☁️ Sincronizado (${{Object.keys(remote).length}} registros)`);
        return true;
      }} catch (e) {{
        if (!silent) showToast(`Error Sync Nube: ${{e.message}}`, false);
        return false;
      }}
    }}

    async function saveAndTestCloudSync() {{
      const url = (document.getElementById('syncUrlInput').value || '').trim();
      const token = (document.getElementById('syncTokenInput').value || '').trim();
      const msgEl = document.getElementById('syncStatusMsg');
      if (!url || !token) {{
        msgEl.textContent = 'Ingresa tanto la URL (/exec) como el PIN secreto.';
        return;
      }}
      msgEl.textContent = 'Probando conexión con Google Sheets...';
      localStorage.setItem(CLOUD_CFG_KEY, JSON.stringify({{ url, token }}));
      updateSyncButtonUI();
      const ok = await pullCloudStates(false);
      if (ok) {{
        closeSyncModal();
      }} else {{
        msgEl.textContent = 'No se pudo conectar. Verifica que la URL termine en /exec y que el PIN coincida con SECRET_TOKEN.';
      }}
    }}

    function loadLocalStates() {{
      try {{
        return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{{}}');
      }} catch (e) {{
        return {{}};
      }}
    }}

    function mergeLocalStates() {{
      if (isLocalApi) return;
      const saved = loadLocalStates();
      DATA.propiedades.forEach(p => {{
        const s = saved[propKey(p)];
        if (s) {{
          if (s.estado_usuario) p.estado_usuario = s.estado_usuario;
          if (s.notas !== undefined) p.notas = s.notas;
        }}
      }});
    }}
    mergeLocalStates();

    const fmtCLP = (n) => (n === null || n === undefined) ? 'Sin precio' : '$' + Math.round(n).toLocaleString('es-CL');

    function fmtDateCL(isoStr) {{
      if (!isoStr) return '';
      const d = isoStr.slice(0, 10).split('-');
      if (d.length !== 3) return isoStr;
      return `${{d[2]}}/${{d[1]}}/${{d[0]}}`;
    }}

    function effectivePubDate(p) {{
      return p.fecha_publicacion || (p.primera_vez_vista ? p.primera_vez_vista.slice(0, 10) : '1970-01-01');
    }}

    function effectiveTotalPrice(p) {{
      return p.costo_total_estimado_clp ?? p.precio_clp ?? 999999999;
    }}

    function showToast(msg, ok = true) {{
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.style.background = ok ? '#059669' : '#dc2626';
      el.style.color = '#ffffff';
      el.style.display = 'block';
      setTimeout(() => el.style.display = 'none', 2200);
    }}

    function initMetaAndKpis() {{
      const run = DATA.ultima_corrida || {{}};
      const ufTxt = run.uf_usada ? `UF usada: ${{fmtCLP(run.uf_usada)}} (${{run.uf_origen || ''}})` : 'Sin corrida registrada aún';
      document.getElementById('metaBar').textContent = `Actualizado: ${{DATA.generado_en}} · ${{ufTxt}}`;

      const okProps = DATA.propiedades.filter(p => p.cumple_perfil && p.estado_usuario !== 'descartada');
      const casas = okProps.filter(p => p.tipo_propiedad === 'casa').length;
      const deptos = okProps.filter(p => p.tipo_propiedad === 'departamento').length;
      const prio = okProps.filter(p => p.es_comuna_prioritaria).length;
      const nuevas = okProps.filter(p => p.es_nueva_corrida).length;
      const gcReales = okProps.filter(p => p.gastos_comunes_clp !== null && p.gastos_comunes_clp !== undefined).length;

      const kpis = [
        {{ label: 'Propiedades en perfil', val: okProps.length, sub: `${{prio}} en tus 6 comunas prioritarias` }},
        {{ label: 'Camino Casas', val: casas, sub: 'Tope máx. $1.300.000 CLP' }},
        {{ label: 'Camino Deptos', val: deptos, sub: 'Tope máx. $1.100.000 CLP' }},
        {{ label: 'Novedades última corrida', val: nuevas, sub: 'Vistas por primera vez' }},
        {{ label: 'Con Gasto Común real', val: gcReales, sub: 'Extraído desde ficha o aviso' }},
        {{ label: 'Fuentes en censo', val: DATA.fuentes.length, sub: 'Concentradores, corredoras y boutique' }},
      ];
      document.getElementById('kpis').innerHTML = kpis.map(k => `
        <div class="kpi">
          <div class="label">${{k.label}}</div>
          <div class="val">${{k.val}}</div>
          <div class="sub">${{k.sub}}</div>
        </div>
      `).join('');

      // Poblar dropdown comunas
      const comunasSet = new Set(DATA.comunas_prioritarias);
      DATA.propiedades.forEach(p => {{ if (p.comuna) comunasSet.add(p.comuna); }});
      const selCom = document.getElementById('fComuna');
      Array.from(comunasSet).forEach(c => {{
        const opt = document.createElement('option');
        opt.value = c;
        opt.textContent = DATA.comunas_prioritarias.includes(c) ? `★ ${{c}}` : c;
        selCom.appendChild(opt);
      }});

      // Poblar dropdown fuentes con conteo de propiedades que cumplen perfil
      const fuenteCounts = {{}};
      const fuenteNames = {{}};
      DATA.propiedades.forEach(p => {{
        const fid = p.fuente_id;
        fuenteNames[fid] = p.fuente_nombre || fid;
        if (!fuenteCounts[fid]) fuenteCounts[fid] = {{ ok: 0, total: 0 }};
        fuenteCounts[fid].total += 1;
        if (p.cumple_perfil) fuenteCounts[fid].ok += 1;
      }});
      const selF = document.getElementById('fFuente');
      Object.keys(fuenteCounts)
        .sort((a, b) => fuenteCounts[b].ok - fuenteCounts[a].ok || fuenteNames[a].localeCompare(fuenteNames[b]))
        .forEach(fid => {{
          const opt = document.createElement('option');
          opt.value = fid;
          opt.textContent = `${{fuenteNames[fid]}} (${{fuenteCounts[fid].ok}} en perfil)`;
          selF.appendChild(opt);
        }});
    }}

    function getFilteredProperties() {{
      const tipo = document.getElementById('fTipo').value;
      const comuna = document.getElementById('fComuna').value;
      const fuente = document.getElementById('fFuente').value;
      const orden = document.getElementById('fOrden').value;
      const estado = document.getElementById('fEstado').value;
      const pMax = parseInt(document.getElementById('fPrecioMax').value || '0', 10);
      const texto = (document.getElementById('fTexto').value || '').trim().toLowerCase();
      const soloPrio = document.getElementById('fSoloPrio').checked;
      const soloNuevas = document.getElementById('fSoloNuevas').checked;
      const agruparRepetidos = document.getElementById('fAgruparRepetidos').checked;
      const ocultarAmoblados = document.getElementById('fOcultarAmoblados').checked;
      const mostrarFuera = document.getElementById('fMostrarFuera').checked;

      const filtered = DATA.propiedades.filter(p => {{
        if (!mostrarFuera && !p.cumple_perfil) return false;
        if (ocultarAmoblados && p.es_amoblado) return false;
        if (tipo !== 'all' && p.tipo_propiedad !== tipo) return false;
        if (comuna !== 'all' && p.comuna !== comuna) return false;
        if (fuente !== 'all' && p.fuente_id !== fuente) return false;
        if (soloPrio && !p.es_comuna_prioritaria) return false;
        if (soloNuevas && !p.es_nueva_corrida) return false;
        if (estado === 'activas' && p.estado_usuario === 'descartada') return false;
        if (estado !== 'all' && estado !== 'activas' && p.estado_usuario !== estado) return false;
        if (pMax > 0 && p.precio_clp && p.precio_clp > pMax) return false;
        if (texto) {{
          const hay = `${{p.titulo || ''}} ${{p.comuna || ''}} ${{p.direccion_referencial || ''}} ${{p.fuente_nombre || ''}} ${{p.notas || ''}}`.toLowerCase();
          if (!hay.includes(texto)) return false;
        }}
        return true;
      }});

      filtered.sort((a, b) => {{
        // Siempre mostrar primero los que cumplen perfil si 'Ver fuera de filtro' está activo
        if (a.cumple_perfil !== b.cumple_perfil) return b.cumple_perfil - a.cumple_perfil;

        if (orden === 'precio_asc') {{
          return effectiveTotalPrice(a) - effectiveTotalPrice(b);
        }}
        if (orden === 'fecha_desc') {{
          const hasA = a.fecha_publicacion ? 1 : 0;
          const hasB = b.fecha_publicacion ? 1 : 0;
          if (hasA !== hasB) return hasB - hasA;
          const cmp = effectivePubDate(b).localeCompare(effectivePubDate(a));
          return cmp !== 0 ? cmp : (effectiveTotalPrice(a) - effectiveTotalPrice(b));
        }}
        if (orden === 'fecha_prio') {{
          if (a.es_comuna_prioritaria !== b.es_comuna_prioritaria) return b.es_comuna_prioritaria - a.es_comuna_prioritaria;
          const hasA = a.fecha_publicacion ? 1 : 0;
          const hasB = b.fecha_publicacion ? 1 : 0;
          if (hasA !== hasB) return hasB - hasA;
          const cmp = effectivePubDate(b).localeCompare(effectivePubDate(a));
          return cmp !== 0 ? cmp : (effectiveTotalPrice(a) - effectiveTotalPrice(b));
        }}
        if (orden === 'm2_desc') {{
          return (b.m2_utiles || b.m2_totales || 0) - (a.m2_utiles || a.m2_totales || 0);
        }}
        // Default: precio_prio (comunas prioritarias primero, luego menor a mayor precio total)
        if (a.es_comuna_prioritaria !== b.es_comuna_prioritaria) return b.es_comuna_prioritaria - a.es_comuna_prioritaria;
        if (a.prioridad_orden !== b.prioridad_orden) return a.prioridad_orden - b.prioridad_orden;
        return effectiveTotalPrice(a) - effectiveTotalPrice(b);
      }});

      if (!agruparRepetidos) {{
        return filtered.map(p => Object.assign({{}}, p, {{ _otras_fuentes: [] }}));
      }}

      // Agrupación conservadora (solo mismo strong_dedup_key + precio dentro de ±12%)
      function completenessScore(p) {{
        let s = 0;
        if (p.gastos_comunes_clp !== null && p.gastos_comunes_clp !== undefined && !p.es_gasto_comun_estimado) s += 3;
        if (p.ubicacion_precision === 'exacta' && p.lat !== null) s += 2;
        if (p.fecha_publicacion) s += 2;
        if (p.m2_utiles || p.m2_totales) s += 1;
        if (p.estacionamientos !== null && p.estacionamientos !== undefined) s += 1;
        if (p.bodega !== null && p.bodega !== undefined) s += 1;
        return s;
      }}
      const groups = [];
      const keyMap = {{}};
      filtered.forEach(p => {{
        const skey = p.strong_dedup_key;
        if (!skey) {{
          groups.push([p]);
          return;
        }}
        let placed = false;
        const candIndices = keyMap[skey] || [];
        for (const gi of candIndices) {{
          const ref = groups[gi][0];
          const p1 = p.precio_clp || 0, p2 = ref.precio_clp || 0;
          const close = (!p1 || !p2) ? true : (Math.abs(p1 - p2) / Math.max(p1, p2) <= 0.12);
          if (close) {{
            groups[gi].push(p);
            placed = true;
            break;
          }}
        }}
        if (!placed) {{
          const idx = groups.length;
          groups.push([p]);
          if (!keyMap[skey]) keyMap[skey] = [];
          keyMap[skey].push(idx);
        }}
      }});

      return groups.map(grp => {{
        if (grp.length === 1) return Object.assign({{}}, grp[0], {{ _otras_fuentes: [] }});
        const ranked = grp.slice().sort((a, b) => completenessScore(b) - completenessScore(a) || effectiveTotalPrice(a) - effectiveTotalPrice(b));
        const winner = Object.assign({{}}, ranked[0]);
        const seenU = new Set([winner.url]);
        winner._otras_fuentes = [];
        ranked.slice(1).forEach(d => {{
          if (d.url && !seenU.has(d.url)) {{
            seenU.add(d.url);
            winner._otras_fuentes.push({{
              fuente_nombre: d.fuente_nombre || d.fuente_id,
              url: d.url,
              precio_clp: d.precio_clp
            }});
          }}
        }});
        return winner;
      }});
    }}

    function renderCards() {{
      const list = getFilteredProperties();
      const ordenTxt = document.getElementById('fOrden').selectedOptions[0].textContent;
      document.getElementById('propsCount').textContent = `Mostrando ${{list.length}} propiedades · Orden: ${{ordenTxt}}`;
      const cont = document.getElementById('cardsContainer');

      if (!list.length) {{
        cont.innerHTML = `<div class="empty-state">No hay propiedades para estos filtros todavía. Prueba quitando algún filtro o revisando la pestaña <strong>Accesos Rápidos</strong>.</div>`;
        updateMap(list);
        return;
      }}

      cont.innerHTML = list.map(p => {{
        const tipoBadge = p.tipo_propiedad === 'casa' ? '<span class="badge b-casa">Casa</span>' :
                          p.tipo_propiedad === 'departamento' ? '<span class="badge b-depto">Depto</span>' :
                          '<span class="badge">Tipo ?</span>';
        const prioBadge = p.es_comuna_prioritaria ? '<span class="badge b-prio">★ Prioritaria</span>' : '';
        const newBadge = p.es_nueva_corrida ? '<span class="badge b-new">NUEVA</span>' : '';
        const dropBadge = (p.cambio_precio_reciente_clp || 0) < 0 ? `<span class="badge b-drop">Bajó ${{fmtCLP(Math.abs(p.cambio_precio_reciente_clp))}}</span>` : '';
        const amobBadge = p.es_amoblado ? '<span class="badge b-amob">🛋️ Amoblado</span>' : '';
        const compBadge = p.es_compromiso_compra ? '<span class="badge b-comp">📝 Opción compra</span>' : '';
        const dupCount = (p._otras_fuentes || []).length;
        const dupBadge = dupCount > 0 ? `<span class="badge b-warn">En ${{dupCount + 1}} avisos</span>` : '';
        const verifBadge = p.detalle_enriquecido ? '<span class="badge b-ok">✓ Ficha verificada</span>' : '';
        const fueraBadge = !p.cumple_perfil ? `<span class="badge b-err">Fuera de filtro: ${{(p.motivos_descarte || []).join(', ')}}</span>` : '';
        const altSourcesHtml = dupCount > 0
          ? `<div class="alt-sources"><span>🔗 También en:</span> ${{p._otras_fuentes.map(o => `<a href="${{o.url}}" target="_blank" rel="noopener">${{o.fuente_nombre}} ↗</a>`).join('')}}</div>`
          : '';

        const gcLine = p.gastos_comunes_clp !== null && p.gastos_comunes_clp !== undefined
          ? `GC real: <strong>${{fmtCLP(p.gastos_comunes_clp)}}</strong> · Total: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`
          : (p.es_gasto_comun_estimado
              ? `GC ref.: ~$200.000 · Total ref.: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`
              : `Total ref.: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`);

        const dormsTxt = p.dormitorios !== null && p.dormitorios !== undefined ? `🛏️ ${{p.dormitorios}} dorms` : '<span class="spec-missing">🛏️ Dorms: ?</span>';
        const m2Txt = p.m2_utiles ? `📐 ${{p.m2_utiles}} m²` : '<span class="spec-missing">📐 m²: ?</span>';
        const estacTxt = p.estacionamientos !== null && p.estacionamientos !== undefined ? `🚗 ${{p.estacionamientos}} estac.` : '<span class="spec-missing">🚗 Estac.: ?</span>';
        const bodTxt = p.bodega === 1 ? '📦 Con bodega' : (p.bodega === 0 ? '📦 Sin bodega' : '<span class="spec-missing">📦 Bodega: ?</span>');
        const mapsBtn = p.google_maps_url
          ? `<a class="btn btn-maps" href="${{p.google_maps_url}}" target="_blank" rel="noopener">📍 Google Maps (${{p.ubicacion_precision}})</a>`
          : '';

        const pubDateHtml = p.fecha_publicacion
          ? `<span class="pub-date">📅 Publicado: ${{fmtDateCL(p.fecha_publicacion)}}</span>`
          : `<span>📅 Detectado: ${{fmtDateCL(p.primera_vez_vista)}} <em>(sin fecha en aviso)</em></span>`;

        const states = ['nueva','revisada','interesante','contactada','visitada','descartada'];
        const userBar = `
          <div class="user-ctrl">
            <select onchange="saveState(${{p.id}}, this.value, null)">
              ${{states.map(s => `<option value="${{s}}" ${{p.estado_usuario === s ? 'selected' : ''}}>${{s}}</option>`).join('')}}
            </select>
            <input style="flex:1" type="text" value="${{(p.notas || '').replace(/"/g, '&quot;')}}" placeholder="Nota personal..." onblur="saveState(${{p.id}}, null, this.value)" />
          </div>
        `;

        return `
          <article class="card ${{p.es_comuna_prioritaria ? 'prioritaria' : ''}} ${{p.es_nueva_corrida ? 'nueva' : ''}} ${{p.estado_usuario === 'descartada' ? 'descartada' : ''}}">
            <div class="card-top">
              <div class="badges">
                ${{tipoBadge}} ${{prioBadge}} ${{newBadge}} ${{dropBadge}} ${{amobBadge}} ${{compBadge}} ${{verifBadge}} ${{dupBadge}} ${{fueraBadge}}
              </div>
              <span class="badge">${{p.comuna || 'Sin comuna'}}</span>
            </div>
            <h3 class="title">${{p.titulo}}</h3>
            <div class="price-box">
              <div>
                <div class="price-main">${{fmtCLP(p.precio_clp)}}</div>
                <div class="price-sub">${{p.moneda_original === 'UF' ? `(Publicado en ${{p.precio_original}} UF)` : 'Publicado en CLP'}}</div>
              </div>
              <div class="price-total" style="text-align:right;">${{gcLine}}</div>
            </div>
            <div class="specs">
              <span>${{dormsTxt}}</span>
              <span>${{m2Txt}}</span>
              <span>${{estacTxt}}</span>
              <span>${{bodTxt}}</span>
            </div>
            <div class="meta-row">
              <span>Fuente: <strong>${{p.fuente_nombre || p.fuente_id}}</strong></span>
              ${{pubDateHtml}}
            </div>
            ${{p.direccion_referencial ? `<div class="price-sub">📍 ${{p.direccion_referencial}}</div>` : ''}}
            <div class="actions">
              <a class="btn btn-primary" href="${{p.url}}" target="_blank" rel="noopener">Ver aviso original ↗</a>
              ${{mapsBtn}}
            </div>
            ${{altSourcesHtml}}
            ${{userBar}}
          </article>
        `;
      }}).join('');

      updateMap(list);
    }}

    function updateMap(list) {{
      if (!mapInstance) return;
      markersLayer.clearLayers();
      let plotted = 0;
      const bounds = [];

      list.forEach(p => {{
        if (p.map_lat === null || p.map_lon === null) return;
        plotted++;
        bounds.push([p.map_lat, p.map_lon]);
        const color = p.map_exacta ? '#059669' : '#d97706';
        const marker = L.circleMarker([p.map_lat, p.map_lon], {{
          radius: p.es_comuna_prioritaria ? 9 : 7,
          fillColor: color,
          color: '#ffffff',
          weight: 2,
          opacity: 1,
          fillOpacity: 0.92
        }});
        const gmaps = p.google_maps_url ? `<br/><a href="${{p.google_maps_url}}" target="_blank">📍 Abrir en Google Maps</a>` : '';
        const pubTxt = p.fecha_publicacion ? `Publicado: ${{fmtDateCL(p.fecha_publicacion)}}` : `Detectado: ${{fmtDateCL(p.primera_vez_vista)}}`;
        marker.bindPopup(`
          <strong>${{p.titulo}}</strong><br/>
          ${{p.comuna || ''}} · ${{p.tipo_propiedad}} · ${{p.fuente_nombre || p.fuente_id}}<br/>
          Arriendo: <strong>${{fmtCLP(p.precio_clp)}}</strong><br/>
          Total ref.: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong><br/>
          Dorms: ${{p.dormitorios ?? '?'}} · m²: ${{p.m2_utiles ?? '?'}}<br/>
          ${{pubTxt}}<br/>
          <em>Ubicación: ${{p.map_exacta ? 'Exacta' : 'Referencial (comuna)'}}</em><br/>
          <a href="${{p.url}}" target="_blank">Ver aviso ↗</a>${{gmaps}}
        `);
        marker.addTo(markersLayer);
      }});

      document.getElementById('mapCounter').textContent = `· ${{plotted}} propiedades en el mapa`;
      if (bounds.length > 0) {{
        mapInstance.fitBounds(bounds, {{ padding: [30, 30], maxZoom: 14 }});
      }}
    }}

    function ensureMap() {{
      if (mapInstance) {{
        setTimeout(() => mapInstance.invalidateSize(), 120);
        return;
      }}
      if (window.location.protocol === 'file:') {{
        document.getElementById('mapCounter').innerHTML =
          '· <span style="color:#b45309">Nota: Al abrir vía <code>file://</code> OpenStreetMap puede mostrar 403; en tu web de GitHub Pages (HTTPS) funciona nativamente.</span>';
      }}
      mapInstance = L.map('map').setView([-33.4489, -70.60], 12);

      const osmStandard = L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
      }});
      const cartoVoyager = L.tileLayer('https://{{s}}.basemaps.cartocdn.com/rastertiles/voyager/{{z}}/{{x}}/{{y}}{{r}}.png', {{
        subdomains: 'abcd',
        maxZoom: 20,
        attribution: '&copy; OpenStreetMap contributors &copy; CARTO'
      }});
      const esriSat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}', {{
        maxZoom: 19,
        attribution: 'Tiles &copy; Esri'
      }});

      osmStandard.addTo(mapInstance);
      L.control.layers({{
        'OpenStreetMap (Por defecto)': osmStandard,
        'Callejero Limpio (CARTO)': cartoVoyager,
        'Satélite (Esri)': esriSat
      }}).addTo(mapInstance);

      markersLayer = L.layerGroup().addTo(mapInstance);
      updateMap(getFilteredProperties());
    }}

    function renderAssistedAndCensus() {{
      const al = DATA.assisted_links || {{}};
      document.getElementById('assistedComunas').innerHTML = (al.por_comuna || []).map(c => `
        <div class="panel-box" style="background:var(--surface-2);">
          <h3>★ ${{c.comuna}}</h3>
          <div style="font-size:0.78rem; color:#5b21b6; font-weight:700;">Casas (máx. $1.3M · 3+ dorms)</div>
          <div class="link-pills">${{c.enlaces_casa.map(e => `<a class="pill" href="${{e.url}}" target="_blank" rel="noopener">${{e.portal}} ↗</a>`).join('')}}</div>
          <div style="font-size:0.78rem; color:#075985; font-weight:700;">Deptos (máx. $1.1M · 3+ dorms)</div>
          <div class="link-pills">${{c.enlaces_depto.map(e => `<a class="pill" href="${{e.url}}" target="_blank" rel="noopener">${{e.portal}} ↗</a>`).join('')}}</div>
        </div>
      `).join('');

      const renderList = (items) => items.map(i => `
        <div style="padding:8px 0; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; gap:8px; align-items:center;">
          <div>
            <strong>${{i.nombre}}</strong> <span class="badge">${{i.metodo || 'pendiente'}}</span><br/>
            <span class="price-sub">${{i.cobertura || ''}}</span>
          </div>
          <div style="display:flex; gap:6px;">
            ${{i.url ? `<a class="pill" href="${{i.url}}" target="_blank" rel="noopener">Web ↗</a>` : ''}}
            ${{i.instagram_url ? `<a class="pill" href="${{i.instagram_url}}" target="_blank" rel="noopener">${{i.instagram}} ↗</a>` : ''}}
          </div>
        </div>
      `).join('');

      document.getElementById('assistedBoutique').innerHTML = renderList(al.boutique_y_redes || []);
      document.getElementById('assistedCorredoras').innerHTML = renderList(al.corredoras_web || []);

      const dirs = (al.directorios_gremiales || []).map(d => `<a class="pill" href="${{d.url}}" target="_blank" rel="noopener">${{d.nombre}} ↗</a>`).join('');
      const tags = (al.hashtags_ig || []).map(t => `<a class="pill" href="${{t.url}}" target="_blank" rel="noopener">${{t.tag}} ↗</a>`).join('');
      const qs = (al.consultas_google || []).map(q => `<a class="pill" href="${{q.url}}" target="_blank" rel="noopener">🔎 ${{q.consulta}} ↗</a>`).join('');
      document.getElementById('discoveryBox').innerHTML = `
        <div style="margin-bottom:8px;"><strong>Directorios gremiales:</strong><div class="link-pills">${{dirs}}</div></div>
        <div style="margin-bottom:8px;"><strong>Hashtags Instagram RM:</strong><div class="link-pills">${{tags}}</div></div>
        <div><strong>Búsquedas en Google para descubrir corredoras locales:</strong><div class="link-pills">${{qs}}</div></div>
      `;

      const emails = DATA.email_history || [];
      const emailBody = document.getElementById('emailLogBody');
      if (emailBody) {{
        emailBody.innerHTML = emails.length ? emails.map(e => `
          <tr>
            <td><strong>${{e.fecha_chile || e.fecha_utc}}</strong></td>
            <td>${{e.asunto}}</td>
            <td>${{e.deptos_nuevos}}</td>
            <td>${{e.casas_nuevas}}</td>
            <td>${{e.bajadas_precio}}</td>
            <td>${{e.enviado ? '<span class="badge b-prio">✓ Enviado</span>' : `<span class="badge b-err">Error: ${{e.motivo}}</span>`}}</td>
          </tr>
        `).join('') : '<tr><td colspan="6" style="color:var(--muted); text-align:center;">Aún no hay correos registrados desde que se activó el historial (el próximo envío aparecerá aquí automáticamente).</td></tr>';
      }}

      document.getElementById('censusBody').innerHTML = DATA.fuentes.map(f => {{
        const esAutoConRun = Boolean(f.ultima_corrida_ok);
        const modoTxt = f.metodo_extraccion === 'asistido'
          ? '<span class="badge">asistido (manual)</span>'
          : (esAutoConRun
              ? `<span class="badge b-prio">${{f.metodo_extraccion}} (activo)</span>`
              : `<span class="badge b-warn">${{f.metodo_extraccion}} (sin conector aún)</span>`);
        const runTxt = esAutoConRun
          ? f.ultima_corrida_ok.slice(0,16)
          : (f.metodo_extraccion === 'asistido' ? 'Vía Accesos Rápidos / inbox' : 'Pendiente conector');
        const countTxt = esAutoConRun
          ? f.ultimo_conteo
          : (f.metodo_extraccion === 'asistido' ? 'Manual' : '—');
        return `
        <tr>
          <td><code>${{f.id}}</code></td>
          <td><strong>${{f.nombre}}</strong></td>
          <td>${{f.categoria}}</td>
          <td><span class="badge">${{f.estado_censo}}</span></td>
          <td>${{modoTxt}}</td>
          <td>${{runTxt}}</td>
          <td>${{countTxt}}</td>
          <td>
            ${{f.url_arriendo_rm ? `<a class="pill" href="${{f.url_arriendo_rm}}" target="_blank">Web</a>` : ''}}
            ${{f.instagram ? `<span class="price-sub">${{f.instagram}}</span>` : ''}}
          </td>
        </tr>
      `;
      }}).join('');
    }}

    async function saveState(propId, estado, notas) {{
      const target = DATA.propiedades.find(p => p.id === propId);
      if (!target) return;
      if (estado !== null) target.estado_usuario = estado;
      if (notas !== null) target.notas = notas;

      if (isLocalApi) {{
        const body = {{}};
        if (estado !== null) body.estado_usuario = estado;
        if (notas !== null) body.notas = notas;
        try {{
          const res = await fetch(`/api/property/${{propId}}`, {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify(body)
          }});
          if (!res.ok) throw new Error('Error guardando');
          showToast('Guardado en SQLite');
        }} catch (e) {{
          showToast('No se pudo guardar en SQLite', false);
        }}
        return;
      }}

      try {{
        const saved = loadLocalStates();
        saved[propKey(target)] = {{
          estado_usuario: target.estado_usuario,
          notas: target.notas || ''
        }};
        localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
      }} catch (e) {{
        showToast('No se pudo guardar localmente', false);
      }}

      const cfg = getCloudConfig();
      if (cfg) {{
        try {{
          const res = await fetch(cfg.url, {{
            method: 'POST',
            headers: {{ 'Content-Type': 'text/plain;charset=utf-8' }},
            body: JSON.stringify({{
              token: cfg.token,
              action: 'save_state',
              prop_key: propKey(target),
              estado_usuario: target.estado_usuario,
              notas: target.notas || '',
              titulo: target.titulo || '',
              comuna: target.comuna || '',
              url: target.url || ''
            }})
          }});
          const data = await res.json();
          if (!data.ok) throw new Error(data.error || 'Error guardando');
          showToast('☁️ Guardado en Google Sheets');
        }} catch (e) {{
          showToast('Guardado local (falló sync nube)', false);
        }}
      }} else {{
        showToast('Guardado en tu navegador');
      }}
    }}

    function exportUserNotes() {{
      const saved = loadLocalStates();
      DATA.propiedades.forEach(p => {{
        if (p.estado_usuario !== 'nueva' || (p.notas && p.notas.trim())) {{
          saved[propKey(p)] = {{ estado_usuario: p.estado_usuario, notas: p.notas || '' }};
        }}
      }});
      const blob = new Blob([JSON.stringify(saved, null, 2)], {{ type: 'application/json' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'mis_notas_propiedades_rm.json';
      a.click();
      URL.revokeObjectURL(url);
      showToast('Notas exportadas');
    }}

    function importUserNotes(event) {{
      const file = event.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {{
        try {{
          const imported = JSON.parse(reader.result);
          const merged = Object.assign(loadLocalStates(), imported);
          localStorage.setItem(STORAGE_KEY, JSON.stringify(merged));
          mergeLocalStates();
          renderCards();
          showToast('Notas importadas correctamente');
        }} catch (e) {{
          showToast('Archivo JSON inválido', false);
        }}
      }};
      reader.readAsText(file);
    }}

    // Tabs
    document.querySelectorAll('.tab-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        document.querySelectorAll('.tab-panel').forEach(p => p.classList.remove('active'));
        btn.classList.add('active');
        document.getElementById(btn.dataset.tab).classList.add('active');
        if (btn.dataset.tab === 'tab-map') ensureMap();
      }});
    }});

    ['fTipo','fComuna','fFuente','fOrden','fEstado','fPrecioMax','fTexto','fSoloPrio','fSoloNuevas','fAgruparRepetidos','fOcultarAmoblados','fMostrarFuera'].forEach(id => {{
      document.getElementById(id).addEventListener('input', renderCards);
      document.getElementById(id).addEventListener('change', renderCards);
    }});

    const autoConnected = consumeMagicSyncHash();
    initMetaAndKpis();
    updateSyncButtonUI();
    renderCards();
    renderAssistedAndCensus();
    pullCloudStates(!autoConnected);
  </script>
</body>
</html>
"""
    output_path.write_text(html, encoding="utf-8")
    return output_path
