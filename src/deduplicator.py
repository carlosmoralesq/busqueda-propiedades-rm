"""Motor de deduplicación exacta y detección de posibles duplicados cross-fuente."""

from __future__ import annotations

import hashlib
from typing import Any

from .normalizer import normalize_comuna, strip_accents_lower


def compute_fingerprint(prop: dict[str, Any]) -> str:
    """
    Genera una huella aproximada para detectar la misma propiedad publicada
    en distintas fuentes (ej. corredora + Portal Inmobiliario + Chilepropiedades).
    Agrupa por: comuna + tipo + dormitorios + m² (banda de 5 m²) + precio (banda de $50.000).
    """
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
    """Solo agrupar como posible duplicado si tenemos datos suficientes para evitar falsos positivos."""
    has_comuna = bool(prop.get("comuna"))
    has_precio = bool(prop.get("precio_clp"))
    has_size_or_dorms = (prop.get("dormitorios") is not None) or (
        (prop.get("m2_utiles") or prop.get("m2_totales")) is not None
    )
    return has_comuna and has_precio and has_size_or_dorms
