"""Testa as regras do banco entrando como cada conta, pela API REST.

Por padrão roda SÓ no emulador local, que carrega as mesmas regras de
firebase/database.rules.json, e nada chega ao banco real. Uso, a partir da raiz:
    npx firebase-tools emulators:start --only auth,database     # num terminal, e deixe aberto
    python3 firebase/testar_regras.py                             # noutro

Para conferir as regras já publicadas, --producao roda contra o banco real com as
senhas do ambiente. O teste grava na torre-a de verdade e muda o limite dela para 30:
    SENHA_PLACA=... EMAIL_ADMIN=... SENHA_ADMIN=... python3 firebase/testar_regras.py --producao
"""
import json, os, re, sys, urllib.error, urllib.parse, urllib.request

import emulador

PRODUCAO = "--producao" in sys.argv
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def campo(texto, nome):
    # aceita o JSON da CLI e o trecho do console, que vem sem aspas nas chaves
    return re.search(r"""["']?%s["']?\s*:\s*["']([^"']+)["']""" % nome, texto).group(1)


if PRODUCAO:
    cfg = open(os.path.join(RAIZ, "dashboard", "config.js")).read()
    CHAVE, AUTH, NS = campo(cfg, "apiKey"), "https://identitytoolkit.googleapis.com/v1", None
    BANCO = campo(cfg, "databaseURL").rstrip("/")
    CONTA_PLACA = ("torre-a@condominio-exemplo.com", os.environ["SENHA_PLACA"])
    CONTA_ADMIN = (os.environ["EMAIL_ADMIN"], os.environ["SENHA_ADMIN"])
    print("ATENÇÃO: testando no banco REAL. O teste grava na torre-a e muda o limite dela para 30.\n")
else:
    emulador.main()  # cria as contas e o /acesso no emulador, ou sai avisando que ele não está de pé
    CHAVE, AUTH, BANCO, NS = "local", emulador.AUTH, emulador.BANCO, emulador.NS
    CONTA_PLACA = ("torre-a@condominio-exemplo.com", emulador.SENHA)
    CONTA_ADMIN = ("admin@local.test", emulador.SENHA)
    print()


def req(metodo, url, corpo=None):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(url, data=dados, method=metodo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:80]


def login(email, senha):
    s, d = req("POST", f"{AUTH}/accounts:signInWithPassword?key={CHAVE}",
               {"email": email, "password": senha, "returnSecureToken": True})
    assert s == 200, f"login de {email} falhou: {s} {d}"
    return d["idToken"]


placa = login(*CONTA_PLACA)
admin = login(*CONTA_ADMIN)
T = {".sv": "timestamp"}
falhas = 0


def caso(nome, esperado, metodo, caminho, token=None, corpo=None):
    global falhas
    consulta = urllib.parse.urlencode({k: v for k, v in (("ns", NS), ("auth", token)) if v})
    s, d = req(metodo, f"{BANCO}/{caminho}.json" + (f"?{consulta}" if consulta else ""), corpo)
    ok = (s == 200) == esperado
    falhas += not ok
    print(f"{'ok  ' if ok else 'FALHA'} {'permite' if esperado else 'nega   '} {nome} (HTTP {s})")
    return d


caso("sem login, ler devices", False, "GET", "devices")
caso("sem login, ler acesso", False, "GET", "acesso")
caso("placa A grava o próprio latest", True, "PUT", "devices/torre-a/latest", placa,
     {"nivel": 70, "limite": 30, "estado": "normal"})
caso("placa A grava o status", True, "PUT", "devices/torre-a/status", placa,
     {"online": True, "vistoPorUltimo": T})
caso("placa A grava o latest da torre B", False, "PUT", "devices/torre-b/latest", placa,
     {"nivel": 1, "limite": 30, "estado": "normal"})
h = caso("placa A grava no histórico", True, "POST", "devices/torre-a/history", placa,
         {"ts": T, "nivel": 70, "temperatura": 24.5, "umidade": 60})
caso("placa A reescreve um ponto do histórico", False, "PUT", f"devices/torre-a/history/{h['name']}", placa,
     {"ts": T, "nivel": 1, "temperatura": 1, "umidade": 1})
caso("placa A lê a própria torre", True, "GET", "devices/torre-a", placa)
caso("placa A lê a torre B", False, "GET", "devices/torre-b", placa)
caso("placa A lê o acesso", False, "GET", "acesso", placa)
caso("placa A cria comando", False, "POST", "devices/torre-a/commands", placa,
     {"tipo": "limite", "valor": 40, "criadoEm": T, "estado": "pendente"})
caso("placa A muda o limite para 5 (fora da faixa)", False, "PUT", "devices/torre-a/config", placa,
     {"limite": 5, "atualizadoEm": T, "origem": "placa"})
caso("placa A muda o limite para 35", True, "PUT", "devices/torre-a/config", placa,
     {"limite": 35, "atualizadoEm": T, "origem": "placa"})
caso("placa A grava o estado e o diagnóstico num PATCH só", True, "PATCH", "devices/torre-a", placa,
     {"latest": {"nivel": 70, "limite": 30, "estado": "normal"}, "status": {"online": True, "vistoPorUltimo": T},
      "diag": {"boot": 1, "uptime": 10, "causa": "pwron"},
      "boots/00001": {"ts": T, "boot": 1, "causa": "pwron"},
      "logs/00001-00001": {"ts": T, "k": "boot", "b": 1, "u": 0}})
caso("placa A grava o diagnóstico da torre B", False, "PUT", "devices/torre-b/diag", placa,
     {"boot": 1, "uptime": 10})
caso("placa A grava log sem tipo", False, "PUT", "devices/torre-a/logs/00001-00002", placa, {"ts": T})
caso("admin grava o diagnóstico", False, "PUT", "devices/torre-a/diag", admin, {"boot": 1, "uptime": 1})
caso("admin lê todas as torres", True, "GET", "devices", admin)
c = caso("admin cria comando pendente", True, "POST", "devices/torre-a/commands", admin,
         {"tipo": "mensagem", "valor": "Teste", "criadoEm": T, "estado": "pendente"})
caso("admin cria comando já executado", False, "POST", "devices/torre-a/commands", admin,
     {"tipo": "mensagem", "valor": "x", "criadoEm": T, "estado": "executado"})
caso("admin cria comando de tipo desconhecido", False, "POST", "devices/torre-a/commands", admin,
     {"tipo": "apagar", "valor": 1, "criadoEm": T, "estado": "pendente"})
caso("admin grava o latest de uma torre", False, "PUT", "devices/torre-a/latest", admin,
     {"nivel": 1, "limite": 30, "estado": "normal"})
caso("placa A confirma o comando", True, "PATCH", f"devices/torre-a/commands/{c['name']}", placa,
     {"estado": "executado", "executadoEm": T})
caso("placa A confirma o mesmo comando de novo", False, "PATCH", f"devices/torre-a/commands/{c['name']}", placa,
     {"estado": "executado", "executadoEm": T})
caso("admin muda o limite para 30", True, "PUT", "devices/torre-a/config", admin,
     {"limite": 30, "atualizadoEm": T, "origem": "dashboard"})
print("\nfalhas:", falhas)
if PRODUCAO:
    # latest e status a placa regrava no próximo ciclo; o limite fica em 30 até alguém mudar
    print("Para apagar o que o teste deixou na torre-a real (nunca /devices inteiro, que é o histórico das placas):")
    print(f"  npx firebase-tools database:remove /devices/torre-a/history/{h['name']}")
    print(f"  npx firebase-tools database:remove /devices/torre-a/commands/{c['name']}")
sys.exit(1 if falhas else 0)
