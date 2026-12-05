"""Sincronización bidireccional con Google Sheets vía Google Apps Script Web App ($0 costo)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from .db import PropertyDB


def get_sheets_env_config() -> tuple[str | None, str | None]:
    url = (os.environ.get("GSHEET_SYNC_URL") or "").strip() or None
    token = (os.environ.get("GSHEET_SYNC_TOKEN") or "").strip() or None
    return url, token


def pull_states_from_sheets(
    db: PropertyDB,
    sync_url: str | None = None,
    token: str | None = None,
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Descarga los estados/notas guardados desde PC o celular en Google Sheets y los aplica en SQLite."""
    env_url, env_tok = get_sheets_env_config()
    url = sync_url or env_url
    tok = token or env_tok
    if not url or not tok:
        return {"ok": False, "actualizados": 0, "motivo": "Sin GSHEET_SYNC_URL / GSHEET_SYNC_TOKEN"}

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url, params={"token": tok, "action": "get_states"})
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            return {"ok": False, "actualizados": 0, "motivo": data.get("error", "Error Apps Script")}
        states = data.get("states") or {}
        count = db.apply_remote_states(states)
        return {"ok": True, "actualizados": count, "total_remotos": len(states)}


def push_active_properties_to_sheets(
    propiedades: list[dict[str, Any]],
    sync_url: str | None = None,
    token: str | None = None,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Envía el espejo diario de propiedades activas en perfil hacia la pestaña 'Propiedades_Activas' del Sheet."""
    env_url, env_tok = get_sheets_env_config()
    url = sync_url or env_url
    tok = token or env_tok
    if not url or not tok:
        return {"ok": False, "enviadas": 0, "motivo": "Sin GSHEET_SYNC_URL / GSHEET_SYNC_TOKEN"}

    activas = [p for p in propiedades if p.get("cumple_perfil") and p.get("activa", 1)]
    rows = []
    for p in activas:
        gc_tipo = (
            "Estimado ($200k)"
            if p.get("es_gasto_comun_estimado")
            else ("Real" if p.get("gastos_comunes_clp") is not None else "N/A")
        )
        rows.append(
            {
                "prop_key": f"{p['fuente_id']}:{p['external_id']}",
                "estado_usuario": p.get("estado_usuario", "nueva"),
                "prioritaria": "Sí" if p.get("es_comuna_prioritaria") else "Otra RM",
                "comuna": p.get("comuna") or "",
                "tipo": (p.get("tipo_propiedad") or "").capitalize(),
                "titulo": p.get("titulo") or "",
                "precio_clp": p.get("precio_clp") or "",
                "gastos_comunes_clp": p.get("gastos_comunes_clp") if p.get("gastos_comunes_clp") is not None else "",
                "total_estimado_clp": p.get("costo_total_estimado_clp") or "",
                "tipo_gc": gc_tipo,
                "dormitorios": p.get("dormitorios") if p.get("dormitorios") is not None else "?",
                "m2_utiles": p.get("m2_utiles") if p.get("m2_utiles") is not None else "?",
                "estacionamientos": p.get("estacionamientos") if p.get("estacionamientos") is not None else "?",
                "bodega": "Sí" if p.get("bodega") == 1 else ("No" if p.get("bodega") == 0 else "?"),
                "fecha_publicacion": p.get("fecha_publicacion") or "",
                "fuente": p.get("fuente_nombre") or p.get("fuente_id"),
                "url": p.get("url") or "",
                "google_maps_url": p.get("google_maps_url") or "",
                "notas": p.get("notas") or "",
            }
        )

    payload = {"token": tok, "action": "sync_properties", "rows": rows}
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return {
            "ok": bool(data.get("ok")),
            "enviadas": len(rows),
            "motivo": data.get("message") or data.get("error") or "OK",
        }
