"""Normalización de comunas RM, precios CLP/UF, atributos y enlaces a Google Maps."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from urllib.parse import quote_plus

# Comunas de la Región Metropolitana con su nombre canónico y coordenadas referenciales (centro aproximado)
COMUNAS_RM_COORDS: dict[str, tuple[float, float]] = {
    "Providencia": (-33.4314, -70.6093),
    "Ñuñoa": (-33.4569, -70.6036),
    "Las Condes": (-33.4126, -70.5675),
    "San Miguel": (-33.4969, -70.6515),
    "La Reina": (-33.4439, -70.5401),
    "Peñalolén": (-33.4864, -70.5469),
    "Santiago": (-33.4489, -70.6693),
    "Vitacura": (-33.3928, -70.5761),
    "Lo Barnechea": (-33.3500, -70.5167),
    "Macul": (-33.4895, -70.6001),
    "La Florida": (-33.5227, -70.5983),
    "Independencia": (-33.4150, -70.6650),
    "Recoleta": (-33.4063, -70.6416),
    "Estación Central": (-33.4582, -70.6991),
    "Quinta Normal": (-33.4285, -70.6997),
    "San Joaquín": (-33.4959, -70.6285),
    "La Cisterna": (-33.5322, -70.6634),
    "Maipú": (-33.5106, -70.7573),
    "Puente Alto": (-33.6117, -70.5758),
    "Huechuraba": (-33.3728, -70.6358),
    "Conchalí": (-33.3847, -70.6761),
    "Pedro Aguirre Cerda": (-33.4883, -70.6775),
    "Cerrillos": (-33.4969, -70.7131),
    "Lo Espejo": (-33.5214, -70.6889),
    "La Granja": (-33.5356, -70.6258),
    "San Ramón": (-33.5419, -70.6425),
    "El Bosque": (-33.5625, -70.6756),
    "San Bernardo": (-33.5922, -70.6996),
    "La Pintana": (-33.5833, -70.6344),
    "Lo Prado": (-33.4444, -70.7256),
    "Pudahuel": (-33.4408, -70.7689),
    "Cerro Navia": (-33.4222, -70.7353),
    "Renca": (-33.4028, -70.7278),
    "Quilicura": (-33.3614, -70.7303),
    "Colina": (-33.2022, -70.6750),
    "Lampa": (-33.2867, -70.8758),
    "Buin": (-33.7322, -70.7428),
    "Paine": (-33.8081, -70.7411),
    "Talagante": (-33.6639, -70.9278),
    "Peñaflor": (-33.6067, -70.8772),
    "Padre Hurtado": (-33.5758, -70.8186),
    "Isla de Maipo": (-33.7536, -70.9036),
    "El Monte": (-33.6797, -70.9850),
    "Melipilla": (-33.6856, -71.2147),
    "Curacaví": (-33.4044, -71.1325),
    "Pirque": (-33.6333, -70.5833),
    "San José de Maipo": (-33.6394, -70.3519),
    "Calera de Tango": (-33.6331, -70.7850),
    "Tiltil": (-33.0833, -70.9333),
    "María Pinto": (-33.5167, -71.1167),
    "Alhué": (-34.0333, -71.1000),
    "San Pedro": (-33.8936, -71.4567),
}


def strip_accents_lower(text: str) -> str:
    """Convierte texto a minúsculas sin tildes ni diacríticos (ej. 'Ñuñoa' -> 'nunoa')."""
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", text)
    sin_marcas = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", sin_marcas).strip().lower()


# Índice de búsqueda rápida (sin tildes ni ñ) -> nombre canónico
_COMUNA_LOOKUP: dict[str, str] = {}
for _canonical in COMUNAS_RM_COORDS:
    _key = strip_accents_lower(_canonical)
    _COMUNA_LOOKUP[_key] = _canonical
    _COMUNA_LOOKUP[_key.replace(" ", "-")] = _canonical

# Alias frecuentes en portales chilenos
_COMUNA_ALIASES: dict[str, str] = {
    "nunoa": "Ñuñoa",
    "nuñoa": "Ñuñoa",
    "unoa": "Ñuñoa",
    "penalolen": "Peñalolén",
    "peñalolen": "Peñalolén",
    "penalolén": "Peñalolén",
    "pealolen": "Peñalolén",
    "santiago centro": "Santiago",
    "stgo centro": "Santiago",
    "estacion central": "Estación Central",
    "las condes": "Las Condes",
    "la reina": "La Reina",
    "san miguel": "San Miguel",
    "providencia": "Providencia",
    "lo barnechea": "Lo Barnechea",
    "la dehesa": "Lo Barnechea",
    "san joaquin": "San Joaquín",
    "maipu": "Maipú",
    "conchali": "Conchalí",
    "penaflor": "Peñaflor",
    "peaflor": "Peñaflor",
    "curacavi": "Curacaví",
    "maria pinto": "María Pinto",
    "alhue": "Alhué",
    "san jose de maipo": "San José de Maipo",
}
_COMUNA_LOOKUP.update({strip_accents_lower(k): v for k, v in _COMUNA_ALIASES.items()})

# Comunas fuera de RM cuyo nombre contiene una comuna RM como subcadena
_NON_RM_COMUNA_EXCLUSIONS = (
    "san pedro de la paz",
    "san pedro de atacama",
    "santiago de chile norte",
)


def normalize_comuna(raw_text: str | None) -> str | None:
    """Normaliza una comuna RM a su forma canónica con tildes y 'ñ'."""
    if not raw_text:
        return None
    cleaned = strip_accents_lower(raw_text)
    cleaned = re.sub(r"[,/|]+", " ", cleaned)
    cleaned = re.sub(r"\b(region metropolitana|rm|chile|metropolitana|de santiago)\b", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    for excl in _NON_RM_COMUNA_EXCLUSIONS:
        if excl in cleaned:
            return raw_text.strip() or None

    if cleaned in _COMUNA_LOOKUP:
        return _COMUNA_LOOKUP[cleaned]

    # Buscar coincidencia de comuna más larga dentro del texto (evita confundir 'Santiago' antes que 'Providencia')
    sorted_keys = sorted(_COMUNA_LOOKUP.keys(), key=len, reverse=True)
    for key in sorted_keys:
        if key == "santiago":
            continue
        if re.search(rf"\b{re.escape(key)}\b", cleaned):
            return _COMUNA_LOOKUP[key]

    if re.search(r"\bsantiago\b", cleaned):
        return "Santiago"

    return raw_text.strip() or None


def normalize_property_type(raw_text: str | None) -> str:
    """Clasifica en 'casa', 'departamento' o 'desconocido'."""
    if not raw_text:
        return "desconocido"
    t = strip_accents_lower(raw_text)
    if any(w in t for w in ("departamento", "depto", "dpto", "apartamento", "penthouse", "duplex", "loft")):
        return "departamento"
    if any(w in t for w in ("casa", "casas", "townhouse", "pareada", "aislada", "chalet")):
        return "casa"
    return "desconocido"


def parse_price_text(raw_text: str | None) -> tuple[float | None, str | None]:
    """
    Extrae (monto, moneda) desde texto chileno.
    Ejemplos:
      '$ 1.150.000' -> (1150000.0, 'CLP')
      '28,5 UF'     -> (28.5, 'UF')
      'UF 32.5'     -> (32.5, 'UF')
      '950.000'     -> (950000.0, 'CLP')
    """
    if not raw_text:
        return None, None
    text = raw_text.strip().upper()
    is_uf = "UF" in text or "U.F" in text

    # Capturar bloque numérico
    match = re.search(r"(\d[\d\.,\s]*\d|\d+)", text)
    if not match:
        return None, None

    num_str = match.group(1).replace(" ", "")
    if is_uf:
        # En UF suele usarse coma decimal (28,5) o punto decimal (28.5)
        if "," in num_str and "." in num_str:
            num_str = num_str.replace(".", "").replace(",", ".")
        elif "," in num_str:
            num_str = num_str.replace(",", ".")
        try:
            val = float(num_str)
            return val, "UF"
        except ValueError:
            return None, None

    # En CLP los puntos y comas suelen ser separadores de miles ($1.150.000)
    # Si hay decimal real al final con 1-2 dígitos tras coma (raro en CLP), lo quitamos
    if re.search(r",\d{1,2}$", num_str):
        num_str = num_str.split(",")[0]
    digits = re.sub(r"[^\d]", "", num_str)
    if not digits:
        return None, None
    val = float(int(digits))

    # Heurística de seguridad: si alguien escribió "950 mil"
    if "MIL" in text and val < 10000:
        val *= 1000.0

    # Si no decía UF pero el número es pequeño típico de UF en arriendo (ej. 10 a 120)
    if not is_uf and 5 <= val <= 150 and "$" not in text and "CLP" not in text:
        return val, "UF"

    return val, "CLP"


def parse_clp_amount(raw_text: str | int | float | None) -> int | None:
    """Extrae un monto entero en CLP (útil para gastos comunes)."""
    if raw_text is None:
        return None
    if isinstance(raw_text, (int, float)):
        return int(round(raw_text)) if raw_text >= 0 else None
    val, moneda = parse_price_text(str(raw_text))
    if val is None:
        return None
    if moneda == "CLP":
        return int(round(val))
    return None


def parse_int_attribute(raw_text: str | int | float | None) -> int | None:
    """Extrae un entero (dormitorios, baños, estacionamientos) o None si no existe."""
    if raw_text is None:
        return None
    if isinstance(raw_text, bool):
        return int(raw_text)
    if isinstance(raw_text, (int, float)):
        return int(raw_text)
    m = re.search(r"(\d+)", str(raw_text))
    return int(m.group(1)) if m else None


def parse_m2_attribute(raw_text: str | int | float | None) -> float | None:
    """Extrae superficie en m² (ej. '82 m²', '82,5 m2', '1.429 mt2') o None si no existe."""
    if raw_text is None:
        return None
    if isinstance(raw_text, (int, float)):
        return float(raw_text) if raw_text > 0 else None
    m = re.search(r"(\d+(?:[.,]\d+)?)", str(raw_text))
    if not m:
        return None
    num = m.group(1)
    # En Chile '1.429' (punto seguido de exactamente 3 dígitos) es separador de miles, no decimal
    if re.fullmatch(r"\d{1,3}\.\d{3}", num):
        num = num.replace(".", "")
    else:
        num = num.replace(",", ".")
    val = float(num)
    return val if val > 0 else None


def is_valid_rm_coords(lat: float | None, lon: float | None) -> bool:
    """Verifica que las coordenadas caigan dentro del rango geográfico de la RM."""
    if lat is None or lon is None:
        return False
    return (-34.4 <= lat <= -32.8) and (-71.6 <= lon <= -69.8)


def get_comuna_reference_coords(comuna: str | None) -> tuple[float | None, float | None]:
    """Devuelve coordenadas referenciales del centro de la comuna para el mapa."""
    if not comuna:
        return None, None
    canonical = normalize_comuna(comuna)
    if canonical and canonical in COMUNAS_RM_COORDS:
        return COMUNAS_RM_COORDS[canonical]
    return None, None


def build_google_maps_url(
    lat: float | None = None,
    lon: float | None = None,
    direccion: str | None = None,
    barrio: str | None = None,
    comuna: str | None = None,
) -> tuple[str | None, str]:
    """
    Construye el enlace a Google Maps y devuelve (url, nivel_precision).
    Niveles: 'exacta', 'calle', 'barrio', 'comuna', 'sin_ubicacion'.
    """
    if is_valid_rm_coords(lat, lon):
        return f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}", "exacta"

    comuna_norm = normalize_comuna(comuna) or ""
    if direccion and direccion.strip():
        partes = [direccion.strip()]
        if comuna_norm and strip_accents_lower(comuna_norm) not in strip_accents_lower(direccion):
            partes.append(comuna_norm)
        partes.append("Región Metropolitana, Chile")
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(', '.join(partes))}", "calle"

    if barrio and barrio.strip():
        partes = [barrio.strip()]
        if comuna_norm:
            partes.append(comuna_norm)
        partes.append("Región Metropolitana, Chile")
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(', '.join(partes))}", "barrio"

    if comuna_norm:
        query = f"{comuna_norm}, Región Metropolitana, Chile"
        return f"https://www.google.com/maps/search/?api=1&query={quote_plus(query)}", "comuna"

    return None, "sin_ubicacion"


def extract_gastos_comunes_from_text(text: str | None) -> int | None:
    """
    Extrae gastos comunes reales en CLP desde textos o fichas chilenas.
    Soporta variantes: 'Gastos comunes desde $ 190.000', 'Gastos comunes | 0 CLP',
    'GGCC: $160.000', 'G.C. 180 mil', 'sin gastos comunes', espacios no separables (\xa0).
    """
    if not text:
        return None
    clean = text.replace("\xa0", " ")
    low = strip_accents_lower(clean)

    # Casos explícitos de $0 / incluidos
    if re.search(
        r"(?:sin\s+gastos?\s*comunes?|gastos?\s*comunes?\s*(?:incluidos?|no\s+aplica|\$?\s*0\b|[:|]\s*0\s*clp))",
        low,
    ):
        return 0

    # Etiquetas comunes de gastos comunes en Chile
    label_re = r"(?:gastos?\s*comunes?|g\.?\s*c\.?|gg\.?\s*cc\.?)"
    pattern = re.compile(
        rf"{label_re}\s*(?:aprox\.?|aproximados?|desde|estimados?|mensuales?)?\s*[:|\-]?\s*(?:aprox\.?\s*)?(?:desde\s*)?(?:\$|clp)?\s*(\d{{1,3}}(?:[.\s]\d{{3}})+|\d{{2,7}})\s*(mil|clp)?",
        re.IGNORECASE,
    )
    for m in pattern.finditer(clean):
        num_raw = re.sub(r"[^\d]", "", m.group(1))
        if not num_raw:
            continue
        val = int(num_raw)
        unit = (m.group(2) or "").lower()
        if unit == "mil" and val < 2000:
            val *= 1000
        if val == 0:
            return 0
        # Rango razonable de gastos comunes en Chile ($10.000 a $1.200.000 CLP)
        if 10000 <= val <= 1200000:
            return val
    return None


def parse_publication_date_es(text: str | None, reference_date: date | None = None) -> str | None:
    """
    Extrae fecha de publicación en formato ISO 'YYYY-MM-DD' desde fechas exactas o relativas en español.
    Ejemplos:
      'Publicado hace 3 días' -> YYYY-MM-DD
      'Publicado hace 1 mes'  -> YYYY-MM-DD
      'Publicado: | 28/11/2026' -> '2026-11-28'
      'Publicado hoy' / 'Publicado ayer'
    """
    if not text:
        return None
    ref = reference_date or date.today()
    clean = text.replace("\xa0", " ")
    low = strip_accents_lower(clean)

    # 1. Fecha explícita junto a 'publicado' (DD/MM/YYYY o DD-MM-YYYY)
    m_pub_dmy = re.search(r"publicad[oa]\s*[:|]?\s*\|?\s*(\d{1,2})[/-](\d{1,2})[/-](20\d{2})", low)
    if m_pub_dmy:
        d, mo, y = int(m_pub_dmy.group(1)), int(m_pub_dmy.group(2)), int(m_pub_dmy.group(3))
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            pass

    # 2. Fecha ISO explícita junto a 'publicado'
    m_iso = re.search(r"publicad[oa][^\d]{0,12}(20\d{2})-(\d{2})-(\d{2})", low)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))).isoformat()
        except ValueError:
            pass

    # 3. Fechas relativas: 'publicado hoy' / 'publicado ayer' / 'publicado hace N dias/semanas/meses/anos/horas'
    if re.search(r"publicad[oa]\s+hoy\b", low):
        return ref.isoformat()
    if re.search(r"publicad[oa]\s+ayer\b", low):
        return (ref - timedelta(days=1)).isoformat()

    m_rel = re.search(
        r"publicad[oa]\s+hace\s+(?:mas\s+de\s+)?(\d+|un|una)\s+(hora|horas|dia|dias|semana|semanas|mes|meses|ano|anos)",
        low,
    )
    if m_rel:
        qty_raw = m_rel.group(1)
        qty = 1 if qty_raw in ("un", "una") else int(qty_raw)
        unit = m_rel.group(2)
        if unit.startswith("hora"):
            return (ref - timedelta(days=qty // 24)).isoformat()
        if unit.startswith("dia"):
            return (ref - timedelta(days=qty)).isoformat()
        if unit.startswith("semana"):
            return (ref - timedelta(days=qty * 7)).isoformat()
        if unit.startswith("mes"):
            return (ref - timedelta(days=qty * 30)).isoformat()
        if unit.startswith("ano"):
            return (ref - timedelta(days=qty * 365)).isoformat()

    # 4. Fecha suelta DD/MM/YYYY al inicio de tarjeta (ej. Chilepropiedades: "Destacado | 29/11/2026 |")
    m_any = re.search(r"\b(\d{2})/(\d{2})/(20\d{2})\b", clean)
    if m_any:
        d, mo, y = int(m_any.group(1)), int(m_any.group(2)), int(m_any.group(3))
        try:
            dt = date(y, mo, d)
            if date(2020, 1, 1) <= dt <= ref + timedelta(days=2):
                return dt.isoformat()
        except ValueError:
            pass

    return None


def date_from_hours_ago(hours: float | int | None, reference_dt: datetime | None = None) -> str | None:
    """Convierte horasPublicado (ej. TOCTOC) en fecha ISO 'YYYY-MM-DD'."""
    if hours is None:
        return None
    try:
        h = float(hours)
        if h < 0 or h > 24 * 365 * 5:
            return None
        ref = reference_dt or datetime.now()
        return (ref - timedelta(hours=h)).date().isoformat()
    except (TypeError, ValueError):
        return None


# Prefijos viales, colegios, malls o referencias que NO indican la comuna real de la propiedad
_STREET_OR_NEAR_PREFIX_RE = re.compile(
    r"(?:\b(?:av|av\.|avenida|camino|camino\s+a|calle|pasaje|metro|estacion|"
    r"cerca\s+de|a\s+pasos\s+de|a\s+pasos\s+del|pasos\s+de|pasos\s+del|"
    r"limite\s+con|chacra|villa|parque|plaza|portal|mall|colegio|clinica|"
    r"hospital|universidad|campus|estadio|cousino|ruta|carretera|"
    r"conectividad\s+a|acceso\s+a|hacia|direccion\s+a|salida\s+a|"
    r"esquina|esq\.?|con|barrio|condominio|edificio|torre|club)\s+)$",
    re.IGNORECASE,
)

# Sufijos que indican nombre de calle, barrio o colegio en vez de comuna
_STREET_OR_NEAR_SUFFIX_RE = re.compile(
    r"^(?:\s+(?:con|norte|sur|oriente|poniente|central|miravalle|arcangel|alto|bajo)\b|\s*/)",
    re.IGNORECASE,
)

# Comunas cuyo nombre coincide con calles/sectores muy frecuentes en el sector oriente:
# solo aceptarlas como corrección si dicen explícitamente "comuna de <X>"
_AMBIGUOUS_STREET_COMUNAS = {
    "el bosque",
    "alhue",
    "san ramon",
    "colina",
    "san pedro",
    "san miguel",
    "la reina",
    "macul",
    "providencia",
    "las condes",
    "lo barnechea",
    "vitacura",
}

_COMUNA_KEYS_NO_STGO = sorted(
    [strip_accents_lower(c) for c in COMUNAS_RM_COORDS if strip_accents_lower(c) != "santiago"],
    key=len,
    reverse=True,
)


def resolve_comuna_with_title(
    portal_comuna: str | None,
    titulo: str | None,
) -> tuple[str | None, str | None]:
    """
    Valida la comuna declarada por el portal frente a menciones explícitas en el título.
    Evita falsos positivos con calles, colegios, malls o intersecciones de Santiago
    (ej. 'El Bosque / Diego de Almagro', 'Alhué con Fleming', 'Portal La Reina',
    'Parque Cousiño Macul', 'Colegio San Miguel Arcángel', 'Colina Miravalle').

    Devuelve (comuna_resuelta, nota_correccion_o_None).
    """
    comuna_portal = normalize_comuna(portal_comuna)
    if not titulo:
        return comuna_portal, None

    t_norm = strip_accents_lower(titulo)
    for excl in _NON_RM_COMUNA_EXCLUSIONS:
        t_norm = t_norm.replace(excl, " ")

    matches_titulo: list[str] = []
    for ck in _COMUNA_KEYS_NO_STGO:
        for m in re.finditer(rf"\b{re.escape(ck)}\b", t_norm):
            prefix = t_norm[: m.start()]
            suffix = t_norm[m.end() :]
            # Si dice explícitamente "comuna de <ck>" o "comuna <ck>", siempre es válido
            explicit_comuna = bool(re.search(r"\bcomuna(?:\s+de)?\s+$", prefix))
            if not explicit_comuna:
                # Si es un nombre muy ambiguo de calle/sector en Santiago y ya tenemos comuna del portal, no sobreescribir
                if comuna_portal and ck in _AMBIGUOUS_STREET_COMUNAS:
                    continue
                if _STREET_OR_NEAR_PREFIX_RE.search(prefix):
                    continue
                if _STREET_OR_NEAR_SUFFIX_RE.search(suffix):
                    continue
                # Intersección con "/" justo antes (ej. "Vecinal/El Bosque/Apoquindo")
                if prefix.rstrip().endswith("/"):
                    continue
            cand = _COMUNA_LOOKUP.get(ck)
            if cand and cand not in matches_titulo:
                matches_titulo.append(cand)

    if not matches_titulo:
        return comuna_portal, None

    if comuna_portal and comuna_portal in matches_titulo:
        return comuna_portal, None

    if len(matches_titulo) == 1:
        nueva = matches_titulo[0]
        if not comuna_portal:
            return nueva, None
        return nueva, f"Comuna corregida desde título ({comuna_portal} -> {nueva})"

    return comuna_portal, None

