"""Generador de visor web local (output/dashboard.html) con mapa interactivo Leaflet y Google Maps."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Any

from .config_loader import OUTPUT_DIR
from .normalizer import get_comuna_reference_coords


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
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ultima_corrida_id = ultima_corrida.get("id") if ultima_corrida else None

    # Enriquecer propiedades con coordenadas para mapa (exactas o referenciales por comuna)
    enriched_props = []
    for p in propiedades:
        item = dict(p)
        item["es_nueva_corrida"] = bool(ultima_corrida_id and p.get("primera_corrida_id") == ultima_corrida_id)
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
  <style>
    :root {{
      --bg: #0f172a;
      --surface: #1e293b;
      --surface-2: #273549;
      --border: #334155;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --green: #10b981;
      --amber: #f59e0b;
      --red: #ef4444;
      --purple: #a78bfa;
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
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
      border-bottom: 1px solid var(--border);
      padding: 18px 24px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }}
    header h1 {{ margin: 0; font-size: 1.35rem; letter-spacing: -0.02em; }}
    .meta-bar {{ font-size: 0.85rem; color: var(--muted); }}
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
      padding: 12px 14px;
    }}
    .kpi .label {{ font-size: 0.76rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi .val {{ font-size: 1.45rem; font-weight: 700; margin-top: 2px; }}
    .kpi .sub {{ font-size: 0.78rem; color: var(--muted); }}
    .tabs {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      border-bottom: 1px solid var(--border);
      margin-bottom: 16px;
      padding-bottom: 10px;
    }}
    .tab-btn {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 8px 16px;
      border-radius: 8px;
      cursor: pointer;
      font-weight: 600;
      font-size: 0.9rem;
    }}
    .tab-btn.active {{
      background: var(--accent);
      color: #0b1120;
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
    }}
    .filter-group {{ display: flex; flex-direction: column; gap: 4px; min-width: 145px; }}
    .filter-group label {{ font-size: 0.76rem; color: var(--muted); }}
    input, select, textarea {{
      background: var(--bg);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 7px 10px;
      font-size: 0.88rem;
    }}
    .check-inline {{ display: flex; align-items: center; gap: 6px; padding-bottom: 6px; font-size: 0.88rem; cursor: pointer; }}
    .cards {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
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
      transition: border-color 0.15s;
    }}
    .card.prioritaria {{ border-left: 4px solid var(--green); }}
    .card.nueva {{ box-shadow: 0 0 0 1px var(--amber); }}
    .card.descartada {{ opacity: 0.55; }}
    .card-top {{ display: flex; justify-content: space-between; gap: 8px; align-items: flex-start; }}
    .badges {{ display: flex; flex-wrap: wrap; gap: 5px; }}
    .badge {{
      font-size: 0.72rem;
      padding: 2px 7px;
      border-radius: 999px;
      font-weight: 600;
      background: var(--surface-2);
      color: var(--text);
    }}
    .b-prio {{ background: rgba(16,185,129,0.2); color: #6ee7b7; }}
    .b-new {{ background: rgba(245,158,11,0.25); color: #fcd34d; }}
    .b-casa {{ background: rgba(167,139,250,0.2); color: #c4b5fd; }}
    .b-depto {{ background: rgba(56,189,248,0.2); color: #7dd3fc; }}
    .b-warn {{ background: rgba(245,158,11,0.18); color: #fdba74; }}
    .b-drop {{ background: rgba(16,185,129,0.28); color: #34d399; }}
    .b-err {{ background: rgba(239,68,68,0.22); color: #fca5a5; }}
    .title {{ font-size: 1rem; font-weight: 700; margin: 0; color: var(--text); }}
    .price-box {{
      background: rgba(15,23,42,0.55);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 9px 11px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }}
    .price-main {{ font-size: 1.2rem; font-weight: 800; color: #38bdf8; }}
    .price-sub {{ font-size: 0.8rem; color: var(--muted); }}
    .price-total {{ font-size: 0.9rem; font-weight: 700; color: #f8fafc; }}
    .specs {{ display: flex; flex-wrap: wrap; gap: 10px; font-size: 0.84rem; color: #cbd5e1; }}
    .spec-missing {{ color: var(--amber); font-style: italic; }}
    .actions {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: auto; padding-top: 6px; }}
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 6px 11px;
      border-radius: 7px;
      text-decoration: none;
      font-size: 0.82rem;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      cursor: pointer;
    }}
    .btn-primary {{ background: var(--accent); color: #0b1120; border-color: var(--accent); }}
    .btn-maps {{ background: rgba(16,185,129,0.18); color: #6ee7b7; border-color: rgba(16,185,129,0.4); }}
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
      border: 1px solid var(--border);
      background: #1e293b;
    }}
    .map-legend {{
      display: flex;
      gap: 16px;
      flex-wrap: wrap;
      margin-bottom: 10px;
      font-size: 0.85rem;
      color: var(--muted);
    }}
    table {{ width: 100%; border-collapse: collapse; background: var(--surface); border-radius: 10px; overflow: hidden; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; font-size: 0.86rem; }}
    th {{ background: var(--surface-2); color: var(--muted); font-weight: 600; }}
    .grid-2 {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }}
    .panel-box {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }}
    .panel-box h3 {{ margin: 0 0 10px; font-size: 1rem; }}
    .link-pills {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 10px; }}
    .pill {{
      font-size: 0.8rem;
      padding: 5px 10px;
      border-radius: 6px;
      background: var(--bg);
      border: 1px solid var(--border);
      color: var(--accent);
      text-decoration: none;
    }}
    .pill:hover {{ border-color: var(--accent); }}
    .empty-state {{
      background: var(--surface);
      border: 1px dashed var(--border);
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
      color: #06281e;
      padding: 10px 16px;
      border-radius: 8px;
      font-weight: 700;
      display: none;
      z-index: 9999;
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
      <button class="tab-btn" data-tab="tab-census">Censo de Fuentes</button>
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
        <div class="filter-group">
          <label>Arriendo máx. (CLP)</label>
          <input type="number" id="fPrecioMax" placeholder="Ej. 1100000" step="50000" />
        </div>
        <div class="filter-group" style="flex:1; min-width: 190px;">
          <label>Buscar texto / calle / fuente</label>
          <input type="text" id="fTexto" placeholder="Ej. Ñuñoa, metro, patio..." />
        </div>
        <label class="check-inline"><input type="checkbox" id="fSoloPrio" /> Solo 6 comunas prioritarias</label>
        <label class="check-inline"><input type="checkbox" id="fSoloNuevas" /> Solo novedades</label>
        <label class="check-inline"><input type="checkbox" id="fMostrarFuera" /> Ver fuera de filtro</label>
      </div>
      <div id="propsCount" style="margin-bottom:10px; color:var(--muted); font-size:0.88rem;"></div>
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
          Si encuentras una buena propiedad en Portal Inmobiliario, TOCTOC, Houm, Yapo o Instagram, agrégala al sistema con:<br/>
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

    <!-- TAB 4: CENSO -->
    <section id="tab-census" class="tab-panel">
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

  <div class="toast" id="toast">Guardado en SQLite</div>

  <script>
    const DATA = {data_json};
    const isLocalApi = (window.location.hostname === '127.0.0.1' || window.location.hostname === 'localhost');
    const STORAGE_KEY = 'busqueda_propiedades_rm_estados_v1';
    let mapInstance = null;
    let markersLayer = null;

    function propKey(p) {{ return `${{p.fuente_id}}:${{p.external_id}}`; }}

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

    function showToast(msg, ok = true) {{
      const el = document.getElementById('toast');
      el.textContent = msg;
      el.style.background = ok ? '#10b981' : '#ef4444';
      el.style.color = ok ? '#06281e' : '#ffffff';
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
      const bajadas = okProps.filter(p => (p.cambio_precio_reciente_clp || 0) < 0).length;

      const kpis = [
        {{ label: 'Propiedades en perfil', val: okProps.length, sub: `${{prio}} en tus 6 comunas prioritarias` }},
        {{ label: 'Camino Casas', val: casas, sub: 'Tope máx. $1.300.000 CLP' }},
        {{ label: 'Camino Deptos', val: deptos, sub: 'Tope máx. $1.100.000 CLP' }},
        {{ label: 'Novedades última corrida', val: nuevas, sub: 'Vistas por primera vez' }},
        {{ label: 'Bajadas de precio', val: bajadas, sub: 'Detectadas vs. corrida anterior' }},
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
      const sel = document.getElementById('fComuna');
      Array.from(comunasSet).forEach(c => {{
        const opt = document.createElement('option');
        opt.value = c;
        opt.textContent = DATA.comunas_prioritarias.includes(c) ? `★ ${{c}}` : c;
        sel.appendChild(opt);
      }});
    }}

    function getFilteredProperties() {{
      const tipo = document.getElementById('fTipo').value;
      const comuna = document.getElementById('fComuna').value;
      const estado = document.getElementById('fEstado').value;
      const pMax = parseInt(document.getElementById('fPrecioMax').value || '0', 10);
      const texto = (document.getElementById('fTexto').value || '').trim().toLowerCase();
      const soloPrio = document.getElementById('fSoloPrio').checked;
      const soloNuevas = document.getElementById('fSoloNuevas').checked;
      const mostrarFuera = document.getElementById('fMostrarFuera').checked;

      return DATA.propiedades.filter(p => {{
        if (!mostrarFuera && !p.cumple_perfil) return false;
        if (tipo !== 'all' && p.tipo_propiedad !== tipo) return false;
        if (comuna !== 'all' && p.comuna !== comuna) return false;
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
    }}

    function renderCards() {{
      const list = getFilteredProperties();
      document.getElementById('propsCount').textContent = `Mostrando ${{list.length}} propiedades (ordenadas: comunas prioritarias primero, luego menor costo total CLP)`;
      const cont = document.getElementById('cardsContainer');

      if (!list.length) {{
        cont.innerHTML = `<div class="empty-state">No hay propiedades para estos filtros todavía. Prueba quitando algún filtro o agrega propiedades desde <strong>Accesos Rápidos</strong> / <code>add-url</code>.</div>`;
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
        const dupBadge = (p.total_en_grupo_dedup || 1) > 1 ? `<span class="badge b-warn">Posible duplicado (${{p.total_en_grupo_dedup}} fuentes)</span>` : '';
        const fueraBadge = !p.cumple_perfil ? `<span class="badge b-err">Fuera de filtro: ${{(p.motivos_descarte || []).join(', ')}}</span>` : '';

        const gcLine = p.gastos_comunes_clp !== null && p.gastos_comunes_clp !== undefined
          ? `GC real: ${{fmtCLP(p.gastos_comunes_clp)}} · <strong>Total: ${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`
          : (p.es_gasto_comun_estimado
              ? `GC ref.: ~$200.000 · <strong>Total ref.: ${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`
              : `Total ref.: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong>`);

        const dormsTxt = p.dormitorios !== null && p.dormitorios !== undefined ? `🛏️ ${{p.dormitorios}} dorms` : '<span class="spec-missing">🛏️ Dorms: ?</span>';
        const m2Txt = p.m2_utiles ? `📐 ${{p.m2_utiles}} m²` : '<span class="spec-missing">📐 m²: ?</span>';
        const estacTxt = p.estacionamientos !== null && p.estacionamientos !== undefined ? `🚗 ${{p.estacionamientos}} estac.` : '<span class="spec-missing">🚗 Estac.: ?</span>';
        const bodTxt = p.bodega === 1 ? '📦 Con bodega' : (p.bodega === 0 ? '📦 Sin bodega' : '<span class="spec-missing">📦 Bodega: ?</span>');
        const mapsBtn = p.google_maps_url
          ? `<a class="btn btn-maps" href="${{p.google_maps_url}}" target="_blank" rel="noopener">📍 Google Maps (${{p.ubicacion_precision}})</a>`
          : '';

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
                ${{tipoBadge}} ${{prioBadge}} ${{newBadge}} ${{dropBadge}} ${{dupBadge}} ${{fueraBadge}}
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
            <div class="price-sub">
              Fuente: <strong>${{p.fuente_nombre || p.fuente_id}}</strong>
              ${{p.direccion_referencial ? ' · ' + p.direccion_referencial : ''}}
            </div>
            <div class="actions">
              <a class="btn btn-primary" href="${{p.url}}" target="_blank" rel="noopener">Ver aviso original ↗</a>
              ${{mapsBtn}}
            </div>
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
        const color = p.map_exacta ? '#10b981' : '#f59e0b';
        const marker = L.circleMarker([p.map_lat, p.map_lon], {{
          radius: p.es_comuna_prioritaria ? 9 : 7,
          fillColor: color,
          color: '#0f172a',
          weight: 2,
          opacity: 1,
          fillOpacity: 0.9
        }});
        const gmaps = p.google_maps_url ? `<br/><a href="${{p.google_maps_url}}" target="_blank">📍 Abrir en Google Maps</a>` : '';
        marker.bindPopup(`
          <strong>${{p.titulo}}</strong><br/>
          ${{p.comuna || ''}} · ${{p.tipo_propiedad}}<br/>
          Arriendo: <strong>${{fmtCLP(p.precio_clp)}}</strong><br/>
          Total ref.: <strong>${{fmtCLP(p.costo_total_estimado_clp)}}</strong><br/>
          Dorms: ${{p.dormitorios ?? '?'}} · m²: ${{p.m2_utiles ?? '?'}}<br/>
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
          '· <span style="color:#f59e0b">Nota: Al abrir vía <code>file://</code> OpenStreetMap puede mostrar 403; publicado en GitHub Pages (HTTPS) funciona nativamente.</span>';
      }}
      mapInstance = L.map('map').setView([-33.4489, -70.60], 12);

      // OpenStreetMap como capa principal (funciona nativamente sobre HTTPS en GitHub Pages)
      const osmStandard = L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
      }});
      const cartoVoyager = L.tileLayer('https://{{s}}.basemaps.cartocdn.com/rastertiles/voyager/{{z}}/{{x}}/{{y}}{{r}}.png', {{
        subdomains: 'abcd',
        maxZoom: 20,
        attribution: '&copy; OpenStreetMap contributors &copy; CARTO'
      }});
      const cartoDark = L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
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
        'Modo Oscuro (CARTO)': cartoDark,
        'Satélite (Esri)': esriSat
      }}).addTo(mapInstance);

      markersLayer = L.layerGroup().addTo(mapInstance);
      updateMap(getFilteredProperties());
    }}

    function renderAssistedAndCensus() {{
      const al = DATA.assisted_links || {{}};
      document.getElementById('assistedComunas').innerHTML = (al.por_comuna || []).map(c => `
        <div class="panel-box" style="background:var(--bg);">
          <h3>★ ${{c.comuna}}</h3>
          <div style="font-size:0.78rem; color:#c4b5fd; font-weight:600;">Casas (máx. $1.3M · 3+ dorms)</div>
          <div class="link-pills">${{c.enlaces_casa.map(e => `<a class="pill" href="${{e.url}}" target="_blank" rel="noopener">${{e.portal}} ↗</a>`).join('')}}</div>
          <div style="font-size:0.78rem; color:#7dd3fc; font-weight:600;">Deptos (máx. $1.1M · 3+ dorms)</div>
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

      // Modo online (GitHub Pages) o archivo local: guardar en localStorage del navegador
      try {{
        const saved = loadLocalStates();
        saved[propKey(target)] = {{
          estado_usuario: target.estado_usuario,
          notas: target.notas || ''
        }};
        localStorage.setItem(STORAGE_KEY, JSON.stringify(saved));
        showToast('Guardado en tu navegador');
      }} catch (e) {{
        showToast('No se pudo guardar localmente', false);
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

    ['fTipo','fComuna','fEstado','fPrecioMax','fTexto','fSoloPrio','fSoloNuevas','fMostrarFuera'].forEach(id => {{
      document.getElementById(id).addEventListener('input', renderCards);
      document.getElementById(id).addEventListener('change', renderCards);
    }});

    initMetaAndKpis();
    renderCards();
    renderAssistedAndCensus();
  </script>
</body>
</html>
"""
    output_path.write_text(html, encoding="utf-8")
    return output_path
