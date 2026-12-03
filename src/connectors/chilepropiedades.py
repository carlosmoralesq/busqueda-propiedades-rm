"""Conector automático para Chilepropiedades.cl (HTML limpio)."""

from __future__ import annotations

import hashlib
import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    extract_gastos_comunes_from_text,
    normalize_comuna,
    parse_int_attribute,
    parse_m2_attribute,
    parse_price_text,
    parse_publication_date_es,
    strip_accents_lower,
)
from .base import BaseConnector, RawListing

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-CL,es;q=0.9",
}


def _slug(comuna: str) -> str:
    return strip_accents_lower(comuna).replace(" ", "-")


class ChilepropiedadesConnector(BaseConnector):
    fuente_id = "chilepropiedades"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str, str | None]]:
        caminos = self.perfil.get("caminos", {})
        comunas_prio = self.perfil.get("comunas_prioritarias", [])
        urls: list[tuple[str, str, str | None]] = []

        for comuna in comunas_prio:
            sl = _slug(comuna)
            if caminos.get("casa", {}).get("activo", True):
                urls.append(("casa", f"https://chilepropiedades.cl/propiedades/arriendo-mensual/casa/{sl}/0", comuna))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append(("departamento", f"https://chilepropiedades.cl/propiedades/arriendo-mensual/departamento/{sl}/0", comuna))

        if not self.perfil.get("descartar_otras_comunas", False):
            if caminos.get("casa", {}).get("activo", True):
                urls.append(("casa", "https://chilepropiedades.cl/propiedades/arriendo-mensual/casa/region-metropolitana-de-santiago-rm/0", None))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append(("departamento", "https://chilepropiedades.cl/propiedades/arriendo-mensual/departamento/region-metropolitana-de-santiago-rm/0", None))

        return urls

    def fetch(self) -> list[RawListing]:
        seen: dict[str, RawListing] = {}
        urls = self._build_urls()

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            for idx, (tipo, url, comuna_hint) in enumerate(urls):
                if idx > 0:
                    time.sleep(0.4)
                try:
                    resp = client.get(url, headers=HEADERS)
                    if resp.status_code != 200:
                        continue
                    soup = BeautifulSoup(resp.text, "lxml")
                    for card in soup.select("div.clp-publication-element"):
                        item = self._parse_card(card, tipo, comuna_hint)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception:
                    continue

        return list(seen.values())

    def _parse_card(self, card, tipo: str, comuna_hint: str | None) -> RawListing | None:
        link = card.select_one("a[href*='ver-publicacion']")
        if not link or not link.get("href"):
            return None
        href = link["href"]
        full_url = href if href.startswith("http") else f"https://chilepropiedades.cl{href}"
        m_id = re.search(r"ver-publicacion/(\d+)", full_url)
        ext_id = m_id.group(1) if m_id else hashlib.sha1(full_url.encode("utf-8")).hexdigest()[:14]

        txt = card.get_text(" | ", strip=True)

        # Dirección y título
        h2 = card.select_one("h2, .publication-title-list")
        titulo = h2.get_text(" ", strip=True) if h2 else ""
        addr_el = card.select_one(".clp-publication-address, h3")
        direccion = addr_el.get_text(" ", strip=True) if addr_el else None

        if not direccion:
            # Buscar patrón "Comuna, Calle ..." en el texto separado por |
            for part in txt.split(" | "):
                if "," in part and any(w in part.lower() for w in ("av", "calle", "ñuñoa", "providencia", "las condes", "la reina", "san miguel", "peñalolén", "/")):
                    direccion = part.strip()
                    break

        if not titulo:
            titulo = direccion or f"{tipo.capitalize()} en arriendo ({comuna_hint or 'RM'})"

        # Precio (Chilepropiedades separa símbolo y monto en spans: "$ | 630.000" o "UF | 28,5")
        price_el = card.select_one(".clp-value-container, .publication-price")
        price_txt = price_el.get_text(" ", strip=True) if price_el else ""
        if not price_txt or not re.search(r"\d", price_txt):
            m_p = re.search(r"(?:(?:\$|CLP|UF)\s*\|?\s*[\d\.,]+|[\d\.,]+\s*\|?\s*UF)", txt, re.IGNORECASE)
            price_txt = m_p.group(0).replace("|", " ") if m_p else ""
        monto, moneda = parse_price_text(price_txt)

        # Atributos estructurados
        dorms = None
        banos = None
        m2_utiles = None
        m2_totales = None
        estac = None

        m_d = re.search(r"Habitaciones:\s*\|?\s*(\d+)", txt, re.IGNORECASE)
        if m_d:
            dorms = int(m_d.group(1))
        m_b = re.search(r"Baños:\s*\|?\s*(\d+)", txt, re.IGNORECASE)
        if m_b:
            banos = int(m_b.group(1))
        m_est = re.search(r"Estacionamientos?:\s*\|?\s*(\d+)", txt, re.IGNORECASE)
        if m_est:
            estac = int(m_est.group(1))
        m_cons = re.search(r"(?:Construidos|Útiles|Utiles|Superficie):\s*\|?\s*([\d,\.]+)\s*m", txt, re.IGNORECASE)
        if m_cons:
            m2_utiles = parse_m2_attribute(m_cons.group(1))
        m_terr = re.search(r"Terreno:\s*\|?\s*([\d,\.]+)\s*m", txt, re.IGNORECASE)
        if m_terr:
            m2_totales = parse_m2_attribute(m_terr.group(1))
            if m2_utiles is None and tipo == "departamento":
                m2_utiles = m2_totales

        # Gastos comunes, fecha de publicación y bodega si se mencionan en la tarjeta
        gc = extract_gastos_comunes_from_text(txt)
        fecha_pub = parse_publication_date_es(txt)

        blob_low = strip_accents_lower(txt)
        bodega = True if "bodega" in blob_low and "sin bodega" not in blob_low else (False if "sin bodega" in blob_low else None)
        comuna = normalize_comuna(direccion) or normalize_comuna(txt) or comuna_hint

        img = card.select_one("img")
        img_url = img.get("data-src") or img.get("src") if img else None

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=full_url,
            titulo=titulo[:140],
            tipo_propiedad=tipo,
            comuna=comuna,
            direccion_referencial=direccion,
            precio_texto=price_txt,
            precio_monto=monto,
            moneda=moneda,
            gastos_comunes_clp=gc,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            m2_totales=m2_totales,
            estacionamientos=estac,
            bodega=bodega,
            imagen_url=img_url,
            descripcion_corta=txt[-260:],
            fecha_publicacion=fecha_pub,
        )
