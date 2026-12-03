"""Interfaz estándar BaseConnector y modelo RawListing para todas las fuentes."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class RawListing:
    fuente_id: str
    external_id: str
    url: str
    titulo: str
    tipo_propiedad: str = "desconocido"  # casa | departamento | desconocido
    comuna: str | None = None
    barrio_sector: str | None = None
    direccion_referencial: str | None = None
    lat: float | None = None
    lon: float | None = None
    precio_texto: str | None = None
    precio_monto: float | None = None
    moneda: str | None = None  # CLP | UF
    gastos_comunes_clp: int | None = None
    dormitorios: int | None = None
    banos: int | None = None
    m2_utiles: float | None = None
    m2_totales: float | None = None
    estacionamientos: int | None = None
    bodega: bool | None = None
    imagen_url: str | None = None
    publicador: str | None = None
    descripcion_corta: str | None = None
    fecha_publicacion: str | None = None


class BaseConnector(ABC):
    fuente_id: str = ""
    es_automatico: bool = True

    def __init__(self, perfil: dict[str, Any], fuente_cfg: dict[str, Any] | None = None) -> None:
        self.perfil = perfil
        self.fuente_cfg = fuente_cfg or {}

    @abstractmethod
    def fetch(self) -> list[RawListing]:
        """Obtiene avisos crudos desde la fuente."""
        raise NotImplementedError
