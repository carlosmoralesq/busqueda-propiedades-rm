"""Punto de entrada CLI del sistema de búsqueda de propiedades RM."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Permitir ejecutar como `python src/main.py` desde la raíz del proyecto
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.census_checker import run_census_check
from src.config_loader import DB_PATH, add_source_to_censo, ensure_directories, load_censo, load_perfil
from src.connectors.inbox_connector import (
    append_manual_entry,
    infer_source_id_from_url,
    try_fetch_url_metadata,
)
from src.db import PropertyDB
from src.notifier import send_daily_email_notification
from src.pipeline import rebuild_outputs, run_pipeline
from src.sheets_sync import pull_states_from_sheets, push_active_properties_to_sheets
from src.web.server import serve_dashboard


def cmd_census_check(args: argparse.Namespace) -> None:
    print("Ejecutando diagnóstico técnico del censo de fuentes RM...")
    results = run_census_check(update_yaml=not args.no_update)
    auto_a = sum(1 for r in results if r["metodo_recomendado"] == "auto_http")
    auto_b = sum(1 for r in results if r["metodo_recomendado"] == "auto_json_hidr")
    asist = sum(1 for r in results if r["metodo_recomendado"] == "asistido")
    print(f"Listo: {len(results)} fuentes evaluadas -> Nivel A (auto_http): {auto_a} | Nivel B (auto_json_hidr): {auto_b} | Nivel C (asistido): {asist}")
    print("Reporte detallado generado en: docs/censo_diagnostico.md")


def cmd_add_source(args: argparse.Namespace) -> None:
    nueva = add_source_to_censo(
        source_id=args.id,
        nombre=args.nombre,
        categoria=args.categoria,
        url_base=args.url,
        url_arriendo_rm=args.url_arriendo or args.url,
        instagram=args.instagram,
        cobertura=args.cobertura,
        notas=args.notas,
        estado_censo=args.estado,
    )
    print(f"Fuente agregada al censo como '{nueva['estado_censo']}': {nueva['id']} ({nueva['nombre']})")
    print("Siguiente paso sugerido: ejecuta 'python src/main.py census-check' para diagnosticarla.")


def cmd_discover_guide(_args: argparse.Namespace) -> None:
    censo = load_censo()
    desc = censo.get("descubrimiento", {})
    print("=== GUÍA DE DESCUBRIMIENTO DE NUEVAS FUENTES RM ===\n")
    print("1. Directorios gremiales:")
    for d in desc.get("directorios_gremiales", []):
        print(f"   - {d['nombre']}: {d['url']}")
        print(f"     Uso: {d.get('uso', '')}")
    print("\n2. Hashtags recomendados en Instagram:")
    print("   " + "  ".join(desc.get("hashtags_instagram", [])))
    print("\n3. Consultas de búsqueda sugeridas (Google):")
    for q in desc.get("consultas_busqueda_web", []):
        print(f"   - {q}")
    print("\nPara registrar una fuente nueva encontrada:")
    print('   python src/main.py add-source --id nueva_corredora --nombre "Nombre" --categoria boutique_influencer --url "https://..." --instagram "@cuenta"')


def cmd_add_url(args: argparse.Namespace) -> None:
    meta = {} if args.no_fetch else try_fetch_url_metadata(args.url)
    fuente_id = args.fuente or infer_source_id_from_url(args.url)
    entry = {
        "url": args.url,
        "titulo": args.titulo or meta.get("titulo") or f"Propiedad desde {fuente_id}",
        "fuente": fuente_id,
        "tipo_propiedad": args.tipo or meta.get("tipo_propiedad") or "",
        "comuna": args.comuna or meta.get("comuna") or "",
        "direccion": args.direccion or "",
        "precio": args.precio or meta.get("precio") or "",
        "gastos_comunes": args.gc or "",
        "dormitorios": args.dorms if args.dorms is not None else meta.get("dormitorios", ""),
        "banos": args.banos if args.banos is not None else "",
        "m2_utiles": args.m2 if args.m2 is not None else meta.get("m2_utiles", ""),
        "estacionamientos": args.estac if args.estac is not None else "",
        "bodega": args.bodega or "",
        "lat": args.lat or "",
        "lon": args.lon or "",
        "publicador": args.publicador or "",
        "notas": args.notas or "",
    }
    csv_path = append_manual_entry(entry)
    print(f"Propiedad agregada a la bandeja asistida: {csv_path}")
    print(f"  Título: {entry['titulo']} | Comuna: {entry['comuna'] or '?'} | Precio: {entry['precio'] or '?'}")
    if args.run:
        res = run_pipeline(offline=True)
        print(f"Tablero y Excel actualizados (nuevas: {res['nuevas']}, cambios precio: {res['cambios_precio']}).")


def cmd_run(args: argparse.Namespace) -> None:
    only_list = [s.strip() for s in args.only.split(",") if s.strip()] if getattr(args, "only", None) else None
    print(f"Iniciando flujo recurrente de búsqueda de propiedades RM{f' (solo: {only_list})' if only_list else ''}...")
    res = run_pipeline(offline=args.offline, only_sources=only_list)
    print(f"\n=== RESUMEN CORRIDA #{res['corrida_id']} ===")
    print(f"UF usada          : ${res['uf_usada']:,.0f} CLP ({res['uf_origen']})".replace(",", "."))
    print(f"Procesadas        : {res['total_procesadas']}")
    print(f"Nuevas            : {res['nuevas']}")
    print(f"Cambios de precio : {res['cambios_precio']}")
    print(f"Posibles bajas    : {res['bajas']}")
    enr = res.get("enriquecimiento") or {}
    if enr.get("evaluadas"):
        print(
            f"Fichas verificadas: {enr['evaluadas']} "
            f"(GC reales: {enr['gc_encontrados']}, fechas: {enr['fechas_encontradas']}, coords exactas: {enr['coords_encontradas']})"
        )
    vig = res.get("vigencia") or {}
    if vig.get("verificadas"):
        print(f"Vigencia URLs     : {vig['verificadas']} revisadas ({vig['despublicadas']} despublicadas retiradas)")
    sh = res.get("sheets") or {}
    if (sh.get("push") or {}).get("ok"):
        print(f"Google Sheets     : espejo actualizado ({sh['push']['enviadas']} activas)")
    if res["errores"]:
        print(f"Advertencias ({len(res['errores'])}):")
        for e in res["errores"]:
            print(f"  - {e}")
    print("\nSalidas actualizadas:")
    for k, v in res["outputs"].items():
        print(f"  - {k}: {v}")


def cmd_export(_args: argparse.Namespace) -> None:
    ensure_directories()
    perfil = load_perfil()
    censo = load_censo()
    with PropertyDB(DB_PATH) as db:
        db.sync_fuentes(censo.get("fuentes", []))
        outputs = rebuild_outputs(db, perfil, censo)
    print("Salidas regeneradas:")
    for k, v in outputs.items():
        print(f"  - {k}: {v}")


def cmd_notify(args: argparse.Namespace) -> None:
    ensure_directories()
    with PropertyDB(DB_PATH) as db:
        res = send_daily_email_notification(
            db,
            dry_run=args.dry_run,
            sample_if_empty=args.sample_if_empty,
        )
    print(f"Asunto        : {res['asunto']}")
    print(
        f"Contenido     : {res['deptos_nuevos']} deptos nuevos · "
        f"{res['casas_nuevas']} casas nuevas · {res['bajadas_precio']} bajadas de precio"
    )
    print(f"Preview HTML  : {res['preview_path']}")
    print(f"Estado envío  : {'ENVIADO a ' + ', '.join(res['destinatarios']) if res['enviado'] else res['motivo']}")


def cmd_sync_sheets(_args: argparse.Namespace) -> None:
    ensure_directories()
    with PropertyDB(DB_PATH) as db:
        pull_res = pull_states_from_sheets(db)
        props = db.get_properties(only_active=True, only_matching=True)
        push_res = push_active_properties_to_sheets(props)
    print(f"Pull estados  : {pull_res}")
    print(f"Push activas  : {push_res}")


def cmd_re_evaluate(_args: argparse.Namespace) -> None:
    ensure_directories()
    perfil = load_perfil()
    censo = load_censo()
    with PropertyDB(DB_PATH) as db:
        db.sync_fuentes(censo.get("fuentes", []))
        res = db.re_evaluate_all_active(perfil)
        outs = rebuild_outputs(db, perfil, censo)
    print(f"Re-evaluación completada sobre {res['evaluadas']} propiedades activas:")
    print(f"  En perfil antes   : {res['antes_en_perfil']}")
    print(f"  En perfil después : {res['despues_en_perfil']} (excluidas: {res['excluidas_nuevas']}, rescatadas: {res['rescatadas']})")
    print(f"  Comunas corregidas: {res['comunas_corregidas']}")
    for c in res["detalle_comunas"][:10]:
        print(f"    - [{c['fuente_id']}] {c['antes']} -> {c['despues']} | {c['titulo']}")
    for e in res["detalle_excluidas"][:15]:
        print(f"    - EXCLUIDA [{e['fuente_id']}] {e['comuna']} ${e['precio_clp'] or 0:,} | {', '.join(e['motivos'])} | {e['titulo']}")
    print("Salidas regeneradas:")
    for k, v in outs.items():
        print(f"  - {k}: {v}")


def cmd_serve(args: argparse.Namespace) -> None:
    ensure_directories()
    perfil = load_perfil()
    censo = load_censo()
    with PropertyDB(DB_PATH) as db:
        db.sync_fuentes(censo.get("fuentes", []))
        rebuild_outputs(db, perfil, censo)
    serve_dashboard(host=args.host, port=args.port)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="busqueda-propiedades-rm",
        description="Sistema híbrido y repetible de búsqueda de arriendos en la Región Metropolitana.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("census-check", help="Diagnostica técnicamente las fuentes del censo RM.")
    p_check.add_argument("--no-update", action="store_true", help="No sobrescribir metodo_extraccion en YAML.")
    p_check.set_defaults(func=cmd_census_check)

    p_src = sub.add_parser("add-source", help="Agrega una nueva fuente descubierta al censo.")
    p_src.add_argument("--id", required=True, help="Identificador único en snake_case.")
    p_src.add_argument("--nombre", required=True, help="Nombre visible de la fuente.")
    p_src.add_argument(
        "--categoria",
        required=True,
        choices=["concentrador", "proptech", "corredora_tradicional", "boutique_influencer", "clasificados_particulares"],
    )
    p_src.add_argument("--url", required=True, help="URL principal o de arriendos.")
    p_src.add_argument("--url-arriendo", dest="url_arriendo", help="URL directa de arriendos RM.")
    p_src.add_argument("--instagram", help="Usuario de Instagram (ej. @cuenta).")
    p_src.add_argument("--cobertura", default="Región Metropolitana")
    p_src.add_argument("--notas", default="")
    p_src.add_argument("--estado", default="candidata", choices=["candidata", "activa", "pausada"])
    p_src.set_defaults(func=cmd_add_source)

    p_disc = sub.add_parser("discover-guide", help="Muestra semillas para descubrir nuevas fuentes RM.")
    p_disc.set_defaults(func=cmd_discover_guide)

    p_url = sub.add_parser("add-url", help="Agrega un aviso de una fuente asistida (IG, Portal Inmobiliario, etc.).")
    p_url.add_argument("url", help="URL del aviso o publicación.")
    p_url.add_argument("--titulo", help="Título del aviso.")
    p_url.add_argument("--fuente", help="ID de la fuente (se infiere desde la URL si se omite).")
    p_url.add_argument("--tipo", choices=["casa", "departamento", "desconocido"], help="Tipo de propiedad.")
    p_url.add_argument("--comuna", help="Comuna (ej. Providencia, Ñuñoa / nunoa).")
    p_url.add_argument("--direccion", help="Calle o sector referencial.")
    p_url.add_argument("--precio", help="Precio arriendo (ej. 1050000 o '29 UF').")
    p_url.add_argument("--gc", help="Gastos comunes en CLP (ej. 180000).")
    p_url.add_argument("--dorms", type=int, help="Cantidad de dormitorios.")
    p_url.add_argument("--banos", type=int, help="Cantidad de baños.")
    p_url.add_argument("--m2", type=float, help="Superficie útil en m².")
    p_url.add_argument("--estac", type=int, help="Cantidad de estacionamientos.")
    p_url.add_argument("--bodega", choices=["si", "no"], help="Tiene bodega (si/no).")
    p_url.add_argument("--lat", type=float, help="Latitud exacta si está disponible.")
    p_url.add_argument("--lon", type=float, help="Longitud exacta si está disponible.")
    p_url.add_argument("--publicador", help="Nombre de corredora o dueño.")
    p_url.add_argument("--notas", help="Notas personales.")
    p_url.add_argument("--no-fetch", action="store_true", help="No intentar leer metadatos online de la URL.")
    p_url.add_argument("--run", action="store_true", help="Actualizar SQLite, tablero y Excel de inmediato.")
    p_url.set_defaults(func=cmd_add_url)

    p_run = sub.add_parser("run", help="Ejecuta el flujo recurrente completo de actualización.")
    p_run.add_argument("--offline", action="store_true", help="Procesar solo bandeja local sin consultas web.")
    p_run.add_argument("--only", help="Ejecutar solo conectores específicos separados por coma (ej. portal_inmobiliario).")
    p_run.set_defaults(func=cmd_run)

    p_exp = sub.add_parser("export", help="Regenera dashboard.html, Excel y CSV desde SQLite.")
    p_exp.set_defaults(func=cmd_export)

    p_re = sub.add_parser("re-evaluate", help="Re-evalúa propiedades activas en SQLite con las reglas actuales y regenera salidas.")
    p_re.set_defaults(func=cmd_re_evaluate)

    p_not = sub.add_parser("notify", help="Envía (o previsualiza) el correo diario de novedades en las 6 comunas.")
    p_not.add_argument("--dry-run", action="store_true", help="Solo genera output/ultimo_email_preview.html sin enviar.")
    p_not.add_argument("--sample-if-empty", action="store_true", help="Si no hay nuevas, incluye muestra de 5+5 para previsualizar diseño.")
    p_not.set_defaults(func=cmd_notify)

    p_sh = sub.add_parser("sync-sheets", help="Sincroniza estados y espejo de activas con Google Sheets.")
    p_sh.set_defaults(func=cmd_sync_sheets)

    p_srv = sub.add_parser("serve", help="Levanta visor local interactivo conectado a SQLite.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.set_defaults(func=cmd_serve)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
