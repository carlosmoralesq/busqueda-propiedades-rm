"""Conector automático para Schumacher Propiedades (HTML limpio)."""

from __future__ import annotations

import hashlib
import re
import time
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    normalize_comuna,
    normalize_property_type,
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


class SchumacherConnector(BaseConnector):
    fuente_id = "schumacher"
    es_automatico = True

    def fetch(self) -> list[RawListing]:
        seen: dict[str, RawListing] = {}
        urls = [
            "https://www.schumacherpropiedades.cl/arriendos.php",
            "https://www.schumacherpropiedades.cl/arriendos.php?pag=2",
            "https://www.schumacherpropiedades.cl/arriendos.php?pag=3",
        ]

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            for idx, url in enumerate(urls):
                if idx > 0:
                    time.sleep(0.4)
                try:
                    resp = client.get(url, headers=HEADERS)
                    if resp.status_code != 200:
                        continue
                    soup = BeautifulSoup(resp.text, "lxml")
                    links = soup.select("a[href*='/propiedad/']")
                    processed: set[str] = set()
                    for a in links:
                        href = (a.get("href") or "").strip()
                        if not href or href in processed:
                            continue
                        processed.add(href)
                        card = self._find_card(a)
                        item = self._parse_card(card, href)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception:
                    continue

        return list(seen.values())

    def _find_card(self, anchor):
        node = anchor
        for _ in range(5):
            parent = node.parent
            if not parent or parent.name in ("body", "html", "section", "main"):
                break
            unique_hrefs = {l.get("href") for l in parent.select("a[href*='/propiedad/']") if l.get("href")}
            if len(unique_hrefs) > 1:
                break
            node = parent
            txt = node.get_text(" ", strip=True)
            if "COD:" in txt and ("$" in txt or "UF" in txt):
                return node
        return node

    def _parse_card(self, card, href: str) -> RawListing | None:
        full_url = urljoin("https://www.schumacherpropiedades.cl", href)
        txt = card.get_text(" | ", strip=True)
        low = strip_accents_lower(txt)

        if "arriendo" not in low and "arriendo" not in href.lower():
            return None
        if any(bad in low for bad in ("oficina", "local comercial", "estacionamiento en arriendo", "bodega en arriendo")):
            return None

        m_cod = re.search(r"COD:\s*(\d+)", txt, re.IGNORECASE)
        ext_id = f"sch-{m_cod.group(1)}" if m_cod else hashlib.sha1(full_url.encode("utf-8")).hexdigest()[:14]

        tipo = normalize_property_type(f"{href} {txt}")
        comuna = normalize_comuna(txt) or normalize_comuna(href.replace("-", " "))

        # Segmentos: COD: 111277 | Arriendo | Departamento en Recoleta | Bellavista con Loreto | 1 Dormitorios | 1 Baños | ...
        segments = [s.strip() for s in txt.split(" | ") if s.strip()]
        titulo = ""
        direccion = None
        for seg in segments:
            sl = seg.lower()
            if sl.startswith("cod:") or sl in ("arriendo", "ver detalles") or "$" in seg or "uf" in sl or "dorm" in sl or "bañ" in sl:
                continue
            if not titulo:
                titulo = seg
            elif not direccion:
                direccion = seg
                break

        if not titulo:
            titulo = f"{tipo.capitalize()} en arriendo ({comuna or 'RM'})"

        # Precio CLP preferido
        monto = None
        moneda = None
        price_txt = ""
        m_clp = re.search(r"\$\s*([\d\.]{5,12})", txt)
        m_uf = re.search(r"([\d,\.]+)\s*UF", txt, re.IGNORECASE)
        if m_clp:
            price_txt = f"$ {m_clp.group(1)}"
            monto, moneda = parse_price_text(price_txt)
        elif m_uf:
            price_txt = f"UF {m_uf.group(1)}"
            monto, moneda = parse_price_text(price_txt)

        dorms = None
        banos = None
        m2_utiles = None
        m_d = re.search(r"(\d+)\s*dormitorio", low)
        if m_d:
            dorms = int(m_d.group(1))
        m_b = re.search(r"(\d+)\s*(?:bano|baño)", low)
        if m_b:
            banos = int(m_b.group(1))
        m_m2 = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²)", low)
        if m_m2:
            m2_utiles = parse_m2_attribute(m_m2.group(1))

        img = card.find("img")
        img_url = urljoin("https://www.schumacherpropiedades.cl", img.get("src")) if img and img.get("src") else None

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
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            imagen_url=img_url,
            publicador="Schumacher Propiedades",
            descripcion_corta=txt[:240],
        )
