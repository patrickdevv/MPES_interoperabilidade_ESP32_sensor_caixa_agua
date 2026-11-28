# Sensor de nível de caixa d'água — RoboCore BlackBoard Wisdom (ESP32 / MicroPython)
#
# O potenciômetro deslizante simula o nível da água (0..100%).
#   Bar graph ... mostra o nível em faixas de 25% (25/50/75/100%)
#   LED RGB ..... pisca 1x por segundo: vermelho em 0-25% (crítico), amarelo em 26-50% (alerta)
#   Buzzer ...... 3 bipes no momento em que o nível chega a 25%
#   OLED ........ nível em %, alerta e status da nuvem
#   Ambiente .... temperatura e umidade (HTU21D) e luminosidade (APDS-9960)
#   Firebase .... a placa entra com a conta dela e grava em devices/{torre}/ (firebase.py):
#                 latest + status a cada 5 s (e na hora em que o estado muda), history a cada
#                 30 s e events ao entrar em alerta, crítico ou voltar ao normal.
#                 A rede roda numa thread separada: o laço principal nunca espera a internet,
#                 e sem rede tudo o que é local continua funcionando (F13 / RNF01 / RNF02).
#
# A placa não tem buzzer embutido: os bipes saem por PWM no PINO_BUZZER (padrão D25,
# sinal do conector SERVO, que tem GND/5V/SIGNAL). Plugue ali um buzzer (passivo ou ativo).
#
# Hardware (mapa oficial RoboCore):
#   OLED SSD1306 128x64 ... I2C SDA=21 SCL=22 (0x3C)
#   Pot. deslizante ....... GPIO 39 (ADC, 0..4095)
#   Bar graph (4 LEDs) .... 25%=D13  50%=D4  75%=D16  100%=D17
#   LED RGB ............... R=D19  G=D23  B=D18
#   Temperatura/umidade ... HTU21D, I2C 0x40
#   Luz ................... APDS-9960, I2C 0x39 (canal "clear" da luz ambiente)

import time, math
import machine, network
import _thread
import ssd1306

try:
    import config
except ImportError:
    config = None

# ---------------------------------------------------------------- configuração
INVERTER_SLIDER = getattr(config, "INVERTER_SLIDER", True)  # nesta placa o slider lê invertido
TORRE = getattr(config, "DISPOSITIVO_ID", "torre-a")       # precisa ser a torre da conta da placa
NUVEM = bool(config and getattr(config, "FIREBASE_API_KEY", None))
LIMITE = 25              # limite mínimo (%): no limite ou abaixo é crítico; até +25 pontos é alerta
ESTADO_MS = 5000         # latest + status (F11)
HISTORICO_MS = 30000     # history (F12)
AMBIENTE_MS = 2000       # intervalo entre leituras de temperatura, umidade e luz
WIFI_RETRY_MS = 15000    # tenta reconectar o Wi-Fi a cada 15 s se caiu
PINO_BUZZER = 25         # sinal do conector SERVO
FREQ_BIPE = 2000         # Hz
BIPE_MS = 150            # duração de cada bipe e de cada pausa
HISTERESE = 2            # % — ao subir, só troca de faixa 2 pontos acima da divisa (evita oscilar)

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


# cor do LED RGB por faixa: 1 = crítico (vermelho), 2 = alerta (amarelo = R + G)
COR_FAIXA = {1: (1, 0, 0), 2: (1, 1, 0)}
ESTADO_FAIXA = {1: "critico", 2: "alerta", 3: "normal", 4: "normal"}
# mesmos nomes de evento que o dashboard publicado conhece
EVENTO_ESTADO = {"critico": "nivel_critico", "alerta": "nivel_alerta", "normal": "normalizado"}


def som(ligado):
    buzzer.duty(512 if ligado else 0)  # 50% de duty = tom audível


# ---------------------------------------------------------------- ambiente
HTU21D = 0x40
APDS9960 = 0x39


def iniciar_luz():
    """Liga o sensor de luz ambiente do APDS-9960 (ganho 4x, integração ~200 ms)."""
    try:
        i2c.writeto_mem(APDS9960, 0x81, b"\xb6")  # ATIME: 74 ciclos de 2,78 ms
        i2c.writeto_mem(APDS9960, 0x8F, b"\x01")  # AGAIN: 4x
        i2c.writeto_mem(APDS9960, 0x80, b"\x03")  # ENABLE: PON + AEN
        return True
    except OSError as e:
        print("APDS-9960 indisponivel:", e)
        return False


def ler_luz():
    """(bruto, pct): contagem do canal 'clear' e um % relativo em escala logarítmica
    (próxima da percepção do olho). Não é lux calibrado. None se o sensor falhar."""
    try:
        b = i2c.readfrom_mem(APDS9960, 0x94, 2)
        bruto = b[0] | (b[1] << 8)
        return bruto, round(math.log10(1 + bruto) / math.log10(65536) * 100)
    except OSError:
        return None, None


