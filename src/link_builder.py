"""Generador de enlaces pre-filtrados (1-clic) para fuentes asistidas y descubrimiento."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from .normalizer import strip_accents_lower


def _slug_comuna(comuna: str) -> str:
    return strip_accents_lower(comuna).replace(" ", "-")


def build_assisted_links(perfil: dict[str, Any], censo: dict[str, Any]) -> dict[str, Any]:
    """
    Genera enlaces directos ya pre-filtrados por camino (Casas máx. 1.3M y Deptos máx. 1.1M,
    3+ dormitorios) para las comunas prioritarias en los portales principales, más accesos a
    corredoras boutique/Instagram y semillas de descubrimiento.
    """
    caminos = perfil.get("caminos", {})
    casa_max = int(caminos.get("casa", {}).get("arriendo_max_clp", 1300000))
    depto_max = int(caminos.get("departamento", {}).get("arriendo_max_clp", 1100000))
    dorms_min = int(perfil.get("caracteristicas", {}).get("dormitorios_min", 3))
    comunas_prio = perfil.get("comunas_prioritarias", [])

    por_comuna: list[dict[str, Any]] = []
    for comuna in comunas_prio:
        slug = _slug_comuna(comuna)
        por_comuna.append(
            {
                "comuna": comuna,
                "enlaces_casa": [
                    {
                        "portal": "Portal Inmobiliario",
                        "url": f"https://www.portalinmobiliario.com/arriendo/casa/propiedades-usadas/{dorms_min}-dormitorios/{slug}-metropolitana/_PriceRange_0CLP-{casa_max}CLP",
                    },
                    {
                        "portal": "TOCTOC",
                        "url": f"https://www.toctoc.com/arriendo/casa/metropolitana/{slug}?dormitoriosDesde={dorms_min}&precioHasta={casa_max}&moneda=1",
                    },
                    {
                        "portal": "Chilepropiedades",
                        "url": f"https://chilepropiedades.cl/propiedades/arriendo/casa/{slug}/0",
                    },
                    {
                        "portal": "Houm",
                        "url": f"https://houm.com/cl/arriendo-casas-{slug}",
                    },
                    {
                        "portal": "Yapo",
                        "url": f"https://www.yapo.cl/region-metropolitana/arrendar?q={quote_plus(f'casa {comuna} {dorms_min} dormitorios')}",
                    },
                ],
                "enlaces_depto": [
                    {
                        "portal": "Portal Inmobiliario",
                        "url": f"https://www.portalinmobiliario.com/arriendo/departamento/propiedades-usadas/{dorms_min}-dormitorios/{slug}-metropolitana/_PriceRange_0CLP-{depto_max}CLP",
                    },
                    {
                        "portal": "TOCTOC",
                        "url": f"https://www.toctoc.com/arriendo/departamento/metropolitana/{slug}?dormitoriosDesde={dorms_min}&precioHasta={depto_max}&moneda=1",
                    },
                    {
                        "portal": "Chilepropiedades",
                        "url": f"https://chilepropiedades.cl/propiedades/arriendo/departamento/{slug}/0",
                    },
                    {
                        "portal": "Houm",
                        "url": f"https://houm.com/cl/arriendo-departamentos-{slug}",
                    },
                    {
                        "portal": "Assetplan",
                        "url": f"https://www.assetplan.cl/arriendo/departamento/{slug}",
                    },
                ],
            }
        )

    boutique_y_redes = []
    corredoras_web = []
    for f in censo.get("fuentes", []):
        if f.get("estado_censo") == "descartada":
            continue
        ig = f.get("instagram")
        ig_url = f"https://www.instagram.com/{ig.lstrip('@')}/" if ig else None
        item = {
            "id": f["id"],
            "nombre": f["nombre"],
            "categoria": f["categoria"],
            "estado_censo": f.get("estado_censo"),
            "metodo": f.get("metodo_extraccion"),
            "url": f.get("url_arriendo_rm") or f.get("url_base"),
            "instagram": ig,
            "instagram_url": ig_url,
            "cobertura": f.get("cobertura", ""),
        }
        if f["categoria"] == "boutique_influencer":
            boutique_y_redes.append(item)
        elif f["categoria"] == "corredora_tradicional":
            corredoras_web.append(item)

    desc = censo.get("descubrimiento", {})
    consultas_google = [
        {"consulta": q, "url": f"https://www.google.com/search?q={quote_plus(q)}"}
        for q in desc.get("consultas_busqueda_web", [])
    ]
    hashtags_ig = [
        {
            "tag": tag,
            "url": f"https://www.instagram.com/explore/tags/{tag.lstrip('#').lower()}/",
        }
        for tag in desc.get("hashtags_instagram", [])
    ]

    return {
        "por_comuna": por_comuna,
        "boutique_y_redes": boutique_y_redes,
        "corredoras_web": corredoras_web,
        "directorios_gremiales": desc.get("directorios_gremiales", []),
        "consultas_google": consultas_google,
        "hashtags_ig": hashtags_ig,
    }
