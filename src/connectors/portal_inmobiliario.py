"""Conector automático para Portal Inmobiliario (Mercado Libre Chile)."""

from __future__ import annotations

import hashlib
import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    normalize_comuna,
    parse_int_attribute,
    parse_m2_attribute,
    parse_price_text,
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


class PortalInmobiliarioConnector(BaseConnector):
    fuente_id = "portal_inmobiliario"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str, str | None]]:
        caminos = self.perfil.get("caminos", {})
        casa_max = int(caminos.get("casa", {}).get("arriendo_max_clp", 1300000))
        depto_max = int(caminos.get("departamento", {}).get("arriendo_max_clp", 1100000))
        dorms_min = int(self.perfil.get("caracteristicas", {}).get("dormitorios_min", 3))
        comunas_prio = self.perfil.get("comunas_prioritarias", [])

        urls: list[tuple[str, str, str | None]] = []
        for comuna in comunas_prio:
            sl = _slug(comuna)
            if caminos.get("casa", {}).get("activo", True):
                urls.append((
                    "casa",
                    f"https://www.portalinmobiliario.com/arriendo/casa/propiedades-usadas/{dorms_min}-dormitorios/{sl}-metropolitana/_PriceRange_0CLP-{casa_max}CLP",
                    comuna,
                ))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append((
                    "departamento",
                    f"https://www.portalinmobiliario.com/arriendo/departamento/propiedades-usadas/{dorms_min}-dormitorios/{sl}-metropolitana/_PriceRange_0CLP-{depto_max}CLP",
                    comuna,
                ))

        # También incluir búsqueda amplia RM para no descartar otras comunas
        if not self.perfil.get("descartar_otras_comunas", False):
            if caminos.get("casa", {}).get("activo", True):
                urls.append((
                    "casa",
                    f"https://www.portalinmobiliario.com/arriendo/casa/propiedades-usadas/{dorms_min}-dormitorios/metropolitana/_PriceRange_0CLP-{casa_max}CLP",
                    None,
                ))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append((
                    "departamento",
                    f"https://www.portalinmobiliario.com/arriendo/departamento/propiedades-usadas/{dorms_min}-dormitorios/metropolitana/_PriceRange_0CLP-{depto_max}CLP",
                    None,
                ))
        return urls

    def fetch(self) -> list[RawListing]:
        seen: dict[str, RawListing] = {}
        urls = self._build_urls()

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            for idx, (tipo, url, comuna_hint) in enumerate(urls):
                if idx > 0:
                    time.sleep(0.45)
                try:
                    resp = client.get(url, headers=HEADERS)
                    if resp.status_code != 200:
                        continue
                    soup = BeautifulSoup(resp.text, "lxml")
                    cards = soup.select("li.ui-search-layout__item")
                    if not cards:
                        cards = soup.select("div.poly-card")

                    for card in cards:
                        item = self._parse_card(card, tipo, comuna_hint)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception:
                    continue

        return list(seen.values())

    def _parse_card(self, card, tipo: str, comuna_hint: str | None) -> RawListing | None:
        link = card.select_one("a.poly-component__title, a.ui-search-link, a[href*='MLC-']")
        if not link or not link.get("href"):
            return None
        raw_url = link["href"].split("#")[0].split("?")[0]
        m_id = re.search(r"(MLC-\d+)", raw_url)
        ext_id = m_id.group(1) if m_id else hashlib.sha1(raw_url.encode("utf-8")).hexdigest()[:14]

        titulo = link.get_text(" ", strip=True)
        if not titulo:
            h = card.select_one("h2, h3")
            titulo = h.get_text(" ", strip=True) if h else "Propiedad Portal Inmobiliario"

        # Precio
        price_el = card.select_one(".poly-price__current, .andes-money-amount")
        price_txt = price_el.get_text(" ", strip=True) if price_el else ""
        monto, moneda = parse_price_text(price_txt)

        # Atributos (dormitorios, baños, m²)
        attr_texts = [el.get_text(" ", strip=True) for el in card.select(".poly-attributes_list__item, li")]
        full_text = card.get_text(" | ", strip=True)

        dorms = None
        banos = None
        m2_utiles = None
        m2_totales = None

        for at in attr_texts:
            al = at.lower()
            if "dorm" in al:
                dorms = parse_int_attribute(at)
            elif "bañ" in al or "ban" in al:
                banos = parse_int_attribute(at)
            elif "m²" in al or "m2" in al:
                val = parse_m2_attribute(at)
                if "útil" in al or "util" in al:
                    m2_utiles = val
                elif "total" in al:
                    m2_totales = val
                elif m2_utiles is None:
                    m2_utiles = val

        # Fallback por regex sobre texto completo de la tarjeta
        if dorms is None:
            m = re.search(r"(\d+)\s*dormitorio", full_text, re.IGNORECASE)
            if m:
                dorms = int(m.group(1))
        if m2_utiles is None and m2_totales is None:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*m²\s*(?:útiles|utiles|totales)?", full_text, re.IGNORECASE)
            if m:
                m2_utiles = float(m.group(1).replace(",", "."))

        # Ubicación / calle
        loc_el = card.select_one(".poly-component__location, .ui-search-item__location")
        direccion = loc_el.get_text(" ", strip=True) if loc_el else None
        comuna = normalize_comuna(direccion) or normalize_comuna(titulo) or comuna_hint

        # Pistas opcionales de estacionamiento y bodega (sin asumir 0/False si no se mencionan)
        blob_low = strip_accents_lower(f"{titulo} {full_text}")
        estac = None
        bodega = None
        if re.search(r"\b(\d+)\s*(?:estac|estacionamiento)", blob_low):
            estac = int(re.search(r"\b(\d+)\s*(?:estac|estacionamiento)", blob_low).group(1))
        elif any(k in blob_low for k in ("estacionamiento", "estac.", "e y b", "estac+bod")):
            estac = 1
        if any(k in blob_low for k in ("bodega", "e y b", "estac+bod", "c/bodega")):
            bodega = True

        img = card.select_one("img")
        img_url = None
        if img:
            img_url = img.get("data-src") or img.get("src")

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=raw_url,
            titulo=titulo,
            tipo_propiedad=tipo,
            comuna=comuna,
            direccion_referencial=direccion,
            precio_texto=price_txt,
            precio_monto=monto,
            moneda=moneda,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            m2_totales=m2_totales,
            estacionamientos=estac,
            bodega=bodega,
            imagen_url=img_url,
        )
