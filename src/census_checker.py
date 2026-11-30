"""Diagnóstico técnico real de accesibilidad para cada fuente del censo RM."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .config_loader import CENSO_PATH, DOCS_DIR, load_censo, save_censo

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ANTIBOT_SIGNATURES = (
    "cf-browser-verification",
    "attention required! | cloudflare",
    "just a moment...",
    "challenge-platform",
    "datadome",
    "px-captcha",
    "g-recaptcha",
    "hcaptcha",
    "access denied",
    "verify you are human",
)


def probe_source(fuente: dict[str, Any], timeout: float = 12.0) -> dict[str, Any]:
    """Inspecciona de forma pasiva una fuente del censo y recomienda Nivel A, B o C."""
    url = fuente.get("url_arriendo_rm") or fuente.get("url_base")
    result: dict[str, Any] = {
        "id": fuente["id"],
        "nombre": fuente["nombre"],
        "categoria": fuente["categoria"],
        "url_probada": url,
        "http_status": None,
        "antibot_detectado": False,
        "tiene_next_data": False,
        "tiene_json_ld": False,
        "es_wordpress": False,
        "senales_propiedades": 0,
        "metodo_recomendado": "asistido",
        "detalle": "",
    }

    if not url:
        result["detalle"] = "Sin URL configurada"
        return result

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "es-CL,es;q=0.9",
    }

    try:
        with httpx.Client(timeout=timeout, follow_redirects=True, verify=True) as client:
            resp = client.get(url, headers=headers)
            result["http_status"] = resp.status_code
            html = resp.text or ""
            html_lower = html.lower()

            if resp.status_code in (401, 403, 429, 503):
                result["antibot_detectado"] = True
                result["metodo_recomendado"] = "asistido"
                result["detalle"] = f"HTTP {resp.status_code} (protección o acceso restringido -> usar flujo asistido)"
                return result

            if resp.status_code >= 400:
                result["metodo_recomendado"] = "asistido"
                result["detalle"] = f"HTTP {resp.status_code} en URL de arriendo (revisar ruta o usar flujo asistido)"
                return result

            if any(sig in html_lower for sig in ANTIBOT_SIGNATURES):
                result["antibot_detectado"] = True
                result["metodo_recomendado"] = "asistido"
                result["detalle"] = "Detectado desafío anti-bot/CAPTCHA -> usar flujo asistido"
                return result

            soup = BeautifulSoup(html, "lxml")
            next_data = soup.find("script", id="__NEXT_DATA__")
            json_ld = soup.find_all("script", type="application/ld+json")
            is_wp = ("wp-content" in html_lower) or ("wp-json" in html_lower)

            result["tiene_next_data"] = next_data is not None
            result["tiene_json_ld"] = len(json_ld) > 0
            result["es_wordpress"] = is_wp

            text_sample = soup.get_text(" ", strip=True).lower()
            senales = sum(
                1
                for kw in ("arriendo", "dormitorio", "dorm", "baño", "m²", "m2", "uf", "providencia", "ñuñoa", "las condes")
                if kw in text_sample
            )
            result["senales_propiedades"] = senales

            # Clasificación pragmática
            if next_data is not None and senales >= 3:
                result["metodo_recomendado"] = "auto_json_hidr"
                result["detalle"] = "Nivel B: HTML accesible con __NEXT_DATA__ y datos de propiedades"
            elif senales >= 4 and len(html) > 8000:
                result["metodo_recomendado"] = "auto_http"
                extra = " (WordPress)" if is_wp else ""
                extra += " + JSON-LD" if json_ld else ""
                result["detalle"] = f"Nivel A: HTML limpio accesible con señales de avisos{extra}"
            elif len(html) < 5000 or senales <= 2:
                result["metodo_recomendado"] = "asistido"
                result["detalle"] = "Nivel C: SPA JS sin SSR completo o sin avisos en HTML inicial -> flujo asistido"
            else:
                result["metodo_recomendado"] = "auto_http"
                result["detalle"] = "Nivel A: Accesible por HTTP (requiere validar selectores)"

    except httpx.TimeoutException:
        result["detalle"] = "Timeout al conectar (>12s) -> flujo asistido"
    except Exception as exc:
        result["detalle"] = f"Error de conexión ({type(exc).__name__}): {str(exc)[:80]}"

    return result


def run_census_check(update_yaml: bool = True) -> list[dict[str, Any]]:
    """Ejecuta el diagnóstico sobre todo el censo y genera docs/censo_diagnostico.md."""
    censo = load_censo(CENSO_PATH)
    fuentes = censo.get("fuentes", [])
    resultados: list[dict[str, Any]] = []

    for f in fuentes:
        r = probe_source(f)
        resultados.append(r)
        if update_yaml:
            f["metodo_extraccion"] = r["metodo_recomendado"]

    if update_yaml:
        save_censo(censo, CENSO_PATH)

    _write_diagnostic_markdown(resultados)
    return resultados


def _write_diagnostic_markdown(resultados: list[dict[str, Any]]) -> None:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = DOCS_DIR / "censo_diagnostico.md"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    auto_a = [r for r in resultados if r["metodo_recomendado"] == "auto_http"]
    auto_b = [r for r in resultados if r["metodo_recomendado"] == "auto_json_hidr"]
    asist = [r for r in resultados if r["metodo_recomendado"] == "asistido"]

    lines = [
        "# Diagnóstico Técnico del Censo de Fuentes RM",
        "",
        f"- **Fecha de diagnóstico:** {now}",
        f"- **Total fuentes evaluadas:** {len(resultados)}",
        f"- **Nivel A (`auto_http`):** {len(auto_a)}",
        f"- **Nivel B (`auto_json_hidr`):** {len(auto_b)}",
        f"- **Nivel C (`asistido`):** {len(asist)}",
        "",
        "## Resumen por Fuente",
        "",
        "| ID | Fuente | Categoría | HTTP | Recomendación | Diagnóstico |",
        "|---|---|---|---:|---|---|",
    ]
    for r in resultados:
        status = str(r["http_status"]) if r["http_status"] else "ERR"
        detalle = re.sub(r"\|", "-", r["detalle"])
        lines.append(
            f"| `{r['id']}` | {r['nombre']} | {r['categoria']} | {status} | **`{r['metodo_recomendado']}`** | {detalle} |"
        )

    lines.extend(
        [
            "",
            "## Criterio de Clasificación",
            "- **`auto_http` (Nivel A):** HTML accesible directamente sin desafíos anti-bot y con contenido de propiedades visible.",
            "- **`auto_json_hidr` (Nivel B):** Web moderna que entrega datos hidratados (`__NEXT_DATA__` / JSON-LD) sin bloqueo.",
            "- **`asistido` (Nivel C):** Protección anti-bot, requerimiento de sesión (ej. Instagram), SPA vacía sin SSR o error HTTP. Se trabaja mediante accesos directos pre-filtrados y la bandeja `data/inbox/`.",
        ]
    )

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
