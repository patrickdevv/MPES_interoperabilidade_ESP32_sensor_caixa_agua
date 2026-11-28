"""Simula a placa de uma torre: manda leituras ao Firebase e executa os comandos.

Usa o mesmo firmware/src/firebase.py da placa, com a conta da torre, então passa
pelas mesmas regras de acesso. Serve para testar o dashboard sem a placa.

Por padrão grava SÓ no emulador local (veja firebase/emulador.py): o banco real,
que o dashboard publicado mostra, fica só com dados das placas de verdade.

Uso, a partir da raiz do repositório (precisa do pacote requests):
    python3 firebase/simular_torre.py torre-a            # no emulador local
    python3 firebase/simular_torre.py torre-a --rapido   # histórico a cada 5 s

Gravar no banco real só como plano B da apresentação, se uma placa falhar, e sabendo
que os dados simulados vão aparecer para todos:
    SENHA_PLACA=... python3 firebase/simular_torre.py torre-a --producao
"""
import os
import random
import re
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "firmware", "src"))
import firebase  # noqa: E402
import requests  # noqa: E402


class SoEmulador:
    """Desvia as chamadas do firebase.py para o emulador deste computador.

    Qualquer endereço que não seja o login ou o banco do Firebase é recusado, para o
    modo local nunca alcançar o projeto real por engano."""

    def _url(self, url):
        if url.startswith("https://identitytoolkit.googleapis.com/"):
            return "http://127.0.0.1:9099/" + url[len("https://"):]
        m = re.match(r"https://([^./]+)\.firebaseio\.com/(.*)", url)
        if m:
            caminho, _, consulta = m.group(2).partition("?")
            return f"http://127.0.0.1:9000/{caminho}?ns={m.group(1)}" + (f"&{consulta}" if consulta else "")
        raise RuntimeError(f"modo local recusou um endereço de fora: {url}")

    def post(self, url, **kw):
        return requests.post(self._url(url), **kw)

    def request(self, metodo, url, **kw):
        return requests.request(metodo, self._url(url), **kw)

ESTADO_A_CADA = 5      # s, o máximo do RF04
HISTORICO_A_CADA = 30  # s, como na especificação


def configuracao():
    # aceita o JSON gerado pela CLI e o trecho do console, que vem sem aspas nas chaves
    texto = open(os.path.join(RAIZ, "dashboard", "config.js")).read()
    achados = {}
    for campo in ("apiKey", "databaseURL"):
        m = re.search(r"""["']?%s["']?\s*:\s*["']([^"']+)["']""" % campo, texto)
        if not m:
            sys.exit(f"dashboard/config.js sem o campo {campo}. Copie a configuração do app web do console.")
        achados[campo] = m.group(1)
    return achados["apiKey"], achados["databaseURL"]


def estado_de(nivel, limite):
    if nivel <= limite:
        return "critico"
    if nivel <= limite + 25:
        return "alerta"
    return "normal"


def main():
    torre = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "torre-b"
    rapido = "--rapido" in sys.argv
    producao = "--producao" in sys.argv
    chave, banco = configuracao()
    if producao:
        if "SENHA_PLACA" not in os.environ:
            sys.exit("No banco real, a senha da placa vem de SENHA_PLACA.")
        senha = os.environ["SENHA_PLACA"]
        print("ATENÇÃO: gravando no banco REAL. Os dados simulados vão aparecer no dashboard publicado.")
    else:
        firebase.requests = SoEmulador()
        senha = "local123456"  # a conta só existe no emulador (firebase/emulador.py)
    fb = firebase.Firebase(chave, banco, torre + "@condominio-exemplo.com", senha, torre)

    limite = fb.ler_config().get("limite", 25)
    nivel = random.uniform(55, 80)
    s = {"nivel": nivel, "limite": limite, "estado": estado_de(nivel, limite), "bomba": False,
         "temperatura": random.uniform(23, 26), "umidade": random.uniform(55, 65), "luz": 8.0,
         "ultimo_evento": None, "t_hist": 0.0, "t_amostra": 0.0, "inicio": time.time(), "seq": 0,
         "boot": random.randint(1, 40)}
    print(f"{torre}: simulando no {'banco REAL' if producao else 'emulador local'}. Ctrl+C para parar.")
    while True:
        try:
            ciclo(fb, s, rapido)
        except Exception as erro:  # Wi-Fi oscilando, 401 ou 5xx: registra e tenta de novo, sem derrubar o plano B
            print(f"falha, tentando de novo em {ESTADO_A_CADA} s: {erro}")
        time.sleep(ESTADO_A_CADA)


