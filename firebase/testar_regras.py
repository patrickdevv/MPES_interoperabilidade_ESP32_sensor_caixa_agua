"""Testa as regras do banco entrando como cada conta, pela API REST.

Uso, a partir da raiz do repositório:
    SENHA_PLACA=... EMAIL_ADMIN=... SENHA_ADMIN=... python3 firebase/testar_regras.py dashboard/config.js

As senhas vêm do ambiente e nunca ficam no código. Os testes gravam na torre-a;
depois, apague os dados de teste pelo console ou com
    npx firebase-tools database:remove /devices
"""
import json, os, re, sys, urllib.request, urllib.error

cfg = open(sys.argv[1]).read()
KEY = re.search(r'"apiKey":\s*"([^"]+)"', cfg).group(1)
DB = re.search(r'"databaseURL":\s*"([^"]+)"', cfg).group(1).rstrip("/")

def req(metodo, url, corpo=None):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(url, data=dados, method=metodo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:80]

def login(email, senha):
    s, d = req("POST", f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={KEY}",
               {"email": email, "password": senha, "returnSecureToken": True})
    assert s == 200, f"login de {email} falhou: {s} {d}"
    return d["idToken"]

placa = login("torre-a@condominio-exemplo.com", os.environ["SENHA_PLACA"])
admin = login(os.environ["EMAIL_ADMIN"], os.environ["SENHA_ADMIN"])
T = {".sv": "timestamp"}
falhas = 0

def caso(nome, esperado, metodo, caminho, token=None, corpo=None):
    global falhas
    url = f"{DB}/{caminho}.json" + (f"?auth={token}" if token else "")
    s, d = req(metodo, url, corpo)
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
sys.exit(1 if falhas else 0)
