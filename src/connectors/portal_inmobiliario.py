"""Conector para Portal Inmobiliario (Mercado Libre Chile): API oficial MLC + HTTP + fallback Playwright."""

from __future__ import annotations

import hashlib
import os
import re
import time
from typing import Any

import httpx
from bs4 import BeautifulSoup

from ..normalizer import (
    COMUNAS_RM_COORDS,
    normalize_comuna,
    parse_clp_amount,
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
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-CL,es;q=0.9",
}

# Categorías oficiales de Mercado Libre Chile (Inmuebles MLC1459)
MLC_RENT_CATEGORIES = {
    "casa": "MLC6406",
    "departamento": "MLC6407",
}

ML_BLOCK_MARKERS = (
    "account-verification",
    "login",
    "captcha",
    "verify you are human",
    "suspicious",
    "access denied",
)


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
        # 1. Vía oficial recomendada en la nube: API de Mercado Libre Chile (si existen credenciales OAuth)
        token = self._get_ml_access_token()
        if token:
            api_items = self._fetch_via_ml_api(token)
            if api_items:
                print(f"[portal_inmobiliario] OK vía API oficial MLC: {len(api_items)} avisos")
                return api_items

        # 2. Vía rápida: HTTP directo (funciona bien en IP residencial en Chile)
        http_items, diag_http = self._fetch_via_httpx()
        if http_items:
            print(f"[portal_inmobiliario] OK vía HTTP directo: {len(http_items)} avisos")
            return http_items

        print(f"[portal_inmobiliario] HTTP directo devolvió 0 avisos ({diag_http}). Probando Playwright...")

        # 3. Fallback limpio con navegador estándar Playwright Chromium (sin evadir CAPTCHAs/muros)
        pw_items, diag_pw = self._fetch_via_playwright()
        if pw_items:
            print(f"[portal_inmobiliario] OK vía Playwright: {len(pw_items)} avisos")
            return pw_items

        print(f"[portal_inmobiliario] Playwright devolvió 0 avisos ({diag_pw}).")
        return []

    # ------------------------------------------------------------------
    # VÍA 1: API Oficial de Mercado Libre Chile (OAuth)
    # ------------------------------------------------------------------
    def _get_ml_access_token(self) -> str | None:
        direct = (os.environ.get("ML_ACCESS_TOKEN") or "").strip()
        client_id = (os.environ.get("ML_CLIENT_ID") or "").strip()
        client_secret = (os.environ.get("ML_CLIENT_SECRET") or "").strip()
        refresh_token = (os.environ.get("ML_REFRESH_TOKEN") or "").strip()

        if client_id and client_secret and refresh_token:
            try:
                with httpx.Client(timeout=15.0) as client:
                    resp = client.post(
                        "https://api.mercadolibre.com/oauth/token",
                        data={
                            "grant_type": "refresh_token",
                            "client_id": client_id,
                            "client_secret": client_secret,
                            "refresh_token": refresh_token,
                        },
                    )
                    if resp.status_code == 200:
                        tok = resp.json().get("access_token")
                        if tok:
                            return str(tok)
                    else:
                        print(f"[portal_inmobiliario] Refresh token ML falló: HTTP {resp.status_code}")
            except Exception as exc:
                print(f"[portal_inmobiliario] Error renovando token ML: {exc}")

        return direct or None

    def _fetch_via_ml_api(self, access_token: str) -> list[RawListing]:
        caminos = self.perfil.get("caminos", {})
        comunas_prio = self.perfil.get("comunas_prioritarias", [])
        seen: dict[str, RawListing] = {}
        headers = {"Authorization": f"Bearer {access_token}", "User-Agent": "BusquedaPropiedadesRM/1.0"}

        with httpx.Client(timeout=18.0) as client:
            for tipo, cat_id in MLC_RENT_CATEGORIES.items():
                if not caminos.get(tipo, {}).get("activo", True):
                    continue
                queries = list(comunas_prio) + (["Region Metropolitana"] if not self.perfil.get("descartar_otras_comunas", False) else [])
                for q in queries:
                    try:
                        resp = client.get(
                            "https://api.mercadolibre.com/sites/MLC/search",
                            params={"category": cat_id, "q": q, "limit": 50},
                            headers=headers,
                        )
                        if resp.status_code != 200:
                            print(f"[portal_inmobiliario] API MLC {cat_id} '{q}' -> HTTP {resp.status_code}")
                            if resp.status_code in (401, 403):
                                return list(seen.values())
                            continue
                        for obj in resp.json().get("results", []):
                            item = self._parse_ml_api_item(obj, tipo)
                            if item and item.external_id not in seen:
                                seen[item.external_id] = item
                        time.sleep(0.25)
                    except Exception:
                        continue
        return list(seen.values())

    def _parse_ml_api_item(self, obj: dict[str, Any], tipo: str) -> RawListing | None:
        ext_id = str(obj.get("id") or "").strip()
        url = (obj.get("permalink") or "").strip()
        if not ext_id or not url:
            return None

        loc = obj.get("location") or {}
        state_name = strip_accents_lower(((loc.get("state") or {}).get("name")) or "")
        city_name = ((loc.get("city") or {}).get("name")) or ""
        neigh_name = ((loc.get("neighborhood") or {}).get("name")) or ""
        addr_line = (loc.get("address_line") or "").strip() or None

        comuna = normalize_comuna(city_name) or normalize_comuna(neigh_name) or normalize_comuna(addr_line)
        es_rm = ("metropolitana" in state_name) or (comuna in COMUNAS_RM_COORDS)
        if not es_rm:
            return None

        curr_raw = (obj.get("currency_id") or "CLP").upper()
        moneda = "UF" if curr_raw in ("CLF", "UF") else "CLP"
        precio = obj.get("price")
        monto = float(precio) if precio is not None else None

        attrs = {a.get("id"): a.get("value_name") for a in (obj.get("attributes") or []) if a.get("id")}
        dorms = parse_int_attribute(attrs.get("BEDROOMS"))
        banos = parse_int_attribute(attrs.get("FULL_BATHROOMS") or attrs.get("BATHROOMS"))
        m2_utiles = parse_m2_attribute(attrs.get("COVERED_AREA"))
        m2_totales = parse_m2_attribute(attrs.get("TOTAL_AREA"))
        estac = parse_int_attribute(attrs.get("PARKING_LOTS"))
        gc = parse_clp_amount(attrs.get("MAINTENANCE_FEE"))

        bodega = None
        if "HAS_STORAGE_ROOM" in attrs and attrs["HAS_STORAGE_ROOM"]:
            bodega = strip_accents_lower(str(attrs["HAS_STORAGE_ROOM"])) in ("si", "yes", "true", "1")
        elif "STORAGE_ROOMS" in attrs and attrs["STORAGE_ROOMS"]:
            n_bod = parse_int_attribute(attrs["STORAGE_ROOMS"])
            if n_bod is not None:
                bodega = n_bod > 0

        lat = loc.get("latitude")
        lon = loc.get("longitude")
        try:
            lat = float(lat) if lat not in (None, "", 0, 0.0) else None
            lon = float(lon) if lon not in (None, "", 0, 0.0) else None
        except (TypeError, ValueError):
            lat, lon = None, None

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=url,
            titulo=(obj.get("title") or "Propiedad Portal Inmobiliario").strip(),
            tipo_propiedad=tipo,
            comuna=comuna,
            barrio_sector=neigh_name or None,
            direccion_referencial=addr_line or neigh_name or None,
            lat=lat,
            lon=lon,
            precio_texto=f"{moneda} {monto}" if monto is not None else None,
            precio_monto=monto,
            moneda=moneda,
            gastos_comunes_clp=gc,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            m2_totales=m2_totales,
            estacionamientos=estac,
            bodega=bodega,
            imagen_url=obj.get("thumbnail"),
        )

    # ------------------------------------------------------------------
    # VÍA 2: HTTP Directo (httpx)
    # ------------------------------------------------------------------
    def _fetch_via_httpx(self) -> tuple[list[RawListing], str]:
        seen: dict[str, RawListing] = {}
        urls = self._build_urls()
        first_diag = "sin respuesta"

        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            for idx, (tipo, url, comuna_hint) in enumerate(urls):
                if idx > 0:
                    time.sleep(0.45)
                try:
                    resp = client.get(url, headers=HEADERS)
                    final_url = str(resp.url)
                    if idx == 0:
                        first_diag = f"HTTP {resp.status_code}, len={len(resp.text)}, final={final_url[:90]}"
                    if resp.status_code != 200:
                        if idx == 0 and resp.status_code in (403, 429):
                            # Si la primera URL ya está bloqueada por IP, no insistir con 14 requests
                            break
                        continue
                    if any(m in final_url.lower() for m in ("account-verification", "login")):
                        first_diag = f"Redirigido a verificación/login: {final_url[:90]}"
                        break
                    soup = BeautifulSoup(resp.text, "lxml")
                    cards = soup.select("li.ui-search-layout__item") or soup.select("div.poly-card")
                    for card in cards:
                        item = self._parse_card(card, tipo, comuna_hint)
                        if item and item.external_id not in seen:
                            seen[item.external_id] = item
                except Exception as exc:
                    if idx == 0:
                        first_diag = f"{type(exc).__name__}: {exc}"
                    continue

        return list(seen.values()), first_diag

    # ------------------------------------------------------------------
    # VÍA 3: Playwright Chromium estándar (sin bypass de CAPTCHAs)
    # ------------------------------------------------------------------
    def _fetch_via_playwright(self) -> tuple[list[RawListing], str]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return [], "Playwright no instalado"

        seen: dict[str, RawListing] = {}
        urls = self._build_urls()
        diag = "sin resultados"

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                locale="es-CL",
                timezone_id="America/Santiago",
                viewport={"width": 1366, "height": 900},
                user_agent=HEADERS["User-Agent"],
            )
            page = context.new_page()
            try:
                for idx, (tipo, url, comuna_hint) in enumerate(urls):
                    if idx > 0:
                        time.sleep(0.7)
                    try:
                        resp = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        page.wait_for_timeout(2000)
                        final_url = page.url
                        status = resp.status if resp else 0
                        title = page.title()
                        html = page.content()
                        low_check = f"{final_url} {title}".lower()

                        if idx == 0:
                            diag = f"HTTP {status}, title={title[:50]!r}, final={final_url[:80]}"

                        # Respeto estricto: si hay verificación, login o CAPTCHA, detener sin evadir
                        if status in (403, 429) or any(m in low_check for m in ML_BLOCK_MARKERS):
                            diag = f"Bloqueo/verificación de Mercado Libre en IP de nube ({final_url[:80]}, title={title[:40]!r})"
                            break

                        soup = BeautifulSoup(html, "lxml")
                        cards = soup.select("li.ui-search-layout__item") or soup.select("div.poly-card")
                        for card in cards:
                            item = self._parse_card(card, tipo, comuna_hint)
                            if item and item.external_id not in seen:
                                seen[item.external_id] = item
                    except Exception as exc:
                        if idx == 0:
                            diag = f"{type(exc).__name__}: {str(exc)[:80]}"
                        continue
            finally:
                browser.close()

        return list(seen.values()), diag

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

        price_el = card.select_one(".poly-price__current, .andes-money-amount")
        price_txt = price_el.get_text(" ", strip=True) if price_el else ""
        monto, moneda = parse_price_text(price_txt)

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

        if dorms is None:
            m = re.search(r"(\d+)\s*dormitorio", full_text, re.IGNORECASE)
            if m:
                dorms = int(m.group(1))
        if m2_utiles is None and m2_totales is None:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*m²\s*(?:útiles|utiles|totales)?", full_text, re.IGNORECASE)
            if m:
                m2_utiles = float(m.group(1).replace(",", "."))

        loc_el = card.select_one(".poly-component__location, .ui-search-item__location")
        direccion = loc_el.get_text(" ", strip=True) if loc_el else None
        comuna = normalize_comuna(direccion) or normalize_comuna(titulo) or comuna_hint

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
        img_url = (img.get("data-src") or img.get("src")) if img else None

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
