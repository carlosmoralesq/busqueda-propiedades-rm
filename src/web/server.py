"""Micro-servidor HTTP local para interactuar con el visor y guardar estados/notas en SQLite."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

from ..config_loader import DB_PATH, OUTPUT_DIR, load_censo, load_perfil
from ..dashboard_generator import generate_dashboard_html
from ..db import PropertyDB
from ..link_builder import build_assisted_links


def serve_dashboard(host: str = "127.0.0.1", port: int = 8765) -> None:
    dashboard_file = OUTPUT_DIR / "dashboard.html"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            print(f"[web] {self.address_string()} - {format % args}")

        def _send_json(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in ("/", "/dashboard.html"):
                if not dashboard_file.exists():
                    self._send_json(404, {"error": "Aún no se ha generado output/dashboard.html. Ejecuta 'run' primero."})
                    return
                content = dashboard_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            self._send_json(404, {"error": "Ruta no encontrada"})

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path.startswith("/api/property/"):
                try:
                    prop_id = int(path.split("/")[-1])
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length).decode("utf-8")
                    data = json.loads(raw) if raw else {}

                    with PropertyDB(DB_PATH) as db:
                        db.update_user_state(
                            prop_id,
                            estado_usuario=data.get("estado_usuario"),
                            notas=data.get("notas"),
                            calificacion=data.get("calificacion"),
                        )
                        perfil = load_perfil()
                        censo = load_censo()
                        generate_dashboard_html(
                            propiedades=db.get_properties(only_active=True),
                            fuentes=db.get_fuentes(),
                            assisted_links=build_assisted_links(perfil, censo),
                            ultima_corrida=db.get_latest_run(),
                            perfil=perfil,
                        )
                    self._send_json(200, {"ok": True, "id": prop_id})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return
            self._send_json(404, {"error": "Endpoint no encontrado"})

    server = HTTPServer((host, port), Handler)
    print(f"Visor interactivo disponible en: http://{host}:{port}")
    print("Presiona Ctrl+C para detener el servidor.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
    finally:
        server.server_close()
