"""Verificador de vigencia de avisos: detecta y retira propiedades despublicadas, pausadas o arrendadas."""

from __future__ import annotations

import time
from urllib.parse import urlparse

import httpx

from .db import PropertyDB
from .normalizer import strip_accents_lower

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}

CHECKABLE_SOURCES = (
    "portal_inmobiliario",
    "chilepropiedades",
    "toctoc",
    "la_casa_de_juana",
    "fuenzalida",
    "schumacher",
)

UNAVAILABLE_TEXT_SIGNATURES: dict[str, tuple[str, ...]] = {
    "portal_inmobiliario": (
        "publicacion pausada",
        "publicacion finalizada",
        "esta publicacion esta pausada",
        "no encontramos la publicacion",
        "parece que esta pagina no existe",
    ),
    "chilepropiedades": (
        "publicacion no encontrada",
        "aviso no disponible",
        "propiedad no disponible",
        "este aviso ya no esta disponible",
        "la publicacion que buscas no existe",
    ),
    "toctoc": (
        "propiedad no disponible",
        "aviso no encontrado",
        "ya no esta disponible",
        "esta propiedad ya no se encuentra disponible",
    ),
    "la_casa_de_juana": (
        "arriendo comprometido",
        "ya fue arrendado",
        "ya fue arrendada",
        ">arrendado<",
        ">arrendada<",
        "reservado",
    ),
    "fuenzalida": (
        "propiedad no encontrada",
        "ya no se encuentra disponible",
    ),
    "schumacher": (
        "propiedad no encontrada",
        "no disponible",
    ),
}


def detect_unavailable_reason(
    fuente_id: str,
    status_code: int,
    final_url: str,
    original_url: str,
    html_text: str = "",
) -> str | None:
    """
    Evalúa si una ficha dejó de estar publicada.
    Devuelve motivo ('despublicada_404', 'publicacion_pausada', 'redirigida_a_listado', etc.)
    o None si sigue vigente (o ante errores transitorios 403/429/5xx).
    """
    if status_code in (404, 410):
        return f"despublicada_http_{status_code}"

    # No dar de baja por errores transitorios o bloqueos puntuales
    if status_code != 200:
        return None

    orig_path = (urlparse(original_url).path or "").rstrip("/").lower()
    final_path = (urlparse(final_url).path or "").rstrip("/").lower()
    final_low = (final_url or "").lower()

    # NUNCA dar de baja por muros de verificación / login / anti-bot en IPs de nube
    if any(m in final_low for m in ("account-verification", "/login", "captcha", "/auth", "challenge")):
        return None

    # Si una ficha individual redirige a la portada o a un listado genérico sin ID
    if orig_path and final_path in ("", "/", "/arriendo", "/propiedades", "/propiedades-arriendo"):
        return "redirigida_a_portada"
    if fuente_id == "portal_inmobiliario" and "mlc-" in orig_path and "mlc-" not in final_path:
        return "redirigida_sin_ficha"
    if fuente_id == "chilepropiedades" and "ver-publicacion" in orig_path and "ver-publicacion" not in final_path:
        return "redirigida_sin_ficha"

    low = strip_accents_lower(html_text[:120000])
    for sig in UNAVAILABLE_TEXT_SIGNATURES.get(fuente_id, ()):
        if sig in low:
            return f"despublicada_texto:{sig.replace(' ', '_')}"

    return None


def verify_active_properties_availability(
    db: PropertyDB,
    hours_stale: int = 20,
    max_items: int = 90,
    pause_seconds: float = 0.2,
) -> dict[str, int]:
    """
    Verifica rotativamente la vigencia de propiedades activas en perfil y da de baja
    inmediatamente las que ya fueron pausadas, arrendadas o eliminadas (404/410).
    """
    candidates = db.get_properties_for_availability_check(
        CHECKABLE_SOURCES, hours_stale=hours_stale, limit=max_items
    )
    stats = {"verificadas": 0, "despublicadas": 0}
    if not candidates:
        return stats

    with httpx.Client(timeout=12.0, follow_redirects=True) as client:
        for idx, prop in enumerate(candidates):
            if idx > 0 and pause_seconds > 0:
                time.sleep(pause_seconds)
            url = prop.get("url") or ""
            if not url.startswith("http"):
                continue

            try:
                resp = client.get(url, headers=HEADERS)
            except Exception:
                # Error de red transitorio: no desactivar
                continue

            reason = detect_unavailable_reason(
                fuente_id=prop["fuente_id"],
                status_code=resp.status_code,
                final_url=str(resp.url),
                original_url=url,
                html_text=resp.text if resp.status_code == 200 else "",
            )
            stats["verificadas"] += 1
            if reason:
                db.deactivate_property(prop["id"], reason)
                stats["despublicadas"] += 1
            else:
                db.mark_url_verified(prop["id"])

    return stats
