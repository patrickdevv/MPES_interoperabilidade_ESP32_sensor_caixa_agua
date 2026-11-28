"""Simula a placa de uma torre: manda leituras ao Firebase e executa os comandos.

Usa o mesmo firmware/src/firebase.py da placa, com a conta da torre, então passa
pelas mesmas regras de acesso. Serve para testar o dashboard sem a placa e como
plano B na demonstração.

Uso, a partir da raiz do repositório (precisa do pacote requests):
    SENHA_PLACA=... python3 firebase/simular_torre.py torre-b
    SENHA_PLACA=... python3 firebase/simular_torre.py torre-a --rapido   # histórico a cada 5 s

A chave de API vem do dashboard/config.js. A senha vem do ambiente e nunca fica no código.
"""
import os
import random
import re
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, "firmware", "src"))
import firebase  # noqa: E402

ESTADO_A_CADA = 5      # s, o máximo do RF04
HISTORICO_A_CADA = 30  # s, como na especificação


def configuracao():
    texto = open(os.path.join(RAIZ, "dashboard", "config.js")).read()
    chave = re.search(r'"apiKey":\s*"([^"]+)"', texto).group(1)
    banco = re.search(r'"databaseURL":\s*"([^"]+)"', texto).group(1)
    return chave, banco


def estado_de(nivel, limite):
    if nivel <= limite:
        return "critico"
    if nivel <= limite + 25:
        return "alerta"
    return "normal"


def main():
    torre = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "torre-b"
    rapido = "--rapido" in sys.argv
    chave, banco = configuracao()
    fb = firebase.Firebase(chave, banco, torre + "@condominio-exemplo.com", os.environ["SENHA_PLACA"], torre)

    limite = fb.ler_config().get("limite", 25)
    nivel, bomba = random.uniform(55, 80), False
    temperatura, umidade, luz = random.uniform(23, 26), random.uniform(55, 65), 8.0
    estado, ultimo_evento = estado_de(nivel, limite), None
    t_hist = 0.0
    print(f"{torre}: simulando. Ctrl+C para parar.")

    while True:
        # a caixa esvazia com o consumo; a bomba (automática ou por comando) enche
        if nivel < limite + 5:
            bomba = True
        if nivel > 95:
            bomba = False
        nivel = max(0.0, min(100.0, nivel + (4.0 if bomba else -random.uniform(0.8, 2.2))))
        temperatura += random.uniform(-0.15, 0.15)
        umidade = max(30.0, min(95.0, umidade + random.uniform(-0.6, 0.6)))
        vibracao = random.uniform(55, 75) if bomba else random.uniform(2, 8)
        som = random.uniform(45, 60) if bomba else random.uniform(5, 15)

        novo = estado_de(nivel, limite)
        if novo != estado:
            tipo = {"critico": "nivel_critico", "alerta": "nivel_alerta", "normal": "normalizado"}[novo]
            ultimo_evento = fb.registrar_evento(tipo, round(nivel))
            print(f"evento {tipo} em {round(nivel)}%")
            estado = novo

        fb.enviar_estado({
            "nivel": round(nivel), "limite": limite, "estado": estado, "bombaLigada": bomba,
            "temperatura": round(temperatura, 1), "umidade": round(umidade), "luz": round(luz),
            "vibracao": round(vibracao), "som": round(som), "simulado": True,
        }, rssi=-60)

        agora = time.time()
        if agora - t_hist >= (5 if rapido else HISTORICO_A_CADA):
            fb.gravar_historico({"nivel": round(nivel), "temperatura": round(temperatura, 1),
                                 "umidade": round(umidade), "luz": round(luz),
                                 "som": round(som), "vibracao": round(vibracao)})
            t_hist = agora

        for cid, cmd in fb.comandos_pendentes().items():
            tipo, valor = cmd.get("tipo"), cmd.get("valor")
            if tipo == "limite":
                limite = int(valor)
                fb.gravar_limite(limite, "dashboard")
            elif tipo == "mensagem":
                print(f"mensagem no display: {valor}")
            elif tipo == "reconhecer" and ultimo_evento:
                fb.reconhecer_evento(ultimo_evento)
            elif tipo == "bomba":
                bomba = bool(valor)
            fb.confirmar(cid)
            print(f"comando {tipo} = {valor}: executado")

        print(f"nivel {round(nivel)}% ({estado}), bomba {'ligada' if bomba else 'desligada'}")
        time.sleep(ESTADO_A_CADA)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
