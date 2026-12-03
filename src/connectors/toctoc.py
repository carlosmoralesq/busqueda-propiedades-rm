"""Conector automático para TOCTOC (__NEXT_DATA__ JSON con coordenadas exactas)."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    date_from_hours_ago,
    extract_gastos_comunes_from_text,
    normalize_comuna,
    normalize_property_type,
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


class TocTocConnector(BaseConnector):
    fuente_id = "toctoc"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str, str | None]]:
        caminos = self.perfil.get("caminos", {})
        comunas_prio = self.perfil.get("comunas_prioritarias", [])
        urls: list[tuple[str, str, str | None]] = []

        for comuna in comunas_prio:
            sl = _slug(comuna)
            if caminos.get("casa", {}).get("activo", True):
                urls.append(("casa", f"https://www.toctoc.com/arriendo/casa/metropolitana/{sl}", comuna))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append(("departamento", f"https://www.toctoc.com/arriendo/departamento/metropolitana/{sl}", comuna))

        # También incluir búsqueda amplia RM para no descartar otras comunas
        if not self.perfil.get("descartar_otras_comunas", False):
            if caminos.get("casa", {}).get("activo", True):
                urls.append(("casa", "https://www.toctoc.com/arriendo/casa/metropolitana", None))
            if caminos.get("departamento", {}).get("activo", True):
                urls.append(("departamento", "https://www.toctoc.com/arriendo/departamento/metropolitana", None))

        return urls

    def fetch(self) -> list[RawListing]:
        seen: dict[str, RawListing] = {}
        urls = self._build_urls()

        with httpx.Client(timeout=18.0, follow_redirects=True) as client:
            for idx, (tipo, url, comuna_hint) in enumerate(urls):
                if idx > 0:
                    time.sleep(0.45)
                try:
                    resp = client.get(url, headers=HEADERS)
                    if resp.status_code != 200:
                        continue
                    soup = BeautifulSoup(resp.text, "lxml")
                    nd_tag = soup.find("script", id="__NEXT_DATA__")
                    if not nd_tag or not nd_tag.string:
                        continue
                    data = json.loads(nd_tag.string)
                    pp = data.get("props", {}).get("pageProps", {})
                    results = (pp.get("propiedades") or {}).get("results") or []

                    for obj in results:
                        item = self._parse_item(obj, tipo, comuna_hint)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception:
                    continue

        return list(seen.values())

    def _parse_item(self, obj: dict[str, Any], tipo_default: str, comuna_hint: str | None) -> RawListing | None:
        url = (obj.get("urlFicha") or "").strip()
        if not url:
            return None
        ext_id = str(obj.get("idProperty") or obj.get("hashId") or url)
        titulo = (obj.get("titulo") or "Propiedad TOCTOC").strip()
        tipo = normalize_property_type(obj.get("tipoPropiedad") or tipo_default)
        if tipo == "desconocido":
            tipo = tipo_default

        # Precios: preferir CLP directo si TOCTOC lo entrega en precios[], si no UF
        monto = None
        moneda = None
        price_txt = ""
        precios = obj.get("precios") or []
        clp_entry = next((p for p in precios if (p.get("prefix") or "").strip() == "$" and p.get("value")), None)
        uf_entry = next((p for p in precios if (p.get("prefix") or "").strip().upper() == "UF" and p.get("value")), None)

        if clp_entry:
            price_txt = f"$ {clp_entry['value']}"
            monto, moneda = parse_price_text(price_txt)
        elif uf_entry:
            price_txt = f"UF {uf_entry['value']}"
            monto, moneda = parse_price_text(price_txt)

        dorms_list = obj.get("dormitorios") or []
        bannos_list = obj.get("bannos") or []
        sup_list = obj.get("superficie") or []

        dorms = parse_int_attribute(dorms_list[0]) if dorms_list else None
        banos = parse_int_attribute(bannos_list[0]) if bannos_list else None
        m2_utiles = parse_m2_attribute(sup_list[0]) if sup_list else None

        lat = obj.get("latitud")
        lon = obj.get("longitud")
        try:
            lat = float(lat) if lat is not None else None
            lon = float(lon) if lon is not None else None
        except (TypeError, ValueError):
            lat, lon = None, None

        desc = (obj.get("description") or "").strip()
        blob_low = strip_accents_lower(f"{titulo} {desc}")

        # Gastos comunes desde descripción (soporta GGCC, G.C., '180 mil', '$50.000', etc.)
        gc = extract_gastos_comunes_from_text(desc)
        fecha_pub = date_from_hours_ago(obj.get("horasPublicado"))

        # Estacionamiento y bodega (null-safe: solo asignar si aparece explícito)
        estac = None
        bodega = None
        if any(k in blob_low for k in ("sin estacionamiento", "no tiene estacionamiento", "no incluye estacionamiento", "0 estacionamiento")):
            estac = 0
        else:
            m_e = re.search(r"\b(\d+)\s*estacionamiento", blob_low)
            if m_e:
                estac = int(m_e.group(1))
            elif "estacionamiento" in blob_low and "estacionamiento de visitas" not in blob_low:
                estac = 1

        if any(k in blob_low for k in ("sin bodega", "no tiene bodega", "no incluye bodega", "0 bodega")):
            bodega = False
        elif "bodega" in blob_low:
            bodega = True

        img = (obj.get("imagenPrincipal") or {}).get("src")
        publicador = (obj.get("imagenInmobiliaria") or {}).get("alt") or None
        comuna = normalize_comuna(obj.get("comuna")) or comuna_hint

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=url,
            titulo=titulo,
            tipo_propiedad=tipo,
            comuna=comuna,
            lat=lat,
            lon=lon,
            precio_texto=price_txt,
            precio_monto=monto,
            moneda=moneda,
            gastos_comunes_clp=gc,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            estacionamientos=estac,
            bodega=bodega,
            imagen_url=img,
            publicador=publicador,
            descripcion_corta=desc[:260] if desc else None,
            fecha_publicacion=fecha_pub,
        )
