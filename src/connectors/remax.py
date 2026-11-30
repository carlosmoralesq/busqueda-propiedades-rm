"""Conector automático para RE/MAX Chile usando Playwright (Chromium headless, $0 costo)."""

from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urljoin

from ..normalizer import (
    COMUNAS_RM_COORDS,
    normalize_comuna,
    parse_m2_attribute,
    parse_price_text,
    strip_accents_lower,
)
from .base import BaseConnector, RawListing

# Provincia 47862 = Provincia de Santiago (Región Metropolitana)
# TransactionTypeUID=260 = Arriendo
# MacroPropertyTypeUIDs: 19367 = Casa, 19365 = Departamento
# Nota: NO anteponer Country=Chile& porque React reinicia el filtro de Provincia.
REMAX_URLS = {
    "casa": (
        "https://www.remax.cl/listings?Province=47862&CountryId=1028"
        "&ProvinceNM=47862-Santiago&ListingClass=-1&TransactionTypeUID=260&MacroPropertyTypeUIDs=19367"
    ),
    "departamento": (
        "https://www.remax.cl/listings?Province=47862&CountryId=1028"
        "&ProvinceNM=47862-Santiago&ListingClass=-1&TransactionTypeUID=260&MacroPropertyTypeUIDs=19365"
    ),
}


