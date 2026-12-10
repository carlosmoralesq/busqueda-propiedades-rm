"""Conector automático para Fuenzalida Propiedades (corredora tradicional RM)."""

from __future__ import annotations

import hashlib
import re
import time
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    COMUNAS_RM_COORDS,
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


class FuenzalidaConnector(BaseConnector):
    fuente_id = "fuenzalida"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str]]:
        caminos = self.perfil.get("caminos", {})
        urls: list[tuple[str, str]] = []
        # regiones=15 (Metropolitana), ordemaniento=2 (Precio menor a mayor), tiposMarcados: 2=Casa, 3=Departamento
        if caminos.get("casa", {}).get("activo", True):
            for pag in (1, 2, 3):
                urls.append((
                    "casa",
                    f"https://fuenzalida.com/fuenzalida/propiedad/arriendo/?operacion_simple=Arriendo&tiposMarcados=2&regiones=15&ordemaniento=2&porPagina=100&pagina={pag}",
                ))
        if caminos.get("departamento", {}).get("activo", True):
            for pag in (1, 2, 3):
                urls.append((
                    "departamento",
                    f"https://fuenzalida.com/fuenzalida/propiedad/arriendo/?operacion_simple=Arriendo&tiposMarcados=3&regiones=15&ordemaniento=2&porPagina=100&pagina={pag}",
                ))
        return urls

    def fetch(self) -> list[RawListing]:
        seen: dict[str, RawListing] = {}
        urls = self._build_urls()

        with httpx.Client(timeout=18.0, follow_redirects=True) as client:
            for idx, (tipo_default, url) in enumerate(urls):
                if idx > 0:
                    time.sleep(0.45)
                try:
                    resp = client.get(url, headers=HEADERS)
                    if resp.status_code != 200:
                        continue
                    soup = BeautifulSoup(resp.text, "lxml")

                    # Buscar contenedores que envuelvan cada enlace ficha-propiedad/arriendo/
                    links = soup.select("a[href*='ficha-propiedad/arriendo/']")
                    processed_hrefs: set[str] = set()
                    for a in links:
                        href = a.get("href", "").strip()
                        if not href or href in processed_hrefs:
                            continue
                        processed_hrefs.add(href)
                        card = self._find_card_container(a)
                        item = self._parse_card(card, href, tipo_default)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception:
                    continue

        return list(seen.values())

    def _find_card_container(self, anchor):
        node = anchor
        for _ in range(5):
            parent = node.parent
            if not parent or parent.name in ("body", "html", "section", "main"):
                break
            # Subir hasta un bloque que contenga precio ($ o UF) pero no demasiados avisos
            txt = parent.get_text(" ", strip=True)
            links_in = parent.select("a[href*='ficha-propiedad/arriendo/']")
            unique_hrefs = {l.get("href") for l in links_in if l.get("href")}
            if len(unique_hrefs) > 1:
                break
            node = parent
            if ("$" in txt or "UF" in txt) and len(txt) > 50:
                return node
        return node

    def _parse_card(self, card, href: str, tipo_default: str) -> RawListing | None:
        full_url = urljoin("https://fuenzalida.com", href)
        parts_url = [p for p in href.strip("/").split("/") if p]

        # Patrón típico: /fuenzalida/ficha-propiedad/arriendo/<region>/<comuna>/<tipo>/<codigo>
        ext_id = parts_url[-1] if parts_url and parts_url[-1].isdigit() else hashlib.sha1(full_url.encode("utf-8")).hexdigest()[:14]

        # Filtrar oficinas / locales si vienen mezclados en la URL
        href_low = href.lower()
        if any(bad in href_low for bad in ("/oficina/", "/local", "/bodega/", "/terreno/", "/estacionamiento/")):
            return None

        tipo = tipo_default
        if "/casa/" in href_low:
            tipo = "casa"
        elif "/departamento/" in href_low:
            tipo = "departamento"

        txt = card.get_text(" | ", strip=True)
        low = strip_accents_lower(txt)

        # Filtrar estrictamente Región Metropolitana por segmento de región en la URL
        # Patrón: /fuenzalida/ficha-propiedad/arriendo/<region>/<comuna>/<tipo>/<codigo>
        if len(parts_url) >= 7:
            region_slug = strip_accents_lower(parts_url[-4])
            if region_slug not in ("santiago", "metropolitana", "region-metropolitana", "rm"):
                return None

        # Comuna desde URL o texto (filtrar estrictamente Región Metropolitana)
        comuna = None
        if len(parts_url) >= 6:
            comuna = normalize_comuna(parts_url[-3].replace("-", " "))
        if not comuna:
            comuna = normalize_comuna(txt)
        if not comuna or comuna not in COMUNAS_RM_COORDS:
            return None

        # Título y dirección referencial
        segments = [s.strip().strip('"') for s in txt.split(" | ") if s.strip()]
        titulo = ""
        direccion = None
        for seg in segments:
            if seg.upper() in ("ARRIENDO", "VENTA", "DESTACADO") or seg.isdigit():
                continue
            if "$" in seg or "UF" in seg or "mt2" in seg.lower():
                continue
            if not titulo and len(seg) > 8:
                titulo = seg
            elif not direccion and len(seg) > 6:
                direccion = seg
                break
        if not titulo:
            titulo = f"{tipo.capitalize()} en arriendo ({comuna or 'RM'}) - Fuenzalida"

        # Precio: preferir CLP directo ("$ 950.000.-"), si no UF ("UF 28.-")
        monto = None
        moneda = None
        price_txt = ""
        m_clp = re.search(r"\$\s*([\d\.]{5,12})", txt)
        m_uf = re.search(r"UF\s*([\d\.,]+)", txt, re.IGNORECASE)
        if m_clp:
            price_txt = f"$ {m_clp.group(1)}"
            monto, moneda = parse_price_text(price_txt)
        elif m_uf:
            price_txt = f"UF {m_uf.group(1)}"
            monto, moneda = parse_price_text(price_txt)

        # Superficies ("85 mt2 aproximadamente")
        m2_matches = re.findall(r"(\d+(?:[.,]\d+)?)\s*(?:mt2|m2|m²)", txt, re.IGNORECASE)
        m2_utiles = parse_m2_attribute(m2_matches[0]) if m2_matches else None
        m2_totales = parse_m2_attribute(m2_matches[1]) if len(m2_matches) > 1 else None

        # Dormitorios y baños (en Fuenzalida suelen aparecer como números al final o con etiqueta)
        dorms = None
        banos = None
        m_d = re.search(r"(\d+)\s*(?:dormitorio|dorm|hab)", low)
        if m_d:
            dorms = int(m_d.group(1))
        m_b = re.search(r"(\d+)\s*(?:bano|baño)", low)
        if m_b:
            banos = int(m_b.group(1))

        # Si los últimos dos segmentos son enteros pequeños (ej. "... | 3 | 2" = dorms | baños)
        if dorms is None and len(segments) >= 2 and segments[-2].isdigit() and segments[-1].isdigit():
            d_cand = int(segments[-2])
            b_cand = int(segments[-1])
            if 1 <= d_cand <= 10 and 1 <= b_cand <= 10:
                dorms = d_cand
                banos = b_cand

        estac = 1 if "estacionamiento" in low and "sin estacionamiento" not in low else None
        bodega = True if "bodega" in low and "sin bodega" not in low else None

        img = card.find("img")
        img_url = None
        if img:
            src = img.get("data-src") or img.get("src")
            if src:
                img_url = urljoin("https://fuenzalida.com", src)

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=f"fz-{ext_id}",
            url=full_url,
            titulo=titulo[:140],
            tipo_propiedad=tipo if tipo != "desconocido" else normalize_property_type(titulo),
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
            publicador="Fuenzalida Propiedades",
            descripcion_corta=txt[:240],
        )
