"""HTTP fixture embedded only in the trusted delivery demo archive."""
from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import sys
import zipfile


def serve():
    import solution
    entry = Path(sys.argv[0])
    artifact = hashlib.sha256(entry.read_bytes()).hexdigest() if zipfile.is_zipfile(entry) else None
    folder = entry if entry.is_dir() else entry.parent
    assets = {}
    for name in ("index.html", "openapi.json"):
        if artifact:
            with zipfile.ZipFile(entry) as archive:
                if name in archive.namelist():
                    assets[name] = archive.read(name)
        elif (folder / name).is_file():
            assets[name] = (folder / name).read_bytes()
    database = "registration.sqlite"
    solution.init(database)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, value, status=200):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            name = {"/": "index.html", "/openapi.json": "openapi.json"}.get(self.path)
            if name in assets:
                body = assets[name]
                self.send_response(200)
                self.send_header("Content-Type", "application/json" if name.endswith(".json")
                                 else "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            with closing(sqlite3.connect(database)) as db:
                if self.path == "/health":
                    db.execute("SELECT phone FROM accounts LIMIT 1")
                    db.execute("SELECT phone FROM events LIMIT 1")
                    self.reply(dict(ok=True, artifact=artifact))
                elif self.path == "/records":
                    self.reply({table: [r[0] for r in db.execute(f"SELECT phone FROM {table}")]
                                for table in ("accounts", "events")})
                else:
                    self.send_error(404)

        def do_POST(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if (self.path != "/register" or not 0 < size <= 4096
                        or self.headers.get_content_type() != "application/json"):
                    raise ValueError
                payload = json.loads(self.rfile.read(size))
                if (not isinstance(payload, dict) or set(payload) != {"phone", "verified"}
                        or not isinstance(payload["phone"], str) or len(payload["phone"]) > 64
                        or type(payload["verified"]) is not bool):
                    raise ValueError
            except (ValueError, RecursionError):
                self.reply({"error": "Invalid registration"}, 400)
                return
            self.reply(solution.register(database, payload["phone"], payload["verified"]))

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        Path("port.tmp").write_text(str(server.server_port), encoding="ascii")
        Path("port.tmp").replace("port")
        server.serve_forever()


if __name__ == "__main__":
    serve()

