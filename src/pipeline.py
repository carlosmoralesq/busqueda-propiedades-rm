"""Orquestador del flujo recurrente (Pista B): UF -> conectores -> normalización -> SQLite -> salidas."""

from __future__ import annotations

from typing import Any

from .availability_checker import verify_active_properties_availability
from .config_loader import DB_PATH, ensure_directories, load_censo, load_perfil
from .connectors.base import BaseConnector, RawListing
from .connectors.inbox_connector import InboxConnector
from .currency import convert_to_clp, get_uf_value
from .dashboard_generator import generate_dashboard_html
from .db import PropertyDB
from .deduplicator import compute_fingerprint, should_group_duplicates
from .detail_enricher import enrich_pending_details
from .exporter import export_csv, export_excel
from .filter_engine import evaluate_property
from .link_builder import build_assisted_links
from .normalizer import (
    build_google_maps_url,
    normalize_comuna,
    normalize_property_type,
    parse_price_text,
    resolve_comuna_with_title,
)
from .sheets_sync import pull_states_from_sheets, push_active_properties_to_sheets


def get_registered_connectors(
    perfil: dict[str, Any],
    censo: dict[str, Any],
    offline: bool = False,
    only_sources: list[str] | None = None,
) -> list[BaseConnector]:
    """Construye la lista de conectores activos (automáticos + bandeja asistida)."""
    connectors: list[BaseConnector] = []

    if not offline:
        try:
            from .connectors.registry import build_auto_connectors

            auto_list = build_auto_connectors(perfil, censo)
            if only_sources:
                allowed = {s.strip() for s in only_sources if s.strip()}
                auto_list = [c for c in auto_list if c.fuente_id in allowed]
            connectors.extend(auto_list)
        except ImportError:
            pass

    if not only_sources or "inbox_manual" in only_sources:
        connectors.append(InboxConnector(perfil))
    return connectors


def normalize_and_evaluate(raw: RawListing, uf_clp: float, perfil: dict[str, Any]) -> dict[str, Any]:
    """Convierte un RawListing en registro listo para SQLite con CLP, Maps y evaluación null-safe."""
    monto = raw.precio_monto
    moneda = raw.moneda
    if monto is None and raw.precio_texto:
        monto, moneda = parse_price_text(raw.precio_texto)
    moneda = (moneda or "CLP").upper()
    precio_clp = convert_to_clp(monto, moneda, uf_clp)

    comuna_norm, _ = resolve_comuna_with_title(raw.comuna or raw.direccion_referencial, raw.titulo)
    if not comuna_norm:
        comuna_norm = normalize_comuna(raw.titulo)
    tipo_norm = raw.tipo_propiedad
    if tipo_norm not in ("casa", "departamento"):
        tipo_norm = normalize_property_type(f"{raw.tipo_propiedad} {raw.titulo}")

    gmaps_url, precision = build_google_maps_url(
        lat=raw.lat,
        lon=raw.lon,
        direccion=raw.direccion_referencial,
        barrio=raw.barrio_sector,
        comuna=comuna_norm,
    )

    prop_dict: dict[str, Any] = {
        "fuente_id": raw.fuente_id,
        "external_id": raw.external_id,
        "url": raw.url,
        "titulo": raw.titulo.strip(),
        "tipo_propiedad": tipo_norm,
        "comuna": comuna_norm,
        "barrio_sector": raw.barrio_sector,
        "direccion_referencial": raw.direccion_referencial,
        "lat": raw.lat,
        "lon": raw.lon,
        "ubicacion_precision": precision,
        "google_maps_url": gmaps_url,
        "moneda_original": moneda,
        "precio_original": monto,
        "precio_clp": precio_clp,
        "gastos_comunes_clp": raw.gastos_comunes_clp,
        "dormitorios": raw.dormitorios,
        "banos": raw.banos,
        "m2_utiles": raw.m2_utiles,
        "m2_totales": raw.m2_totales,
        "estacionamientos": raw.estacionamientos,
        "bodega": raw.bodega,
        "imagen_url": raw.imagen_url,
        "publicador": raw.publicador,
        "descripcion_corta": raw.descripcion_corta,
        "fecha_publicacion": raw.fecha_publicacion,
    }

    ev = evaluate_property(prop_dict, perfil)
    prop_dict.update(
        {
            "costo_total_estimado_clp": ev.costo_total_estimado_clp,
            "es_gasto_comun_estimado": ev.es_gasto_comun_estimado,
            "cumple_perfil": ev.incluida,
            "cumple_precio": ev.cumple_precio,
            "es_comuna_prioritaria": ev.es_comuna_prioritaria,
            "prioridad_orden": ev.prioridad_orden,
            "datos_faltantes": ev.datos_faltantes,
            "motivos_descarte": ev.motivos_descarte,
            "fingerprint_dedup": compute_fingerprint(prop_dict) if should_group_duplicates(prop_dict) else None,
        }
    )
    return prop_dict


