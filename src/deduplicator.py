"""Motor de deduplicación segura (conservadora) para correo diario y visor web."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .normalizer import normalize_comuna, strip_accents_lower

# Plantillas genéricas de portales que NO deben usarse para agrupar avisos distintos
# (evita mezclar dos departamentos diferentes del mismo edificio o misma calle)
_GENERIC_TITLE_PATTERNS = (
    re.compile(r"\((?:houm|remax|fuenzalida)\)\s*$", re.IGNORECASE),
    re.compile(r"-\s*(?:fuenzalida|remax|houm)\s*$", re.IGNORECASE),
    re.compile(
        r"^(?:arriendo\s+(?:de\s+)?)?(?:casa|departamento|depto|dpto)(?:\s+\d+\s*d(?:orm(?:s|itorios?)?)?)?"
        r"(?:\s+en\s+arriendo)?(?:\s+de\s+\d+\s*dorm(?:s|itorios?)?)?(?:\s+(?:en|comuna(?:\s+de)?))?\s+[a-z\s]{2,28}$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(?:departamento|depto|casa)\s+en\s+(?:av\.?|avenida|calle|pasaje|san\s+petersburgo|santa\s+rosa)\b[^,]{0,35}$",
        re.IGNORECASE,
    ),
)


def normalize_title_for_dedup(titulo: str | None) -> str:
    """Normaliza un título para comparación exacta segura (sin tildes, signos ni espacios extra)."""
    if not titulo:
        return ""
    t = strip_accents_lower(titulo)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return re.sub(r"\s+", " ", t)


def is_generic_title(titulo: str | None) -> bool:
    """Retorna True si el título es una plantilla genérica de portal y NO identifica un aviso único."""
    if not titulo:
        return True
    raw_low = strip_accents_lower(titulo)
    norm = normalize_title_for_dedup(titulo)
    if len(norm) < 18 or len(norm.split()) < 3:
        return True
    for pat in _GENERIC_TITLE_PATTERNS:
        if pat.search(raw_low) or pat.search(norm):
            return True
    return False


def compute_strong_dedup_key(prop: dict[str, Any]) -> str | None:
    """
    Huella CONSERVADORA de duplicado de alta confianza (Regla A únicamente):
      - Comuna normalizada + tipo de propiedad + título específico idéntico normalizado.
      - NO agrupa por coordenadas ni por m²+dorms para evitar mezclar dos propiedades
        distintas del mismo edificio o condominio.
    Devuelve None si el título es genérico o faltan datos mínimos.
    """
    titulo = prop.get("titulo")
    if is_generic_title(titulo):
        return None
    comuna = strip_accents_lower(normalize_comuna(prop.get("comuna")) or "")
    tipo = (prop.get("tipo_propiedad") or "desconocido").lower()
    if not comuna:
        return None
    norm_title = normalize_title_for_dedup(titulo)
    raw = f"title|{comuna}|{tipo}|{norm_title}"
    return "t_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def compute_fingerprint(prop: dict[str, Any]) -> str:
    """
    Huella unificada almacenada en SQLite (`fingerprint_dedup`):
      1. Si califica como duplicado seguro por título específico -> `t_<hash>` (alta confianza,
         usado para agrupar en correos diarios y visor web).
      2. Si no, solo genera huella informativa aproximada cuando tiene `m2_utiles`/`m2_totales`
         reales (nunca agrupa propiedades sin m² para evitar falsos positivos).
    """
    strong = compute_strong_dedup_key(prop)
    if strong:
        return strong

    comuna = strip_accents_lower(normalize_comuna(prop.get("comuna")) or "sin_comuna")
    tipo = (prop.get("tipo_propiedad") or "desconocido").lower()
    dorms = str(prop.get("dormitorios")) if prop.get("dormitorios") is not None else "x"

    m2 = prop.get("m2_utiles") or prop.get("m2_totales")
    m2_bucket = str(int(round(float(m2) / 5.0) * 5)) if m2 else "x"

    precio = prop.get("precio_clp")
    precio_bucket = str(int(round(int(precio) / 50000.0) * 50000)) if precio else "x"

    raw = f"{comuna}|{tipo}|d{dorms}|m{m2_bucket}|p{precio_bucket}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def should_group_duplicates(prop: dict[str, Any]) -> bool:
    """
    Habilita `fingerprint_dedup` solo cuando hay señal confiable:
      - Título específico no genérico (duplicado seguro `t_...`), O
      - Comuna + precio + superficie m² real (evita agrupar propiedades sin m²).
    """
    if compute_strong_dedup_key(prop) is not None:
        return True
    has_comuna = bool(prop.get("comuna"))
    has_precio = bool(prop.get("precio_clp"))
    has_real_m2 = (prop.get("m2_utiles") or prop.get("m2_totales")) is not None
    return has_comuna and has_precio and has_real_m2


def _listing_completeness_score(p: dict[str, Any]) -> tuple[int, int]:
    """Puntúa qué aviso dentro de un grupo duplicado es el mejor representante principal."""
    score = 0
    if p.get("gastos_comunes_clp") is not None and not p.get("es_gasto_comun_estimado"):
        score += 3
    if p.get("ubicacion_precision") == "exacta" and p.get("lat") is not None:
        score += 2
    if p.get("fecha_publicacion"):
        score += 2
    if p.get("m2_utiles") or p.get("m2_totales"):
        score += 1
    if p.get("estacionamientos") is not None:
        score += 1
    if p.get("bodega") is not None:
        score += 1
    if p.get("imagen_url"):
        score += 1
    precio_sort = -(p.get("costo_total_estimado_clp") or p.get("precio_clp") or 999_999_999)
    return (score, precio_sort)


def _prices_are_close(p1: int | None, p2: int | None, max_rel_diff: float = 0.12) -> bool:
    if not p1 or not p2:
        return True
    hi = max(p1, p2)
    return abs(p1 - p2) / hi <= max_rel_diff


def collapse_safe_duplicates(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Colapsa únicamente duplicados SEGUROS (mismo título específico + comuna + tipo + precio ±12%).
    Nunca pierde enlaces: adjunta `otras_fuentes` y `ids_relacionados` al representante elegido.
    Preserva el orden relativo original del primer elemento de cada grupo.
    """
    groups: list[list[dict[str, Any]]] = []
    key_to_group_indices: dict[str, list[int]] = {}

    for item in items:
        skey = compute_strong_dedup_key(item)
        if not skey:
            groups.append([item])
            continue

        placed = False
        for g_idx in key_to_group_indices.get(skey, []):
            ref = groups[g_idx][0]
            if _prices_are_close(item.get("precio_clp"), ref.get("precio_clp")):
                groups[g_idx].append(item)
                placed = True
                break

        if not placed:
            new_idx = len(groups)
            groups.append([item])
            key_to_group_indices.setdefault(skey, []).append(new_idx)

    collapsed: list[dict[str, Any]] = []
    for grp in groups:
        if len(grp) == 1:
            single = dict(grp[0])
            single["otras_fuentes"] = []
            single["ids_relacionados"] = [single["id"]] if single.get("id") is not None else []
            collapsed.append(single)
            continue

        ranked = sorted(grp, key=_listing_completeness_score, reverse=True)
        winner = dict(ranked[0])
        otras: list[dict[str, Any]] = []
        seen_urls = {winner.get("url")}
        ids_rel = [winner["id"]] if winner.get("id") is not None else []

        for dup in ranked[1:]:
            if dup.get("id") is not None:
                ids_rel.append(dup["id"])
            u = dup.get("url")
            if u and u not in seen_urls:
                seen_urls.add(u)
                otras.append(
                    {
                        "fuente_id": dup.get("fuente_id"),
                        "fuente_nombre": dup.get("fuente_nombre") or dup.get("fuente_id"),
                        "url": u,
                        "precio_clp": dup.get("precio_clp"),
                    }
                )

        winner["otras_fuentes"] = otras
        winner["ids_relacionados"] = ids_rel
        collapsed.append(winner)

    return collapsed
