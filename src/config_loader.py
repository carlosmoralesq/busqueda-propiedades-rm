"""Carga y gestión de archivos de configuración YAML (perfil y censo de fuentes)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
DATA_DIR = ROOT_DIR / "data"
INBOX_DIR = DATA_DIR / "inbox"
OUTPUT_DIR = ROOT_DIR / "output"
DOCS_DIR = ROOT_DIR / "docs"

PERFIL_PATH = CONFIG_DIR / "perfil_busqueda.yaml"
CENSO_PATH = CONFIG_DIR / "censo_fuentes.yaml"
DB_PATH = DATA_DIR / "propiedades.db"


def ensure_directories() -> None:
    """Garantiza que existan las carpetas operativas del proyecto."""
    for folder in (CONFIG_DIR, DATA_DIR, INBOX_DIR, OUTPUT_DIR, DOCS_DIR, DATA_DIR / "logs"):
        folder.mkdir(parents=True, exist_ok=True)


def load_perfil(path: Path = PERFIL_PATH) -> dict[str, Any]:
    """Carga el perfil de búsqueda desde YAML."""
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def load_censo(path: Path = CENSO_PATH) -> dict[str, Any]:
    """Carga el censo de fuentes inmobiliarias desde YAML."""
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {"fuentes": [], "descubrimiento": {}}


def save_censo(censo: dict[str, Any], path: Path = CENSO_PATH) -> None:
    """Guarda el censo de fuentes preservando orden y codificación UTF-8."""
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(censo, fh, allow_unicode=True, sort_keys=False, width=110)


def add_source_to_censo(
    source_id: str,
    nombre: str,
    categoria: str,
    url_base: str,
    url_arriendo_rm: str | None = None,
    instagram: str | None = None,
    cobertura: str = "Región Metropolitana",
    notas: str = "",
    prioridad: int = 2,
    estado_censo: str = "candidata",
    path: Path = CENSO_PATH,
) -> dict[str, Any]:
    """Agrega una nueva fuente descubierta al censo (evita duplicar IDs)."""
    censo = load_censo(path)
    fuentes = censo.setdefault("fuentes", [])
    for f in fuentes:
        if f.get("id") == source_id:
            raise ValueError(f"Ya existe una fuente con id '{source_id}' en {path.name}")

    nueva = {
        "id": source_id,
        "nombre": nombre,
        "categoria": categoria,
        "url_base": url_base,
        "url_arriendo_rm": url_arriendo_rm or url_base,
        "instagram": instagram,
        "cobertura": cobertura,
        "estado_censo": estado_censo,
        "metodo_extraccion": "pendiente",
        "prioridad": prioridad,
        "notas": notas,
    }
    fuentes.append(nueva)
    save_censo(censo, path)
    return nueva
