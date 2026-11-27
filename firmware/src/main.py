# Sensor de nível de caixa d'água — RoboCore BlackBoard Wisdom (ESP32 / MicroPython)
#
# O potenciômetro deslizante simula o nível da água (0..100%).
#   Bar graph ... mostra o nível em faixas de 25% (25/50/75/100%)
#   LED RGB ..... em 25% (nível crítico) pisca vermelho 1x por segundo
#   Buzzer ...... 3 bipes no momento em que o nível chega a 25%
#   OLED ........ nível em %, faixa, alerta e status da rede
#   Wi-Fi ....... envia cada mudança de nível (e um "sinal de vida" a cada 5 s) para o
#                 servidor (POST /api/leituras), que alimenta o dashboard em tempo real.
#                 Sem rede o sensor continua funcionando localmente.
#
# A placa não tem buzzer embutido: os bipes saem por PWM no PINO_BUZZER (padrão D25,
# sinal do conector SERVO, que tem GND/5V/SIGNAL). Plugue ali um buzzer (passivo ou ativo).
#
# Hardware (mapa oficial RoboCore):
#   OLED SSD1306 128x64 ... I2C SDA=21 SCL=22 (0x3C)
#   Pot. deslizante ....... GPIO 39 (ADC, 0..4095)
#   Bar graph (4 LEDs) .... 25%=D13  50%=D4  75%=D16  100%=D17
#   LED RGB ............... R=D19  G=D23  B=D18

import time, json
import machine, network
import ssd1306

try:
    import config
except ImportError:
    config = None

# ---------------------------------------------------------------- configuração
INVERTER_SLIDER = getattr(config, "INVERTER_SLIDER", True)  # nesta placa o slider lê invertido
DISPOSITIVO = getattr(config, "DISPOSITIVO_ID", "caixa-01")
URL = getattr(config, "SERVIDOR_URL", "").rstrip("/")
ENVIO_MIN_MS = 250       # intervalo mínimo entre envios enquanto o slider se move
VIDA_MS = 5000           # reenvia o estado atual a cada 5 s (dashboard detecta offline)
ESPERA_FALHA_MS = 5000   # após falha de envio, espera antes de tentar de novo
PINO_BUZZER = 25         # sinal do conector SERVO
FREQ_BIPE = 2000         # Hz
BIPE_MS = 150            # duração de cada bipe e de cada pausa
HISTERESE = 3            # % — evita oscilar (e bipar de novo) na fronteira entre faixas

# ---------------------------------------------------------------- hardware
i2c = machine.SoftI2C(scl=machine.Pin(22), sda=machine.Pin(21))
oled = ssd1306.SSD1306_I2C(128, 64, i2c)
slider = machine.ADC(machine.Pin(39))
slider.atten(machine.ADC.ATTN_11DB)
BARRA = [machine.Pin(p, machine.Pin.OUT, value=0) for p in (13, 4, 16, 17)]  # 25/50/75/100%
RGB = [machine.Pin(p, machine.Pin.OUT, value=0) for p in (19, 23, 18)]       # R, G, B
buzzer = machine.PWM(machine.Pin(PINO_BUZZER), freq=FREQ_BIPE, duty=0)


def barra(n):
    """Acende os n primeiros LEDs do bar graph (1..4)."""
    for i, led in enumerate(BARRA):
        led.value(1 if i < n else 0)


def rgb(r, g, b):
    for led, v in zip(RGB, (r, g, b)):
        led.value(v)


def som(ligado):
    buzzer.duty(512 if ligado else 0)  # 50% de duty = tom audível


# ---------------------------------------------------------------- leitura
def ler_percentual():
    raw = sum(slider.read() for _ in range(16)) // 16
    if INVERTER_SLIDER:
        raw = 4095 - raw
    return raw * 100 // 4095


