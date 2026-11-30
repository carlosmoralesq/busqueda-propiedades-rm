"""Conector de bandeja asistida (data/inbox/manual.csv y captura rápida por URL)."""

from __future__ import annotations

import csv
import hashlib
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from ..config_loader import INBOX_DIR
from ..normalizer import (
    normalize_comuna,
    normalize_property_type,
    parse_clp_amount,
    parse_int_attribute,
    parse_m2_attribute,
    parse_price_text,
)
from .base import BaseConnector, RawListing

MANUAL_CSV_PATH = INBOX_DIR / "manual.csv"
MANUAL_CSV_HEADERS = [
    "url",
    "titulo",
    "fuente",
    "tipo_propiedad",
    "comuna",
    "direccion",
    "precio",
    "gastos_comunes",
    "dormitorios",
    "banos",
    "m2_utiles",
    "estacionamientos",
    "bodega",
    "lat",
    "lon",
    "publicador",
    "notas",
]


def ensure_manual_csv(csv_path: Path = MANUAL_CSV_PATH) -> Path:
    """Crea la plantilla data/inbox/manual.csv si todavía no existe."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if not csv_path.exists():
        with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=MANUAL_CSV_HEADERS)
            writer.writeheader()
    return csv_path


def _parse_bool_optional(val: str | None) -> bool | None:
    if val is None:
        return None
    v = str(val).strip().lower()
    if not v:
        return None
    if v in ("1", "si", "sí", "true", "yes", "s", "y"):
        return True
    if v in ("0", "no", "false", "n"):
        return False
    return None


def _parse_float_optional(val: str | None) -> float | None:
    if val is None or not str(val).strip():
        return None
    try:
        return float(str(val).strip().replace(",", "."))
    except ValueError:
        return None


def infer_source_id_from_url(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    mapping = {
        "portalinmobiliario": "portal_inmobiliario",
        "toctoc": "toctoc",
        "chilepropiedades": "chilepropiedades",
        "houm": "houm",
        "yapo": "yapo",
        "goplaceit": "goplaceit",
        "assetplan": "assetplan",
        "remax": "remax",
        "fuenzalida": "fuenzalida",
        "procasa": "procasa",
        "lacasadejuana": "la_casa_de_juana",
        "elnidopropiedades": "el_nido_propiedades",
        "mocasasboutique": "mo_casas_boutique",
        "instagram": "instagram_manual",
    }
    for key, sid in mapping.items():
        if key in host:
            return sid
    return "inbox_manual"


def try_fetch_url_metadata(url: str, timeout: float = 10.0) -> dict[str, Any]:
    """
    Intenta leer metadatos básicos (OpenGraph / título / pistas de texto) de una URL
    de forma pasiva. Si el sitio bloquea, devuelve diccionario vacío sin fallar.
    """
    info: dict[str, Any] = {}
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(
                url,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                    ),
                    "Accept-Language": "es-CL,es;q=0.9",
                },
            )
            if resp.status_code != 200:
                return info
            soup = BeautifulSoup(resp.text, "lxml")

            og_title = soup.find("meta", property="og:title")
            title_tag = soup.find("title")
            titulo = (
                og_title.get("content")
                if og_title and og_title.get("content")
                else (title_tag.get_text(" ", strip=True) if title_tag else "")
            )
            if titulo:
                info["titulo"] = titulo.strip()

            og_desc = soup.find("meta", property="og:description")
            desc = og_desc.get("content", "").strip() if og_desc else ""
            if desc:
                info["descripcion"] = desc

            og_img = soup.find("meta", property="og:image")
            if og_img and og_img.get("content"):
                info["imagen_url"] = og_img.get("content").strip()

            blob = f"{titulo} {desc}"
            tipo = normalize_property_type(blob)
            if tipo != "desconocido":
                info["tipo_propiedad"] = tipo

            comuna = normalize_comuna(blob)
            if comuna:
                info["comuna"] = comuna

            m_dorms = re.search(r"(\d+)\s*(?:dormitorio|dorm|hab|pieza)s?", blob, re.IGNORECASE)
            if m_dorms:
                info["dormitorios"] = int(m_dorms.group(1))

            m_m2 = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²)", blob, re.IGNORECASE)
            if m_m2:
                info["m2_utiles"] = float(m_m2.group(1).replace(",", "."))

            m_price = re.search(r"(?:\$\s*[\d\.]{6,}|UF\s*[\d,\.]+|[\d,\.]+\s*UF)", blob, re.IGNORECASE)
            if m_price:
                info["precio"] = m_price.group(0)

    except Exception:
        return info
    return info


def append_manual_entry(entry: dict[str, Any], csv_path: Path = MANUAL_CSV_PATH) -> Path:
    """Agrega una fila validada a data/inbox/manual.csv."""
    ensure_manual_csv(csv_path)
    row = {h: entry.get(h, "") for h in MANUAL_CSV_HEADERS}
    with csv_path.open("a", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=MANUAL_CSV_HEADERS)
        writer.writerow(row)
    return csv_path


class InboxConnector(BaseConnector):
    fuente_id = "inbox_manual"
    es_automatico = False

    def __init__(
        self,
        perfil: dict[str, Any],
        fuente_cfg: dict[str, Any] | None = None,
        csv_path: Path = MANUAL_CSV_PATH,
    ) -> None:
        super().__init__(perfil, fuente_cfg)
        self.csv_path = csv_path

    def fetch(self) -> list[RawListing]:
        ensure_manual_csv(self.csv_path)
        listings: list[RawListing] = []

        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            for idx, row in enumerate(reader, start=1):
                url = (row.get("url") or "").strip()
                titulo = (row.get("titulo") or "").strip()
                if not url and not titulo:
                    continue
                url_final = url or f"manual://entrada-{idx}"
                fuente_id = (row.get("fuente") or "").strip() or infer_source_id_from_url(url_final)
                ext_id = hashlib.sha1(url_final.encode("utf-8")).hexdigest()[:14]

                precio_raw = (row.get("precio") or "").strip()
                monto, moneda = parse_price_text(precio_raw)
                tipo_raw = (row.get("tipo_propiedad") or "").strip() or titulo

                listings.append(
                    RawListing(
                        fuente_id=fuente_id,
                        external_id=ext_id,
                        url=url_final,
                        titulo=titulo or f"Propiedad guardada ({fuente_id})",
                        tipo_propiedad=normalize_property_type(tipo_raw),
                        comuna=normalize_comuna(row.get("comuna") or titulo),
                        direccion_referencial=(row.get("direccion") or "").strip() or None,
                        lat=_parse_float_optional(row.get("lat")),
                        lon=_parse_float_optional(row.get("lon")),
                        precio_texto=precio_raw or None,
                        precio_monto=monto,
                        moneda=moneda,
                        gastos_comunes_clp=parse_clp_amount(row.get("gastos_comunes")),
                        dormitorios=parse_int_attribute(row.get("dormitorios")),
                        banos=parse_int_attribute(row.get("banos")),
                        m2_utiles=parse_m2_attribute(row.get("m2_utiles")),
                        estacionamientos=parse_int_attribute(row.get("estacionamientos")),
                        bodega=_parse_bool_optional(row.get("bodega")),
                        publicador=(row.get("publicador") or "").strip() or None,
                        descripcion_corta=(row.get("notas") or "").strip() or None,
                    )
                )
        return listings
