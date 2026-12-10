"""Conector automático para Houm Chile usando Playwright (propiedades verificadas RM, incluye GC aprox.)."""

from __future__ import annotations

import hashlib
import re
import time
from typing import Any
from urllib.parse import urljoin

from ..normalizer import (
    COMUNAS_RM_COORDS,
    extract_gastos_comunes_from_text,
    normalize_comuna,
    parse_m2_attribute,
    parse_price_text,
    strip_accents_lower,
)
from .base import BaseConnector, RawListing

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _slug(comuna: str) -> str:
    return strip_accents_lower(comuna).replace(" ", "-")


class HoumConnector(BaseConnector):
    fuente_id = "houm"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str, str | None]]:
        caminos = self.perfil.get("caminos", {})
        comunas_prio = self.perfil.get("comunas_prioritarias", [])
        urls: list[tuple[str, str, str | None]] = []

        # URLs generales RM (casas + departamentos páginas 1-2)
        if caminos.get("casa", {}).get("activo", True):
            urls.append(("casa", "https://houm.com/cl/arriendo-casa-region-metropolitana", None))
        if caminos.get("departamento", {}).get("activo", True):
            urls.append(("departamento", "https://houm.com/cl/arriendo-departamentos-region-metropolitana", None))
            urls.append(("departamento", "https://houm.com/cl/arriendo-departamentos-region-metropolitana?page=2", None))

        # URLs específicas por cada comuna prioritaria (patrón verificado: /arriendo-departamentos-region-metropolitana/<slug>)
        for comuna in comunas_prio:
            sl = _slug(comuna)
            if caminos.get("departamento", {}).get("activo", True):
                urls.append((
                    "departamento",
                    f"https://houm.com/cl/arriendo-departamentos-region-metropolitana/{sl}",
                    comuna,
                ))
            if caminos.get("casa", {}).get("activo", True):
                urls.append((
                    "casa",
                    f"https://houm.com/cl/arriendo-casa-region-metropolitana/{sl}",
                    comuna,
                ))

        return urls

    def fetch(self) -> list[RawListing]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return []

        seen: dict[str, RawListing] = {}
        urls = self._build_urls()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                locale="es-CL",
                timezone_id="America/Santiago",
                viewport={"width": 1366, "height": 900},
                user_agent=USER_AGENT,
            )
            page = context.new_page()
            try:
                for idx, (tipo, url, comuna_hint) in enumerate(urls):
                    if idx > 0:
                        time.sleep(0.5)
                    try:
                        resp = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        if resp and resp.status == 404:
                            continue
                        page.wait_for_timeout(3000)

                        cards = page.eval_on_selector_all(
                            "a[href*='/arriendo-']",
                            """els => {
                                const seenHref = new Set();
                                const out = [];
                                for (const e of els) {
                                    const href = e.getAttribute('href') || '';
                                    const txt = (e.innerText || '').replace(/\\n+/g, ' | ').trim();
                                    if (!href || seenHref.has(href)) continue;
                                    if (!/\\/\\d+$/.test(href.split('?')[0])) continue;
                                    if (!txt.includes('$') && !txt.includes('UF')) continue;
                                    seenHref.add(href);
                                    const img = e.querySelector('img');
                                    out.push({
                                        href,
                                        text: txt,
                                        img: img ? (img.getAttribute('src') || img.getAttribute('data-src') || '') : ''
                                    });
                                }
                                return out;
                            }""",
                        )

                        for card in cards:
                            item = self._parse_card(card, tipo, comuna_hint)
                            if item and item.external_id not in seen:
                                seen[item.external_id] = item
                    except Exception:
                        continue
            finally:
                browser.close()

        return list(seen.values())

    def _parse_card(self, card: dict[str, Any], tipo_default: str, comuna_hint: str | None) -> RawListing | None:
        href = (card.get("href") or "").strip()
        txt = (card.get("text") or "").strip()
        if not href or not txt:
            return None

        full_url = urljoin("https://houm.com", href)
        m_id = re.search(r"/(\d+)(?:\?|$)", full_url)
        ext_id = f"houm-{m_id.group(1)}" if m_id else f"houm-{hashlib.sha1(full_url.encode('utf-8')).hexdigest()[:14]}"

        low = strip_accents_lower(txt)
        tipo = tipo_default
        if "arriendo-casa" in strip_accents_lower(href) or "| casa |" in low:
            tipo = "casa"
        elif "arriendo-departamento" in strip_accents_lower(href) or "| departamento |" in low:
            tipo = "departamento"

        # Precio principal (primer monto antes de '/ mes' o primer $ / UF)
        # Ej: "Anterior | Siguiente | $670.000 | / | mes | $90.000 Gastos comunes aprox. | 40 m² | 1 | 1 | Departamento | Ñuñoa, Región Metropolitana"
        segments = [s.strip() for s in txt.split(" | ") if s.strip() and s.strip() not in ("Anterior", "Siguiente", "/", "mes")]

        price_txt = ""
        monto = None
        moneda = None
        gc = None

        for seg in segments:
            sl = strip_accents_lower(seg)
            if "gastos comunes" in sl or "gasto comun" in sl:
                gc = extract_gastos_comunes_from_text(seg)
                if gc is None:
                    gc_m, gc_mon = parse_price_text(seg)
                    if gc_m is not None and gc_mon == "CLP":
                        gc = int(round(gc_m))
            elif monto is None and ("$" in seg or "uf" in sl):
                price_txt = seg
                monto, moneda = parse_price_text(seg)

        # Superficie, dormitorios y baños:
        # En Houm vienen en orden tras la superficie: "100 m² | 4 | 1 | Casa | Ñuñoa, Región Metropolitana"
        m2_utiles = None
        dorms = None
        banos = None
        comuna = None

        for idx, seg in enumerate(segments):
            if m2_utiles is None and re.search(r"\d+(?:[.,]\d+)?\s*m[2²]", seg, re.IGNORECASE):
                m2_utiles = parse_m2_attribute(seg)
                # Los dos segmentos enteros siguientes suelen ser dormitorios y baños
                if idx + 1 < len(segments) and segments[idx + 1].isdigit():
                    dorms = int(segments[idx + 1])
                if idx + 2 < len(segments) and segments[idx + 2].isdigit():
                    banos = int(segments[idx + 2])
            if "metropolitana" in strip_accents_lower(seg):
                comuna = normalize_comuna(seg)

        if not comuna:
            comuna = normalize_comuna(txt) or comuna_hint
        if comuna and comuna not in COMUNAS_RM_COORDS:
            return None

        titulo = f"{tipo.capitalize()} en arriendo — {comuna or 'RM'} (Houm)"
        if dorms is not None:
            titulo = f"{tipo.capitalize()} {dorms}D en arriendo — {comuna or 'RM'} (Houm)"

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=full_url,
            titulo=titulo,
            tipo_propiedad=tipo,
            comuna=comuna,
            precio_texto=price_txt,
            precio_monto=monto,
            moneda=moneda,
            gastos_comunes_clp=gc,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            imagen_url=card.get("img") or None,
            publicador="Houm",
            descripcion_corta=txt[:240],
        )