def diagnostico_simulado(s):
    """O que o firmware/src/diagnostico.py manda, inventado, para a aba Diagnóstico do dashboard."""
    up = int(time.time() - s["inicio"])
    bloco = random.randint(30, 52) * 1024
    m = {"boot": s["boot"], "uptime": up, "causa": "pwron", "suspeita": "energia: desligou ou brownout (simulado)",
         "heapLivre": random.randint(40, 60) * 1024, "idfLivre": bloco + 20000, "idfBloco": bloco, "idfMin": 24 * 1024,
         "flashLivre": 1200 * 1024, "rssi": random.randint(-80, -55), "wifiQuedas": up // 600, "reqOk": up // 3,
         "reqFalha": up // 90, "erros": {"memoria": up // 200, "timeout": up // 300} if up > 300 else None,
         "latMedia": random.randint(900, 1800), "latMax": random.randint(2000, 6000), "lacoMax": random.randint(20, 400),
         "fase": "ocioso", "faseS": 0, "versao": "simulado", "ts": firebase.AGORA_SERVIDOR}
    extra = {"diag": m}
    if s["seq"] == 0:
        extra["boots/%05d" % s["boot"]] = {"ts": firebase.AGORA_SERVIDOR, "boot": s["boot"], "causa": "pwron",
                                            "suspeita": m["suspeita"], "foraS": 12, "anterior": {"u": 3400, "f": "PATCH / tls"}}
    if time.time() - s["t_amostra"] >= 60:
        s["t_amostra"] = time.time()
        s["seq"] += 1
        extra["logs/%05d-%05d" % (s["boot"], s["seq"])] = {"ts": firebase.AGORA_SERVIDOR, "k": "amostra", "b": s["boot"],
                                                            "u": up, **{k: m[k] for k in ("idfBloco", "idfMin", "heapLivre", "rssi", "latMax", "lacoMax", "flashLivre")}}
    return extra


def ciclo(fb, s, rapido):
    """Um ciclo de 5 s: atualiza a caixa, manda o estado e o histórico e executa os comandos."""
    # a caixa esvazia com o consumo; a bomba (automática ou por comando) enche
    if s["nivel"] < s["limite"] + 5:
        s["bomba"] = True
    if s["nivel"] > 95:
        s["bomba"] = False
    s["nivel"] = max(0.0, min(100.0, s["nivel"] + (4.0 if s["bomba"] else -random.uniform(0.8, 2.2))))
    s["temperatura"] += random.uniform(-0.15, 0.15)
    s["umidade"] = max(30.0, min(95.0, s["umidade"] + random.uniform(-0.6, 0.6)))
    vibracao = random.uniform(55, 75) if s["bomba"] else random.uniform(2, 8)
    som = random.uniform(45, 60) if s["bomba"] else random.uniform(5, 15)
    nivel = round(s["nivel"])

    novo = estado_de(s["nivel"], s["limite"])
    if novo != s["estado"]:
        tipo = {"critico": "nivel_critico", "alerta": "nivel_alerta", "normal": "normalizado"}[novo]
        s["ultimo_evento"] = fb.registrar_evento(tipo, nivel)
        print(f"evento {tipo} em {nivel}%")
        s["estado"] = novo

    leitura = {"nivel": nivel, "temperatura": round(s["temperatura"], 1), "umidade": round(s["umidade"]),
               "luz": round(s["luz"]), "som": round(som), "vibracao": round(vibracao)}
    fb.enviar_estado({**leitura, "limite": s["limite"], "estado": s["estado"], "bombaLigada": s["bomba"],
                      "simulado": True}, rssi=-60, extra=diagnostico_simulado(s))
    if time.time() - s["t_hist"] >= (5 if rapido else HISTORICO_A_CADA):
        fb.gravar_historico(leitura)
        s["t_hist"] = time.time()

    for cid, cmd in fb.comandos_pendentes().items():
        tipo, valor = cmd.get("tipo"), cmd.get("valor")
        if tipo == "limite":
            s["limite"] = int(valor)
            fb.gravar_limite(s["limite"], "dashboard")
        elif tipo == "mensagem":
            print(f"mensagem no display: {valor}")
        elif tipo == "reconhecer" and s["ultimo_evento"]:
            fb.reconhecer_evento(s["ultimo_evento"])
        elif tipo == "bomba":
            s["bomba"] = bool(valor)
        fb.confirmar(cid)
        print(f"comando {tipo} = {valor}: executado")
    print(f"nivel {nivel}% ({s['estado']}), bomba {'ligada' if s['bomba'] else 'desligada'}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
