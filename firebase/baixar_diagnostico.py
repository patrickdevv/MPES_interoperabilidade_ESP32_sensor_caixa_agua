"""Baixa o diagnóstico de uma torre e resume o que derruba a placa.

Lê devices/{torre}/diag, boots e logs (o que o firmware/src/diagnostico.py manda) com a
conta da administradora, salva tudo em logs/ (JSON e CSV) e mostra o resumo: causas dos
reinícios, quedas do Wi-Fi e motivo, falhas da nuvem por classe, memória para o TLS, laço
travado, flash e as pistas.

Uso, da raiz do repositório:
    EMAIL_ADMIN=... SENHA_ADMIN=... python3 firebase/baixar_diagnostico.py torre-a
    python3 firebase/baixar_diagnostico.py torre-a --local         # emulador (admin@local.test)
    python3 firebase/baixar_diagnostico.py --arquivo logs/placa-.../diag.log   # log da flash (USB)
    ... --ultimos 2000      # quantos logs baixar (padrão 1000, os mais recentes)
"""
import argparse
import collections
import csv
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOCO_TLS = 36 * 1024     # o TLS precisa de ~33 KB contínuos; abaixo disso a conexão falha


def campo(texto, nome):
    return re.search(r"""["']?%s["']?\s*:\s*["']([^"']+)["']""" % nome, texto).group(1)


