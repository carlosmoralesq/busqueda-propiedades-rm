"""Registro de conectores automáticos habilitados según censo_fuentes.yaml."""

from __future__ import annotations

from typing import Any

from .base import BaseConnector
from .chilepropiedades import ChilepropiedadesConnector
from .fuenzalida import FuenzalidaConnector
from .houm import HoumConnector
from .la_casa_de_juana import LaCasaDeJuanaConnector
from .portal_inmobiliario import PortalInmobiliarioConnector
from .remax import RemaxConnector
from .schumacher import SchumacherConnector
from .toctoc import TocTocConnector
from .yapo import YapoConnector

CONNECTOR_CLASSES: dict[str, type[BaseConnector]] = {
    "portal_inmobiliario": PortalInmobiliarioConnector,
    "toctoc": TocTocConnector,
    "chilepropiedades": ChilepropiedadesConnector,
    "remax": RemaxConnector,
    "fuenzalida": FuenzalidaConnector,
    "houm": HoumConnector,
    "yapo": YapoConnector,
    "schumacher": SchumacherConnector,
    "la_casa_de_juana": LaCasaDeJuanaConnector,
}


def build_auto_connectors(perfil: dict[str, Any], censo: dict[str, Any]) -> list[BaseConnector]:
    """Instancia solo los conectores automáticos cuya fuente está 'activa' en el censo."""
    active_map = {
        f["id"]: f
        for f in censo.get("fuentes", [])
        if f.get("estado_censo") == "activa"
    }
    connectors: list[BaseConnector] = []
    for fid, cls in CONNECTOR_CLASSES.items():
        if fid in active_map:
            connectors.append(cls(perfil=perfil, fuente_cfg=active_map[fid]))
    return connectors
