/**
 * =============================================================================
 * Google Apps Script — Micro-Backend Privado para Búsqueda de Propiedades RM
 * =============================================================================
 * 1. Crea un Google Sheet nuevo (ej. "Seguimiento Propiedades RM").
 * 2. Menú Extensiones -> Apps Script -> pega todo este archivo.
 * 3. Cambia MI_PIN_SECRETO_AQUI por un PIN o clave privada que tú elijas.
 * 4. Clic en "Implementar" -> "Nueva implementación" -> tipo "Aplicación web":
 *      - Ejecutar como: "Yo"
 *      - Quién tiene acceso: "Cualquier persona" (la seguridad la valida tu PIN)
 * 5. Copia la URL resultante (/exec) y tu PIN:
 *      - Agrégalos en GitHub Secrets (GSHEET_SYNC_URL y GSHEET_SYNC_TOKEN).
 *      - Pégalos 1 sola vez en el botón "☁️ Sync Nube" de tu visor web en PC y celular.
 */

const SECRET_TOKEN = "MI_PIN_SECRETO_AQUI";
const SHEET_ESTADOS = "Estados";
const SHEET_PROPIEDADES = "Propiedades_Activas";

const ESTADOS_HEADERS = [
  "prop_key",
  "estado_usuario",
  "notas",
  "titulo",
  "comuna",
  "url",
  "actualizado_en",
];

const PROPS_HEADERS = [
  "prop_key",
  "Estado",
  "Prioritaria",
  "Comuna",
  "Tipo",
  "Título",
  "Arriendo (CLP)",
  "Gasto Común (CLP)",
  "Total Estimado (CLP)",
  "Tipo GC",
  "Dorms",
  "m² Útiles",
  "Estac.",
  "Bodega",
  "Fecha Publicación",
  "Fuente",
  "Link Aviso",
  "Google Maps",
  "Notas",
];

function _jsonResponse(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(
    ContentService.MimeType.JSON
  );
}

function _getOrCreateSheet(name, headers) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
  }
  if (sh.getLastRow() === 0) {
    sh.appendRow(headers);
    sh.getRange(1, 1, 1, headers.length).setFontWeight("bold");
    sh.setFrozenRows(1);
  }
  return sh;
}

function _readStatesMap() {
  const sh = _getOrCreateSheet(SHEET_ESTADOS, ESTADOS_HEADERS);
  const lastRow = sh.getLastRow();
  const states = {};
  if (lastRow < 2) return states;

  const values = sh.getRange(2, 1, lastRow - 1, ESTADOS_HEADERS.length).getValues();
  for (let i = 0; i < values.length; i++) {
    const key = String(values[i][0] || "").trim();
    if (!key) continue;
    states[key] = {
      estado_usuario: String(values[i][1] || "nueva"),
      notas: String(values[i][2] || ""),
      actualizado_en: String(values[i][6] || ""),
    };
  }
  return states;
}

function doGet(e) {
  const token = (e && e.parameter && e.parameter.token) || "";
  if (token !== SECRET_TOKEN) {
    return _jsonResponse({ ok: false, error: "PIN inválido" });
  }
  return _jsonResponse({ ok: true, states: _readStatesMap() });
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    lock.waitLock(15000);
    const raw = (e && e.postData && e.postData.contents) || "{}";
    const body = JSON.parse(raw);

    if ((body.token || "") !== SECRET_TOKEN) {
      return _jsonResponse({ ok: false, error: "PIN inválido" });
    }

    const action = body.action || "save_state";

    // Acción 1: Guardar estado/nota de una propiedad desde PC o celular
    if (action === "save_state") {
      const propKey = String(body.prop_key || "").trim();
      if (!propKey) {
        return _jsonResponse({ ok: false, error: "Falta prop_key" });
      }
      const sh = _getOrCreateSheet(SHEET_ESTADOS, ESTADOS_HEADERS);
      const now = Utilities.formatDate(new Date(), "America/Santiago", "yyyy-MM-dd HH:mm:ss");
      const lastRow = sh.getLastRow();
      let foundRow = -1;

      if (lastRow >= 2) {
        const keys = sh.getRange(2, 1, lastRow - 1, 1).getValues();
        for (let i = 0; i < keys.length; i++) {
          if (String(keys[i][0]).trim() === propKey) {
            foundRow = i + 2;
            break;
          }
        }
      }

      const rowData = [
        propKey,
        String(body.estado_usuario || "nueva"),
        String(body.notas || ""),
        String(body.titulo || ""),
        String(body.comuna || ""),
        String(body.url || ""),
        now,
      ];

      if (foundRow > 0) {
        sh.getRange(foundRow, 1, 1, rowData.length).setValues([rowData]);
      } else {
        sh.appendRow(rowData);
      }
      return _jsonResponse({ ok: true, prop_key: propKey, actualizado_en: now });
    }

    // Acción 2: Espejo diario de propiedades activas desde GitHub Actions
    if (action === "sync_properties") {
      const rows = body.rows || [];
      const states = _readStatesMap();
      const sh = _getOrCreateSheet(SHEET_PROPIEDADES, PROPS_HEADERS);

      sh.clearContents();
      sh.getRange(1, 1, 1, PROPS_HEADERS.length).setValues([PROPS_HEADERS]).setFontWeight("bold");
      sh.setFrozenRows(1);

      if (rows.length > 0) {
        const matrix = rows.map(function (r) {
          const st = states[r.prop_key] || {};
          return [
            r.prop_key || "",
            st.estado_usuario || r.estado_usuario || "nueva",
            r.prioritaria || "",
            r.comuna || "",
            r.tipo || "",
            r.titulo || "",
            r.precio_clp !== "" ? Number(r.precio_clp) : "",
            r.gastos_comunes_clp !== "" ? Number(r.gastos_comunes_clp) : "",
            r.total_estimado_clp !== "" ? Number(r.total_estimado_clp) : "",
            r.tipo_gc || "",
            r.dormitorios !== undefined ? r.dormitorios : "",
            r.m2_utiles !== undefined ? r.m2_utiles : "",
            r.estacionamientos !== undefined ? r.estacionamientos : "",
            r.bodega || "",
            r.fecha_publicacion || "",
            r.fuente || "",
            r.url || "",
            r.google_maps_url || "",
            st.notas !== undefined ? st.notas : (r.notas || ""),
          ];
        });
        sh.getRange(2, 1, matrix.length, PROPS_HEADERS.length).setValues(matrix);
        sh.getRange(2, 7, matrix.length, 3).setNumberFormat("$#,##0");
      }
      return _jsonResponse({ ok: true, message: "Sincronizadas " + rows.length + " propiedades" });
    }

    return _jsonResponse({ ok: false, error: "Acción desconocida: " + action });
  } catch (err) {
    return _jsonResponse({ ok: false, error: String(err) });
  } finally {
    lock.releaseLock();
  }
}