def faixa_de(pct, faixa_atual):
    """Converte % em faixa 1..4 (25/50/75/100%), arredondando para o quarto mais próximo.
    Fronteiras: 37,5 / 62,5 / 87,5 %, com histerese em torno delas."""
    alvo = min(4, max(1, (pct * 4 + 50) // 100))
    if faixa_atual is None or alvo == faixa_atual:
        return alvo
    fronteira = (faixa_atual + (0.5 if alvo > faixa_atual else -0.5)) * 25
    if abs(pct - fronteira) < HISTERESE:
        return faixa_atual
    return alvo


# ---------------------------------------------------------------- rede
wlan = network.WLAN(network.STA_IF)


def wifi_iniciar():
    """Dispara a conexão sem bloquear; o laço principal segue funcionando."""
    if not config or not URL:
        print("Sem config.py: modo somente local")
        return
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(config.WIFI_SSID, config.WIFI_SENHA)


def enviar(pct, faixa, seq):
    import requests
    corpo = {
        "dispositivo_id": DISPOSITIVO,
        "nivel_pct": pct,
        "faixa_pct": faixa * 25,
        "critico": faixa == 1,
        "seq": seq,
    }
    r = requests.post(URL + "/api/leituras", data=json.dumps(corpo),
                      headers={"Content-Type": "application/json"}, timeout=2)
    ok = r.status_code == 201
    if not ok:
        print("Servidor recusou:", r.status_code, r.text)
    r.close()
    return ok


def rede_txt(online):
    if not config or not URL:
        return "local"
    if not wlan.isconnected():
        return "sem wi-fi"
    return "online" if online else "sem servidor"


# ---------------------------------------------------------------- display
def desenhar(pct, faixa, alerta, rede=""):
    oled.fill(0)
    oled.text("CAIXA D'AGUA", 16, 0)
    txt = "%d%%" % pct
    # número grande (escala 3) desenhado a partir da fonte 8x8
    import framebuf
    w = 8 * len(txt)
    buf = bytearray(w)
    fb = framebuf.FrameBuffer(buf, w, 8, framebuf.MONO_VLSB)
    fb.text(txt, 0, 0)
    x0 = (128 - w * 3) // 2
    for x in range(w):
        for y in range(8):
            if fb.pixel(x, y):
                oled.fill_rect(x0 + x * 3, 12 + y * 3, 3, 3, 1)
    oled.rect(0, 40, 128, 8, 1)
    oled.fill_rect(0, 40, 128 * pct // 100, 8, 1)
    rodape = "NIVEL CRITICO!" if alerta else "%d%% | %s" % (faixa * 25, rede)
    oled.text(rodape, (128 - 8 * len(rodape)) // 2, 54)
    oled.show()


# ---------------------------------------------------------------- laço principal
def principal():
    faixa = None
    pct_ant = None
    bipes_restantes = 0   # meias-etapas: liga/desliga alternados
    t_bipe = t_pisca = time.ticks_ms()
    vermelho = False
    seq = 0
    t_envio = time.ticks_add(time.ticks_ms(), -VIDA_MS)
    t_falha = time.ticks_ms()  # dá tempo para a 1ª conexão antes de qualquer reconexão
    pct_enviado = None
    online = False
    rede_ant = None
    wifi_iniciar()

    while True:
        agora = time.ticks_ms()
        pct = ler_percentual()
        nova = faixa_de(pct, faixa)

        if nova != faixa:
            print("Nivel: %d%% -> faixa %d%%" % (pct, nova * 25))
            barra(nova)
            if nova == 1:  # chegou em 25%: 3 bipes e começa a piscar vermelho
                bipes_restantes = 6
                t_bipe = agora
                som(True)
                vermelho = True
                t_pisca = agora
                rgb(1, 0, 0)
            else:
                bipes_restantes = 0
                som(False)
                rgb(0, 0, 0)
            faixa = nova
            pct_ant = None

        # bipes sem bloquear o laço
        if bipes_restantes and time.ticks_diff(agora, t_bipe) >= BIPE_MS:
            t_bipe = agora
            bipes_restantes -= 1
            som(bipes_restantes % 2 == 0 and bipes_restantes > 0)

        # pisca vermelho 1x por segundo (500 ms aceso / 500 ms apagado)
        if faixa == 1 and time.ticks_diff(agora, t_pisca) >= 500:
            t_pisca = agora
            vermelho = not vermelho
            rgb(1 if vermelho else 0, 0, 0)

        # envio ao servidor: na mudança (limitado a 4/s) ou como sinal de vida a cada 5 s
        if URL and wlan.isconnected():
            desde = time.ticks_diff(agora, t_envio)
            mudou = pct != pct_enviado and desde >= ENVIO_MIN_MS
            if (mudou or desde >= VIDA_MS) and time.ticks_diff(agora, t_falha) >= ESPERA_FALHA_MS:
                seq += 1
                try:
                    online = enviar(pct, faixa, seq)
                except Exception as e:
                    print("Falha no envio:", e)
                    online = False
                t_envio = time.ticks_ms()
                if online:
                    pct_enviado = pct
                else:
                    t_falha = t_envio
        else:
            online = False
            # reconecta o Wi-Fi a cada 15 s se caiu (connect() não bloqueia)
            if URL and time.ticks_diff(agora, t_falha) >= 15000:
                t_falha = agora
                try:
                    wlan.disconnect()
                except OSError:
                    pass
                wifi_iniciar()

        rede = rede_txt(online)
        if rede != rede_ant:
            print("Rede:", rede, wlan.ifconfig()[0] if wlan.isconnected() else "")
            rede_ant = rede
            pct_ant = None
        if pct_ant is None or abs(pct - pct_ant) >= 1:
            desenhar(pct, faixa, faixa == 1, rede)
            pct_ant = pct

        time.sleep_ms(20)


try:
    principal()
except KeyboardInterrupt:
    som(False)
    rgb(0, 0, 0)
    barra(0)
    oled.fill(0)
    oled.text("Parado (Ctrl-C)", 4, 28)
    oled.show()
