"""Exportación a CSV y Excel (.xlsx) con precios siempre en CLP y enlaces a Google Maps."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .config_loader import OUTPUT_DIR


def _format_bool_es(val: Any) -> str:
    if val is None:
        return "No informado"
    return "Sí" if bool(val) else "No"


def export_csv(propiedades: list[dict[str, Any]], output_path: Path = OUTPUT_DIR / "propiedades.csv") -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "id",
        "estado_usuario",
        "cumple_perfil",
        "es_comuna_prioritaria",
        "comuna",
        "tipo_propiedad",
        "titulo",
        "precio_clp",
        "gastos_comunes_clp",
        "costo_total_estimado_clp",
        "es_gasto_comun_estimado",
        "dormitorios",
        "banos",
        "m2_utiles",
        "estacionamientos",
        "bodega",
        "direccion_referencial",
        "ubicacion_precision",
        "google_maps_url",
        "fuente_nombre",
        "url",
        "datos_faltantes",
        "motivos_descarte",
        "total_en_grupo_dedup",
        "cambio_precio_reciente_clp",
        "fecha_publicacion",
        "primera_vez_vista",
        "notas",
    ]
    with output_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for p in propiedades:
            writer.writerow(
                {
                    "id": p.get("id"),
                    "estado_usuario": p.get("estado_usuario"),
                    "cumple_perfil": "Sí" if p.get("cumple_perfil") else "No",
                    "es_comuna_prioritaria": "Sí" if p.get("es_comuna_prioritaria") else "No",
                    "comuna": p.get("comuna") or "",
                    "tipo_propiedad": p.get("tipo_propiedad") or "",
                    "titulo": p.get("titulo") or "",
                    "precio_clp": p.get("precio_clp") or "",
                    "gastos_comunes_clp": p.get("gastos_comunes_clp") if p.get("gastos_comunes_clp") is not None else "",
                    "costo_total_estimado_clp": p.get("costo_total_estimado_clp") or "",
                    "es_gasto_comun_estimado": "Estimado ($200k)" if p.get("es_gasto_comun_estimado") else "Real / N/A",
                    "dormitorios": p.get("dormitorios") if p.get("dormitorios") is not None else "No informado",
                    "banos": p.get("banos") if p.get("banos") is not None else "",
                    "m2_utiles": p.get("m2_utiles") if p.get("m2_utiles") is not None else "No informado",
                    "estacionamientos": p.get("estacionamientos") if p.get("estacionamientos") is not None else "No informado",
                    "bodega": _format_bool_es(p.get("bodega")),
                    "direccion_referencial": p.get("direccion_referencial") or p.get("barrio_sector") or "",
                    "ubicacion_precision": p.get("ubicacion_precision") or "",
                    "google_maps_url": p.get("google_maps_url") or "",
                    "fuente_nombre": p.get("fuente_nombre") or p.get("fuente_id"),
                    "url": p.get("url") or "",
                    "datos_faltantes": ", ".join(p.get("datos_faltantes") or []),
                    "motivos_descarte": "; ".join(p.get("motivos_descarte") or []),
                    "total_en_grupo_dedup": p.get("total_en_grupo_dedup", 1),
                    "cambio_precio_reciente_clp": p.get("cambio_precio_reciente_clp") or 0,
                    "fecha_publicacion": p.get("fecha_publicacion") or "",
                    "primera_vez_vista": p.get("primera_vez_vista") or "",
                    "notas": p.get("notas") or "",
                }
            )
    return output_path


def export_excel(
    propiedades: list[dict[str, Any]],
    historial_precios: list[dict[str, Any]],
    ultima_corrida_id: int | None = None,
    output_path: Path = OUTPUT_DIR / "propiedades.xlsx",
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    prio_fill = PatternFill("solid", fgColor="ECFDF5")
    new_fill = PatternFill("solid", fgColor="FEF9C3")
    link_font = Font(color="2563EB", underline="single")

    headers = [
        "ID",
        "Estado",
        "Prioritaria",
        "Comuna",
        "Tipo",
        "Título",
        "Arriendo (CLP)",
        "Gasto Común (CLP)",
        "Total Estimado (CLP)",
        "Tipo GC",
        "Dorms",
        "Baños",
        "m² Útiles",
        "Estac.",
        "Bodega",
        "Dirección / Sector",
        "Google Maps",
        "Fuente",
        "Link Aviso",
        "Datos Faltantes",
        "Pos. Duplicados",
        "Cambio Precio",
        "Fecha Publicación",
        "Primera Vez Vista",
        "Notas",
    ]

    def _populate_sheet(ws, rows_data: list[dict[str, Any]]) -> None:
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for p in rows_data:
            row_vals = [
                p.get("id"),
                p.get("estado_usuario", "nueva"),
                "Sí" if p.get("es_comuna_prioritaria") else "Otra RM",
                p.get("comuna") or "",
                (p.get("tipo_propiedad") or "").capitalize(),
                p.get("titulo") or "",
                p.get("precio_clp"),
                p.get("gastos_comunes_clp"),
                p.get("costo_total_estimado_clp"),
                "Estimado ($200k)" if p.get("es_gasto_comun_estimado") else ("Real" if p.get("gastos_comunes_clp") is not None else "N/A"),
                p.get("dormitorios") if p.get("dormitorios") is not None else "?",
                p.get("banos") if p.get("banos") is not None else "",
                p.get("m2_utiles") if p.get("m2_utiles") is not None else "?",
                p.get("estacionamientos") if p.get("estacionamientos") is not None else "?",
                _format_bool_es(p.get("bodega")),
                p.get("direccion_referencial") or p.get("barrio_sector") or "",
                p.get("google_maps_url") or "",
                p.get("fuente_nombre") or p.get("fuente_id"),
                p.get("url") or "",
                ", ".join(p.get("datos_faltantes") or []),
                p.get("total_en_grupo_dedup", 1),
                p.get("cambio_precio_reciente_clp") or 0,
                p.get("fecha_publicacion") or "",
                (p.get("primera_vez_vista") or "")[:16],
                p.get("notas") or "",
            ]
            ws.append(row_vals)
            row_idx = ws.max_row

            # Formato CLP
            for money_col in (7, 8, 9, 22):
                c = ws.cell(row=row_idx, column=money_col)
                if isinstance(c.value, (int, float)):
                    c.number_format = "$#,##0"

            # Enlaces clicables
            gmaps_cell = ws.cell(row=row_idx, column=17)
            if gmaps_cell.value:
                gmaps_cell.hyperlink = gmaps_cell.value
                gmaps_cell.value = f"Maps ({p.get('ubicacion_precision', 'ver')})"
                gmaps_cell.font = link_font

            url_cell = ws.cell(row=row_idx, column=19)
            if url_cell.value and str(url_cell.value).startswith("http"):
                url_cell.hyperlink = url_cell.value
                url_cell.value = "Ver aviso"
                url_cell.font = link_font

            if ultima_corrida_id and p.get("primera_corrida_id") == ultima_corrida_id:
                ws.cell(row=row_idx, column=2).fill = new_fill
            elif p.get("es_comuna_prioritaria"):
                ws.cell(row=row_idx, column=3).fill = prio_fill

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(ws.max_row, 1)}"

        widths = [6, 12, 11, 15, 13, 42, 15, 15, 17, 16, 8, 7, 10, 8, 12, 26, 16, 20, 12, 24, 13, 14, 15, 17, 28]
        for idx, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = w

    # Hoja 1: Activas que cumplen el perfil (Casas + Deptos)
    ws_activas = wb.active
    ws_activas.title = "Propiedades Activas"
    activas_ok = [p for p in propiedades if p.get("cumple_perfil") and p.get("estado_usuario") != "descartada"]
    _populate_sheet(ws_activas, activas_ok)

    # Hoja 2: Novedades y cambios de precio
    ws_nov = wb.create_sheet("Novedades y Cambios")
    novedades = [
        p
        for p in activas_ok
        if (ultima_corrida_id and p.get("primera_corrida_id") == ultima_corrida_id)
        or (p.get("cambio_precio_reciente_clp") or 0) != 0
    ]
    _populate_sheet(ws_nov, novedades)

    # Hoja 3: Todas (incluyendo descartadas / fuera de filtro para auditoría)
    ws_todas = wb.create_sheet("Todas (Auditoría)")
    _populate_sheet(ws_todas, propiedades)

    # Hoja 4: Historial de precios
    ws_hist = wb.create_sheet("Historial Precios")
    hist_headers = ["Fecha", "Comuna", "Tipo", "Título", "Precio CLP", "Original", "Moneda", "Fuente", "URL"]
    ws_hist.append(hist_headers)
    for col_idx in range(1, len(hist_headers) + 1):
        c = ws_hist.cell(row=1, column=col_idx)
        c.fill = header_fill
        c.font = header_font
    for h in historial_precios:
        ws_hist.append(
            [
                (h.get("fecha") or "")[:16],
                h.get("comuna") or "",
                h.get("tipo_propiedad") or "",
                h.get("titulo") or "",
                h.get("precio_clp"),
                h.get("precio_original"),
                h.get("moneda_original"),
                h.get("fuente_id"),
                h.get("url"),
            ]
        )
        ws_hist.cell(row=ws_hist.max_row, column=5).number_format = "$#,##0"
    ws_hist.freeze_panes = "A2"

    wb.save(output_path)
    return output_path
