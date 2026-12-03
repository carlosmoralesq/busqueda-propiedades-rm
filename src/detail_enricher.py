"""Enriquecimiento puntual desde fichas individuales (GC reales, fecha de publicación, bodega, estac. y coordenadas)."""

from __future__ import annotations

import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .db import PropertyDB
from .filter_engine import evaluate_property
from .normalizer import (
    build_google_maps_url,
    extract_gastos_comunes_from_text,
    is_valid_rm_coords,
    parse_m2_attribute,
    parse_publication_date_es,
    strip_accents_lower,
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}

ENRICHABLE_SOURCES = ("portal_inmobiliario", "chilepropiedades", "toctoc", "la_casa_de_juana")


def parse_detail_html(html: str, fuente_id: str) -> dict[str, Any]:
    """Extrae atributos precisos desde el HTML de una ficha individual."""
    soup = BeautifulSoup(html, "lxml")
    txt = soup.get_text(" | ", strip=True).replace("\xa0", " ")
    low = strip_accents_lower(txt)

    out: dict[str, Any] = {}

    # 1. Gastos comunes reales
    gc = extract_gastos_comunes_from_text(txt)
    if gc is not None:
        out["gastos_comunes_clp"] = gc

    # 2. Fecha de publicación (relativa o exacta)
    fecha_pub = parse_publication_date_es(txt)
    if fecha_pub:
        out["fecha_publicacion"] = fecha_pub

    # 3. Estacionamientos (priorizar tabla de especificaciones estructurada)
    m_est = re.search(r"estacionamientos?\s*[:|]?\s*\|?\s*(\d+)\b", low)
    if m_est:
        val_e = int(m_est.group(1))
        if 0 <= val_e <= 15:
            out["estacionamientos"] = val_e
    elif any(k in low for k in ("no incluye estacionamiento", "sin estacionamiento", "no tiene estacionamiento")):
        out["estacionamientos"] = 0

    # 4. Bodegas (priorizar tabla estructurada 'Bodegas | 1' o 'Bodegas | 0')
    m_bod = re.search(r"bodegas?\s*[:|]?\s*\|?\s*(\d+)\b", low)
    if m_bod:
        out["bodega"] = int(m_bod.group(1)) > 0
    elif re.search(r"bodega\s*[:|]\s*\|?\s*si\b", low):
        out["bodega"] = True
    elif re.search(r"bodega\s*[:|]\s*\|?\s*no\b", low) or any(
        k in low for k in ("sin bodega", "no incluye bodega", "no tiene bodega")
    ):
        out["bodega"] = False
    elif fuente_id in ("toctoc", "chilepropiedades") and re.search(r"\bcon\s+bodega\b|\+\s*bodega\b|y\s+bodega\b", low):
        out["bodega"] = True

    # 5. Superficie útil si viene en ficha detallada (ej. Chilepropiedades: "Superficie Útil | 80,04 m²")
    m_sup = re.search(r"superficie\s+util\s*[:|]?\s*\|?\s*(\d+(?:[.,]\d+)?)\s*m", low)
    if m_sup:
        m2 = parse_m2_attribute(m_sup.group(1))
        if m2 and 15 <= m2 <= 2000:
            out["m2_utiles"] = m2

    # 6. Coordenadas exactas RM embebidas en el HTML
    m_ll = re.search(r"(-33\.\d{4,7})\s*[,\"'\s:a-zA-Z_-]{1,25}(-70\.\d{4,7})", html)
    if m_ll:
        try:
            lat = float(m_ll.group(1))
            lon = float(m_ll.group(2))
            if is_valid_rm_coords(lat, lon):
                out["lat"] = lat
                out["lon"] = lon
        except ValueError:
            pass

    return out


def enrich_pending_details(
    db: PropertyDB,
    perfil: dict[str, Any],
    max_items: int = 180,
    pause_seconds: float = 0.2,
) -> dict[str, int]:
    """
    Consulta la ficha individual solo de propiedades que cumplen el perfil y aún no tienen
    detalle_enriquecido = 1. Al quedar persistido en SQLite, corridas futuras solo procesan las nuevas.
    """
    pending = db.get_properties_pending_enrichment(ENRICHABLE_SOURCES, limit=max_items)
    stats = {"evaluadas": 0, "gc_encontrados": 0, "fechas_encontradas": 0, "coords_encontradas": 0}
    if not pending:
        return stats

    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        for idx, prop in enumerate(pending):
            if idx > 0 and pause_seconds > 0:
                time.sleep(pause_seconds)
            url = prop.get("url") or ""
            if not url.startswith("http"):
                continue

            parsed: dict[str, Any] = {}
            try:
                resp = client.get(url, headers=HEADERS)
                if resp.status_code == 200 and len(resp.text) > 5000:
                    parsed = parse_detail_html(resp.text, prop["fuente_id"])
            except Exception:
                # Si falla temporalmente por red, no marcamos como enriquecida para reintentar luego
                continue

            stats["evaluadas"] += 1

            # Mezclar datos existentes con hallazgos de la ficha
            merged = dict(prop)
            if "gastos_comunes_clp" in parsed:
                merged["gastos_comunes_clp"] = parsed["gastos_comunes_clp"]
                stats["gc_encontrados"] += 1
            if "fecha_publicacion" in parsed and not merged.get("fecha_publicacion"):
                merged["fecha_publicacion"] = parsed["fecha_publicacion"]
                stats["fechas_encontradas"] += 1
            if "estacionamientos" in parsed:
                merged["estacionamientos"] = parsed["estacionamientos"]
            if "bodega" in parsed:
                merged["bodega"] = parsed["bodega"]
            elif merged.get("bodega") is not None:
                merged["bodega"] = bool(merged["bodega"])
            if "m2_utiles" in parsed and merged.get("m2_utiles") is None:
                merged["m2_utiles"] = parsed["m2_utiles"]

            lat_final = merged.get("lat")
            lon_final = merged.get("lon")
            if lat_final is None and "lat" in parsed:
                lat_final = parsed["lat"]
                lon_final = parsed["lon"]
                stats["coords_encontradas"] += 1

            gmaps_url, precision = build_google_maps_url(
                lat=lat_final,
                lon=lon_final,
                direccion=merged.get("direccion_referencial"),
                barrio=merged.get("barrio_sector"),
                comuna=merged.get("comuna"),
            )

            ev = evaluate_property(merged, perfil)
            db.apply_enrichment(
                prop["id"],
                {
                    "gastos_comunes_clp": parsed.get("gastos_comunes_clp"),
                    "costo_total_estimado_clp": ev.costo_total_estimado_clp,
                    "es_gasto_comun_estimado": ev.es_gasto_comun_estimado,
                    "fecha_publicacion": parsed.get("fecha_publicacion"),
                    "estacionamientos": parsed.get("estacionamientos"),
                    "bodega": parsed.get("bodega"),
                    "m2_utiles": parsed.get("m2_utiles") if prop.get("m2_utiles") is None else None,
                    "lat": lat_final if prop.get("lat") is None else None,
                    "lon": lon_final if prop.get("lon") is None else None,
                    "ubicacion_precision": precision,
                    "google_maps_url": gmaps_url,
                    "cumple_perfil": ev.incluida,
                    "datos_faltantes": ev.datos_faltantes,
                    "motivos_descarte": ev.motivos_descarte,
                },
            )

    return stats
