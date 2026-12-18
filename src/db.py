"""Capa de persistencia SQLite (fuente única de verdad, historial de precios y estados del usuario)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from .config_loader import DB_PATH
from .deduplicator import (
    collapse_safe_duplicates,
    compute_fingerprint,
    compute_strong_dedup_key,
    should_group_duplicates,
)
from .filter_engine import evaluate_property
from .normalizer import build_google_maps_url, resolve_comuna_with_title

ESTADOS_USUARIO_VALIDOS = ("nueva", "revisada", "interesante", "contactada", "visitada", "descartada")


class PropertyDB:
    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "PropertyDB":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS uf_cache (
                fecha TEXT PRIMARY KEY,
                valor_clp REAL NOT NULL,
                origen TEXT NOT NULL,
                actualizado_en TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS fuentes (
                id TEXT PRIMARY KEY,
                nombre TEXT NOT NULL,
                categoria TEXT NOT NULL,
                url_base TEXT,
                url_arriendo_rm TEXT,
                instagram TEXT,
                estado_censo TEXT NOT NULL,
                metodo_extraccion TEXT NOT NULL,
                prioridad INTEGER DEFAULT 2,
                ultima_corrida_ok TEXT,
                ultimo_conteo INTEGER DEFAULT 0,
                ultimo_error TEXT
            );

            CREATE TABLE IF NOT EXISTS corridas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha_inicio TEXT NOT NULL,
                fecha_fin TEXT,
                uf_usada REAL,
                uf_origen TEXT,
                total_procesadas INTEGER DEFAULT 0,
                nuevas INTEGER DEFAULT 0,
                cambios_precio INTEGER DEFAULT 0,
                bajas INTEGER DEFAULT 0,
                errores TEXT
            );

            CREATE TABLE IF NOT EXISTS propiedades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fuente_id TEXT NOT NULL,
                external_id TEXT NOT NULL,
                url TEXT NOT NULL,
                titulo TEXT NOT NULL,
                tipo_propiedad TEXT DEFAULT 'desconocido',
                comuna TEXT,
                barrio_sector TEXT,
                direccion_referencial TEXT,
                lat REAL,
                lon REAL,
                ubicacion_precision TEXT DEFAULT 'sin_ubicacion',
                google_maps_url TEXT,
                moneda_original TEXT DEFAULT 'CLP',
                precio_original REAL,
                precio_clp INTEGER,
                gastos_comunes_clp INTEGER,
                costo_total_estimado_clp INTEGER,
                es_gasto_comun_estimado INTEGER DEFAULT 0,
                dormitorios INTEGER,
                banos INTEGER,
                m2_utiles REAL,
                m2_totales REAL,
                estacionamientos INTEGER,
                bodega INTEGER,
                imagen_url TEXT,
                publicador TEXT,
                descripcion_corta TEXT,
                fecha_publicacion TEXT,
                detalle_enriquecido INTEGER DEFAULT 0,
                cumple_perfil INTEGER DEFAULT 1,
                cumple_precio INTEGER DEFAULT 1,
                es_comuna_prioritaria INTEGER DEFAULT 0,
                prioridad_orden INTEGER DEFAULT 99,
                datos_faltantes_json TEXT DEFAULT '[]',
                motivos_descarte_json TEXT DEFAULT '[]',
                fingerprint_dedup TEXT,
                primera_vez_vista TEXT NOT NULL,
                ultima_vez_vista TEXT NOT NULL,
                primera_corrida_id INTEGER,
                ultima_corrida_id INTEGER,
                corridas_ausente INTEGER DEFAULT 0,
                activa INTEGER DEFAULT 1,
                cambio_precio_reciente_clp INTEGER DEFAULT 0,
                notificada_email INTEGER DEFAULT 0,
                precio_notificado_clp INTEGER,
                ultima_verificacion_url TEXT,
                motivo_baja TEXT,
                fecha_baja TEXT,
                estado_usuario TEXT DEFAULT 'nueva',
                notas TEXT DEFAULT '',
                calificacion INTEGER,
                UNIQUE(fuente_id, external_id)
            );

            CREATE TABLE IF NOT EXISTS historial_precios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                propiedad_id INTEGER NOT NULL REFERENCES propiedades(id) ON DELETE CASCADE,
                fecha TEXT NOT NULL,
                precio_clp INTEGER NOT NULL,
                precio_original REAL,
                moneda_original TEXT
            );

            CREATE TABLE IF NOT EXISTS historial_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha_utc TEXT NOT NULL,
                fecha_chile TEXT NOT NULL,
                asunto TEXT NOT NULL,
                destinatarios TEXT NOT NULL,
                deptos_nuevos INTEGER DEFAULT 0,
                casas_nuevas INTEGER DEFAULT 0,
                bajadas_precio INTEGER DEFAULT 0,
                enviado INTEGER DEFAULT 0,
                motivo TEXT DEFAULT ''
            );

            CREATE INDEX IF NOT EXISTS idx_prop_activa_prio
                ON propiedades (activa, cumple_perfil, es_comuna_prioritaria DESC, prioridad_orden ASC);
            CREATE INDEX IF NOT EXISTS idx_prop_fingerprint
                ON propiedades (fingerprint_dedup);
            """
        )
        # Migración automática segura para bases existentes sin columnas nuevas
        cols = {row["name"] for row in self.conn.execute("PRAGMA table_info(propiedades)").fetchall()}
        if "fecha_publicacion" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN fecha_publicacion TEXT")
        if "detalle_enriquecido" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN detalle_enriquecido INTEGER DEFAULT 0")
        if "notificada_email" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN notificada_email INTEGER DEFAULT 0")
            # Marcar propiedades históricas ya existentes como notificadas para evitar spam en el primer correo
            self.conn.execute("UPDATE propiedades SET notificada_email = 1")
        if "precio_notificado_clp" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN precio_notificado_clp INTEGER")
            self.conn.execute("UPDATE propiedades SET precio_notificado_clp = precio_clp WHERE notificada_email = 1")
        if "ultima_verificacion_url" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN ultima_verificacion_url TEXT")
        if "motivo_baja" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN motivo_baja TEXT")
        if "fecha_baja" not in cols:
            self.conn.execute("ALTER TABLE propiedades ADD COLUMN fecha_baja TEXT")
        self.conn.commit()

    # --- UF Cache ---
    def get_uf_for_date(self, fecha: str) -> float | None:
        row = self.conn.execute("SELECT valor_clp FROM uf_cache WHERE fecha = ?", (fecha,)).fetchone()
        return float(row["valor_clp"]) if row else None

    def get_latest_uf(self) -> float | None:
        row = self.conn.execute(
            "SELECT valor_clp FROM uf_cache ORDER BY fecha DESC LIMIT 1"
        ).fetchone()
        return float(row["valor_clp"]) if row else None

    def save_uf_for_date(self, fecha: str, valor_clp: float, origen: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """
            INSERT INTO uf_cache (fecha, valor_clp, origen, actualizado_en)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(fecha) DO UPDATE SET
                valor_clp = excluded.valor_clp,
                origen = excluded.origen,
                actualizado_en = excluded.actualizado_en
            """,
            (fecha, valor_clp, origen, now),
        )
        self.conn.commit()

    # --- Fuentes ---
    def sync_fuentes(self, fuentes: list[dict[str, Any]]) -> None:
        for f in fuentes:
            self.conn.execute(
                """
                INSERT INTO fuentes (id, nombre, categoria, url_base, url_arriendo_rm, instagram,
                                     estado_censo, metodo_extraccion, prioridad)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    nombre = excluded.nombre,
                    categoria = excluded.categoria,
                    url_base = excluded.url_base,
                    url_arriendo_rm = excluded.url_arriendo_rm,
                    instagram = excluded.instagram,
                    estado_censo = excluded.estado_censo,
                    metodo_extraccion = excluded.metodo_extraccion,
                    prioridad = excluded.prioridad
                """,
                (
                    f["id"],
                    f["nombre"],
                    f["categoria"],
                    f.get("url_base"),
                    f.get("url_arriendo_rm"),
                    f.get("instagram"),
                    f.get("estado_censo", "candidata"),
                    f.get("metodo_extraccion", "pendiente"),
                    f.get("prioridad", 2),
                ),
            )
        self.conn.commit()

    def update_fuente_run_status(self, fuente_id: str, conteo: int, error: str | None = None) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        if error is None:
            self.conn.execute(
                "UPDATE fuentes SET ultima_corrida_ok = ?, ultimo_conteo = ?, ultimo_error = NULL WHERE id = ?",
                (now, conteo, fuente_id),
            )
        else:
            self.conn.execute(
                "UPDATE fuentes SET ultimo_error = ? WHERE id = ?",
                (error, fuente_id),
            )
        self.conn.commit()

    # --- Corridas ---
    def start_run(self, uf_usada: float, uf_origen: str) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO corridas (fecha_inicio, uf_usada, uf_origen) VALUES (?, ?, ?)",
            (now, uf_usada, uf_origen),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(
        self,
        corrida_id: int,
        total_procesadas: int,
        nuevas: int,
        cambios_precio: int,
        bajas: int,
        errores: list[str],
    ) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """
            UPDATE corridas
            SET fecha_fin = ?, total_procesadas = ?, nuevas = ?,
                cambios_precio = ?, bajas = ?, errores = ?
            WHERE id = ?
            """,
            (now, total_procesadas, nuevas, cambios_precio, bajas, json.dumps(errores, ensure_ascii=False), corrida_id),
        )
        self.conn.commit()

    def get_latest_run(self) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM corridas ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    # --- Propiedades ---
    def upsert_property(self, record: dict[str, Any], corrida_id: int) -> tuple[str, int]:
        """
        Inserta o actualiza una propiedad preservando estado_usuario, notas y calificacion.
        Devuelve (evento, propiedad_id) donde evento es 'nueva' | 'cambio_precio' | 'actualizada'.
        """
        now = datetime.now().isoformat(timespec="seconds")
        existing = self.conn.execute(
            """
            SELECT id, precio_clp, detalle_enriquecido, gastos_comunes_clp,
                   costo_total_estimado_clp, es_gasto_comun_estimado,
                   ubicacion_precision, google_maps_url,
                   cumple_perfil, datos_faltantes_json, motivos_descarte_json
            FROM propiedades WHERE fuente_id = ? AND external_id = ?
            """,
            (record["fuente_id"], record["external_id"]),
        ).fetchone()

        bodega_int = None if record.get("bodega") is None else (1 if record["bodega"] else 0)

        if existing is None:
            cur = self.conn.execute(
                """
                INSERT INTO propiedades (
                    fuente_id, external_id, url, titulo, tipo_propiedad,
                    comuna, barrio_sector, direccion_referencial, lat, lon,
                    ubicacion_precision, google_maps_url,
                    moneda_original, precio_original, precio_clp,
                    gastos_comunes_clp, costo_total_estimado_clp, es_gasto_comun_estimado,
                    dormitorios, banos, m2_utiles, m2_totales, estacionamientos, bodega,
                    imagen_url, publicador, descripcion_corta, fecha_publicacion, detalle_enriquecido,
                    cumple_perfil, cumple_precio, es_comuna_prioritaria, prioridad_orden,
                    datos_faltantes_json, motivos_descarte_json, fingerprint_dedup,
                    primera_vez_vista, ultima_vez_vista, primera_corrida_id, ultima_corrida_id,
                    corridas_ausente, activa, cambio_precio_reciente_clp
                ) VALUES (
                    ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, 0,
                    ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?, ?,
                    0, 1, 0
                )
                """,
                (
                    record["fuente_id"],
                    record["external_id"],
                    record["url"],
                    record["titulo"],
                    record.get("tipo_propiedad", "desconocido"),
                    record.get("comuna"),
                    record.get("barrio_sector"),
                    record.get("direccion_referencial"),
                    record.get("lat"),
                    record.get("lon"),
                    record.get("ubicacion_precision", "sin_ubicacion"),
                    record.get("google_maps_url"),
                    record.get("moneda_original", "CLP"),
                    record.get("precio_original"),
                    record.get("precio_clp"),
                    record.get("gastos_comunes_clp"),
                    record.get("costo_total_estimado_clp"),
                    1 if record.get("es_gasto_comun_estimado") else 0,
                    record.get("dormitorios"),
                    record.get("banos"),
                    record.get("m2_utiles"),
                    record.get("m2_totales"),
                    record.get("estacionamientos"),
                    bodega_int,
                    record.get("imagen_url"),
                    record.get("publicador"),
                    record.get("descripcion_corta"),
                    record.get("fecha_publicacion"),
                    1 if record.get("cumple_perfil") else 0,
                    1 if record.get("cumple_precio") else 0,
                    1 if record.get("es_comuna_prioritaria") else 0,
                    record.get("prioridad_orden", 99),
                    json.dumps(record.get("datos_faltantes", []), ensure_ascii=False),
                    json.dumps(record.get("motivos_descarte", []), ensure_ascii=False),
                    record.get("fingerprint_dedup"),
                    now,
                    now,
                    corrida_id,
                    corrida_id,
                ),
            )
            prop_id = int(cur.lastrowid)
            if record.get("precio_clp") is not None:
                self.conn.execute(
                    """
                    INSERT INTO historial_precios (propiedad_id, fecha, precio_clp, precio_original, moneda_original)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (prop_id, now, record["precio_clp"], record.get("precio_original"), record.get("moneda_original")),
                )
            self.conn.commit()
            return "nueva", prop_id

        prop_id = int(existing["id"])
        old_price = existing["precio_clp"]
        new_price = record.get("precio_clp")
        delta = 0
        evento = "actualizada"

        # Registrar cambio de precio significativo (> $5.000 CLP para evitar micro-fluctuaciones diarias de UF)
        if old_price is not None and new_price is not None and abs(new_price - old_price) >= 5000:
            delta = int(new_price - old_price)
            evento = "cambio_precio"
            self.conn.execute(
                """
                INSERT INTO historial_precios (propiedad_id, fecha, precio_clp, precio_original, moneda_original)
                VALUES (?, ?, ?, ?, ?)
                """,
                (prop_id, now, new_price, record.get("precio_original"), record.get("moneda_original")),
            )

        # Preservar enriquecimiento previo de ficha si ya se había consultado y el precio no cambió
        ya_enriquecido = bool(existing["detalle_enriquecido"])
        prec_rank = {"exacta": 4, "calle": 3, "barrio": 2, "comuna": 1, "sin_ubicacion": 0}
        old_prec = existing["ubicacion_precision"] or "sin_ubicacion"
        new_prec = record.get("ubicacion_precision", "sin_ubicacion")
        use_new_geo = prec_rank.get(new_prec, 0) >= prec_rank.get(old_prec, 0)

        costo_total = record.get("costo_total_estimado_clp")
        es_gc_est = 1 if record.get("es_gasto_comun_estimado") else 0
        cumple_p = 1 if record.get("cumple_perfil") else 0
        datos_f_json = json.dumps(record.get("datos_faltantes", []), ensure_ascii=False)
        motivos_d_json = json.dumps(record.get("motivos_descarte", []), ensure_ascii=False)

        if ya_enriquecido and delta == 0:
            if record.get("gastos_comunes_clp") is None and existing["gastos_comunes_clp"] is not None:
                costo_total = existing["costo_total_estimado_clp"]
                es_gc_est = existing["es_gasto_comun_estimado"]
            cumple_p = existing["cumple_perfil"]
            datos_f_json = existing["datos_faltantes_json"]
            motivos_d_json = existing["motivos_descarte_json"]

        self.conn.execute(
            """
            UPDATE propiedades SET
                url = ?, titulo = ?, tipo_propiedad = ?,
                comuna = COALESCE(?, comuna),
                barrio_sector = COALESCE(?, barrio_sector),
                direccion_referencial = COALESCE(?, direccion_referencial),
                lat = COALESCE(?, lat),
                lon = COALESCE(?, lon),
                ubicacion_precision = ?,
                google_maps_url = ?,
                moneda_original = ?, precio_original = ?, precio_clp = ?,
                gastos_comunes_clp = COALESCE(?, gastos_comunes_clp),
                costo_total_estimado_clp = ?,
                es_gasto_comun_estimado = ?,
                dormitorios = COALESCE(?, dormitorios),
                banos = COALESCE(?, banos),
                m2_utiles = COALESCE(?, m2_utiles),
                m2_totales = COALESCE(?, m2_totales),
                estacionamientos = COALESCE(?, estacionamientos),
                bodega = COALESCE(?, bodega),
                imagen_url = COALESCE(?, imagen_url),
                publicador = COALESCE(?, publicador),
                descripcion_corta = COALESCE(?, descripcion_corta),
                fecha_publicacion = COALESCE(?, fecha_publicacion),
                cumple_perfil = ?, cumple_precio = ?,
                es_comuna_prioritaria = ?, prioridad_orden = ?,
                datos_faltantes_json = ?, motivos_descarte_json = ?,
                fingerprint_dedup = ?,
                ultima_vez_vista = ?, ultima_corrida_id = ?,
                corridas_ausente = 0, activa = 1,
                cambio_precio_reciente_clp = CASE WHEN ? != 0 THEN ? ELSE cambio_precio_reciente_clp END
            WHERE id = ?
            """,
            (
                record["url"],
                record["titulo"],
                record.get("tipo_propiedad", "desconocido"),
                record.get("comuna"),
                record.get("barrio_sector"),
                record.get("direccion_referencial"),
                record.get("lat"),
                record.get("lon"),
                new_prec if use_new_geo else old_prec,
                record.get("google_maps_url") if use_new_geo else existing["google_maps_url"],
                record.get("moneda_original", "CLP"),
                record.get("precio_original"),
                record.get("precio_clp"),
                record.get("gastos_comunes_clp"),
                costo_total,
                es_gc_est,
                record.get("dormitorios"),
                record.get("banos"),
                record.get("m2_utiles"),
                record.get("m2_totales"),
                record.get("estacionamientos"),
                bodega_int,
                record.get("imagen_url"),
                record.get("publicador"),
                record.get("descripcion_corta"),
                record.get("fecha_publicacion"),
                cumple_p,
                1 if record.get("cumple_precio") else 0,
                1 if record.get("es_comuna_prioritaria") else 0,
                record.get("prioridad_orden", 99),
                datos_f_json,
                motivos_d_json,
                record.get("fingerprint_dedup"),
                now,
                corrida_id,
                delta,
                delta,
                prop_id,
            ),
        )
        self.conn.commit()
        return evento, prop_id

    def get_properties_pending_enrichment(
        self, fuentes_permitidas: tuple[str, ...], limit: int = 180
    ) -> list[dict[str, Any]]:
        """Obtiene propiedades activas que cumplen presupuesto y aún no han sido enriquecidas desde su ficha."""
        placeholders = ",".join("?" for _ in fuentes_permitidas)
        rows = self.conn.execute(
            f"""
            SELECT * FROM propiedades
            WHERE activa = 1
              AND cumple_precio = 1
              AND cumple_perfil = 1
              AND COALESCE(detalle_enriquecido, 0) = 0
              AND fuente_id IN ({placeholders})
            ORDER BY es_comuna_prioritaria DESC, prioridad_orden ASC,
                     COALESCE(costo_total_estimado_clp, precio_clp, 999999999) ASC
            LIMIT ?
            """,
            (*fuentes_permitidas, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def apply_enrichment(self, prop_id: int, fields: dict[str, Any]) -> None:
        """Aplica los datos extraídos de la ficha individual y marca detalle_enriquecido = 1."""
        bodega_val = fields.get("bodega")
        bodega_int = None if bodega_val is None else (1 if bodega_val else 0)
        self.conn.execute(
            """
            UPDATE propiedades SET
                gastos_comunes_clp = COALESCE(?, gastos_comunes_clp),
                costo_total_estimado_clp = COALESCE(?, costo_total_estimado_clp),
                es_gasto_comun_estimado = ?,
                fecha_publicacion = COALESCE(?, fecha_publicacion),
                estacionamientos = COALESCE(?, estacionamientos),
                bodega = COALESCE(?, bodega),
                m2_utiles = COALESCE(?, m2_utiles),
                lat = COALESCE(?, lat),
                lon = COALESCE(?, lon),
                ubicacion_precision = COALESCE(?, ubicacion_precision),
                google_maps_url = COALESCE(?, google_maps_url),
                cumple_perfil = ?,
                datos_faltantes_json = ?,
                motivos_descarte_json = ?,
                detalle_enriquecido = 1
            WHERE id = ?
            """,
            (
                fields.get("gastos_comunes_clp"),
                fields.get("costo_total_estimado_clp"),
                1 if fields.get("es_gasto_comun_estimado") else 0,
                fields.get("fecha_publicacion"),
                fields.get("estacionamientos"),
                bodega_int,
                fields.get("m2_utiles"),
                fields.get("lat"),
                fields.get("lon"),
                fields.get("ubicacion_precision"),
                fields.get("google_maps_url"),
                1 if fields.get("cumple_perfil") else 0,
                json.dumps(fields.get("datos_faltantes", []), ensure_ascii=False),
                json.dumps(fields.get("motivos_descarte", []), ensure_ascii=False),
                prop_id,
            ),
        )
        self.conn.commit()

    def mark_missing_for_source(self, fuente_id: str, corrida_id: int, max_ausencias: int = 2) -> int:
        """Incrementa contador de ausencias para avisos no vistos en una fuente automática exitosa."""
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """
            UPDATE propiedades
            SET corridas_ausente = corridas_ausente + 1
            WHERE fuente_id = ? AND activa = 1 AND (ultima_corrida_id IS NULL OR ultima_corrida_id < ?)
            """,
            (fuente_id, corrida_id),
        )
        cur = self.conn.execute(
            """
            UPDATE propiedades
            SET activa = 0,
                motivo_baja = COALESCE(motivo_baja, 'ausente_en_listado'),
                fecha_baja = COALESCE(fecha_baja, ?)
            WHERE fuente_id = ? AND activa = 1 AND corridas_ausente >= ?
            """,
            (now, fuente_id, max_ausencias),
        )
        self.conn.commit()
        return cur.rowcount

    def get_properties_for_availability_check(
        self, fuentes_permitidas: tuple[str, ...], hours_stale: int = 20, limit: int = 100
    ) -> list[dict[str, Any]]:
        """Obtiene propiedades activas cuya vigencia de URL conviene re-verificar."""
        placeholders = ",".join("?" for _ in fuentes_permitidas)
        rows = self.conn.execute(
            f"""
            SELECT id, fuente_id, url, titulo, comuna, ultima_verificacion_url
            FROM propiedades
            WHERE activa = 1
              AND cumple_perfil = 1
              AND fuente_id IN ({placeholders})
              AND (
                    ultima_verificacion_url IS NULL
                    OR datetime(ultima_verificacion_url) <= datetime('now', 'localtime', ?)
              )
            ORDER BY es_comuna_prioritaria DESC, prioridad_orden ASC,
                     COALESCE(ultima_verificacion_url, '1970-01-01') ASC
            LIMIT ?
            """,
            (*fuentes_permitidas, f"-{int(hours_stale)} hours", limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_url_verified(self, prop_id: int) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "UPDATE propiedades SET ultima_verificacion_url = ? WHERE id = ?",
            (now, prop_id),
        )
        self.conn.commit()

    def deactivate_property(self, prop_id: int, motivo: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            """
            UPDATE propiedades
            SET activa = 0,
                motivo_baja = ?,
                fecha_baja = ?,
                ultima_verificacion_url = ?
            WHERE id = ?
            """,
            (motivo, now, now, prop_id),
        )
        self.conn.commit()

    def apply_remote_states(self, states_map: dict[str, dict[str, Any]]) -> int:
        """Sincroniza en SQLite los estados/notas editados desde PC o celular en Google Sheets."""
        updated = 0
        for prop_key, payload in (states_map or {}).items():
            if ":" not in prop_key:
                continue
            fuente_id, external_id = prop_key.split(":", 1)
            estado = payload.get("estado_usuario")
            notas = payload.get("notas")
            if estado is not None and estado not in ESTADOS_USUARIO_VALIDOS:
                estado = None
            if estado is None and notas is None:
                continue
            cur = self.conn.execute(
                """
                UPDATE propiedades
                SET estado_usuario = COALESCE(?, estado_usuario),
                    notas = COALESCE(?, notas)
                WHERE fuente_id = ? AND external_id = ?
                """,
                (estado, notas, fuente_id, external_id),
            )
            if cur.rowcount > 0:
                updated += 1
        self.conn.commit()
        return updated

    def get_pending_email_digest(self, sample_if_empty: bool = False) -> dict[str, Any]:
        """Obtiene propiedades nuevas y bajadas de precio en las 6 comunas prioritarias pendientes de correo."""
        base_select = """
            SELECT p.*, f.nombre AS fuente_nombre
            FROM propiedades p
            LEFT JOIN fuentes f ON f.id = p.fuente_id
        """
        order_sql = """
            ORDER BY p.prioridad_orden ASC,
                     COALESCE(p.costo_total_estimado_clp, p.precio_clp, 999999999) ASC,
                     p.primera_vez_vista DESC
        """

        deptos_nuevos = [
            dict(r)
            for r in self.conn.execute(
                f"""
                {base_select}
                WHERE p.activa = 1 AND p.cumple_perfil = 1 AND p.es_comuna_prioritaria = 1
                  AND COALESCE(p.notificada_email, 0) = 0
                  AND p.tipo_propiedad = 'departamento'
                  AND COALESCE(p.estado_usuario, 'nueva') != 'descartada'
                {order_sql}
                """
            ).fetchall()
        ]
        casas_nuevas = [
            dict(r)
            for r in self.conn.execute(
                f"""
                {base_select}
                WHERE p.activa = 1 AND p.cumple_perfil = 1 AND p.es_comuna_prioritaria = 1
                  AND COALESCE(p.notificada_email, 0) = 0
                  AND p.tipo_propiedad = 'casa'
                  AND COALESCE(p.estado_usuario, 'nueva') != 'descartada'
                {order_sql}
                """
            ).fetchall()
        ]
        bajadas = [
            dict(r)
            for r in self.conn.execute(
                f"""
                {base_select}
                WHERE p.activa = 1 AND p.cumple_perfil = 1 AND p.es_comuna_prioritaria = 1
                  AND COALESCE(p.notificada_email, 0) = 1
                  AND p.precio_notificado_clp IS NOT NULL
                  AND p.precio_clp IS NOT NULL
                  AND p.precio_clp <= (p.precio_notificado_clp - 15000)
                  AND COALESCE(p.estado_usuario, 'nueva') != 'descartada'
                {order_sql}
                """
            ).fetchall()
        ]

        # Claves seguras (título específico + comuna + tipo) ya notificadas anteriormente
        notified_strong_keys = {
            r[0]
            for r in self.conn.execute(
                """
                SELECT DISTINCT fingerprint_dedup
                FROM propiedades
                WHERE activa = 1 AND cumple_perfil = 1
                  AND COALESCE(notificada_email, 0) = 1
                  AND fingerprint_dedup LIKE 't_%'
                """
            ).fetchall()
            if r[0]
        }

        clones_ya_notificados_ids: list[int] = []

        def _filter_and_collapse(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
            filtrados: list[dict[str, Any]] = []
            for item in items:
                skey = compute_strong_dedup_key(item)
                if skey and skey in notified_strong_keys:
                    if item.get("id") is not None:
                        clones_ya_notificados_ids.append(item["id"])
                    continue
                filtrados.append(item)
            return collapse_safe_duplicates(filtrados)

        deptos_nuevos = _filter_and_collapse(deptos_nuevos)
        casas_nuevas = _filter_and_collapse(casas_nuevas)
        bajadas = collapse_safe_duplicates(bajadas)

        if sample_if_empty and not deptos_nuevos and not casas_nuevas:
            deptos_nuevos = collapse_safe_duplicates([
                dict(r)
                for r in self.conn.execute(
                    f"""
                    {base_select}
                    WHERE p.activa = 1 AND p.cumple_perfil = 1 AND p.es_comuna_prioritaria = 1
                      AND p.tipo_propiedad = 'departamento'
                      AND COALESCE(p.estado_usuario, 'nueva') != 'descartada'
                    {order_sql}
                    LIMIT 8
                    """
                ).fetchall()
            ])[:5]
            casas_nuevas = collapse_safe_duplicates([
                dict(r)
                for r in self.conn.execute(
                    f"""
                    {base_select}
                    WHERE p.activa = 1 AND p.cumple_perfil = 1 AND p.es_comuna_prioritaria = 1
                      AND p.tipo_propiedad = 'casa'
                      AND COALESCE(p.estado_usuario, 'nueva') != 'descartada'
                    {order_sql}
                    LIMIT 8
                    """
                ).fetchall()
            ])[:5]

        total_activas_prio = self.conn.execute(
            """
            SELECT tipo_propiedad, COUNT(*) AS cnt
            FROM propiedades
            WHERE activa = 1 AND cumple_perfil = 1 AND es_comuna_prioritaria = 1
              AND COALESCE(estado_usuario, 'nueva') != 'descartada'
            GROUP BY tipo_propiedad
            """
        ).fetchall()
        activas_map = {r["tipo_propiedad"]: r["cnt"] for r in total_activas_prio}

        bajas_24h = self.conn.execute(
            """
            SELECT COUNT(*) FROM propiedades
            WHERE activa = 0 AND fecha_baja IS NOT NULL
              AND datetime(fecha_baja) >= datetime('now', 'localtime', '-24 hours')
            """
        ).fetchone()[0]

        return {
            "departamentos_nuevos": deptos_nuevos,
            "casas_nuevas": casas_nuevas,
            "bajadas_precio": bajadas,
            "clones_ya_notificados_ids": clones_ya_notificados_ids,
            "stats": {
                "activas_deptos_prio": activas_map.get("departamento", 0),
                "activas_casas_prio": activas_map.get("casa", 0),
                "bajas_ultimas_24h": int(bajas_24h or 0),
            },
        }

    def re_evaluate_all_active(self, perfil: dict[str, Any]) -> dict[str, Any]:
        """
        Re-evalúa todas las propiedades activas en SQLite contra el perfil actual
        (corrige comunas desde título, aplica nuevos filtros de calidad y recalcula fingerprints).
        """
        rows = [dict(r) for r in self.conn.execute("SELECT * FROM propiedades WHERE activa = 1").fetchall()]
        antes_perfil = sum(1 for r in rows if r.get("cumple_perfil"))
        despues_perfil = 0
        excluidas: list[dict[str, Any]] = []
        rescatadas: list[dict[str, Any]] = []
        comunas_corregidas: list[dict[str, Any]] = []

        for r in rows:
            old_comuna = r.get("comuna")
            new_comuna, nota_comuna = resolve_comuna_with_title(old_comuna, r.get("titulo"))
            gmaps_url = r.get("google_maps_url")
            precision = r.get("ubicacion_precision")
            if new_comuna and new_comuna != old_comuna:
                comunas_corregidas.append(
                    {
                        "id": r["id"],
                        "fuente_id": r["fuente_id"],
                        "antes": old_comuna,
                        "despues": new_comuna,
                        "titulo": (r.get("titulo") or "")[:70],
                    }
                )
                if precision != "exacta":
                    gmaps_url, precision = build_google_maps_url(
                        lat=r.get("lat"),
                        lon=r.get("lon"),
                        direccion=r.get("direccion_referencial"),
                        barrio=r.get("barrio_sector"),
                        comuna=new_comuna,
                    )

            prop_eval = dict(r)
            prop_eval["comuna"] = new_comuna
            if prop_eval.get("bodega") is not None:
                prop_eval["bodega"] = bool(prop_eval["bodega"])

            ev = evaluate_property(prop_eval, perfil)
            fp = compute_fingerprint(prop_eval) if should_group_duplicates(prop_eval) else None
            was_in = bool(r.get("cumple_perfil"))
            now_in = bool(ev.incluida)
            if now_in:
                despues_perfil += 1
            if was_in and not now_in:
                excluidas.append(
                    {
                        "id": r["id"],
                        "fuente_id": r["fuente_id"],
                        "comuna": new_comuna,
                        "precio_clp": r.get("precio_clp"),
                        "titulo": (r.get("titulo") or "")[:70],
                        "motivos": ev.motivos_descarte,
                    }
                )
            elif not was_in and now_in:
                rescatadas.append(
                    {
                        "id": r["id"],
                        "fuente_id": r["fuente_id"],
                        "comuna": new_comuna,
                        "precio_clp": r.get("precio_clp"),
                        "titulo": (r.get("titulo") or "")[:70],
                    }
                )

            self.conn.execute(
                """
                UPDATE propiedades SET
                    comuna = ?,
                    google_maps_url = ?,
                    ubicacion_precision = ?,
                    costo_total_estimado_clp = ?,
                    es_gasto_comun_estimado = ?,
                    cumple_perfil = ?,
                    cumple_precio = ?,
                    es_comuna_prioritaria = ?,
                    prioridad_orden = ?,
                    datos_faltantes_json = ?,
                    motivos_descarte_json = ?,
                    fingerprint_dedup = ?
                WHERE id = ?
                """,
                (
                    new_comuna,
                    gmaps_url,
                    precision,
                    ev.costo_total_estimado_clp,
                    1 if ev.es_gasto_comun_estimado else 0,
                    1 if now_in else 0,
                    1 if ev.cumple_precio else 0,
                    1 if ev.es_comuna_prioritaria else 0,
                    ev.prioridad_orden,
                    json.dumps(ev.datos_faltantes, ensure_ascii=False),
                    json.dumps(ev.motivos_descarte, ensure_ascii=False),
                    fp,
                    r["id"],
                ),
            )

        self.conn.commit()
        return {
            "evaluadas": len(rows),
            "antes_en_perfil": antes_perfil,
            "despues_en_perfil": despues_perfil,
            "excluidas_nuevas": len(excluidas),
            "rescatadas": len(rescatadas),
            "comunas_corregidas": len(comunas_corregidas),
            "detalle_excluidas": excluidas,
            "detalle_comunas": comunas_corregidas,
        }

    def mark_email_notified(self, prop_ids: list[int]) -> None:
        if not prop_ids:
            return
        placeholders = ",".join("?" for _ in prop_ids)
        self.conn.execute(
            f"""
            UPDATE propiedades
            SET notificada_email = 1,
                precio_notificado_clp = precio_clp
            WHERE id IN ({placeholders})
            """,
            prop_ids,
        )
        self.conn.commit()

    def log_email_event(
        self,
        fecha_utc: str,
        fecha_chile: str,
        asunto: str,
        destinatarios: list[str],
        deptos_nuevos: int,
        casas_nuevas: int,
        bajadas_precio: int,
        enviado: bool,
        motivo: str = "",
    ) -> int:
        cur = self.conn.execute(
            """
            INSERT INTO historial_emails (
                fecha_utc, fecha_chile, asunto, destinatarios,
                deptos_nuevos, casas_nuevas, bajadas_precio, enviado, motivo
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                fecha_utc,
                fecha_chile,
                asunto,
                ", ".join(destinatarios),
                deptos_nuevos,
                casas_nuevas,
                bajadas_precio,
                1 if enviado else 0,
                motivo,
            ),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def get_email_history(self, limit: int = 30) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM historial_emails ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def was_email_sent_today(self, chile_date_yyyy_mm_dd: str) -> bool:
        """Retorna True si ya existe un correo enviado con éxito hoy (hora Chile)."""
        row = self.conn.execute(
            """
            SELECT COUNT(*) FROM historial_emails
            WHERE enviado = 1 AND fecha_chile LIKE ?
            """,
            (f"{chile_date_yyyy_mm_dd}%",),
        ).fetchone()
        return bool(row and row[0] > 0)

    def update_user_state(
        self,
        propiedad_id: int,
        estado_usuario: str | None = None,
        notas: str | None = None,
        calificacion: int | None = None,
    ) -> None:
        if estado_usuario is not None and estado_usuario not in ESTADOS_USUARIO_VALIDOS:
            raise ValueError(f"Estado inválido: {estado_usuario}")
        updates = []
        params: list[Any] = []
        if estado_usuario is not None:
            updates.append("estado_usuario = ?")
            params.append(estado_usuario)
        if notas is not None:
            updates.append("notas = ?")
            params.append(notas)
        if calificacion is not None:
            updates.append("calificacion = ?")
            params.append(calificacion)
        if not updates:
            return
        params.append(propiedad_id)
        self.conn.execute(f"UPDATE propiedades SET {', '.join(updates)} WHERE id = ?", params)
        self.conn.commit()

    def get_properties(self, only_active: bool = True, only_matching: bool = False) -> list[dict[str, Any]]:
        """Obtiene propiedades ordenadas: comunas prioritarias primero, luego precio total."""
        where = []
        if only_active:
            where.append("p.activa = 1")
        if only_matching:
            where.append("p.cumple_perfil = 1")
        where_sql = f"WHERE {' AND '.join(where)}" if where else ""

        rows = self.conn.execute(
            f"""
            SELECT p.*,
                   f.nombre AS fuente_nombre,
                   f.categoria AS fuente_categoria,
                   (SELECT COUNT(*) FROM propiedades p2
                    WHERE p2.fingerprint_dedup IS NOT NULL
                      AND p2.fingerprint_dedup = p.fingerprint_dedup
                      AND p2.activa = 1) AS total_en_grupo_dedup
            FROM propiedades p
            LEFT JOIN fuentes f ON f.id = p.fuente_id
            {where_sql}
            ORDER BY
                p.cumple_perfil DESC,
                p.es_comuna_prioritaria DESC,
                p.prioridad_orden ASC,
                COALESCE(p.costo_total_estimado_clp, p.precio_clp, 999999999) ASC,
                p.primera_vez_vista DESC
            """
        ).fetchall()

        result = []
        for r in rows:
            d = dict(r)
            d["datos_faltantes"] = json.loads(d.get("datos_faltantes_json") or "[]")
            d["motivos_descarte"] = json.loads(d.get("motivos_descarte_json") or "[]")
            result.append(d)
        return result

    def get_price_history(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT h.fecha, p.titulo, p.comuna, p.tipo_propiedad, p.fuente_id,
                   h.precio_clp, h.precio_original, h.moneda_original, p.url
            FROM historial_precios h
            JOIN propiedades p ON p.id = h.propiedad_id
            ORDER BY h.fecha DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def get_fuentes(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM fuentes ORDER BY estado_censo ASC, prioridad ASC, nombre ASC"
        ).fetchall()
        return [dict(r) for r in rows]
