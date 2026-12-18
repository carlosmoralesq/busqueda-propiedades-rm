"""Pruebas unitarias deterministas del núcleo de búsqueda de propiedades RM."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config_loader import load_censo, load_perfil
from src.connectors.base import RawListing
from src.currency import convert_to_clp
from src.dashboard_generator import generate_dashboard_html
from src.db import PropertyDB
from src.exporter import export_csv, export_excel
from src.filter_engine import evaluate_property
from src.link_builder import build_assisted_links
from src.normalizer import build_google_maps_url, normalize_comuna, parse_price_text
from src.pipeline import normalize_and_evaluate


def test_comuna_normalization_variants():
    assert normalize_comuna("nunoa") == "Ñuñoa"
    assert normalize_comuna("ÑUÑOA") == "Ñuñoa"
    assert normalize_comuna("Sector Plaza Nunoa, Region Metropolitana") == "Ñuñoa"
    assert normalize_comuna("penalolen") == "Peñalolén"
    assert normalize_comuna("Peñalolen") == "Peñalolén"
    assert normalize_comuna("San Miguel, Santiago") == "San Miguel"
    assert normalize_comuna("Providencia") == "Providencia"
    assert normalize_comuna("La Reina") == "La Reina"
    assert normalize_comuna("Las Condes") == "Las Condes"


def test_price_parsing_and_uf_to_clp():
    monto, mon = parse_price_text("$ 1.050.000")
    assert monto == 1050000.0 and mon == "CLP"

    monto_uf, mon_uf = parse_price_text("28,5 UF")
    assert monto_uf == 28.5 and mon_uf == "UF"
    assert convert_to_clp(monto_uf, mon_uf, 38500.0) == 1097250


def test_dual_path_budget_and_gc_reference():
    perfil = load_perfil()

    # Casa dentro de tope ($1.300.000)
    ev_casa_ok = evaluate_property(
        {"titulo": "Casa en La Reina", "tipo_propiedad": "casa", "comuna": "La Reina", "precio_clp": 1250000, "dormitorios": 3, "m2_utiles": 95},
        perfil,
    )
    assert ev_casa_ok.incluida is True
    assert ev_casa_ok.costo_total_estimado_clp == 1250000
    assert ev_casa_ok.es_gasto_comun_estimado is False

    # Casa sobre tope ($1.350.000) -> excluida (precio intransable)
    ev_casa_cara = evaluate_property(
        {"titulo": "Casa cara", "tipo_propiedad": "casa", "comuna": "La Reina", "precio_clp": 1350000, "dormitorios": 4, "m2_utiles": 140},
        perfil,
    )
    assert ev_casa_cara.incluida is False
    assert ev_casa_cara.cumple_precio is False

    # Depto dentro de tope ($1.080.000) sin GC -> suma $200.000 referencial
    ev_depto_est = evaluate_property(
        {"titulo": "Depto Nunoa", "tipo_propiedad": "departamento", "comuna": "nunoa", "precio_clp": 1080000, "dormitorios": 3, "m2_utiles": 80},
        perfil,
    )
    assert ev_depto_est.incluida is True
    assert ev_depto_est.es_gasto_comun_estimado is True
    assert ev_depto_est.costo_total_estimado_clp == 1280000

    # Depto con GC real ($165.000) -> usa GC real para total
    ev_depto_real = evaluate_property(
        {"titulo": "Depto Providencia", "tipo_propiedad": "departamento", "comuna": "Providencia", "precio_clp": 1050000, "gastos_comunes_clp": 165000, "dormitorios": 3, "m2_utiles": 85},
        perfil,
    )
    assert ev_depto_real.incluida is True
    assert ev_depto_real.es_gasto_comun_estimado is False
    assert ev_depto_real.costo_total_estimado_clp == 1215000

    # Depto sobre tope ($1.150.000) -> excluida
    ev_depto_caro = evaluate_property(
        {"titulo": "Depto caro", "tipo_propiedad": "departamento", "comuna": "Providencia", "precio_clp": 1150000, "dormitorios": 3, "m2_utiles": 90},
        perfil,
    )
    assert ev_depto_caro.incluida is False
    assert ev_depto_caro.cumple_precio is False


def test_null_safe_missing_attributes_included():
    perfil = load_perfil()

    # Faltan dormitorios, m2, estacionamiento y bodega -> INCLUIDA igual si cumple precio
    ev_missing = evaluate_property(
        {
            "titulo": "Departamento amplio Ñuñoa",
            "tipo_propiedad": "departamento",
            "comuna": "nunoa",
            "precio_clp": 980000,
            "dormitorios": None,
            "m2_utiles": None,
            "estacionamientos": None,
            "bodega": None,
        },
        perfil,
    )
    assert ev_missing.incluida is True
    assert set(ev_missing.datos_faltantes) == {"dormitorios", "m2_utiles", "estacionamiento", "bodega"}

    # Pero si explícitamente tiene 2 dormitorios -> excluida
    ev_2d = evaluate_property(
        {"titulo": "Depto 2D", "tipo_propiedad": "departamento", "comuna": "Ñuñoa", "precio_clp": 900000, "dormitorios": 2},
        perfil,
    )
    assert ev_2d.incluida is False

    # Si explícitamente tiene 60 m² (<75) -> excluida
    ev_chico = evaluate_property(
        {"titulo": "Depto 3D chico", "tipo_propiedad": "departamento", "comuna": "Ñuñoa", "precio_clp": 900000, "dormitorios": 3, "m2_utiles": 60},
        perfil,
    )
    assert ev_chico.incluida is False


def test_priority_comunas_without_discarding_others():
    perfil = load_perfil()

    ev_prio = evaluate_property(
        {"titulo": "Casa Peñalolen", "tipo_propiedad": "casa", "comuna": "penalolen", "precio_clp": 1200000, "dormitorios": 3},
        perfil,
    )
    assert ev_prio.incluida is True
    assert ev_prio.es_comuna_prioritaria is True
    assert ev_prio.prioridad_orden == 6

    ev_otra = evaluate_property(
        {"titulo": "Casa Maipu", "tipo_propiedad": "casa", "comuna": "Maipu", "precio_clp": 950000, "dormitorios": 3},
        perfil,
    )
    assert ev_otra.incluida is True
    assert ev_otra.es_comuna_prioritaria is False
    assert ev_otra.prioridad_orden == 99


def test_google_maps_url_levels():
    url_ex, prec_ex = build_google_maps_url(lat=-33.4569, lon=-70.6036, comuna="Ñuñoa")
    assert prec_ex == "exacta" and "-33.456900,-70.603600" in url_ex

    url_calle, prec_calle = build_google_maps_url(direccion="Av. Irarrázaval 2500", comuna="nunoa")
    assert prec_calle == "calle" and "google.com/maps" in url_calle

    url_com, prec_com = build_google_maps_url(comuna="San Miguel")
    assert prec_com == "comuna" and "San+Miguel" in url_com


def test_sqlite_idempotency_price_drop_dedup_and_exports(tmp_path: Path):
    perfil = load_perfil()
    censo = load_censo()
    db_file = tmp_path / "test.db"

    with PropertyDB(db_file) as db:
        db.sync_fuentes(censo.get("fuentes", []))
        r1 = db.start_run(38500.0, "test")

        raw1 = RawListing(
            fuente_id="chilepropiedades",
            external_id="cp-100",
            url="https://chilepropiedades.cl/ver-publicacion/100",
            titulo="Departamento 3D en Nunoa con bodega y estacionamiento",
            tipo_propiedad="departamento",
            comuna="nunoa",
            direccion_referencial="Av. Pedro de Valdivia 3400",
            precio_monto=1050000,
            moneda="CLP",
            gastos_comunes_clp=175000,
            dormitorios=3,
            banos=2,
            m2_utiles=84,
            estacionamientos=1,
            bodega=True,
        )
        rec1 = normalize_and_evaluate(raw1, 38500.0, perfil)
        ev1, pid1 = db.upsert_property(rec1, r1)
        assert ev1 == "nueva"

        # Mismo inmueble publicado en otra fuente -> debe compartir fingerprint
        raw_dup = RawListing(
            fuente_id="fuenzalida",
            external_id="fz-999",
            url="https://www.fuenzalida.com/propiedad/999",
            titulo="Depto 3 dormitorios Ñuñoa",
            tipo_propiedad="departamento",
            comuna="Ñuñoa",
            precio_monto=1050000,
            moneda="CLP",
            dormitorios=3,
            m2_utiles=85,
        )
        rec_dup = normalize_and_evaluate(raw_dup, 38500.0, perfil)
        db.upsert_property(rec_dup, r1)

        # Usuario marca estado y nota
        db.update_user_state(pid1, estado_usuario="interesante", notas="Visitar el sábado")

        # Segunda corrida: mismo precio -> actualizada y preserva notas
        r2 = db.start_run(38500.0, "test")
        ev2, _ = db.upsert_property(rec1, r2)
        assert ev2 == "actualizada"

        # Tercera corrida: baja de precio de $80.000
        r3 = db.start_run(38500.0, "test")
        raw1.precio_monto = 970000
        rec1_drop = normalize_and_evaluate(raw1, 38500.0, perfil)
        ev3, _ = db.upsert_property(rec1_drop, r3)
        assert ev3 == "cambio_precio"

        props = db.get_properties(only_active=True)
        p1 = next(p for p in props if p["id"] == pid1)
        assert p1["estado_usuario"] == "interesante"
        assert p1["notas"] == "Visitar el sábado"
        assert p1["cambio_precio_reciente_clp"] == -80000
        assert len(db.get_price_history()) >= 3

        # Verificar exportaciones y dashboard con mapa
        csv_p = export_csv(props, tmp_path / "out.csv")
        xlsx_p = export_excel(props, db.get_price_history(), r3, tmp_path / "out.xlsx")
        dash_p = generate_dashboard_html(
            props, db.get_fuentes(), build_assisted_links(perfil, censo), db.get_latest_run(), perfil, tmp_path / "dash.html"
        )
        assert csv_p.exists() and xlsx_p.exists() and dash_p.exists()
        dash_html = dash_p.read_text(encoding="utf-8")
        assert "leaflet" in dash_html.lower()
        assert "Google Maps" in dash_html


def test_remax_card_parser():
    from src.connectors.remax import RemaxConnector

    perfil = load_perfil()
    conn = RemaxConnector(perfil)

    # Casa válida en La Reina dentro de presupuesto
    raw_ok, approx_clp = conn._build_listing(
        {
            "testId": "listing-card-1028-99",
            "href": "/es-cl/propiedades/casa/arriendo/la-reina/av-larrain-5000/1028-99",
            "priceText": "1.200.000 $ Mensual",
            "firstPrice": "1.200.000 $",
            "recurrence": "Mensual",
            "propType": "Casa",
            "address": "Av. Larraín 5000, La Reina, Santiago, Metropolitana De Santiago, Chile",
            "status": "Usada",
            "img": "https://cdn.example.com/1.jpg",
            "labels": ["Dormitorios: 3", "Baños:: 2", "Sup. Habitable(m2) 115,5"],
        },
        "casa",
        41433.0,
    )
    assert raw_ok is not None
    assert approx_clp == 1200000
    assert raw_ok.comuna == "La Reina"
    assert raw_ok.dormitorios == 3
    assert raw_ok.m2_utiles == 115.5

    # Propiedad ya arrendada debe omitirse
    raw_rented, _ = conn._build_listing(
        {
            "testId": "listing-card-1028-100",
            "href": "/es-cl/propiedades/departamento/arriendo/nunoa/1028-100",
            "priceText": "950.000 $",
            "firstPrice": "950.000 $",
            "recurrence": "Mensual",
            "propType": "Departamento",
            "address": "Ñuñoa, Santiago",
            "status": "Arrendada",
            "labels": ["Dormitorios: 3"],
        },
        "departamento",
        41433.0,
    )
    assert raw_rented is None


def test_gastos_comunes_and_publication_date_extractors():
    from datetime import date, datetime
    from src.detail_enricher import parse_detail_html
    from src.normalizer import date_from_hours_ago, extract_gastos_comunes_from_text, parse_publication_date_es

    assert extract_gastos_comunes_from_text("Gastos comunes desde $\xa0190.000") == 190000
    assert extract_gastos_comunes_from_text("Gastos Comunes | $ 200.000 | Amoblado") == 200000
    assert extract_gastos_comunes_from_text("GASTOS COMUNES: $50.000 mensuales") == 50000
    assert extract_gastos_comunes_from_text("GGCC aprox. 165 mil") == 165000
    assert extract_gastos_comunes_from_text("Gastos comunes | 0 CLP") == 0
    assert extract_gastos_comunes_from_text("Sin gastos comunes") == 0

    ref = date(2026, 12, 2)
    assert parse_publication_date_es("Publicado hace 5 días", ref) == "2026-11-27"
    assert parse_publication_date_es("Publicado hace 1 mes", ref) == "2026-11-02"
    assert parse_publication_date_es("Publicado: | 28/11/2026", ref) == "2026-11-28"
    assert parse_publication_date_es("Publicado hoy", ref) == "2026-12-02"
    assert date_from_hours_ago(48, datetime(2026, 12, 2, 12, 0)) == "2026-11-30"

    sample_html = """
    <html><body>
      <div>Publicado hace 3 días</div>
      <div>Gastos comunes desde $&nbsp;185.000</div>
      <div>Estacionamientos: 1 | Bodegas | 1</div>
      <div>Superficie Útil | 84,5 m²</div>
      <script>const loc = {"lat": -33.425549, "lng": -70.619035};</script>
    </body></html>
    """
    parsed = parse_detail_html(sample_html, "portal_inmobiliario")
    assert parsed["gastos_comunes_clp"] == 185000
    assert parsed["estacionamientos"] == 1
    assert parsed["bodega"] is True
    assert parsed["m2_utiles"] == 84.5
    assert parsed["lat"] == -33.425549
    assert parsed["fecha_publicacion"] is not None


def test_availability_checker_and_daily_email_digest(tmp_path: Path):
    from src.availability_checker import detect_unavailable_reason
    from src.notifier import build_daily_email, parse_recipients, send_daily_email_notification

    # 1. Detección de despublicadas sin falsos positivos
    assert detect_unavailable_reason("portal_inmobiliario", 404, "https://portalinmobiliario.com/MLC-1", "https://portalinmobiliario.com/MLC-1") == "despublicada_http_404"
    assert detect_unavailable_reason("portal_inmobiliario", 200, "https://portalinmobiliario.com/MLC-1", "https://portalinmobiliario.com/MLC-1", "<div>Publicación pausada</div>") is not None
    assert detect_unavailable_reason("portal_inmobiliario", 200, "https://www.mercadolibre.cl/gz/account-verification?go=https://portalinmobiliario.com/MLC-1", "https://portalinmobiliario.com/MLC-1", "") is None
    assert detect_unavailable_reason("portal_inmobiliario", 503, "https://portalinmobiliario.com/MLC-1", "https://portalinmobiliario.com/MLC-1", "") is None
    assert detect_unavailable_reason("la_casa_de_juana", 200, "https://lacasadejuana.cl/p/1", "https://lacasadejuana.cl/p/1", "<div>Arriendo comprometido</div>") is not None

    # 2. Parseo de múltiples destinatarios
    assert parse_recipients("a@gmail.com, b@gmail.com; c@gmail.com") == ["a@gmail.com", "b@gmail.com", "c@gmail.com"]

    # 3. Digest diario solo de las 6 comunas prioritarias, separado Deptos vs Casas, y caso vacío
    perfil = load_perfil()
    censo = load_censo()
    with PropertyDB(tmp_path / "email_test.db") as db:
        db.sync_fuentes(censo.get("fuentes", []))
        r1 = db.start_run(41440.0, "test")

        # Depto en Providencia (prioritaria)
        d1 = normalize_and_evaluate(
            RawListing(
                fuente_id="portal_inmobiliario",
                external_id="MLC-1",
                url="https://portalinmobiliario.com/MLC-1",
                titulo="Depto 3D Providencia",
                tipo_propiedad="departamento",
                comuna="Providencia",
                precio_monto=990000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=82,
            ),
            41440.0,
            perfil,
        )
        # Casa en La Reina (prioritaria)
        c1 = normalize_and_evaluate(
            RawListing(
                fuente_id="toctoc",
                external_id="TT-1",
                url="https://toctoc.com/1",
                titulo="Casa 3D La Reina",
                tipo_propiedad="casa",
                comuna="La Reina",
                precio_monto=1250000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=110,
            ),
            41440.0,
            perfil,
        )
        # Casa en Maipú (NO prioritaria -> no debe entrar al correo de 6 comunas)
        c_maipu = normalize_and_evaluate(
            RawListing(
                fuente_id="remax",
                external_id="RM-1",
                url="https://remax.cl/1",
                titulo="Casa Maipú",
                tipo_propiedad="casa",
                comuna="Maipú",
                precio_monto=900000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=100,
            ),
            41440.0,
            perfil,
        )
        _, pid_d1 = db.upsert_property(d1, r1)
        _, pid_c1 = db.upsert_property(c1, r1)
        db.upsert_property(c_maipu, r1)

        digest = db.get_pending_email_digest()
        assert len(digest["departamentos_nuevos"]) == 1
        assert len(digest["casas_nuevas"]) == 1

        subj, plain, html = build_daily_email(digest, fecha_str="05/12/2026")
        assert "1 Depto, 1 Casa" in subj
        assert "Departamentos Nuevos (1)" in html
        assert "Casas Nuevas (1)" in html
        assert "Maipú" not in html

        # Marcar como notificadas -> siguiente correo debe decir "Sin propiedades nuevas por hoy"
        db.mark_email_notified([pid_d1, pid_c1])
        digest_empty = db.get_pending_email_digest()
        assert len(digest_empty["departamentos_nuevos"]) == 0
        assert len(digest_empty["casas_nuevas"]) == 0
        subj_empty, _, html_empty = build_daily_email(digest_empty, fecha_str="06/12/2026")
        assert "Sin propiedades nuevas por hoy" in subj_empty
        assert "Sin propiedades nuevas por hoy" in html_empty

        # Sincronización de estado remoto desde Google Sheets -> SQLite
        updated = db.apply_remote_states({"portal_inmobiliario:MLC-1": {"estado_usuario": "interesante", "notas": "Muy buena"}})
        assert updated == 1
        p_check = next(p for p in db.get_properties() if p["id"] == pid_d1)
        assert p_check["estado_usuario"] == "interesante" and p_check["notas"] == "Muy buena"

        # Dry-run genera preview HTML sin requerir SMTP
        res_dry = send_daily_email_notification(db, dry_run=True, sample_if_empty=True, preview_path=tmp_path / "preview.html")
        assert (tmp_path / "preview.html").exists() and res_dry["deptos_nuevos"] == 1

        # Log de historial de correos
        db.log_email_event(
            fecha_utc="2026-12-09T11:20:00+00:00",
            fecha_chile="2026-12-09 08:20 CLT",
            asunto="Test",
            destinatarios=["a@gmail.com"],
            deptos_nuevos=2,
            casas_nuevas=1,
            bajadas_precio=0,
            enviado=True,
            motivo="OK",
        )
        eh = db.get_email_history()
        assert len(eh) == 1 and eh[0]["fecha_chile"] == "2026-12-09 08:20 CLT"


def test_portal_inmobiliario_ml_api_parser():
    from src.connectors.portal_inmobiliario import PortalInmobiliarioConnector

    conn = PortalInmobiliarioConnector(load_perfil())
    item = conn._parse_ml_api_item(
        {
            "id": "MLC-999888",
            "title": "Depto 3D en Nunoa",
            "permalink": "https://portalinmobiliario.com/MLC-999888-depto-_JM",
            "price": 1050000,
            "currency_id": "CLP",
            "location": {
                "state": {"name": "RM (Metropolitana)"},
                "city": {"name": "Ñuñoa"},
                "neighborhood": {"name": "Plaza Ñuñoa"},
                "address_line": "Irarrázaval 3000",
                "latitude": -33.455,
                "longitude": -70.595,
            },
            "attributes": [
                {"id": "BEDROOMS", "value_name": "3"},
                {"id": "FULL_BATHROOMS", "value_name": "2"},
                {"id": "COVERED_AREA", "value_name": "86 m²"},
                {"id": "PARKING_LOTS", "value_name": "1"},
                {"id": "MAINTENANCE_FEE", "value_name": "180000 CLP"},
                {"id": "HAS_STORAGE_ROOM", "value_name": "Sí"},
            ],
        },
        "departamento",
    )
    assert item is not None
    assert item.comuna == "Ñuñoa"
    assert item.gastos_comunes_clp == 180000
    assert item.dormitorios == 3 and item.m2_utiles == 86.0 and item.bodega is True
    assert item.lat == -33.455 and item.lon == -70.595


def test_houm_yapo_and_m2_thousands_parsers():
    from src.connectors.houm import HoumConnector
    from src.connectors.yapo import YapoConnector
    from src.normalizer import parse_m2_attribute

    assert parse_m2_attribute("1.429 mt2") == 1429.0
    assert parse_m2_attribute("80,04 m²") == 80.04
    assert parse_m2_attribute("115.5 m2") == 115.5

    perfil = load_perfil()

    # Houm Casa 4D Ñuñoa
    houm_item = HoumConnector(perfil)._parse_card(
        {
            "href": "/cl/arriendo-casa-región-metropolitana/ñuñoa/180867",
            "text": "Anterior | Siguiente | $600.000 | / | mes | 100 m² | 4 | 1 | Casa | Ñuñoa, Región Metropolitana",
            "img": "",
        },
        "casa",
        None,
    )
    assert houm_item is not None
    assert houm_item.comuna == "Ñuñoa" and houm_item.tipo_propiedad == "casa"
    assert houm_item.precio_monto == 600000.0 and houm_item.dormitorios == 4 and houm_item.m2_utiles == 100.0

    # Houm Depto con GC aprox.
    houm_depto = HoumConnector(perfil)._parse_card(
        {
            "href": "/cl/arriendo-departamento-región-metropolitana/providencia/166229",
            "text": "Anterior | Siguiente | $980.000 | / | mes | $140.000 Gastos comunes aprox. | 82 m² | 3 | 2 | Departamento | Providencia, Región Metropolitana",
            "img": "",
        },
        "departamento",
        None,
    )
    assert houm_depto is not None
    assert houm_depto.gastos_comunes_clp == 140000 and houm_depto.dormitorios == 3 and houm_depto.m2_utiles == 82.0

    # Yapo con GC reales y publicador dueño directo
    yapo_item = YapoConnector(perfil)._parse_card(
        {
            "href": "/bienes-raices-alquiler-apartamentos/depto-3d-2b-nunoa/33287369",
            "text": "Previous slide | Next slide | LUIS | $ 950.000 | + | $ 150.000 Gastos comunes | Región Metropolitana, Ñuñoa | 3 Dormitorios | 2 Baños | 85 m² | Depto 3D 2B con bodega",
            "img": "",
        },
        "departamento",
        None,
    )
    assert yapo_item is not None
    assert yapo_item.comuna == "Ñuñoa" and yapo_item.precio_monto == 950000.0
    assert yapo_item.gastos_comunes_clp == 150000 and yapo_item.dormitorios == 3 and yapo_item.m2_utiles == 85.0
    assert yapo_item.bodega is True and yapo_item.publicador == "LUIS"

    # Yapo: descartar regiones fuera de RM y botones UI como "WhatsApp" como título
    yapo_biobio = YapoConnector(perfil)._parse_card(
        {
            "href": "/bienes-raices-alquiler-casas/casa-chiguayante/99999999",
            "text": "Previous slide | $ 900.000 | Biobío, Chiguayante | 4 Dormitorios | 2 Baños | 120 m² | Casa en Chiguayante",
            "img": "",
        },
        "casa",
        None,
    )
    assert yapo_biobio is None

    # Normalizador: slug 'unoa' (Fuenzalida) -> 'Ñuñoa', y 'San Pedro de la Paz' NO es RM 'San Pedro'
    assert normalize_comuna("unoa") == "Ñuñoa"
    assert normalize_comuna("san pedro de la paz") != "San Pedro"


def test_quality_filters_comuna_resolution_and_conservative_dedup(tmp_path):
    """Valida filtros de calidad, piso de precio, comuna vs título y dedup conservador (solo Regla A)."""
    from src.deduplicator import collapse_safe_duplicates, compute_strong_dedup_key
    from src.normalizer import resolve_comuna_with_title
    from src.notifier import build_daily_email

    perfil = load_perfil()

    # 1. Piso mínimo de precio (rechaza errores de carga $71 y $124.698; acepta $340.000 real)
    ev_71 = evaluate_property(
        {"titulo": "6d5b Piso Completo En Barrio El Golf", "tipo_propiedad": "departamento", "comuna": "Las Condes", "precio_clp": 71, "dormitorios": 6, "m2_utiles": 256},
        perfil,
    )
    assert ev_71.incluida is False and ev_71.cumple_precio is False

    ev_124k = evaluate_property(
        {"titulo": "DEPTO CON HERMOSA VISTA A LA CORDILLERA", "tipo_propiedad": "departamento", "comuna": "Las Condes", "precio_clp": 124698, "dormitorios": 3, "m2_utiles": 165},
        perfil,
    )
    assert ev_124k.incluida is False and ev_124k.cumple_precio is False

    ev_340k = evaluate_property(
        {"titulo": "SE ARRIENDA DEPTO DE 3 DORMITORIO Y 1 BAÑO EN SAN MIGUEL", "tipo_propiedad": "departamento", "comuna": "San Miguel", "precio_clp": 340000, "dormitorios": 3},
        perfil,
    )
    assert ev_340k.incluida is True

    # 2. Exclusiones por título (piezas, roomies, oficinas, uso mixto comercial, diarios)
    for bad_title in (
        "Arriendo de habitacion en Ñuñoa con espacios comunes",
        "Roomie&Casa/ Solo mujer/ Casa amplia de dos pisos",
        "Departamento para Oficina",
        "Arriendo Casa Uso Oficina Peñalolen",
        "Hermosa Casa Habitacional o Comercial Ñuñoa",
        "arriendo casa las condes diario eventos despedidas",
        "Arriendo De Casa Comercial Ubicada En Larapinta",
    ):
        ev = evaluate_property(
            {"titulo": bad_title, "tipo_propiedad": "casa", "comuna": "Ñuñoa", "precio_clp": 900000, "dormitorios": 4, "m2_utiles": 120},
            perfil,
        )
        assert ev.incluida is False, f"Debió excluir: {bad_title}"

    # 3. Casos legítimos protegidos (compromiso compra, amoblado, 4 habitaciones, pieza servicio, centro comercial)
    for good_title in (
        "Arriendo con compromiso a compra! townhouse San Miguel",
        "Depto Amoblado 3D 2B a pasos de Centro Comercial Providencia",
        "Casa 4 habitaciones y pieza de servicio en Ñuñoa",
    ):
        ev = evaluate_property(
            {"titulo": good_title, "tipo_propiedad": "casa", "comuna": "Ñuñoa", "precio_clp": 1050000, "dormitorios": 4, "m2_utiles": 110},
            perfil,
        )
        assert ev.incluida is True, f"No debió excluir: {good_title} ({ev.motivos_descarte})"

    # 4. Contradicción dormitorios en título vs ficha (1 Dorm en título aunque ficha diga 3D)
    ev_1d = evaluate_property(
        {"titulo": "Mapocho 3521 Depto 1 Dorm Con Terraza", "tipo_propiedad": "departamento", "comuna": "Quinta Normal", "precio_clp": 350000, "dormitorios": 3},
        perfil,
    )
    assert ev_1d.incluida is False

    # 5. Resolución de comuna contra título (corrige errores reales, respeta calles/avenidas)
    c_pa, _ = resolve_comuna_with_title("Las Condes", "ARRIENDO LINDA CASA AISLADA 3D/3B, VILLA LAS PERDICES PUENTE ALTO")
    assert c_pa == "Puente Alto"
    c_nun, _ = resolve_comuna_with_title("Santiago", "Depto. 3d Y 2b. Ñuñoa, San Eugenio 1331")
    assert c_nun == "Ñuñoa"
    c_maipu, _ = resolve_comuna_with_title("Maipú", "ARRIENDO A UNA CUADRA CAMINO MELIPILLA")
    assert c_maipu == "Maipú"
    c_pa_av, _ = resolve_comuna_with_title("Puente Alto", "Excelente propiedad en Av La Florida con San Carlos")
    assert c_pa_av == "Puente Alto"
    # Calles, malls, colegios y barrios del sector oriente NO deben sobreescribir la comuna del portal
    assert resolve_comuna_with_title("Providencia", "EL BOSQUE / DIEGO DE ALMAGRO")[0] == "Providencia"
    assert resolve_comuna_with_title("Las Condes", "Casa en Arriendo en Alhué con Fleming")[0] == "Las Condes"
    assert resolve_comuna_with_title("Las Condes", "Depto 3d/2b A Pasos Del Portal La Reina!")[0] == "Las Condes"
    assert resolve_comuna_with_title("Las Condes", "Campanario, colegio San Miguel Arcangel")[0] == "Las Condes"
    assert resolve_comuna_with_title("Peñalolén", "Arriendo casa 3D 3B en Parque Cousiño Macul")[0] == "Peñalolén"
    assert resolve_comuna_with_title("Las Condes", "CASA EN ARRIENDO 6 D 9B COLINA MIRAVALLE")[0] == "Las Condes"

    # 6. Deduplicación conservadora (agrupa clones exactos con título específico, NO agrupa títulos genéricos)
    assert compute_strong_dedup_key({"titulo": "Casa 4D en arriendo — La Florida (Houm)", "comuna": "La Florida", "tipo_propiedad": "casa"}) is None
    assert compute_strong_dedup_key({"titulo": "Departamento en San Petersburgo", "comuna": "San Miguel", "tipo_propiedad": "departamento"}) is None

    db_path = tmp_path / "dedup_test.db"
    with PropertyDB(db_path) as db:
        r1 = db.start_run(41500.0, "test")
        c_tt = normalize_and_evaluate(
            RawListing(
                fuente_id="toctoc",
                external_id="TT-EL-LLANO",
                url="https://toctoc.com/el-llano",
                titulo="TU NUEVO HOGAR TE ESPERA EN EL CORAZÓN DE EL LLANO",
                tipo_propiedad="casa",
                comuna="San Miguel",
                precio_monto=1200000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=110,
                lat=-33.485,
                lon=-70.651,
            ),
            41500.0,
            perfil,
        )
        c_pi = normalize_and_evaluate(
            RawListing(
                fuente_id="portal_inmobiliario",
                external_id="MLC-EL-LLANO",
                url="https://portalinmobiliario.com/MLC-EL-LLANO",
                titulo="Tu Nuevo Hogar Te Espera En El Corazón De El Llano",
                tipo_propiedad="casa",
                comuna="San Miguel",
                precio_monto=1200000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=110,
            ),
            41500.0,
            perfil,
        )
        _, id_tt = db.upsert_property(c_tt, r1)
        _, id_pi = db.upsert_property(c_pi, r1)

        digest = db.get_pending_email_digest()
        assert len(digest["casas_nuevas"]) == 1
        assert len(digest["casas_nuevas"][0]["otras_fuentes"]) == 1
        assert set(digest["casas_nuevas"][0]["ids_relacionados"]) == {id_tt, id_pi}

        _, _, html = build_daily_email(digest, fecha_str="17/12/2026")
        assert "También publicado en" in html

        # Marcar todo el grupo como notificado -> si llega un tercer clon mañana, NO re-notifica
        db.mark_email_notified(digest["casas_nuevas"][0]["ids_relacionados"])
        c_clon3 = normalize_and_evaluate(
            RawListing(
                fuente_id="chilepropiedades",
                external_id="CP-EL-LLANO",
                url="https://chilepropiedades.cl/el-llano",
                titulo="Tu nuevo hogar te espera en el corazon de El Llano",
                tipo_propiedad="casa",
                comuna="San Miguel",
                precio_monto=1200000,
                moneda="CLP",
                dormitorios=3,
                m2_utiles=110,
            ),
            41500.0,
            perfil,
        )
        db.upsert_property(c_clon3, r1)
        digest2 = db.get_pending_email_digest()
        assert len(digest2["casas_nuevas"]) == 0
        assert len(digest2["clones_ya_notificados_ids"]) == 1

    # Dos deptos distintos con título genérico en la misma comuna/precio NO se colapsan
    gen_items = [
        {"id": 1, "titulo": "Departamento en San Petersburgo", "comuna": "San Miguel", "tipo_propiedad": "departamento", "precio_clp": 380000, "url": "https://a/1"},
        {"id": 2, "titulo": "Departamento en San Petersburgo", "comuna": "San Miguel", "tipo_propiedad": "departamento", "precio_clp": 380000, "url": "https://a/2"},
    ]
    assert len(collapse_safe_duplicates(gen_items)) == 2
