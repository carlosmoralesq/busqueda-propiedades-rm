"""Motor de evaluación dual (Casa vs. Depto) con regla null-safe y priorización de comunas."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .normalizer import normalize_comuna, strip_accents_lower

# Frases legítimas que NO deben disparar exclusiones de pieza/comercial
_SAFE_TITLE_PHRASES_RE = re.compile(
    r"\b("
    r"pieza\s+de\s+servicio|pieza\s+y\s+bano\s+de\s+servicio|pieza\s+principal|"
    r"centro\s+comercial|sector\s+comercial|zona\s+comercial|plaza\s+comercial|"
    r"barrio\s+comercial|eje\s+comercial|polo\s+comercial"
    r")\b",
    re.IGNORECASE,
)

# Detecta menciones explícitas de dormitorios en el título (ej. "1 Dorm", "2D/1B", "2 dormitorios")
_TITLE_DORMS_RE = re.compile(
    r"(?:\b(\d+)\s*(?:dormitorios?|dorms?\.?)\b|\b(\d+)\s*d\s*(?:[+\/\s-]*\d+\s*b)\b)",
    re.IGNORECASE,
)


def extract_explicit_dorms_from_title(titulo: str | None) -> int | None:
    """
    Extrae el máximo número de dormitorios declarado explícitamente en el título.
    Devuelve None si el título no menciona dormitorios o si menciona '+ servicio'.
    """
    if not titulo:
        return None
    t = strip_accents_lower(titulo)
    # Si menciona servicio adicional (+ serv / + pieza de servicio), no contradecir la ficha
    if re.search(r"(\+|mas)\s*(pieza\s+de\s+)?serv", t):
        return None
    nums: list[int] = []
    for m in _TITLE_DORMS_RE.finditer(t):
        raw = m.group(1) or m.group(2)
        if raw and raw.isdigit():
            val = int(raw)
            if 1 <= val <= 15:
                nums.append(val)
    return max(nums) if nums else None


@dataclass
class EvaluationResult:
    incluida: bool
    cumple_precio: bool
    es_comuna_prioritaria: bool
    prioridad_orden: int
    camino: str
    tope_arriendo_clp: int
    costo_total_estimado_clp: int | None
    es_gasto_comun_estimado: bool
    gasto_comun_referencia_usado_clp: int | None
    datos_faltantes: list[str] = field(default_factory=list)
    motivos_descarte: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)


def evaluate_property(prop: dict[str, Any], perfil: dict[str, Any]) -> EvaluationResult:
    """
    Evalúa una propiedad normalizada contra perfil_busqueda.yaml.

    Reglas clave del usuario:
      1. Dos caminos separados:
         - casa: máx. $1.300.000 CLP
         - departamento: máx. $1.100.000 CLP (con GC referencial de $200.000 si no viene informado)
      2. Único parámetro intransable: PRECIO.
      3. Dormitorios >= 3, m² útiles >= 75, estacionamiento y bodega:
         - Si el dato está presente y NO cumple -> se excluye o alerta según la regla.
         - Si el dato NO está informado (None) -> SE INCLUYE IGUAL y se registra en `datos_faltantes`.
      4. Comunas prioritarias aparecen primero; otras comunas RM NO se descartan.
    """
    caminos = perfil.get("caminos", {})
    caract = perfil.get("caracteristicas", {})
    incluir_si_falta = bool(caract.get("incluir_si_falta_dato", True))

    tipo = (prop.get("tipo_propiedad") or "desconocido").lower()
    if tipo == "casa":
        cfg_camino = caminos.get("casa", {})
        min_arriendo = int(cfg_camino.get("arriendo_min_clp", 300000))
        tope_arriendo = int(cfg_camino.get("arriendo_max_clp", 1300000))
        gc_ref = int(cfg_camino.get("gasto_comun_referencial_clp", 0))
    elif tipo == "departamento":
        cfg_camino = caminos.get("departamento", {})
        min_arriendo = int(cfg_camino.get("arriendo_min_clp", 250000))
        tope_arriendo = int(cfg_camino.get("arriendo_max_clp", 1100000))
        gc_ref = int(cfg_camino.get("gasto_comun_referencial_clp", 200000))
    else:
        min_arriendo = int(perfil.get("precio_min_tipo_desconocido_clp", 250000))
        tope_arriendo = int(perfil.get("precio_max_tipo_desconocido_clp", 1300000))
        gc_ref = 0

    precio_clp = prop.get("precio_clp")
    gc_real = prop.get("gastos_comunes_clp")

    # Cálculo de gasto total referencial (siempre en CLP)
    es_gc_estimado = False
    gc_usado: int | None = None
    costo_total: int | None = None

    if precio_clp is not None:
        if gc_real is not None and gc_real >= 0:
            gc_usado = int(gc_real)
            costo_total = int(precio_clp) + gc_usado
        elif gc_ref > 0:
            gc_usado = gc_ref
            es_gc_estimado = True
            costo_total = int(precio_clp) + gc_ref
        else:
            costo_total = int(precio_clp)

    datos_faltantes: list[str] = []
    motivos_descarte: list[str] = []
    alertas: list[str] = []

    # 1. Exclusiones evidentes por título (palabras + patrones regex con protección de falsos positivos)
    titulo_norm = strip_accents_lower(prop.get("titulo") or "")
    titulo_limpio = _SAFE_TITLE_PHRASES_RE.sub(" ", titulo_norm)
    excluido_titulo = False
    for palabra in perfil.get("palabras_excluir_titulo", []):
        p_norm = strip_accents_lower(palabra)
        if p_norm and p_norm in titulo_limpio:
            motivos_descarte.append(f"Título excluido ({palabra})")
            excluido_titulo = True
            break
    if not excluido_titulo:
        for patron in perfil.get("patrones_excluir_titulo", []):
            try:
                m_pat = re.search(patron, titulo_limpio, re.IGNORECASE)
            except re.error:
                continue
            if m_pat:
                motivos_descarte.append(f"Título excluido ({m_pat.group(0).strip()})")
                break

    # 2. Precio (ÚNICO PARÁMETRO INTRANSABLE: entre mínimo realista y tope por camino)
    cumple_precio = True
    if precio_clp is None or precio_clp <= 0:
        cumple_precio = False
        datos_faltantes.append("precio")
        motivos_descarte.append("Sin precio informado")
    elif min_arriendo > 0 and precio_clp < min_arriendo:
        cumple_precio = False
        motivos_descarte.append(
            f"Precio ${precio_clp:,} bajo mínimo realista de {tipo} (${min_arriendo:,})".replace(",", ".")
        )
    elif precio_clp > tope_arriendo:
        cumple_precio = False
        motivos_descarte.append(
            f"Precio ${precio_clp:,} supera tope de {tipo} (${tope_arriendo:,})".replace(",", ".")
        )

    # 3. Dormitorios (>= 3; si falta, incluir igual; validar contradicción explícita en título)
    dorms_min = caract.get("dormitorios_min", 3)
    dorms = prop.get("dormitorios")
    dorms_titulo = extract_explicit_dorms_from_title(prop.get("titulo"))
    if dorms_min is not None and dorms_titulo is not None and dorms_titulo < int(dorms_min):
        motivos_descarte.append(f"Título indica {dorms_titulo} dorm. (mínimo {dorms_min})")
    elif dorms is None:
        datos_faltantes.append("dormitorios")
        if not incluir_si_falta:
            motivos_descarte.append("Sin dato de dormitorios")
    elif dorms_min is not None and dorms < int(dorms_min):
        motivos_descarte.append(f"Tiene {dorms} dorm. (mínimo {dorms_min})")

    # 4. Superficie útil (>= 75 m²; si falta, incluir igual)
    m2_min = caract.get("m2_utiles_min", 75)
    m2_utiles = prop.get("m2_utiles")
    m2_totales = prop.get("m2_totales")
    m2_eval = m2_utiles if m2_utiles is not None else m2_totales
    if m2_eval is None:
        datos_faltantes.append("m2_utiles")
        if not incluir_si_falta:
            motivos_descarte.append("Sin dato de superficie m²")
    elif m2_min is not None and float(m2_eval) < float(m2_min):
        motivos_descarte.append(f"Superficie {m2_eval:g} m² (mínimo {m2_min} m²)")

    # 5. Estacionamiento (requerido; si falta, incluir igual)
    estac = prop.get("estacionamientos")
    if caract.get("estacionamiento_requerido", True):
        if estac is None:
            datos_faltantes.append("estacionamiento")
        elif estac == 0:
            alertas.append("Aviso indica 0 estacionamientos")
            motivos_descarte.append("Sin estacionamiento")

    # 6. Bodega (requerida; si falta, incluir igual)
    bodega = prop.get("bodega")
    if caract.get("bodega_requerida", True):
        if bodega is None:
            datos_faltantes.append("bodega")
        elif bodega is False or bodega == 0:
            alertas.append("Aviso indica sin bodega")
            motivos_descarte.append("Sin bodega")

    # 7. Priorización de comunas (NO descarta otras comunas de la RM)
    comunas_prio = [normalize_comuna(c) for c in perfil.get("comunas_prioritarias", [])]
    comuna_norm = normalize_comuna(prop.get("comuna"))
    if comuna_norm and comuna_norm in comunas_prio:
        es_prio = True
        prioridad_orden = comunas_prio.index(comuna_norm) + 1
    else:
        es_prio = False
        prioridad_orden = 99
        if perfil.get("descartar_otras_comunas", False) and comuna_norm:
            motivos_descarte.append(f"Comuna fuera de lista ({comuna_norm})")

    incluida = len(motivos_descarte) == 0

    return EvaluationResult(
        incluida=incluida,
        cumple_precio=cumple_precio,
        es_comuna_prioritaria=es_prio,
        prioridad_orden=prioridad_orden,
        camino=tipo,
        tope_arriendo_clp=tope_arriendo,
        costo_total_estimado_clp=costo_total,
        es_gasto_comun_estimado=es_gc_estimado,
        gasto_comun_referencia_usado_clp=gc_usado,
        datos_faltantes=datos_faltantes,
        motivos_descarte=motivos_descarte,
        alertas=alertas,
    )
