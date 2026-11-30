"""Conector automático para La Casa de Juana (corredora boutique / Instagram con web propia)."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    normalize_comuna,
    normalize_property_type,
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


class LaCasaDeJuanaConnector(BaseConnector):
    fuente_id = "la_casa_de_juana"
    es_automatico = True

    def fetch(self) -> list[RawListing]:
        url = "https://lacasadejuana.cl/propiedades-arriendo/"
        seen: dict[str, RawListing] = {}

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(url, headers=HEADERS)
            if resp.status_code != 200:
                return []
            soup = BeautifulSoup(resp.text, "lxml")

            for art in soup.select("article"):
                item = self._parse_article(art)
                if item and item.external_id not in seen:
                    seen[item.external_id] = item

        return list(seen.values())

    def _parse_article(self, art) -> RawListing | None:
        link = art.find("a", href=True)
        if not link:
            return None
        href = link["href"].strip()
        if "/propiedades-arriendo/" not in href:
            return None

        parts = [p.strip() for p in art.get_text(" | ", strip=True).split(" | ") if p.strip() and p.strip() != ","]
        if not parts:
            return None

        titulo = parts[0]
        full_txt = " | ".join(parts)
        low = strip_accents_lower(full_txt)

        # Omitir propiedades ya arrendadas o comprometidas que siguen en vitrina histórica
        if any(st in low for st in ("arrendado", "arriendo comprometido", "reservado", "vendido")):
            return None

        # Tipo de propiedad desde la URL (/departamento/ o /casa/) o texto
        tipo = "desconocido"
        if "/departamento/" in href.lower():
            tipo = "departamento"
        elif "/casa/" in href.lower():
            tipo = "casa"
        else:
            tipo = normalize_property_type(full_txt)

        # Comuna y barrio
        comuna = None
        barrio = None
        for p in parts[1:5]:
            if p.lower().startswith("barrio"):
                barrio = p
            elif comuna is None:
                c = normalize_comuna(p)
                if c and c != p or c in ("Providencia", "Ñuñoa", "Las Condes", "La Reina", "Peñalolén", "San Miguel", "Vitacura", "Lo Barnechea", "Santiago", "Macul", "La Florida"):
                    comuna = c
        if not comuna:
            comuna = normalize_comuna(href.replace("-", " "))

        # Dormitorios y baños (ej. "3d+2b" o "3d + 2b")
        dorms = None
        banos = None
        m_db = re.search(r"(\d+)\s*d\s*\+\s*(\d+)\s*b", low)
        if m_db:
            dorms = int(m_db.group(1))
            banos = int(m_db.group(2))
        else:
            m_d = re.search(r"(\d+)\s*d(?:orm)?\b", low)
            if m_d:
                dorms = int(m_d.group(1))

        # Estacionamiento y bodega (ej. "estac+bod", "2 estac+bod", "sin estac")
        estac = None
        bodega = None
        m_e = re.search(r"(\d+)\s*estac", low)
        if m_e:
            estac = int(m_e.group(1))
        elif "sin estac" in low:
            estac = 0
        elif "estac" in low:
            estac = 1

        if "sin bod" in low:
            bodega = False
        elif "bod" in low:
            bodega = True

        # Superficie (ej. "93/103 m2" -> utiles=93, totales=103)
        m2_utiles = None
        m2_totales = None
        m_pair = re.search(r"(\d+(?:[.,]\d+)?)\s*/\s*(\d+(?:[.,]\d+)?)\s*m2", low)
        if m_pair:
            m2_utiles = float(m_pair.group(1).replace(",", "."))
            m2_totales = float(m_pair.group(2).replace(",", "."))
        else:
            m_one = re.search(r"(\d+(?:[.,]\d+)?)\s*m2", low)
            if m_one:
                m2_utiles = float(m_one.group(1).replace(",", "."))

        # Valor (ej. "Valor: | UF 30" o "Valor: | $ 1.150.000")
        price_txt = ""
        m_val = re.search(r"Valor:\s*\|?\s*((?:UF|\$)?\s*\|?\s*[\d\.,]+(?:\s*UF)?)", full_txt, re.IGNORECASE)
        if m_val:
            price_txt = m_val.group(1).replace("|", " ").strip()
        else:
            m_p = re.search(r"(?:UF\s*\|?\s*[\d,\.]+|\$\s*\|?\s*[\d\.]+|[\d,\.]+\s*UF)", full_txt, re.IGNORECASE)
            if m_p:
                price_txt = m_p.group(0).replace("|", " ").strip()
        monto, moneda = parse_price_text(price_txt)

        # ID externo desde slug final (ej. ...-6372/)
        m_id = re.search(r"-(\d+)/?$", href)
        ext_id = f"lcdj-{m_id.group(1)}" if m_id else hashlib.sha1(href.encode("utf-8")).hexdigest()[:14]

        img = art.find("img")
        img_url = img.get("data-src") or img.get("src") if img else None

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=href,
            titulo=titulo,
            tipo_propiedad=tipo,
            comuna=comuna,
            barrio_sector=barrio,
            direccion_referencial=barrio,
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
            publicador="La Casa de Juana",
            descripcion_corta=full_txt[:240],
        )