class RemaxConnector(BaseConnector):
    fuente_id = "remax"
    es_automatico = True

    def fetch(self) -> list[RawListing]:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            # Si Playwright no está instalado en algún entorno local mínimo, no romper el resto del pipeline
            return []

        caminos = self.perfil.get("caminos", {})
        uf_ref = float(self.perfil.get("uf_fallback_clp", 41500))
        seen: dict[str, RawListing] = {}

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                locale="es-CL",
                viewport={"width": 1366, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
                ),
            )
            page = context.new_page()

            try:
                for tipo, url in REMAX_URLS.items():
                    cfg = caminos.get(tipo, {})
                    if not cfg.get("activo", True):
                        continue
                    tope_clp = int(cfg.get("arriendo_max_clp", 1300000 if tipo == "casa" else 1100000))
                    # Margen de +25% antes de cortar paginación para cubrir variaciones de UF
                    cutoff_clp = int(tope_clp * 1.25)
                    max_pages = 8 if tipo == "casa" else 12
                    self._scrape_category(page, tipo, url, cutoff_clp, uf_ref, max_pages, seen)
            finally:
                browser.close()

        return list(seen.values())

    def _scrape_category(
        self,
        page,
        tipo: str,
        url: str,
        cutoff_clp: int,
        uf_ref: float,
        max_pages: int,
        seen: dict[str, RawListing],
    ) -> None:
        page.goto(url, wait_until="domcontentloaded", timeout=35000)
        try:
            page.wait_for_selector("div.listing-card", timeout=20000)
        except Exception:
            return
        page.wait_for_timeout(1800)

        # Filtrar mínimo de dormitorios (ej. 3+) en la UI para no recorrer páginas llenas de 1D/2D
        dorms_min = self.perfil.get("caracteristicas", {}).get("dormitorios_min")
        if dorms_min:
            try:
                bed_cb = page.locator("[aria-labelledby='bedrooms-label']").first
                if bed_cb.is_visible(timeout=3000):
                    bed_cb.click()
                    page.wait_for_timeout(600)
                    opt_bed = page.locator(
                        f"li[role='option']:has-text('{dorms_min}+'), li[role='option']:has-text('{dorms_min}')"
                    ).first
                    if opt_bed.count():
                        opt_bed.click()
                        page.wait_for_timeout(2200)
            except Exception:
                pass

        # Seleccionar orden "Precio Creciente" para barrer primero todo lo que entra en presupuesto
        try:
            sort_cb = page.locator("[aria-labelledby='sort-selector-label sort-selector']").first
            if sort_cb.is_visible(timeout=4000):
                sort_cb.click()
                page.wait_for_timeout(700)
                asc = page.locator("li[role='option']:has-text('Precio Creciente')").first
                if asc.count():
                    asc.click()
                    page.wait_for_timeout(3000)
        except Exception:
            pass

        for page_num in range(1, max_pages + 1):
            raw_cards = self._extract_cards_from_page(page)
            if not raw_cards:
                break

            page_clp_prices: list[int] = []
            for card in raw_cards:
                item, approx_clp = self._build_listing(card, tipo, uf_ref)
                if approx_clp is not None:
                    page_clp_prices.append(approx_clp)
                if item and item.external_id not in seen:
                    seen[item.external_id] = item

            # Corte temprano: como está ordenado por Precio Creciente, si el menor precio
            # de esta página ya supera el tope con margen, no hace falta seguir paginando
            if page_clp_prices and min(page_clp_prices) > cutoff_clp:
                break

            # Avanzar a la página siguiente en la paginación MUI
            if page_num >= max_pages:
                break
            next_btn = page.locator(
                f"ul.MuiPagination-ul button[aria-label='Go to page {page_num + 1}'], "
                "ul.MuiPagination-ul button[aria-label*='next' i], "
                "ul.MuiPagination-ul button[aria-label*='siguiente' i]"
            ).first
            if not next_btn.count() or next_btn.is_disabled():
                break

            first_before = raw_cards[0].get("testId") if raw_cards else None
            next_btn.click()
            page.wait_for_timeout(2800)
            # Esperar cambio real de contenido
            for _ in range(4):
                first_after = page.eval_on_selector(
                    "div.listing-card", "el => el.getAttribute('data-testid')"
                ) if page.locator("div.listing-card").count() else None
                if first_after and first_after != first_before:
                    break
                page.wait_for_timeout(800)

    def _extract_cards_from_page(self, page) -> list[dict[str, Any]]:
        return page.eval_on_selector_all(
            "div.listing-card",
            """els => els.map(card => {
                const testId = card.getAttribute('data-testid') || '';
                const a = card.querySelector("a[href*='/propiedades/']");
                const img = card.querySelector('img');
                const labels = Array.from(card.querySelectorAll('[aria-label]'))
                    .map(x => x.getAttribute('aria-label') || '')
                    .filter(Boolean);
                const q = sel => {
                    const el = card.querySelector(sel);
                    return el ? (el.innerText || '').trim() : '';
                };
                return {
                    testId,
                    href: a ? a.getAttribute('href') : '',
                    priceText: q('[data-testid="price-text"]'),
                    firstPrice: q('[data-testid="card-first-price"]'),
                    recurrence: q('[data-testid="card-price-recurrence"]'),
                    propType: q('[data-testid="listing-card-property-type"]'),
                    address: q('[data-testid="listing-card-address"]'),
                    status: q('[data-testid="listing-card-status-chips-link"]'),
                    img: img ? (img.getAttribute('src') || img.getAttribute('data-src') || '') : '',
                    labels,
                };
            })""",
        )

    def _build_listing(
        self, card: dict[str, Any], tipo_default: str, uf_ref: float
    ) -> tuple[RawListing | None, int | None]:
        href = (card.get("href") or "").strip()
        if not href:
            return None, None
        full_url = urljoin("https://www.remax.cl", href)

        # Omitir avisos ya arrendados, vendidos o con precio por m² (comerciales)
        status_low = strip_accents_lower(card.get("status") or "")
        recurrence_low = strip_accents_lower(card.get("recurrence") or "")
        if any(st in status_low for st in ("arrendada", "arrendado", "vendida", "vendido", "reservada")):
            return None, None
        if "m2" in recurrence_low or "anual" in recurrence_low:
            return None, None

        # Validar tipo residencial (Casa o Departamento)
        ptype_raw = strip_accents_lower(card.get("propType") or "")
        if "casa" in ptype_raw:
            tipo = "casa"
        elif "departamento" in ptype_raw or "penthouse" in ptype_raw:
            tipo = "departamento"
        elif ptype_raw and any(bad in ptype_raw for bad in ("oficina", "terreno", "local", "bodega", "estacionamiento", "industrial")):
            return None, None
        else:
            tipo = tipo_default

        # Parseo de precio (RE/MAX muestra priceText en CLP o firstPrice en CLP/UF)
        first_p = (card.get("firstPrice") or "").strip()
        price_t = (card.get("priceText") or "").strip()
        price_chosen = first_p or price_t
        monto, moneda = parse_price_text(price_chosen)
        if monto is None and price_t:
            monto, moneda = parse_price_text(price_t)

        # Corrección defensiva: en RE/MAX algunos agentes cargan CLP por error en el campo UF (ej. "850.000 UF")
        if moneda == "UF" and monto is not None and monto > 50000:
            moneda = "CLP"

        approx_clp: int | None = None
        if monto is not None:
            approx_clp = int(round(monto * uf_ref)) if moneda == "UF" else int(round(monto))

        # Atributos desde aria-labels ("Dormitorios: 3", "Baños:: 2", "Sup. Habitable(m2) 98")
        dorms = None
        banos = None
        m2_utiles = None
        m2_totales = None
        estac = None

        for lbl in card.get("labels") or []:
            ll = strip_accents_lower(lbl)
            # Quitar "(m2)" / "m²" antes de extraer el número para no capturar el "2" de m2
            lbl_num_src = re.sub(r"\(?\s*m[2²]\s*\)?", " ", lbl, flags=re.IGNORECASE)
            m_num = re.search(r"(\d+(?:[.,]\d+)?)", lbl_num_src)
            if not m_num:
                continue
            val_str = m_num.group(1)
            if "dormitorio" in ll or "habitacion" in ll:
                dorms = int(float(val_str.replace(",", ".")))
            elif "bano" in ll:
                banos = int(float(val_str.replace(",", ".")))
            elif "habitable" in ll or "util" in ll or "construid" in ll:
                m2_utiles = parse_m2_attribute(val_str)
            elif "terreno" in ll or "total" in ll:
                m2_totales = parse_m2_attribute(val_str)
            elif "estacionamiento" in ll or "parking" in ll:
                estac = int(float(val_str.replace(",", ".")))

        address = (card.get("address") or "").strip() or None
        addr_low = strip_accents_lower(address or "")
        comuna = normalize_comuna(address) or normalize_comuna(href.replace("-", " "))

        # Garantizar que solo entren propiedades de la Región Metropolitana
        es_rm = ("metropolitana" in addr_low) or (comuna in COMUNAS_RM_COORDS)
        if not es_rm:
            return None, approx_clp

        # ID externo desde data-testid ("listing-card-1028050238-42") o URL
        tid = (card.get("testId") or "").replace("listing-card-", "").strip()
        ext_id = f"remax-{tid}" if tid else f"remax-{hashlib.sha1(full_url.encode('utf-8')).hexdigest()[:14]}"

        calle_corta = address.split(",")[0].strip() if address and "," in address else (comuna or "RM")
        titulo = f"{tipo.capitalize()} en arriendo — {calle_corta}"
        if comuna and strip_accents_lower(comuna) not in strip_accents_lower(titulo):
            titulo = f"{titulo}, {comuna}"

        return (
            RawListing(
                fuente_id=self.fuente_id,
                external_id=ext_id,
                url=full_url,
                titulo=titulo[:140],
                tipo_propiedad=tipo,
                comuna=comuna,
                direccion_referencial=address,
                precio_texto=price_chosen,
                precio_monto=monto,
                moneda=moneda,
                dormitorios=dorms,
                banos=banos,
                m2_utiles=m2_utiles,
                m2_totales=m2_totales,
                estacionamientos=estac,
                bodega=None,  # RE/MAX no muestra bodega en la tarjeta -> null-safe la incluye igual
                imagen_url=card.get("img") or None,
                publicador="RE/MAX Chile",
                descripcion_corta=f"RE/MAX · {card.get('status') or 'Disponible'} · {address or ''}"[:240],
            ),
            approx_clp,
        )