class Htu21d:
    """Temperatura e umidade sem travar o laço (RNF02): dispara a medição, e a leitura
    é feita numa volta seguinte do laço, depois do tempo de conversão do sensor."""
    T_MS, RH_MS = 55, 20

    def __init__(self):
        self.fase = 0                       # 0 parado, 1 medindo temperatura, 2 medindo umidade
        self.t = time.ticks_add(time.ticks_ms(), -AMBIENTE_MS)
        self.temperatura = None
        self.umidade = None

    def _disparar(self, cmd):
        try:
            i2c.writeto(HTU21D, cmd)
            return True
        except OSError:
            return False

    def _ler(self):
        try:
            d = i2c.readfrom(HTU21D, 3)
            return ((d[0] << 8) | d[1]) & 0xFFFC
        except OSError:
            return None

    def atualizar(self, agora):
        passou = time.ticks_diff(agora, self.t)
        if self.fase == 0 and passou >= AMBIENTE_MS:
            self.fase = 1 if self._disparar(b"\xf3") else 0   # temperatura, sem "hold master"
            self.t = agora
        elif self.fase == 1 and passou >= self.T_MS:
            raw = self._ler()
            self.temperatura = None if raw is None else round(-46.85 + 175.72 * raw / 65536, 1)
            self.fase = 2 if self._disparar(b"\xf5") else 0   # umidade
            self.t = agora
        elif self.fase == 2 and passou >= self.RH_MS:
            raw = self._ler()
            if raw is None:
                self.umidade = None
            else:
                self.umidade = min(100.0, max(0.0, round(-6 + 125 * raw / 65536, 1)))
            self.fase = 0
            self.t = agora


# ---------------------------------------------------------------- nível
def ler_percentual():
    raw = sum(slider.read() for _ in range(16)) // 16
    if INVERTER_SLIDER:
        raw = 4095 - raw
    return raw * 100 // 4095