def pedir(metodo, url, corpo=None):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    r = urllib.request.Request(url, data=dados, method=metodo, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return json.loads(resp.read() or "null")
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %d em %s: %s" % (e.code, url.split("?")[0], e.read().decode()[:120]))
    except urllib.error.URLError as e:
        sys.exit("Sem resposta de %s: %s" % (url.split("?")[0], e))


def baixar(torre, local, ultimos):
    if local:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import emulador
        auth, banco, chave, ns = emulador.AUTH, emulador.BANCO, "local", emulador.NS
        email, senha = "admin@local.test", emulador.SENHA
    else:
        if "EMAIL_ADMIN" not in os.environ or "SENHA_ADMIN" not in os.environ:
            sys.exit("Informe a conta da administradora: EMAIL_ADMIN=... SENHA_ADMIN=...")
        cfg = open(os.path.join(RAIZ, "dashboard", "config.js")).read()
        auth, chave, ns = "https://identitytoolkit.googleapis.com/v1", campo(cfg, "apiKey"), None
        banco = campo(cfg, "databaseURL").rstrip("/")
        email, senha = os.environ["EMAIL_ADMIN"], os.environ["SENHA_ADMIN"]
    token = pedir("POST", "%s/accounts:signInWithPassword?key=%s" % (auth, chave),
                  {"email": email, "password": senha, "returnSecureToken": True})["idToken"]

    def get(caminho, **q):
        q = {k: v for k, v in dict(q, auth=token, ns=ns).items() if v is not None}
        return pedir("GET", "%s/devices/%s/%s.json?%s" % (banco, torre, caminho, urllib.parse.urlencode(q)))

    diag = get("diag")
    boots = get("boots", orderBy='"ts"', limitToLast=100) or {}
    logs = get("logs", orderBy='"ts"', limitToLast=ultimos) or {}
    status = get("status")
    return diag, sorted(boots.values(), key=lambda b: b.get("ts") or 0), \
        sorted(logs.values(), key=lambda l: (l.get("ts") or 0, l.get("b") or 0, l.get("u") or 0)), status


def ler_arquivo(caminho):
    logs = []
    for linha in open(caminho, encoding="utf-8", errors="replace"):
        linha = linha.strip()
        if linha.startswith("{"):
            try:
                logs.append(json.loads(linha))
            except ValueError:
                pass
    # o log da flash não tem a tabela boots: cada evento "boot" faz as vezes dela
    boots = [dict(l, boot=l.get("b")) for l in logs if l.get("k") == "boot"]
    return None, boots, logs, None


def quando(ms):
    return datetime.datetime.fromtimestamp(ms / 1000).strftime("%d/%m %H:%M:%S") if ms else "?"


def kb(v):
    return "--" if v is None else "%d KB" % (v // 1024)


def categoria(causa, suspeita=""):
    s = suspeita or ""
    if causa == "pwron":
        return "energia"
    if causa == "wdt":
        return "travamento"
    if causa == "soft":
        return "reinicio proprio" if s.startswith("a placa reiniciou") else "panico"
    return causa or "?"


def pistas(boots, logs, diag):
    """As mesmas pistas da aba Diagnóstico do dashboard (dashboard/regras.js)."""
    p = []
    cats = collections.Counter(categoria(b.get("causa"), b.get("suspeita")) for b in boots)
    n = sum(cats.values())
    if n:
        if cats["energia"] >= max(1, n // 3):
            fora = [b.get("foraS") for b in boots if b.get("causa") == "pwron" and b.get("foraS") is not None]
            curtos = sum(1 for f in fora if f < 30)
            p.append("ENERGIA: %d de %d reinicios por queda de energia/brownout%s. Teste outra fonte e "
                     "outro cabo, tire o rele do mesmo hub USB e rode o firmware/monitorar_serial.py "
                     "(mostra 'Brownout detector was triggered')." % (
                         cats["energia"], n, " (%d voltaram em menos de 30 s: cara de brownout)" % curtos if curtos else ""))
        if cats["travamento"]:
            fases = collections.Counter(((b.get("anterior") or {}).get("f") or "?") for b in boots if b.get("causa") == "wdt")
            p.append("TRAVAMENTO: %d reinicios pelo watchdog; fase mais comum: %s." % (cats["travamento"], fases.most_common(1)[0][0]))
        if cats["reinicio proprio"]:
            p.append("NUVEM: a placa se reiniciou %d vezes por nuvem parada/excecao (veja 'suspeita')." % cats["reinicio proprio"])
        if cats["panico"]:
            p.append("PANICO: %d reinicios por erro do sistema (veja o erro.log / excecao do boot)." % cats["panico"])
    blocos = [l.get("idfBloco") for l in logs if l.get("idfBloco")] + ([diag["idfBloco"]] if diag and diag.get("idfBloco") else [])
    falhas = collections.Counter(l.get("classe") for l in logs if l.get("k") == "req_falha")
    if blocos and min(blocos) < BLOCO_TLS:
        p.append("MEMORIA: o maior bloco livre chegou a %s (o TLS precisa de ~33 KB)%s." % (
            kb(min(blocos)), "; %d falhas por memoria" % falhas["memoria"] if falhas["memoria"] else ""))
    quedas = collections.Counter(l.get("motivo") for l in logs if l.get("k") == "wifi_caiu")
    if quedas:
        motivo, q = quedas.most_common(1)[0]
        p.append("WI-FI: %d quedas; motivo mais comum: %s (%d)." % (sum(quedas.values()), motivo, q))
    rssi = [l.get("rssiMin") or l.get("rssi") for l in logs if l.get("k") == "amostra" and (l.get("rssiMin") or l.get("rssi"))]
    if rssi and min(rssi) <= -78:
        p.append("SINAL: o RSSI chegou a %d dBm (abaixo de -75 a conexao fica instavel; aproxime o roteador)." % min(rssi))
    if falhas:
        classe, q = falhas.most_common(1)[0]
        p.append("NUVEM: falhas por classe %s; a maior e %s (%d)." % (dict(falhas), classe, q))
    presas = [l for l in logs if l.get("k") == "rede_presa"]
    if presas:
        p.append("REDE PRESA: %d requisicoes passaram de 20 s; fases: %s." % (
            len(presas), dict(collections.Counter(l.get("fase") for l in presas))))
    flash = [l.get("flashLivre") for l in logs if l.get("flashLivre")]
    if flash and min(flash) < 64 * 1024:
        p.append("ARMAZENAMENTO: so %s livres na flash." % kb(min(flash)))
    return p or ["Nada de anormal nos dados baixados (deixe a placa rodar mais tempo)."]


def resumo(diag, boots, logs, status):
    print("\n===== reinicios (%d) =====" % len(boots))
    for b in boots[-25:]:
        ant = b.get("anterior") or {}
        print("  boot %-4s %s  %-6s fora %-7s antes: up %-6s fase %-22s  %s" % (
            b.get("boot"), quando(b.get("inicio") or b.get("ts") or b.get("t")), b.get("causa"),
            "%ss" % b["foraS"] if b.get("foraS") is not None else "?", ant.get("u", "?"),
            str(ant.get("f", "?"))[:22], b.get("suspeita", "")))
        if b.get("excecao"):
            print("        excecao: %s" % b["excecao"].strip().splitlines()[-1][:110])
    tipos = collections.Counter(l.get("k") for l in logs)
    print("\n===== eventos (%d logs) =====" % len(logs))
    for k, n in tipos.most_common():
        print("  %-14s %d" % (k, n))
    am = [l for l in logs if l.get("k") == "amostra"]
    if am:
        def faixa(nome):
            v = [l[nome] for l in am if l.get(nome) is not None]
            return "min %s / max %s" % (min(v), max(v)) if v else "--"
        print("\n===== amostras (%d, uma por minuto) =====" % len(am))
        for nome in ("idfBloco", "idfMin", "heapLivre", "rssi", "rssiMin", "latMax", "lacoMax", "flashLivre", "tempChip"):
            print("  %-11s %s" % (nome, faixa(nome)))
    if diag:
        print("\n===== agora (diag) =====")
        print("  boot %s, ligada ha %ss, causa %s: %s" % (diag.get("boot"), diag.get("uptime"), diag.get("causa"), diag.get("suspeita")))
        print("  memoria: bloco %s, min ja visto %s, heap python %s; flash %s" % (
            kb(diag.get("idfBloco")), kb(diag.get("idfMin")), kb(diag.get("heapLivre")), kb(diag.get("flashLivre"))))
        print("  wi-fi: %s canal %s, rssi %s, quedas %s (ultima: %s), txpower %s" % (
            diag.get("ssid"), diag.get("canal"), diag.get("rssi"), diag.get("wifiQuedas"), diag.get("wifiMotivo"), diag.get("txpower")))
        print("  nuvem: %s ok, %s falhas %s; ultimo erro: %s" % (diag.get("reqOk"), diag.get("reqFalha"), diag.get("erros") or {}, diag.get("ultimoErro")))
        print("  fase da rede: %s ha %ss; visto pelo banco: %s" % (diag.get("fase"), diag.get("faseS"), quando(diag.get("ts"))))
    if status:
        print("  status.vistoPorUltimo: %s" % quando(status.get("vistoPorUltimo")))
    print("\n===== pistas =====")
    for linha in pistas(boots, logs, diag):
        print("  - " + linha)


def salvar(torre, diag, boots, logs):
    os.makedirs(os.path.join(RAIZ, "logs"), exist_ok=True)
    base = os.path.join(RAIZ, "logs", "diagnostico-%s-%s" % (torre, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump({"diag": diag, "boots": boots, "logs": logs}, f, ensure_ascii=False, indent=1)
    chaves = ["ts", "b", "u", "k"] + sorted({k for l in logs for k in l} - {"ts", "b", "u", "k", "t"})
    with open(base + "-logs.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data_hora"] + chaves)
        for l in logs:
            w.writerow([quando(l.get("ts") or l.get("t"))] + [json.dumps(l[k], ensure_ascii=False) if isinstance(l.get(k), (dict, list)) else l.get(k, "") for k in chaves])
    print("Salvo: %s.json e %s-logs.csv" % (base, base))


def main():
    ap = argparse.ArgumentParser(description="Baixa e resume o diagnostico de uma torre")
    ap.add_argument("torre", nargs="?", default="torre-a")
    ap.add_argument("--local", action="store_true", help="emulador local")
    ap.add_argument("--arquivo", help="analisar um diag.log copiado da placa (firmware/baixar_log.sh)")
    ap.add_argument("--ultimos", type=int, default=1000)
    a = ap.parse_args()
    if a.arquivo:
        diag, boots, logs, status = ler_arquivo(a.arquivo)
    else:
        diag, boots, logs, status = baixar(a.torre, a.local, a.ultimos)
        salvar(a.torre, diag, boots, logs)
    resumo(diag, boots, logs, status)


if __name__ == "__main__":
    main()
