"""Notificador diario por correo HTML (Gmail SMTP, $0 costo) para las 6 comunas prioritarias."""

from __future__ import annotations

import os
import re
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape
from pathlib import Path
from typing import Any

from .config_loader import OUTPUT_DIR
from .db import PropertyDB

DEFAULT_WEB_URL = "https://carlosmoralesq.github.io/busqueda-propiedades-rm/"
CHILE_TZ = timezone(timedelta(hours=-3))


def _fmt_clp(val: int | float | None) -> str:
    if val is None:
        return "Sin precio"
    return f"${int(round(val)):,}".replace(",", ".")


def _fmt_date_cl(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    parts = iso_str[:10].split("-")
    if len(parts) != 3:
        return iso_str
    return f"{parts[2]}/{parts[1]}/{parts[0]}"


def parse_recipients(raw_recipients: str | None) -> list[str]:
    """Separa múltiples correos configurados por coma o punto y coma."""
    if not raw_recipients:
        return []
    parts = re.split(r"[,;\s]+", raw_recipients.strip())
    return [p.strip() for p in parts if p.strip() and "@" in p]


def _render_property_card_html(p: dict[str, Any], is_price_drop: bool = False) -> str:
    titulo = escape(p.get("titulo") or "Propiedad sin título")
    comuna = escape(p.get("comuna") or "RM")
    fuente = escape(p.get("fuente_nombre") or p.get("fuente_id") or "")
    url = escape(p.get("url") or "#")
    gmaps = p.get("google_maps_url")

    arriendo = _fmt_clp(p.get("precio_clp"))
    gc = p.get("gastos_comunes_clp")
    total = _fmt_clp(p.get("costo_total_estimado_clp") or p.get("precio_clp"))
    if gc is not None:
        gc_txt = f"GC real: {_fmt_clp(gc)} · Total: <strong>{total}</strong>"
    elif p.get("es_gasto_comun_estimado"):
        gc_txt = f"GC ref.: ~$200.000 · Total ref.: <strong>{total}</strong>"
    else:
        gc_txt = f"Total ref.: <strong>{total}</strong>"

    drop_banner = ""
    if is_price_drop and p.get("precio_notificado_clp") and p.get("precio_clp"):
        ahorro = int(p["precio_notificado_clp"]) - int(p["precio_clp"])
        drop_banner = (
            f'<div style="background:#d1fae5;color:#065f46;padding:4px 8px;border-radius:6px;'
            f'font-size:12px;font-weight:700;display:inline-block;margin-bottom:6px;">'
            f'📉 Bajó {_fmt_clp(ahorro)} (antes {_fmt_clp(p["precio_notificado_clp"])})</div>'
        )

    dorms = f"{p['dormitorios']} dorms" if p.get("dormitorios") is not None else "Dorms: ?"
    m2 = f"{p['m2_utiles']:g} m²" if p.get("m2_utiles") else "m²: ?"
    estac = f"{p['estacionamientos']} estac." if p.get("estacionamientos") is not None else "Estac.: ?"
    bod = "Con bodega" if p.get("bodega") == 1 else ("Sin bodega" if p.get("bodega") == 0 else "Bodega: ?")
    pub_txt = (
        f"Publicado: {_fmt_date_cl(p.get('fecha_publicacion'))}"
        if p.get("fecha_publicacion")
        else f"Detectado: {_fmt_date_cl(p.get('primera_vez_vista'))}"
    )

    maps_btn = (
        f'<a href="{escape(gmaps)}" style="display:inline-block;background:#ecfdf5;color:#065f46;'
        f'border:1px solid #6ee7b7;text-decoration:none;padding:9px 14px;border-radius:8px;'
        f'font-size:13px;font-weight:600;margin:4px 0;">📍 Google Maps</a>'
        if gmaps
        else ""
    )

    otras_fuentes = p.get("otras_fuentes") or []
    otras_html = ""
    if otras_fuentes:
        links_otras = " ".join(
            f'<a href="{escape(str(o.get("url") or ""))}" style="display:inline-block;background:#f1f5f9;'
            f'color:#0369a1;border:1px solid #cbd5e1;text-decoration:none;padding:5px 10px;border-radius:6px;'
            f'font-size:12px;font-weight:600;margin:3px 4px 0 0;">{escape(str(o.get("fuente_nombre") or o.get("fuente_id") or "Otro portal"))} ↗</a>'
            for o in otras_fuentes
            if o.get("url")
        )
        if links_otras:
            otras_html = (
                f'<div style="margin-top:8px;padding-top:8px;border-top:1px dashed #e2e8f0;font-size:12px;color:#475569;">'
                f'🔗 También publicado en:<br/>{links_otras}</div>'
            )

    return f"""
    <div style="background:#ffffff;border:1px solid #e2e8f0;border-left:4px solid #059669;border-radius:10px;padding:14px;margin-bottom:12px;">
      {drop_banner}
      <div style="font-size:12px;color:#475569;margin-bottom:4px;">
        <strong style="color:#0f172a;">★ {comuna}</strong> · {fuente} · {pub_txt}
      </div>
      <div style="font-size:15px;font-weight:700;color:#0f172a;margin-bottom:8px;line-height:1.35;">{titulo}</div>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 10px;margin-bottom:8px;">
        <span style="font-size:17px;font-weight:800;color:#0284c7;">{arriendo}</span>
        <span style="font-size:12px;color:#475569;margin-left:8px;display:inline-block;">{gc_txt}</span>
      </div>
      <div style="font-size:12px;color:#334155;margin-bottom:10px;line-height:1.5;">
        🛏️ {dorms} &nbsp;·&nbsp; 📐 {m2} &nbsp;·&nbsp; 🚗 {estac} &nbsp;·&nbsp; 📦 {bod}
      </div>
      <div>
        <a href="{url}" style="display:inline-block;background:#0284c7;color:#ffffff;text-decoration:none;padding:9px 14px;border-radius:8px;font-size:13px;font-weight:600;margin:4px 6px 4px 0;">Ver aviso original ↗</a>
        {maps_btn}
      </div>
      {otras_html}
    </div>
    """


def build_daily_email(
    digest: dict[str, Any],
    web_url: str = DEFAULT_WEB_URL,
    fecha_str: str | None = None,
) -> tuple[str, str, str]:
    """
    Construye (asunto, cuerpo_texto_plano, cuerpo_html) para el correo diario.
    Si no hay propiedades nuevas ni bajadas de precio, genera el aviso:
    'Sin propiedades nuevas por hoy'.
    """
    hoy = fecha_str or datetime.now(CHILE_TZ).strftime("%d/%m/%Y")
    deptos = digest.get("departamentos_nuevos") or []
    casas = digest.get("casas_nuevas") or []
    bajadas = digest.get("bajadas_precio") or []
    stats = digest.get("stats") or {}

    total_nuevas = len(deptos) + len(casas)

    if total_nuevas == 0 and len(bajadas) == 0:
        subject = f"🏠 Propiedades RM ({hoy}): Sin propiedades nuevas por hoy"
        plain = (
            f"Resumen diario Propiedades RM ({hoy})\n\n"
            "Sin propiedades nuevas por hoy en tus 6 comunas prioritarias.\n"
            f"- Departamentos activos vigentes: {stats.get('activas_deptos_prio', 0)}\n"
            f"- Casas activas vigentes: {stats.get('activas_casas_prio', 0)}\n"
            f"- Propiedades despublicadas limpiadas (24h): {stats.get('bajas_ultimas_24h', 0)}\n\n"
            f"Abrir visor y mapa online: {web_url}\n"
        )
        body_sections = f"""
        <div style="background:#ffffff;border:1px solid #cbd5e1;border-radius:10px;padding:22px;text-align:center;margin-bottom:16px;">
          <div style="font-size:20px;font-weight:800;color:#0f172a;margin-bottom:6px;">Sin propiedades nuevas por hoy</div>
          <p style="margin:0;color:#475569;font-size:14px;">
            Revisamos los 9 portales y corredoras activos en tus 6 comunas prioritarias (Providencia, Ñuñoa, Las Condes, San Miguel, La Reina y Peñalolén) y no aparecieron avisos nuevos dentro de tus topes de presupuesto desde el último resumen.
          </p>
        </div>
        """
    else:
        partes_asunto = []
        if deptos:
            partes_asunto.append(f"{len(deptos)} Depto{'s' if len(deptos) != 1 else ''}")
        if casas:
            partes_asunto.append(f"{len(casas)} Casa{'s' if len(casas) != 1 else ''}")
        if bajadas:
            partes_asunto.append(f"{len(bajadas)} Bajada{'s' if len(bajadas) != 1 else ''}")
        subject = f"🏠 Propiedades RM ({hoy}): {', '.join(partes_asunto)} en tus 6 comunas"

        plain_lines = [f"Resumen diario Propiedades RM ({hoy})", ""]
        if deptos:
            plain_lines.append(f"=== DEPARTAMENTOS NUEVOS ({len(deptos)}) ===")
            for p in deptos:
                plain_lines.append(f"- [{p.get('comuna')}] {p.get('titulo')} | {_fmt_clp(p.get('precio_clp'))} | {p.get('url')}")
            plain_lines.append("")
        if casas:
            plain_lines.append(f"=== CASAS NUEVAS ({len(casas)}) ===")
            for p in casas:
                plain_lines.append(f"- [{p.get('comuna')}] {p.get('titulo')} | {_fmt_clp(p.get('precio_clp'))} | {p.get('url')}")
            plain_lines.append("")
        if bajadas:
            plain_lines.append(f"=== BAJAS DE PRECIO ({len(bajadas)}) ===")
            for p in bajadas:
                plain_lines.append(f"- [{p.get('comuna')}] {p.get('titulo')} | ahora {_fmt_clp(p.get('precio_clp'))} | {p.get('url')}")
            plain_lines.append("")
        plain_lines.append(f"Ver visor completo y mapa: {web_url}")
        plain = "\n".join(plain_lines)

        sections_html = []
        if deptos:
            cards_d = "".join(_render_property_card_html(p) for p in deptos)
            sections_html.append(
                f'<h2 style="font-size:16px;color:#075985;margin:18px 0 10px;border-bottom:2px solid #bae6fd;padding-bottom:4px;">'
                f'🏢 Departamentos Nuevos ({len(deptos)}) — máx. $1.100.000 CLP</h2>{cards_d}'
            )
        else:
            sections_html.append(
                '<p style="font-size:13px;color:#64748b;">🏢 Departamentos nuevos hoy en tus 6 comunas: <strong>0</strong>.</p>'
            )

        if casas:
            cards_c = "".join(_render_property_card_html(p) for p in casas)
            sections_html.append(
                f'<h2 style="font-size:16px;color:#5b21b6;margin:18px 0 10px;border-bottom:2px solid #ddd6fe;padding-bottom:4px;">'
                f'🏡 Casas Nuevas ({len(casas)}) — máx. $1.300.000 CLP</h2>{cards_c}'
            )
        else:
            sections_html.append(
                '<p style="font-size:13px;color:#64748b;">🏡 Casas nuevas hoy en tus 6 comunas: <strong>0</strong>.</p>'
            )

        if bajadas:
            cards_b = "".join(_render_property_card_html(p, is_price_drop=True) for p in bajadas)
            sections_html.append(
                f'<h2 style="font-size:16px;color:#065f46;margin:18px 0 10px;border-bottom:2px solid #a7f3d0;padding-bottom:4px;">'
                f'📉 Bajadas de Precio Detectadas ({len(bajadas)})</h2>{cards_b}'
            )

        body_sections = "\n".join(sections_html)

    html = f"""<!DOCTYPE html>
<html lang="es">
<head><meta charset="UTF-8" /></head>
<body style="margin:0;padding:16px;background:#f1f5f9;font-family:'Segoe UI',Arial,sans-serif;color:#0f172a;">
  <div style="max-width:680px;margin:0 auto;">
    <div style="background:#ffffff;border:1px solid #cbd5e1;border-radius:12px;padding:18px 20px;margin-bottom:14px;">
      <div style="font-size:18px;font-weight:800;color:#0f172a;">🏠 Resumen Diario — Propiedades RM ({hoy})</div>
      <div style="font-size:13px;color:#475569;margin-top:4px;">
        Comunas prioritarias: Providencia · Ñuñoa · Las Condes · San Miguel · La Reina · Peñalolén
      </div>
      <div style="margin-top:10px;font-size:12px;color:#334155;">
        <strong>Activas vigentes en tus 6 comunas:</strong> {stats.get('activas_deptos_prio', 0)} deptos · {stats.get('activas_casas_prio', 0)} casas
        &nbsp;|&nbsp; <strong>Despublicadas limpiadas (24h):</strong> {stats.get('bajas_ultimas_24h', 0)}
      </div>
    </div>

    {body_sections}

    <div style="text-align:center;margin-top:20px;padding:14px;">
      <a href="{escape(web_url)}" style="display:inline-block;background:#0f172a;color:#ffffff;text-decoration:none;padding:11px 22px;border-radius:8px;font-size:14px;font-weight:700;">
        🗺️ Abrir Visor Completo + Mapa Online
      </a>
      <div style="font-size:11px;color:#64748b;margin-top:10px;">
        Generado automáticamente por tu sistema de Búsqueda de Propiedades RM en GitHub Actions.
      </div>
    </div>
  </div>
</body>
</html>
"""
    return subject, plain, html


def send_daily_email_notification(
    db: PropertyDB,
    dry_run: bool = False,
    sample_if_empty: bool = False,
    preview_path: Path = OUTPUT_DIR / "ultimo_email_preview.html",
    web_url: str = DEFAULT_WEB_URL,
    force: bool = False,
) -> dict[str, Any]:
    """
    Construye y envía el correo diario por Gmail SMTP (o genera preview local si dry_run=True).
    Marca las propiedades enviadas como notificada_email = 1 tras envío exitoso.
    Evita envíos duplicados en el mismo día calendario Chile (salvo force=True).
    """
    now_utc = datetime.now(timezone.utc)
    now_cl = now_utc.astimezone(CHILE_TZ)

    digest = db.get_pending_email_digest(sample_if_empty=sample_if_empty)
    subject, plain, html = build_daily_email(digest, web_url=web_url)

    preview_path.parent.mkdir(parents=True, exist_ok=True)
    preview_path.write_text(html, encoding="utf-8")

    ids_to_mark_set: set[int] = set(digest.get("clones_ya_notificados_ids") or [])
    for p in (digest["departamentos_nuevos"] + digest["casas_nuevas"] + digest["bajadas_precio"]):
        if p.get("id") is not None:
            ids_to_mark_set.add(p["id"])
        for rel_id in p.get("ids_relacionados") or []:
            ids_to_mark_set.add(rel_id)
    ids_to_mark = sorted(ids_to_mark_set)

    result: dict[str, Any] = {
        "asunto": subject,
        "deptos_nuevos": len(digest["departamentos_nuevos"]),
        "casas_nuevas": len(digest["casas_nuevas"]),
        "bajadas_precio": len(digest["bajadas_precio"]),
        "preview_path": str(preview_path),
        "enviado": False,
        "destinatarios": [],
        "motivo": "",
    }

    if dry_run:
        result["motivo"] = "dry_run (solo preview HTML generado)"
        return result

    if not force and db.was_email_sent_today(now_cl.strftime("%Y-%m-%d")):
        result["motivo"] = "Omitido: ya se envió el resumen diario hoy (evita duplicados)"
        return result

    smtp_user = (os.environ.get("SMTP_USER") or "").strip()
    smtp_pass = (os.environ.get("SMTP_APP_PASSWORD") or "").strip()
    recipients = parse_recipients(os.environ.get("EMAIL_TO") or smtp_user)

    if not smtp_user or not smtp_pass or not recipients:
        result["motivo"] = "Sin credenciales SMTP configuradas (SMTP_USER / SMTP_APP_PASSWORD / EMAIL_TO)"
        return result

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"Buscador Propiedades RM <{smtp_user}>"
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(plain, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, recipients, msg.as_string())
    except Exception as exc:
        err_msg = f"Error SMTP: {type(exc).__name__} - {exc}"
        db.log_email_event(
            fecha_utc=now_utc.isoformat(timespec="seconds"),
            fecha_chile=now_cl.strftime("%Y-%m-%d %H:%M CLT"),
            asunto=subject,
            destinatarios=recipients,
            deptos_nuevos=result["deptos_nuevos"],
            casas_nuevas=result["casas_nuevas"],
            bajadas_precio=result["bajadas_precio"],
            enviado=False,
            motivo=err_msg[:240],
        )
        raise

    if not sample_if_empty and ids_to_mark:
        db.mark_email_notified(ids_to_mark)

    db.log_email_event(
        fecha_utc=now_utc.isoformat(timespec="seconds"),
        fecha_chile=now_cl.strftime("%Y-%m-%d %H:%M CLT"),
        asunto=subject,
        destinatarios=recipients,
        deptos_nuevos=result["deptos_nuevos"],
        casas_nuevas=result["casas_nuevas"],
        bajadas_precio=result["bajadas_precio"],
        enviado=True,
        motivo="Enviado correctamente vía Gmail SMTP",
    )

    result["enviado"] = True
    result["destinatarios"] = recipients
    result["motivo"] = "Enviado correctamente vía Gmail SMTP"
    return result
