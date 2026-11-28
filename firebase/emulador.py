"""Prepara o emulador local do Firebase: contas de teste e o mapa de acesso.

O emulador roda só neste computador (login na porta 9099, banco na 9000), com as
mesmas regras de firebase/database.rules.json. Nada daqui chega ao projeto real.

Uso, a partir da raiz do repositório:
    npx firebase-tools emulators:start --only auth,database     # num terminal, e deixe aberto
    python3 firebase/emulador.py                                  # noutro, uma vez por início do emulador

Contas criadas, todas com a senha local123456 (só existem no emulador):
    admin@local.test                     administradora (entra no dashboard local)
    torre-a@condominio-exemplo.com       placa da torre-a (o simulador usa esta)
    torre-b@condominio-exemplo.com       placa da torre-b
    torre-c@condominio-exemplo.com       placa da torre-c
"""
import json
import sys
import urllib.error
import urllib.request

AUTH = "http://127.0.0.1:9099/identitytoolkit.googleapis.com/v1"
BANCO = "http://127.0.0.1:9000"
NS = "caixa-dagua-54c28-default-rtdb"
SENHA = "local123456"
TORRES = ["torre-a", "torre-b", "torre-c"]


def pedir(metodo, url, corpo, cabecalhos=None):
    r = urllib.request.Request(url, data=json.dumps(corpo).encode(), method=metodo,
                               headers={"Content-Type": "application/json", **(cabecalhos or {})})
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return json.loads(resp.read() or "null")
    except urllib.error.HTTPError as e:
        return {"erro": e.read().decode()}
    except urllib.error.URLError:
        sys.exit("O emulador não respondeu. Rode antes: npx firebase-tools emulators:start --only auth,database")


def conta(email):
    """Cria a conta no emulador ou, se já existir, só devolve o UID."""
    d = pedir("POST", f"{AUTH}/accounts:signUp?key=local", {"email": email, "password": SENHA, "returnSecureToken": True})
    if "localId" not in d:
        d = pedir("POST", f"{AUTH}/accounts:signInWithPassword?key=local", {"email": email, "password": SENHA, "returnSecureToken": True})
    return d["localId"]


def main():
    acesso = {"admins": {conta("admin@local.test"): True},
              "placas": {conta(f"{t}@condominio-exemplo.com"): t for t in TORRES}}
    # "Bearer owner" é a credencial de administrador do emulador, e só existe nele
    r = pedir("PUT", f"{BANCO}/acesso.json?ns={NS}", acesso, {"Authorization": "Bearer owner"})
    if isinstance(r, dict) and "erro" in r:
        sys.exit(f"Falhou ao gravar o acesso: {r['erro']}")
    print("Emulador pronto. Dashboard local: entre com admin@local.test e a senha", SENHA)
    print("Torres:", ", ".join(TORRES))


if __name__ == "__main__":
    main()
