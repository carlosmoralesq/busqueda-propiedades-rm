"""Conector automático para Yapo.cl (Región Metropolitana, incluye dueños directos y GC)."""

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


class YapoConnector(BaseConnector):
    fuente_id = "yapo"
    es_automatico = True

    def _build_urls(self) -> list[tuple[str, str, str | None]]:
        caminos = self.perfil.get("caminos", {})
        urls: list[tuple[str, str, str | None]] = []

        # Yapo filtra estrictamente por RM con /bienes-raices-alquiler-{tipo}[.N]/region-metropolitana
        if caminos.get("casa", {}).get("activo", True):
            urls.append(("casa", "https://www.yapo.cl/bienes-raices-alquiler-casas/region-metropolitana", None))
            for pag in (2, 3, 4, 5):
                urls.append(("casa", f"https://www.yapo.cl/bienes-raices-alquiler-casas.{pag}/region-metropolitana", None))

        if caminos.get("departamento", {}).get("activo", True):
            urls.append(("departamento", "https://www.yapo.cl/bienes-raices-alquiler-apartamentos/region-metropolitana", None))
            for pag in (2, 3, 4, 5):
                urls.append(("departamento", f"https://www.yapo.cl/bienes-raices-alquiler-apartamentos.{pag}/region-metropolitana", None))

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
                        time.sleep(0.55)
                    try:
                        resp = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                        page.wait_for_timeout(2800)
                        status = resp.status if resp else 0
                        title = (page.title() or "").lower()
                        if status in (403, 429) or any(k in title for k in ("just a moment", "captcha", "access denied")):
                            print(f"[yapo] Bloqueo/verificación detectado en {url} (HTTP {status}); deteniendo sin evadir.")
                            break

                        cards = page.eval_on_selector_all(
                            "a[href*='/bienes-raices-alquiler-']",
                            """els => {
                                const seenHref = new Set();
                                const out = [];
                                for (const e of els) {
                                    const href = e.getAttribute('href') || '';
                                    const txt = (e.innerText || '').replace(/\\n+/g, ' | ').trim();
                                    if (!href || seenHref.has(href)) continue;
                                    if (!/\\/\\d{6,}$/.test(href.split('?')[0])) continue;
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

        full_url = urljoin("https://www.yapo.cl", href)
        m_id = re.search(r"/(\d{6,})(?:\?|$)", full_url)
        ext_id = f"yapo-{m_id.group(1)}" if m_id else f"yapo-{hashlib.sha1(full_url.encode('utf-8')).hexdigest()[:14]}"

        href_low = href.lower()
        tipo = tipo_default
        if "alquiler-casas" in href_low:
            tipo = "casa"
        elif "alquiler-apartamentos" in href_low:
            tipo = "departamento"

        # Filtro estricto RM: si el aviso explícitamente dice otra región de Chile, descartar
        txt_norm = strip_accents_lower(txt)
        if "region metropolitana" not in txt_norm:
            other_regions = (
                "biobio", "nuble", "valparaiso", "coquimbo", "antofagasta", "tarapaca",
                "atacama", "maule", "araucania", "los rios", "los lagos", "aysen",
                "magallanes", "arica", "o'higgins", "ohiggins", "chillan", "concepcion",
            )
            if any(r in txt_norm for r in other_regions):
                return None

        # Ej: "Previous slide | Next slide | RENTA PROPIEDADES | $ 390.000 | + | $ 88.000 Gastos comunes | Región Metropolitana, Santiago | 2 Dormitorios | 1 Baños | 45 m² | Depto..."
        skip_ui = {
            "previous slide", "next slide", "+", "destacado black", "destacado silver",
            "destacado", "oportunidad", "whatsapp", "llamar", "contactar", "ver telefono",
            "ver teléfono", "contactar por whatsapp", "excelente estado", "bajo de precio",
            "bajó de precio", "nuevo", "arriendo", "exclusivo",
        }
        segments = [
            s.strip()
            for s in txt.split(" | ")
            if s.strip()
            and strip_accents_lower(s.strip()) not in skip_ui
            and not s.strip().lower().startswith("asciende tu anuncio")
            and not re.fullmatch(r"\d{2}:\d{2}:\d{2}", s.strip())
        ]

        price_txt = ""
        monto = None
        moneda = None
        gc = None
        comuna = None
        dorms = None
        banos = None
        m2_utiles = None
        publicador = None
        titulo = ""

        for seg in segments:
            sl = strip_accents_lower(seg)
            if "gastos comunes" in sl or "gasto comun" in sl:
                gc = extract_gastos_comunes_from_text(seg)
                if gc is None:
                    gm, gmon = parse_price_text(seg)
                    if gm is not None and gmon == "CLP":
                        gc = int(round(gm))
            elif monto is None and ("$" in seg or "uf" in sl):
                price_txt = seg
                monto, moneda = parse_price_text(seg)
            elif "region metropolitana" in sl:
                comuna = normalize_comuna(seg)
            elif re.search(r"(\d+)\s*dormitorio", sl):
                dorms = int(re.search(r"(\d+)\s*dormitorio", sl).group(1))
            elif re.search(r"(\d+)\s*bano", sl):
                banos = int(re.search(r"(\d+)\s*bano", sl).group(1))
            elif re.search(r"\d+(?:[.,]\d+)?\s*m[2²]", sl):
                m2_utiles = parse_m2_attribute(seg)
            elif monto is None and not publicador and len(seg) <= 45:
                publicador = seg
            elif monto is not None and not titulo and len(seg) >= 10:
                titulo = seg

        if not comuna:
            comuna = normalize_comuna(txt) or comuna_hint
        if not comuna or comuna not in COMUNAS_RM_COORDS:
            return None

        if not titulo:
            # Extraer título legible desde el slug de la URL
            slug_part = href.strip("/").split("/")[-2].replace("-", " ").capitalize() if len(href.strip("/").split("/")) >= 2 else ""
            titulo = slug_part or f"{tipo.capitalize()} en arriendo — {comuna or 'RM'} (Yapo)"

        low = strip_accents_lower(f"{titulo} {txt}")
        estac = None
        bodega = None
        if "sin estacionamiento" in low:
            estac = 0
        elif "estacionamiento" in low:
            estac = 1
        if "sin bodega" in low:
            bodega = False
        elif "bodega" in low:
            bodega = True

        return RawListing(
            fuente_id=self.fuente_id,
            external_id=ext_id,
            url=full_url,
            titulo=titulo[:140],
            tipo_propiedad=tipo,
            comuna=comuna,
            precio_texto=price_txt,
            precio_monto=monto,
            moneda=moneda,
            gastos_comunes_clp=gc,
            dormitorios=dorms,
            banos=banos,
            m2_utiles=m2_utiles,
            estacionamientos=estac,
            bodega=bodega,
            imagen_url=card.get("img") or None,
            publicador=publicador or "Yapo.cl",
            descripcion_corta=txt[:240],
        )
