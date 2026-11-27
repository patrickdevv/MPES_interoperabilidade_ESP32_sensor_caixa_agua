"""Servidor do Sensor de Nível de Caixa d'Água.

Somente biblioteca padrão do Python (http.server + sqlite3), sem dependências.
Implementa o contrato em ../contrato/openapi.yaml, serve o dashboard em / e
distribui as leituras em tempo real via Server-Sent Events (/api/stream).

Uso:
    python3 servidor/servidor.py            # escuta em 0.0.0.0:8091
    python3 servidor/servidor.py --porta 9000
"""

import argparse
import json
import queue
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "dados.db"
DASHBOARD = BASE / "dashboard.html"
CONTRATO = BASE.parent / "contrato" / "openapi.yaml"
FAIXAS = (25, 50, 75, 100)

_lock = threading.Lock()
_assinantes = set()  # filas dos clientes SSE conectados


def agora():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def conectar():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def iniciar_banco():
    with conectar() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS leitura (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id TEXT NOT NULL,
                nivel_pct INTEGER NOT NULL,
                faixa_pct INTEGER NOT NULL,
                critico INTEGER NOT NULL,
                seq INTEGER,
                recebido_em TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_leitura_tempo ON leitura(recebido_em);
            CREATE TABLE IF NOT EXISTS evento (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id TEXT NOT NULL,
                tipo TEXT NOT NULL,
                nivel_pct INTEGER NOT NULL,
                ocorrido_em TEXT NOT NULL
            );
            """
        )


def leitura_json(row):
    d = dict(row)
    d["critico"] = bool(d["critico"])
    return d


class ErroValidacao(Exception):
    pass


def validar(d):
    if not isinstance(d, dict):
        raise ErroValidacao("corpo deve ser um objeto JSON")
    disp = str(d.get("dispositivo_id", "")).strip()
    if not 1 <= len(disp) <= 40:
        raise ErroValidacao("dispositivo_id deve ter entre 1 e 40 caracteres")
    nivel = d.get("nivel_pct")
    if not isinstance(nivel, int) or isinstance(nivel, bool) or not 0 <= nivel <= 100:
        raise ErroValidacao("nivel_pct deve ser inteiro entre 0 e 100")
    faixa = d.get("faixa_pct")
    if faixa not in FAIXAS:
        raise ErroValidacao("faixa_pct deve ser 25, 50, 75 ou 100")
    seq = d.get("seq")
    if seq is not None and (not isinstance(seq, int) or isinstance(seq, bool)):
        raise ErroValidacao("seq deve ser inteiro")
    return disp, nivel, faixa, faixa == 25, seq


def publicar(tipo, dados):
    msg = "event: %s\ndata: %s\n\n" % (tipo, json.dumps(dados, ensure_ascii=False))
    with _lock:
        for q in list(_assinantes):
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


def registrar(d):
    disp, nivel, faixa, critico, seq = validar(d)
    with _lock, conectar() as con:
        ant = con.execute(
            "SELECT critico FROM leitura WHERE dispositivo_id = ? ORDER BY id DESC LIMIT 1", (disp,)
        ).fetchone()
        cur = con.execute(
            "INSERT INTO leitura (dispositivo_id, nivel_pct, faixa_pct, critico, seq, recebido_em)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (disp, nivel, faixa, int(critico), seq, agora()),
        )
        leitura = leitura_json(con.execute("SELECT * FROM leitura WHERE id = ?", (cur.lastrowid,)).fetchone())
        evento = None
        era_critico = bool(ant["critico"]) if ant else False
        if critico != era_critico:
            tipo = "critico_inicio" if critico else "critico_fim"
            cur = con.execute(
                "INSERT INTO evento (dispositivo_id, tipo, nivel_pct, ocorrido_em) VALUES (?, ?, ?, ?)",
                (disp, tipo, nivel, leitura["recebido_em"]),
            )
            evento = dict(con.execute("SELECT * FROM evento WHERE id = ?", (cur.lastrowid,)).fetchone())
    publicar("leitura", leitura)
    if evento:
        print("ALERTA:", evento["tipo"], "(%d%%)" % nivel)
        publicar("alerta", evento)
    return leitura


def estado(minutos):
    """Estado de cada caixa (dispositivo): última leitura e histórico recente."""
    desde = (datetime.now(timezone.utc) - timedelta(minutes=minutos)).isoformat(timespec="milliseconds")
    with conectar() as con:
        atuais = con.execute(
            "SELECT * FROM leitura WHERE id IN (SELECT MAX(id) FROM leitura GROUP BY dispositivo_id)"
            " ORDER BY dispositivo_id"
        ).fetchall()
        hist = con.execute(
            "SELECT dispositivo_id, recebido_em AS t, nivel_pct FROM leitura WHERE recebido_em >= ? ORDER BY id",
            (desde,),
        ).fetchall()
        eventos = con.execute("SELECT * FROM evento ORDER BY id DESC LIMIT 30").fetchall()
    por_disp = {}
    for r in hist:
        por_disp.setdefault(r["dispositivo_id"], []).append({"t": r["t"], "nivel_pct": r["nivel_pct"]})
    return {
        "agora": agora(),
        "dispositivos": [
            {"dispositivo_id": a["dispositivo_id"], "atual": leitura_json(a),
             "historico": por_disp.get(a["dispositivo_id"], [])}
            for a in atuais
        ],
        "eventos": [dict(r) for r in eventos],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "SensorAgua/1.0"
    protocol_version = "HTTP/1.1"

    def _enviar(self, status, corpo, tipo="application/json; charset=utf-8"):
        if not isinstance(corpo, (bytes, bytearray)):
            corpo = json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, fmt, *args):
        if not self.path.startswith(("/api/stream", "/api/leituras")):
            super().log_message(fmt, *args)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/dashboard.html"):
            self._enviar(200, DASHBOARD.read_bytes(), "text/html; charset=utf-8")
        elif url.path == "/openapi.yaml":
            self._enviar(200, CONTRATO.read_bytes(), "application/yaml; charset=utf-8")
        elif url.path == "/health":
            self._enviar(200, {"status": "ok", "agora": agora()})
        elif url.path == "/api/estado":
            try:
                minutos = int(parse_qs(url.query).get("minutos", ["10"])[0])
            except ValueError:
                minutos = 10
            self._enviar(200, estado(max(1, min(minutos, 1440))))
        elif url.path == "/api/stream":
            self._stream()
        else:
            self._enviar(404, {"erro": "não encontrado"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/leituras":
            self._enviar(404, {"erro": "não encontrado"})
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            corpo = json.loads(self.rfile.read(n) or b"null")
            self._enviar(201, registrar(corpo))
        except (ValueError, ErroValidacao) as e:
            self._enviar(422, {"erro": str(e)})

    def _stream(self):
        q = queue.Queue(maxsize=200)
        with _lock:
            _assinantes.add(q)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=10).encode()
                except queue.Empty:
                    msg = b": ping\n\n"
                self.wfile.write(msg)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with _lock:
                _assinantes.discard(q)
            self.close_connection = True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8091)
    args = ap.parse_args()
    iniciar_banco()
    srv = ThreadingHTTPServer(("0.0.0.0", args.porta), Handler)
    srv.daemon_threads = True
    print("Dashboard em http://localhost:%d  (API: /api/leituras, /api/estado, /api/stream)" % args.porta)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
