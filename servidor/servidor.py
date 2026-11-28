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
import re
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
PLACAS = BASE / "placas.json"   # cadastro de placas autorizadas (MAC -> dispositivo_id)
MAC_RE = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
FAIXAS = (25, 50, 75, 100)

ONLINE_S = 15  # sem leituras por mais que isso, a caixa é considerada offline

_lock = threading.Lock()
_assinantes = set()  # filas dos clientes SSE conectados
# Proteção contra nome duplicado: cada dispositivo_id pertence à placa (IP de origem) que o
# está usando. Enquanto ela estiver online, leituras de outra placa com o mesmo nome são
# recusadas (409) e o conflito é avisado no dashboard.
_donos = {}      # dispositivo_id -> (origem, datetime da última leitura aceita)
_conflitos = {}  # dispositivo_id -> {"dispositivo_id", "origem", "dono", "em"}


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
        colunas = [r[1] for r in con.execute("PRAGMA table_info(leitura)")]
        for nome, tipo in (("origem", "TEXT"), ("temperatura_c", "REAL"),
                           ("luminosidade_pct", "INTEGER"), ("luz_bruta", "INTEGER")):
            if nome not in colunas:
                con.execute("ALTER TABLE leitura ADD COLUMN %s %s" % (nome, tipo))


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
    amb = {}
    for campo, minimo, maximo, inteiro in (("temperatura_c", -40, 125, False),
                                           ("luminosidade_pct", 0, 100, True),
                                           ("luz_bruta", 0, 65535, True)):
        v = d.get(campo)
        if v is None:
            amb[campo] = None
            continue
        ok_tipo = isinstance(v, int) if inteiro else isinstance(v, (int, float))
        if isinstance(v, bool) or not ok_tipo or not minimo <= v <= maximo:
            raise ErroValidacao("%s deve ser %s entre %s e %s" % (
                campo, "inteiro" if inteiro else "número", minimo, maximo))
        amb[campo] = v
    placa = d.get("placa_id")
    if placa is not None:
        placa = str(placa).strip().lower()
        if not MAC_RE.match(placa):
            raise ErroValidacao("placa_id deve ser um MAC no formato aa:bb:cc:dd:ee:ff")
    return disp, nivel, faixa, faixa == 25, seq, placa, amb


class ErroNaoAutorizado(Exception):
    pass


_recusas_logadas = set()


def autorizar(disp, placa, ip):
    """Só aceita placas cadastradas em placas.json (lido a cada envio: dá para editar sem reiniciar).
    Sem o arquivo, qualquer placa é aceita."""
    try:
        cadastro = json.loads(PLACAS.read_text(encoding="utf-8"))["placas"]
    except FileNotFoundError:
        return
    for p in cadastro:
        if p["dispositivo_id"] != disp:
            continue
        if placa and placa == p["mac"].lower():
            return
        if not placa and p.get("ip_provisorio") == ip:
            return
    chave = (disp, placa or ip)
    if chave not in _recusas_logadas:
        _recusas_logadas.add(chave)
        print("RECUSADA: placa %s (IP %s) não está cadastrada como %s" % (placa or "sem placa_id", ip, disp))
    raise ErroNaoAutorizado("placa não cadastrada para '%s'" % disp)


def publicar(tipo, dados):
    msg = "event: %s\ndata: %s\n\n" % (tipo, json.dumps(dados, ensure_ascii=False))
    with _lock:
        for q in list(_assinantes):
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass


class ErroConflito(Exception):
    pass


def verificar_dono(disp, origem):
    """Garante que só uma placa por vez use o mesmo dispositivo_id."""
    agora_dt = datetime.now(timezone.utc)
    with _lock:
        dono = _donos.get(disp)
        if dono and dono[0] != origem and (agora_dt - dono[1]).total_seconds() < ONLINE_S:
            conflito = {"dispositivo_id": disp, "origem": origem, "dono": dono[0], "em": agora()}
            novo = disp not in _conflitos
            _conflitos[disp] = conflito
        else:
            _donos[disp] = (origem, agora_dt)
            return
    if novo:
        print("CONFLITO: %s já é usado por %s; leitura de %s recusada" % (disp, conflito["dono"], origem))
    publicar("conflito", conflito)
    raise ErroConflito("dispositivo_id '%s' já está em uso por outra placa (%s)" % (disp, conflito["dono"]))


def conflitos_recentes():
    limite = datetime.now(timezone.utc) - timedelta(seconds=ONLINE_S * 2)
    with _lock:
        return {k: v for k, v in _conflitos.items() if datetime.fromisoformat(v["em"]) >= limite}


def estado_da_faixa(faixa):
    """25% (0-25) = crítico · 50% (26-50) = alerta · 75/100% = normal."""
    return "critico" if faixa == 25 else "alerta" if faixa == 50 else "normal"


TIPO_EVENTO = {"critico": "critico_inicio", "alerta": "alerta_inicio", "normal": "normalizado"}


def registrar(d, ip=None):
    disp, nivel, faixa, critico, seq, placa, amb = validar(d)
    autorizar(disp, placa, ip)
    origem = placa or ip
    verificar_dono(disp, origem)
    with _lock, conectar() as con:
        ant = con.execute(
            "SELECT faixa_pct FROM leitura WHERE dispositivo_id = ? ORDER BY id DESC LIMIT 1", (disp,)
        ).fetchone()
        cur = con.execute(
            "INSERT INTO leitura (dispositivo_id, nivel_pct, faixa_pct, critico, seq, recebido_em, origem,"
            " temperatura_c, luminosidade_pct, luz_bruta) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (disp, nivel, faixa, int(critico), seq, agora(), origem,
             amb["temperatura_c"], amb["luminosidade_pct"], amb["luz_bruta"]),
        )
        leitura = leitura_json(con.execute("SELECT * FROM leitura WHERE id = ?", (cur.lastrowid,)).fetchone())
        evento = None
        estado_ant = estado_da_faixa(ant["faixa_pct"]) if ant else "normal"
        estado_novo = estado_da_faixa(faixa)
        if estado_novo != estado_ant:
            tipo = TIPO_EVENTO[estado_novo]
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
    conflitos = conflitos_recentes()
    por_disp = {}
    for r in hist:
        por_disp.setdefault(r["dispositivo_id"], []).append({"t": r["t"], "nivel_pct": r["nivel_pct"]})
    return {
        "agora": agora(),
        "dispositivos": [
            {"dispositivo_id": a["dispositivo_id"], "atual": leitura_json(a),
             "historico": por_disp.get(a["dispositivo_id"], []),
             "conflito": conflitos.get(a["dispositivo_id"])}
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
            self._enviar(201, registrar(corpo, self.client_address[0]))
        except ErroNaoAutorizado as e:
            self._enviar(403, {"erro": str(e)})
        except ErroConflito as e:
            self._enviar(409, {"erro": str(e)})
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
