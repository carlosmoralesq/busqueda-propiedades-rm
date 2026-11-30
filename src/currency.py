"""Obtención y caché diario del valor de la UF para convertir siempre a CLP."""

from __future__ import annotations

from datetime import date

import httpx

MINDICADOR_UF_URL = "https://mindicador.cl/api/uf"


def fetch_uf_online(timeout: float = 8.0) -> float | None:
    """Consulta el valor actual de la UF en mindicador.cl."""
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(MINDICADOR_UF_URL, headers={"User-Agent": "BusquedaPropiedadesRM/1.0"})
            resp.raise_for_status()
            data = resp.json()
            serie = data.get("serie") or []
            if serie and serie[0].get("valor"):
                return float(serie[0]["valor"])
    except Exception:
        return None
    return None


def get_uf_value(db, fallback_clp: float = 38500.0, allow_network: bool = True) -> tuple[float, str]:
    """
    Obtiene el valor de la UF del día:
      1. Caché local SQLite para hoy.
      2. Consulta en línea a mindicador.cl (si allow_network=True).
      3. Último valor guardado en SQLite.
      4. Valor fallback configurado en perfil_busqueda.yaml.
    Devuelve (valor_uf, origen).
    """
    hoy = date.today().isoformat()
    cached = db.get_uf_for_date(hoy)
    if cached is not None:
        return cached, "cache_hoy"

    if allow_network:
        online = fetch_uf_online()
        if online is not None and online > 10000:
            db.save_uf_for_date(hoy, online, "mindicador.cl")
            return online, "mindicador.cl"

    latest = db.get_latest_uf()
    if latest is not None:
        return latest, "cache_anterior"

    return float(fallback_clp), "fallback_config"


def convert_to_clp(monto: float | None, moneda: str | None, uf_clp: float) -> int | None:
    """Convierte cualquier monto (CLP o UF) a pesos chilenos enteros (CLP)."""
    if monto is None:
        return None
    mon = (moneda or "CLP").upper().strip()
    if mon == "UF":
        return int(round(monto * uf_clp))
    return int(round(monto))
