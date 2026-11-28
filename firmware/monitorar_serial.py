"""Grava a saída serial da placa com data e hora e aponta o que derruba ela.

A serial é o único lugar que mostra o que acontece ANTES do MicroPython: a ROM do ESP32
escreve o motivo de cada reset ("rst:0x1 (POWERON_RESET)") e o ESP-IDF avisa a queda de
tensão ("Brownout detector was triggered") e o pânico ("Guru Meditation Error"). É o que
separa um brownout de alguém desligando a placa, que o firmware vê do mesmo jeito.

Uso, da raiz do repositório (o pyserial vem junto com o mpremote):
    python3 firmware/monitorar_serial.py /dev/cu.usbserial-XXXX
    python3 firmware/monitorar_serial.py /dev/ttyUSB0 --saida logs/torre-a.log

Deixe rodando enquanto a placa trabalha; Ctrl+C mostra o resumo. Se a porta cair (a placa
reiniciou e o USB sumiu), ele espera e reabre sozinho.

ATENÇÃO: o computador também alimenta a placa pelo USB. Para investigar energia, ligue a
placa na mesma fonte de sempre e o computador por um hub com fonte própria, ou compare com
o diagnóstico que a placa grava sozinha (diag.log e o Firebase), que não depende do USB.
"""
import argparse
import datetime
import os
import re
import sys
import time

try:
    import serial
except ImportError:
    sys.exit("Falta o pyserial: pip install pyserial (ou pip install mpremote, que já traz)")

# motivo do reset que a ROM do ESP32 escreve no boot (rst:0x..)
RESET_ROM = {
    0x1: ("energia", "POWERON: ligou ou a energia caiu"),
    0x3: ("software", "SW_RESET"),
    0x4: ("watchdog", "OWDT_RESET (watchdog legado)"),
    0x5: ("deepsleep", "DEEPSLEEP_RESET"),
    0x7: ("watchdog", "TG0WDT_SYS_RESET (watchdog do sistema)"),
    0x8: ("watchdog", "TG1WDT_SYS_RESET (watchdog do sistema)"),
    0x9: ("watchdog", "RTCWDT_SYS_RESET"),
    0xB: ("watchdog", "TGWDT_CPU_RESET"),
    0xC: ("software", "SW_CPU_RESET: machine.reset(), panico ou brownout tratado"),
    0xD: ("watchdog", "RTCWDT_CPU_RESET"),
    0xE: ("externo", "EXT_CPU_RESET"),
    0xF: ("energia", "RTCWDT_BROWN_OUT_RESET: queda de tensao (brownout)"),
    0x10: ("watchdog", "RTCWDT_RTC_RESET"),
}

PADROES = [
    ("energia", re.compile(r"Brownout detector was triggered", re.I), "BROWNOUT: a tensao caiu (fonte fraca, cabo, pico do Wi-Fi)"),
    ("panico", re.compile(r"Guru Meditation|abort\(\) was called|Backtrace:", re.I), "PANICO do sistema"),
    ("memoria", re.compile(r"ENOMEM|ALLOC_FAILED|MemoryError|memory allocation failed", re.I), "falta de memoria"),
    ("excecao", re.compile(r"Traceback \(most recent call last\)"), "excecao no Python"),
    ("wifi", re.compile(r"Wi-Fi: |wifi_caiu|wifi_conectou|Association refused|beacon timeout", re.I), None),
    ("nuvem", re.compile(r"Nuvem: falha|nuvem_caiu|req_falha|rede_presa", re.I), None),
    ("laco", re.compile(r"laco_parou"), None),
    ("reinicio", re.compile(r"Nuvem parada ha 2,5 min|\"k\": \"reinicio\""), "a placa pediu o reinicio"),
]


def abrir(porta, baud):
    s = serial.Serial()
    s.port, s.baudrate, s.timeout = porta, baud, 1
    # DTR e RTS soltos: em muitas placas eles seguram o EN/IO0 e reiniciariam o chip ao abrir
    s.dtr = False
    s.rts = False
    s.open()
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("porta")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--saida", help="arquivo do log (padrão: logs/serial-<data>.log)")
    a = ap.parse_args()
    saida = a.saida or os.path.join("logs", "serial-%s.log" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(os.path.dirname(saida) or ".", exist_ok=True)

    contagem, resets = {}, []
    inicio = datetime.datetime.now()
    print("Gravando em %s. Ctrl+C para parar e ver o resumo." % saida)
    with open(saida, "a", encoding="utf-8") as arq:
        s = None
        while True:
            try:
                if s is None:
                    s = abrir(a.porta, a.baud)
                    print("[monitor] porta aberta")
                bruto = s.readline()
                if not bruto:
                    continue
                agora = datetime.datetime.now()
                linha = bruto.decode("utf-8", "replace").rstrip("\r\n")
                carimbo = agora.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                arq.write("%s %s\n" % (carimbo, linha))
                arq.flush()
                aviso = None
                m = re.search(r"rst:0x([0-9a-f]+)", linha, re.I)
                if m:
                    cod = int(m.group(1), 16)
                    cat, txt = RESET_ROM.get(cod, ("?", "codigo 0x%x" % cod))
                    resets.append((carimbo, cat, txt))
                    contagem["reset_" + cat] = contagem.get("reset_" + cat, 0) + 1
                    aviso = "RESET %s" % txt
                for cat, rx, txt in PADROES:
                    if rx.search(linha):
                        contagem[cat] = contagem.get(cat, 0) + 1
                        if txt:
                            aviso = txt
                        break
                print(("%s %s" % (carimbo[11:], linha)) + ("   <<< %s" % aviso if aviso else ""))
            except KeyboardInterrupt:
                break
            except (serial.SerialException, OSError) as e:
                if s is not None:
                    print("[monitor] porta caiu (%s); tentando reabrir..." % e)
                    arq.write("%s [monitor] porta caiu: %s\n" % (datetime.datetime.now(), e))
                    try:
                        s.close()
                    except Exception:
                        pass
                s = None
                time.sleep(1)

    print("\n===== resumo (%s) =====" % str(datetime.datetime.now() - inicio).split(".")[0])
    if not contagem:
        print("nada de anormal visto")
    for k in sorted(contagem):
        print("  %-18s %d" % (k, contagem[k]))
    if resets:
        print("resets:")
        for carimbo, cat, txt in resets:
            print("  %s  %-9s %s" % (carimbo, cat, txt))
    if contagem.get("energia"):
        print("\n=> houve queda de tensao: troque a fonte/cabo, tire a placa do hub com o rele,"
              " ou baixe mais a potencia do Wi-Fi (WIFI_TXPOWER no app.py).")
    print("log completo:", saida)


if __name__ == "__main__":
    main()