def faixa_de(pct, faixa_atual):
    """Converte % em faixa 1..4 do bar graph:
        0-25% -> 1 (25%, CRÍTICO)   26-50% -> 2   51-75% -> 3   76-100% -> 4
    Descendo, a faixa muda assim que o nível chega na divisa (25% já é crítico).
    Subindo, só muda HISTERESE pontos acima da divisa, para o ruído não ficar alternando."""
    alvo = min(4, max(1, (pct + 24) // 25))
    if faixa_atual is None or alvo <= faixa_atual:
        return alvo
    if pct < faixa_atual * 25 + HISTERESE:
        return faixa_atual
    return alvo


# ---------------------------------------------------------------- rede (thread)
wlan = network.WLAN(network.STA_IF)

# Estado compartilhado entre o laço principal e a thread de rede.
_trava = _thread.allocate_lock()
leitura = {}          # última leitura completa (o laço principal escreve, a rede lê)
eventos = []          # eventos esperando envio: (tipo, valor)
nuvem = {"ok": False, "ultimo_ms": None, "erro": None}
_estado_mudou = [False]   # pede um envio do latest na hora (sem esperar os 5 s)


def wifi_iniciar():
    """Dispara a conexão sem bloquear; o laço principal segue funcionando."""
    if not config:
        return
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(config.WIFI_SSID, config.WIFI_SENHA)


def publicar(dados, evento=None):
    """Chamada pelo laço principal: atualiza a leitura e, se for o caso, enfileira um evento."""
    with _trava:
        leitura.update(dados)
        if evento:
            eventos.append(evento)
            _estado_mudou[0] = True


def _rede():
    import firebase
    fb = firebase.Firebase(config.FIREBASE_API_KEY, config.FIREBASE_DB_URL,
                           config.PLACA_EMAIL, config.PLACA_SENHA, TORRE)
    t_estado = t_hist = time.ticks_add(time.ticks_ms(), -HISTORICO_MS)
    while True:
        if not wlan.isconnected():
            nuvem["ok"] = False
            time.sleep_ms(500)
            continue
        try:
            with _trava:
                pendentes = eventos[:]
                del eventos[:]
                l = dict(leitura)
                urgente = _estado_mudou[0]
                _estado_mudou[0] = False
            if not l:
                time.sleep_ms(200)
                continue
            agora = time.ticks_ms()
            enviou = False
            if urgente or time.ticks_diff(agora, t_estado) >= ESTADO_MS:
                t_estado = agora
                fb.enviar_estado(l, rssi=wlan.status("rssi"))
                enviou = True
            for i, (tipo, valor) in enumerate(pendentes):
                try:
                    fb.registrar_evento(tipo, valor)
                except Exception:
                    with _trava:   # devolve os que faltaram para a próxima tentativa
                        eventos[:0] = pendentes[i:]
                    raise
            if time.ticks_diff(agora, t_hist) >= HISTORICO_MS:
                t_hist = agora
                if l.get("temperatura") is not None and l.get("umidade") is not None:
                    fb.gravar_historico({"nivel": l["nivel"], "temperatura": l["temperatura"],
                                         "umidade": l["umidade"], "luz": l.get("luz")})
                    enviou = True
                else:
                    print("Historico pulado: sem temperatura/umidade")
            if enviou:
                nuvem["ultimo_ms"] = time.ticks_ms()
            if not nuvem["ok"]:
                print("Nuvem: ok (%s)" % TORRE)
            nuvem["ok"] = True
            nuvem["erro"] = None
            time.sleep_ms(100)
        except Exception as e:
            if nuvem["ok"] or nuvem["erro"] != str(e):
                print("Nuvem: falha:", e)
            nuvem["ok"] = False
            nuvem["erro"] = str(e)
            time.sleep_ms(5000)   # espera antes de tentar de novo


def iniciar_rede():
    if not NUVEM:
        print("Sem configuracao do Firebase: modo somente local")
        return
    _thread.stack_size(16 * 1024)   # TLS precisa de mais pilha que o padrão
    _thread.start_new_thread(_rede, ())


def rede_txt():
    if not NUVEM:
        return "local"
    if not wlan.isconnected():
        return "sem wi-fi"
    return "nuvem ok" if nuvem["ok"] else "sem nuvem"


# ---------------------------------------------------------------- display
def desenhar(pct, faixa, rede=""):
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
    if faixa == 1:
        rodape = "NIVEL CRITICO!"
    elif faixa == 2:
        rodape = "NIVEL DE ALERTA"
    else:
        rodape = "%d%% | %s" % (faixa * 25, rede)
    oled.text(rodape, (128 - 8 * len(rodape)) // 2, 54)
    oled.show()


# ---------------------------------------------------------------- laço principal
def principal():
    faixa = None
    pct_ant = None
    bipes_restantes = 0   # meias-etapas: liga/desliga alternados
    t_bipe = t_pisca = time.ticks_ms()
    cor_pisca = None      # cor (r, g, b) piscando no LED RGB, ou None
    aceso = False
    t_wifi = time.ticks_ms()   # dá tempo para a 1ª conexão antes de qualquer reconexão
    rede_ant = None
    wifi_iniciar()
    luz_ok = iniciar_luz()
    htu = Htu21d()
    luz_bruta = luz_pct = None
    t_luz = time.ticks_add(time.ticks_ms(), -AMBIENTE_MS)
    iniciar_rede()

    while True:
        agora = time.ticks_ms()
        pct = ler_percentual()

        # ambiente: temperatura e umidade em etapas (sem esperar), luz a cada 2 s
        htu.atualizar(agora)
        if luz_ok and time.ticks_diff(agora, t_luz) >= AMBIENTE_MS:
            t_luz = agora
            luz_bruta, luz_pct = ler_luz()

        nova = faixa_de(pct, faixa)
        evento = None
        if nova != faixa:
            print("Nivel: %d%% -> faixa %d%%" % (pct, nova * 25))
            barra(nova)
            if nova == 1:  # chegou em 25%: 3 bipes e começa a piscar vermelho
                bipes_restantes = 6
                t_bipe = agora
                som(True)
            else:
                bipes_restantes = 0
                som(False)
            cor_pisca = COR_FAIXA.get(nova)
            aceso = cor_pisca is not None
            t_pisca = agora
            rgb(*(cor_pisca or (0, 0, 0)))
            mudou_estado = faixa is None or ESTADO_FAIXA[nova] != ESTADO_FAIXA[faixa]
            # no boot, só registra evento se já começar em alerta ou crítico
            if mudou_estado and not (faixa is None and ESTADO_FAIXA[nova] == "normal"):
                evento = (EVENTO_ESTADO[ESTADO_FAIXA[nova]], pct)
            faixa = nova
            pct_ant = None

        # bipes sem bloquear o laço
        if bipes_restantes and time.ticks_diff(agora, t_bipe) >= BIPE_MS:
            t_bipe = agora
            bipes_restantes -= 1
            som(bipes_restantes % 2 == 0 and bipes_restantes > 0)

        # pisca 1x por segundo (500 ms aceso / 500 ms apagado) na cor da faixa
        if cor_pisca and time.ticks_diff(agora, t_pisca) >= 500:
            t_pisca = agora
            aceso = not aceso
            rgb(*(cor_pisca if aceso else (0, 0, 0)))

        # o que a thread de rede vai mandar (campos do latest no Firebase)
        publicar({
            "nivel": pct,
            "limite": LIMITE,
            "estado": ESTADO_FAIXA[faixa],
            "faixa": faixa * 25,
            "temperatura": htu.temperatura,
            "umidade": htu.umidade,
            "luz": luz_pct,
            "luzBruta": luz_bruta,
        }, evento)

        # reconecta o Wi-Fi a cada 15 s se caiu (connect() não bloqueia)
        if NUVEM and not wlan.isconnected() and time.ticks_diff(agora, t_wifi) >= WIFI_RETRY_MS:
            t_wifi = agora
            try:
                wlan.disconnect()
            except OSError:
                pass
            wifi_iniciar()

        rede = rede_txt()
        if rede != rede_ant:
            print("Rede:", rede, wlan.ifconfig()[0] if wlan.isconnected() else "")
            rede_ant = rede
            pct_ant = None
        if pct_ant is None or abs(pct - pct_ant) >= 1:
            desenhar(pct, faixa, rede)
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