def rebuild_outputs(db: PropertyDB, perfil: dict[str, Any], censo: dict[str, Any]) -> dict[str, str]:
    """Regenera dashboard.html, propiedades.xlsx y propiedades.csv desde SQLite."""
    props = db.get_properties(only_active=True)
    fuentes = db.get_fuentes()
    hist = db.get_price_history()
    email_hist = db.get_email_history(limit=30)
    ultima = db.get_latest_run()
    ultima_id = ultima.get("id") if ultima else None

    assisted = build_assisted_links(perfil, censo)
    dash_path = generate_dashboard_html(props, fuentes, assisted, ultima, perfil, email_history=email_hist)
    xlsx_path = export_excel(props, hist, ultima_corrida_id=ultima_id)
    csv_path = export_csv(props)
    return {
        "dashboard": str(dash_path),
        "excel": str(xlsx_path),
        "csv": str(csv_path),
    }


def run_pipeline(
    offline: bool = False,
    db_path=DB_PATH,
    only_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Ejecuta el ciclo completo de actualización de forma idempotente."""
    ensure_directories()
    perfil = load_perfil()
    censo = load_censo()

    with PropertyDB(db_path) as db:
        db.sync_fuentes(censo.get("fuentes", []))
        uf_val, uf_src = get_uf_value(
            db,
            fallback_clp=float(perfil.get("uf_fallback_clp", 38500)),
            allow_network=not offline,
        )
        corrida_id = db.start_run(uf_val, uf_src)

        connectors = get_registered_connectors(perfil, censo, offline=offline, only_sources=only_sources)
        total_proc = 0
        nuevas = 0
        cambios = 0
        bajas = 0
        errores: list[str] = []

        for conn in connectors:
            try:
                raw_items = conn.fetch()
                for raw in raw_items:
                    rec = normalize_and_evaluate(raw, uf_val, perfil)
                    evento, _ = db.upsert_property(rec, corrida_id)
                    total_proc += 1
                    if evento == "nueva":
                        nuevas += 1
                    elif evento == "cambio_precio":
                        cambios += 1

                if conn.es_automatico:
                    db.update_fuente_run_status(conn.fuente_id, len(raw_items))
                    if len(raw_items) > 0:
                        bajas += db.mark_missing_for_source(conn.fuente_id, corrida_id)
            except Exception as exc:
                msg = f"{conn.fuente_id}: {type(exc).__name__} - {exc}"
                errores.append(msg)
                if conn.es_automatico:
                    db.update_fuente_run_status(conn.fuente_id, 0, error=str(exc)[:200])

        enrichment_stats = {"evaluadas": 0, "gc_encontrados": 0, "fechas_encontradas": 0, "coords_encontradas": 0}
        avail_stats = {"verificadas": 0, "despublicadas": 0}
        sheets_stats: dict[str, Any] = {"pull": None, "push": None}

        if not offline:
            try:
                enrichment_stats = enrich_pending_details(db, perfil, max_items=220)
            except Exception as exc:
                errores.append(f"detail_enricher: {type(exc).__name__} - {exc}")

            try:
                avail_stats = verify_active_properties_availability(db, hours_stale=20, max_items=90)
                bajas += avail_stats.get("despublicadas", 0)
            except Exception as exc:
                errores.append(f"availability_checker: {type(exc).__name__} - {exc}")

            try:
                sheets_stats["pull"] = pull_states_from_sheets(db)
            except Exception as exc:
                errores.append(f"sheets_pull: {type(exc).__name__} - {exc}")

        db.finish_run(corrida_id, total_proc, nuevas, cambios, bajas, errores)
        outputs = rebuild_outputs(db, perfil, censo)

        if not offline:
            try:
                active_props = db.get_properties(only_active=True, only_matching=True)
                sheets_stats["push"] = push_active_properties_to_sheets(active_props)
            except Exception as exc:
                errores.append(f"sheets_push: {type(exc).__name__} - {exc}")

    return {
        "corrida_id": corrida_id,
        "uf_usada": uf_val,
        "uf_origen": uf_src,
        "total_procesadas": total_proc,
        "nuevas": nuevas,
        "cambios_precio": cambios,
        "bajas": bajas,
        "enriquecimiento": enrichment_stats,
        "vigencia": avail_stats,
        "sheets": sheets_stats,
        "errores": errores,
        "outputs": outputs,
    }
