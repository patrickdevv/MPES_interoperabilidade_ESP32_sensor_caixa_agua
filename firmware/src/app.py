# Monitor da caixa d'água — RoboCore BlackBoard Wisdom (ESP32 / MicroPython)
#
# Interface local (v0.2.0)
#   Slider ....... nível da água (0..100%)
#   Bar graph .... nível, 25% por LED
#   LED RGB ...... apagado = normal · amarelo piscando = atenção (até limite + 25)
#                  vermelho piscando = alarme não reconhecido · vermelho fixo = reconhecido
#   Buzzer ....... 3 bipes ao entrar no crítico (D25, conector SERVO; a placa não tem buzzer)
#   OLED ......... 6 telas: Nível, Ambiente, Bomba, Limite, Conexão, Alarmes
#   Botão ........ clique = próxima tela · segurar 1 s = reconhecer alarme
#                  (na tela Limite, segurar 1 s = limite + 5)
#   Gestos ....... direita/esquerda = próxima/anterior · cima = reconhecer alarme
#                  (na tela Limite, cima/baixo = limite + 5 / - 5)
#   Proximidade .. acende o display quando alguém chega perto; apaga após 60 s sem ninguém
#   Alarmes ...... nível no limite ou abaixo · tampa aberta (luz forte por 3 s)
#                  · possível vazamento (umidade > 85%)
#   Eventos ...... picos de vibração e de ruído; bomba ligada = vibração + ruído por 2 s
#
# Nuvem (v0.3.0): a thread de rede grava em devices/{torre}/ no Firebase (firebase.py):
#   latest + status a cada 5 s e na hora em que o estado muda, history a cada 30 s,
#   events dos alarmes, o reconhecimento deles e config/limite quando muda na placa.
#   Sem rede tudo o que é local continua (RNF01); o laço nunca espera a rede (RNF02).
#
# Hardware (mapa oficial RoboCore): OLED I2C 0x3C · HTU21D 0x40 · APDS-9960 0x39 ·
#   MMA8452Q 0x1D · slider A39 · som A36 · botão D27 · bar graph D13/D4/D16/D17 ·
#   LED RGB D19/D23/D18 · buzzer D25

import time, gc
import machine, network
import _thread
import ssd1306
import apds9960
import vibracao_som

try:
    import config
except ImportError:
    config = None

# ---------------------------------------------------------------- configuração
INVERTER_SLIDER = getattr(config, "INVERTER_SLIDER", True)  # nesta placa o slider lê invertido
TORRE = getattr(config, "DISPOSITIVO_ID", "torre-a")       # precisa ser a torre da conta da placa
NUVEM = bool(config and getattr(config, "FIREBASE_API_KEY", None))

LIMITE_PADRAO, LIMITE_MIN, LIMITE_MAX, LIMITE_PASSO = 25, 10, 60, 5
FAIXA_ATENCAO = 25       # atenção vai do limite até limite + 25
HISTERESE = 2            # ao subir, só sai do estado 2 pontos acima da divisa
LUZ_TAMPA = 90           # luz (%) acima disso por 3 s = tampa aberta
UMIDADE_VAZAMENTO = 85   # umidade (%) acima disso = possível vazamento
PICO_VIBRACAO = 60       # vibração acima disso vira evento
PICO_RUIDO = 85          # ruído acima disso vira evento (numa sala com conversa, 70 disparava toda hora)
INTERVALO_PICO = {"vibracao": 10000, "ruido": 60000}   # no máximo 1 evento por intervalo
BOMBA = 25               # vibração e ruído acima disso por 2 s = bomba ligada
PROX_PERTO = 60          # proximidade (0..255) que acende o display
TELA_APAGA_MS = 60000

ESTADO_MS = 5000         # latest + status (RF04)
HISTORICO_MS = 30000     # history (RF05)
AMBIENTE_MS = 2000
WIFI_TENTATIVA_MS = 15000   # tempo para cada rede conectar antes de tentar a próxima
NUVEM_FALHA_MS = 45000      # conectada mas sem conseguir enviar por 45 s: tenta a próxima rede
DESENHO_MS = 400         # redesenho periódico das leituras ao vivo
CLIQUE_LONGO_MS = 1000

PINO_BUZZER, FREQ_BIPE, BIPE_MS = 25, 2000, 150

# ---------------------------------------------------------------- hardware
i2c = machine.SoftI2C(scl=machine.Pin(22), sda=machine.Pin(21))   # o I2C por hardware derruba a placa junto com a thread de rede
oled = ssd1306.SSD1306_I2C(128, 64, i2c)
slider = machine.ADC(machine.Pin(39))
slider.atten(machine.ADC.ATTN_11DB)
botao = machine.Pin(27, machine.Pin.IN, machine.Pin.PULL_UP)
BARRA = [machine.Pin(p, machine.Pin.OUT, value=0) for p in (13, 4, 16, 17)]  # 25/50/75/100%
RGB = [machine.Pin(p, machine.Pin.OUT, value=0) for p in (19, 23, 18)]       # R, G, B
buzzer = machine.PWM(machine.Pin(PINO_BUZZER), freq=FREQ_BIPE, duty=0)


def barra(n):
    for i, led in enumerate(BARRA):
        led.value(1 if i < n else 0)


def rgb(cor):
    for led, v in zip(RGB, cor):
        led.value(v)


def som_buzzer(ligado):
    buzzer.duty(512 if ligado else 0)


DESLIGADO, VERMELHO, AMARELO = (0, 0, 0), (1, 0, 0), (1, 1, 0)


# ---------------------------------------------------------------- temperatura e umidade
class Htu21d:
    """HTU21D (0x40) sem travar o laço: dispara a medição e lê numa volta seguinte."""
    def __init__(self):
        self.fase = 0
        self.t = time.ticks_add(time.ticks_ms(), -AMBIENTE_MS)
        self.temperatura = None
        self.umidade = None

    def _cmd(self, c):
        try:
            i2c.writeto(0x40, c)
            return True
        except OSError:
            return False

    def _ler(self):
        try:
            d = i2c.readfrom(0x40, 3)
            return ((d[0] << 8) | d[1]) & 0xFFFC
        except OSError:
            return None

    def atualizar(self, agora):
        passou = time.ticks_diff(agora, self.t)
        if self.fase == 0 and passou >= AMBIENTE_MS:
            self.fase, self.t = (1 if self._cmd(b"\xf3") else 0), agora
        elif self.fase == 1 and passou >= 55:
            raw = self._ler()
            self.temperatura = None if raw is None else round(-46.85 + 175.72 * raw / 65536, 1)
            self.fase, self.t = (2 if self._cmd(b"\xf5") else 0), agora
        elif self.fase == 2 and passou >= 20:
            raw = self._ler()
            self.umidade = None if raw is None else min(100.0, max(0.0, round(-6 + 125 * raw / 65536, 1)))
            self.fase, self.t = 0, agora


# ---------------------------------------------------------------- nível e estado
def ler_nivel():
    raw = sum(slider.read() for _ in range(16)) // 16
    if INVERTER_SLIDER:
        raw = 4095 - raw
    return raw * 100 // 4095


def leds_barra(pct, atual):
    """LEDs acesos no bar graph (1..4): 0-25% 1 · 26-50% 2 · 51-75% 3 · 76-100% 4."""
    alvo = min(4, max(1, (pct + 24) // 25))
    if atual is None or alvo <= atual or pct >= atual * 25 + HISTERESE:
        return alvo
    return atual


ORDEM = {"critico": 0, "alerta": 1, "normal": 2}


def estado_de(pct, atual, limite):
    """crítico: nível <= limite · alerta: <= limite + 25 · senão normal.
    Descendo muda na hora; subindo, só HISTERESE pontos acima da divisa."""
    alvo = "critico" if pct <= limite else "alerta" if pct <= limite + FAIXA_ATENCAO else "normal"
    if atual is None or ORDEM[alvo] <= ORDEM[atual]:
        return alvo
    divisa = limite if atual == "critico" else limite + FAIXA_ATENCAO
    return atual if pct < divisa + HISTERESE else alvo


# ---------------------------------------------------------------- rede (thread)
wlan = network.WLAN(network.STA_IF)
_trava = _thread.allocate_lock()
leitura = {}                 # o laço escreve, a rede lê
fila_eventos = []            # (tipo, valor, chave do alarme ou None)
fila_reconhecer = []         # chaves de alarme reconhecidas na placa
evento_do_alarme = {}        # chave do alarme -> id do evento no Firebase
limite_pendente = [None]     # limite mudado na placa, a gravar em config
_urgente = [False]
nuvem = {"ok": False, "ultimo_ms": None, "erro": None}


# Redes em ordem de prioridade (config.WIFI_REDES); sem a lista, usa WIFI_SSID/WIFI_SENHA.
REDES = [(ssid, senha) for ssid, senha in
         (getattr(config, "WIFI_REDES", None) or
          ([(config.WIFI_SSID, config.WIFI_SENHA)] if config else []))
         if ssid]                                   # rede sem nome (não preenchida) fica de fora
wifi = {"idx": 0, "conectou": False, "desde": 0}


def wifi_conectar(idx):
    """Dispara a conexão com REDES[idx] sem bloquear; o laço segue funcionando."""
    if not REDES:
        return
    wifi["idx"] = idx
    wlan.active(True)
    try:
        wlan.disconnect()
    except OSError:
        pass
    ssid, senha = REDES[idx]
    print("Wi-Fi: tentando %s (%d/%d)" % (ssid, idx + 1, len(REDES)))
    wlan.connect(ssid, senha)


def wifi_verificar(agora, t_tentativa):
    """Prioridade: a 1ª rede. Se a tentativa não conectar em 15 s, passa para a próxima;
    se a conexão cair, recomeça pela 1ª. Conectada, não troca (trocar derruba a nuvem)."""
    if wlan.isconnected():
        if not wifi["conectou"]:
            wifi["conectou"] = True
            wifi["desde"] = agora
            print("Wi-Fi: conectado a %s" % REDES[wifi["idx"]][0])
        # Wi-Fi conectado mas a internet não funciona (rede lotada, portal de login...):
        # sem nenhum envio ao Firebase por 45 s, passa para a próxima rede
        ult = nuvem["ultimo_ms"]
        ref = wifi["desde"] if ult is None or time.ticks_diff(ult, wifi["desde"]) < 0 else ult
        if len(REDES) > 1 and not nuvem["ok"] and time.ticks_diff(agora, ref) >= NUVEM_FALHA_MS:
            print("Wi-Fi: %s sem internet util, trocando de rede" % REDES[wifi["idx"]][0])
            wifi["conectou"] = False
            wifi_conectar((wifi["idx"] + 1) % len(REDES))
        return agora
    if time.ticks_diff(agora, t_tentativa) < WIFI_TENTATIVA_MS:
        return t_tentativa
    if wifi["conectou"]:
        wifi["conectou"] = False
        wifi_conectar(0)                                   # caiu: volta à prioridade
    else:
        wifi_conectar((wifi["idx"] + 1) % len(REDES))      # não conectou: próxima rede
    return agora


def publicar(dados):
    with _trava:
        leitura.update(dados)


def enfileirar_evento(tipo, valor, chave=None):
    print("Evento:", tipo, valor)
    with _trava:
        fila_eventos.append((tipo, valor, chave))
        _urgente[0] = True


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
                eventos = fila_eventos[:]
                del fila_eventos[:]
                reconhecer = fila_reconhecer[:]
                del fila_reconhecer[:]
                limite = limite_pendente[0]
                limite_pendente[0] = None
                l = dict(leitura)
                urgente = _urgente[0]
                _urgente[0] = False
            if not l:
                time.sleep_ms(200)
                continue
            agora = time.ticks_ms()
            enviou = False
            if urgente or time.ticks_diff(agora, t_estado) >= ESTADO_MS:
                t_estado = agora
                fb.enviar_estado(l, rssi=wlan.status("rssi"))
                enviou = True
            for i, (tipo, valor, chave) in enumerate(eventos):
                try:
                    eid = fb.registrar_evento(tipo, valor)
                    if chave:
                        evento_do_alarme[chave] = eid
                except Exception:
                    with _trava:
                        fila_eventos[:0] = eventos[i:]
                    raise
            for i, chave in enumerate(reconhecer):
                eid = evento_do_alarme.get(chave)
                if eid:
                    try:
                        fb.reconhecer_evento(eid)
                    except Exception:
                        with _trava:
                            fila_reconhecer[:0] = reconhecer[i:]
                        raise
            if limite is not None:
                try:
                    fb.gravar_limite(limite, "placa")
                except Exception:
                    with _trava:
                        if limite_pendente[0] is None:
                            limite_pendente[0] = limite
                    raise
            if time.ticks_diff(agora, t_hist) >= HISTORICO_MS:
                t_hist = agora
                if l.get("temperatura") is not None and l.get("umidade") is not None:
                    fb.gravar_historico({k: l.get(k) for k in
                                         ("nivel", "temperatura", "umidade", "luz", "som", "vibracao")})
                    enviou = True
            if enviou:
                nuvem["ultimo_ms"] = time.ticks_ms()
            if not nuvem["ok"]:
                print("Nuvem: ok (%s)" % TORRE)
            nuvem["ok"], nuvem["erro"] = True, None
            time.sleep_ms(100)
        except Exception as e:
            if nuvem["ok"] or nuvem["erro"] != str(e):
                print("Nuvem: falha:", e)
            nuvem["ok"], nuvem["erro"] = False, str(e)
            gc.collect()
            # espera curta: com 5 s, uma falha isolada deixava a torre > 15 s sem atualizar
            # e o dashboard a mostrava offline por um instante
            time.sleep_ms(2000)


def iniciar_rede():
    if not NUVEM:
        print("Sem configuracao do Firebase: modo somente local")
        return
    # pilha pequena de propósito: ela sai da mesma memória que o TLS usa, e o TLS
    # (que aloca fora da pilha) precisa de ~35 KB livres a cada conexão com o Firebase
    _thread.stack_size(12 * 1024)
    _thread.start_new_thread(_rede, ())


def rede_txt():
    if not NUVEM:
        return "local"
    if not wlan.isconnected():
        return "sem wi-fi"
    return "nuvem ok" if nuvem["ok"] else "sem nuvem"


# ---------------------------------------------------------------- alarmes
NOMES_ALARME = {"nivel": "NIVEL BAIXO", "tampa": "TAMPA ABERTA", "vazamento": "VAZAMENTO?"}
TIPO_EVENTO = {"nivel": "nivel_critico", "tampa": "tampa_aberta", "vazamento": "vazamento"}


class Alarmes:
    """Alarmes ativos e se cada um foi reconhecido. Um alarme novo gera evento."""
    def __init__(self):
        self.ativos = {}      # chave -> reconhecido (bool)

    def definir(self, chave, ativo, valor):
        if ativo and chave not in self.ativos:
            self.ativos[chave] = False
            enfileirar_evento(TIPO_EVENTO[chave], valor, chave)
            return True
        if not ativo and chave in self.ativos:
            del self.ativos[chave]
        return False

    def pendentes(self):
        return [c for c, rec in self.ativos.items() if not rec]

    def reconhecer(self):
        """Reconhece os alarmes ativos. Devolve quantos foram reconhecidos agora."""
        n = 0
        for chave in self.pendentes():
            self.ativos[chave] = True
            with _trava:
                fila_reconhecer.append(chave)
            n += 1
        if n:
            print("Alarme reconhecido na placa")
        return n


# ---------------------------------------------------------------- display
TELAS = ["NIVEL", "AMBIENTE", "BOMBA", "LIMITE", "CONEXAO", "ALARMES"]


def texto_grande(txt, y, escala=3):
    import framebuf
    w = 8 * len(txt)
    buf = bytearray(w)
    fb = framebuf.FrameBuffer(buf, w, 8, framebuf.MONO_VLSB)
    fb.text(txt, 0, 0)
    x0 = (128 - w * escala) // 2
    for x in range(w):
        for yy in range(8):
            if fb.pixel(x, yy):
                oled.fill_rect(x0 + x * escala, y + yy * escala, escala, escala, 1)


def centro(txt, y):
    oled.text(txt, max(0, (128 - 8 * len(txt)) // 2), y)


def barrinha(y, pct):
    oled.rect(0, y, 128, 6, 1)
    oled.fill_rect(0, y, 128 * max(0, min(100, pct)) // 100, 6, 1)


def fmt(v, casas=1, sufixo=""):
    if v is None:
        return "--"
    return ("%." + str(casas) + "f%s") % (v, sufixo) if casas else "%d%s" % (v, sufixo)


def desenhar(s):
    """s: dicionário com o estado atual (montado no laço principal)."""
    oled.fill(0)
    t = s["tela"]
    # cabeçalho: nome da tela, posição e "!" piscando se há alarme não reconhecido
    oled.text(TELAS[t], 0, 0)
    pos = "%d/%d" % (t + 1, len(TELAS))
    oled.text(pos, 128 - 8 * len(pos), 0)
    if s["pendentes"] and s["pisca"]:
        oled.fill_rect(88, 0, 8, 8, 1)
        oled.text("!", 88, 0, 0)
    oled.hline(0, 10, 128, 1)

    nome = TELAS[t]
    if nome == "NIVEL":
        texto_grande("%d%%" % s["nivel"], 14)
        barrinha(40, s["nivel"])
        est = {"critico": "CRITICO", "alerta": "ATENCAO", "normal": "normal"}[s["estado"]]
        centro("lim %d%% %s" % (s["limite"], est), 52)
    elif nome == "AMBIENTE":
        oled.text("Temp  " + fmt(s["temperatura"], 1, " C"), 0, 16)
        oled.text("Umid  " + fmt(s["umidade"], 1, " %"), 0, 28)
        oled.text("Luz   " + fmt(s["luz"], 0, " %"), 0, 40)
        oled.text("Tampa " + ("ABERTA" if "tampa" in s["alarmes"] else "fechada"), 0, 52)
    elif nome == "BOMBA":
        oled.text("Vibracao %3d" % s["vibracao"], 0, 14)
        barrinha(24, s["vibracao"])
        oled.text("Ruido    %3d" % s["som"], 0, 34)
        barrinha(44, s["som"])
        centro("Bomba " + ("LIGADA" if s["bomba"] else "parada"), 55)
    elif nome == "LIMITE":
        centro("limite minimo", 14)
        texto_grande("%d%%" % s["limite"], 26)
        centro("gesto ^/v ou", 48)
        centro("segure botao", 56)
    elif nome == "CONEXAO":
        oled.text((TORRE + " " + REDES[wifi["idx"]][0])[:16] if REDES else TORRE, 0, 14)
        oled.text("WiFi " + (("%d dBm" % s["rssi"]) if s["rssi"] is not None else "desligado"), 0, 26)
        oled.text("Nuvem " + s["rede"].replace("nuvem ", ""), 0, 38)
        ult = s["ultimo_envio_s"]
        oled.text("Envio " + ("ha %ds" % ult if ult is not None else "--"), 0, 50)
    elif nome == "ALARMES":
        if not s["alarmes"]:
            centro("sem alarmes", 24)
        else:
            y = 14
            for chave, rec in list(s["alarmes"].items())[:3]:
                oled.text(NOMES_ALARME[chave] + ("" if rec else " *"), 0, y)
                y += 10
            centro("* = segure p/ rec" if s["pendentes"] else "reconhecidos", 46)
        if s["mensagem"]:
            oled.text(s["mensagem"][:16], 0, 56)
    oled.show()


# ---------------------------------------------------------------- laço principal
def principal():
    wifi_conectar(0)
    apds = apds9960.Apds9960(i2c)
    vib = vibracao_som.Vibracao(i2c)
    mic = vibracao_som.Som()
    htu = Htu21d()
    alarmes = Alarmes()
    gc.collect()
    iniciar_rede()

    limite = LIMITE_PADRAO
    tela = 0
    estado = None
    leds = None
    luz_bruta = luz = prox = None
    t_luz = t_wifi = t_desenho = t_pisca = t_bipe = t_atividade = time.ticks_ms()
    t_publica = t_gc = t_boot = time.ticks_ms()
    t_tampa = t_bomba = None
    t_pico = {"vibracao": 0, "ruido": 0}
    bomba = False
    pisca = False
    bipes = 0
    tela_ligada = True
    redesenhar = True
    mensagem = None
    # botão
    b_ant, t_press, longo_feito = 1, 0, False

    while True:
        agora = time.ticks_ms()
        atividade = False

        # ---------- sensores
        nivel = ler_nivel()
        htu.atualizar(agora)
        v = vib.atualizar() or 0
        r = mic.atualizar()
        if time.ticks_diff(agora, t_luz) >= 250:
            t_luz = agora
            luz_bruta, luz = apds.luz() if apds.ok else (None, None)
            prox = apds.proximidade() if apds.ok else None
            if prox is not None and prox >= PROX_PERTO:
                atividade = True

        # ---------- entradas: botão (clique / segurar) e gestos
        acao = None
        b = botao.value()
        if b == 0 and b_ant == 1:
            t_press, longo_feito = agora, False
        elif b == 0 and not longo_feito and time.ticks_diff(agora, t_press) >= CLIQUE_LONGO_MS:
            longo_feito, acao = True, "longo"
        elif b == 1 and b_ant == 0 and not longo_feito and time.ticks_diff(agora, t_press) >= 30:
            acao = "clique"
        b_ant = b
        g = apds.gesto() if apds.ok else None
        if g:
            print("Gesto:", g)
            acao = "g_" + g
        if acao:
            atividade = True
            if not tela_ligada:
                acao = None          # o primeiro toque só acende a tela
            elif acao in ("clique", "g_direita"):
                tela = (tela + 1) % len(TELAS)
            elif acao == "g_esquerda":
                tela = (tela - 1) % len(TELAS)
            elif TELAS[tela] == "LIMITE" and acao in ("longo", "g_cima", "g_baixo"):
                passo = -LIMITE_PASSO if acao == "g_baixo" else LIMITE_PASSO
                novo = limite + passo
                if acao == "longo" and novo > LIMITE_MAX:
                    novo = LIMITE_MIN            # segurando o botão, dá a volta
                novo = max(LIMITE_MIN, min(LIMITE_MAX, novo))
                if novo != limite:
                    limite = novo
                    print("Limite:", limite)
                    with _trava:
                        limite_pendente[0] = limite
                        _urgente[0] = True
            elif acao in ("longo", "g_cima"):
                if alarmes.reconhecer():
                    tela = TELAS.index("ALARMES")
            redesenhar = True

        # ---------- nível: bar graph, estado e alarme
        nl = leds_barra(nivel, leds)
        if nl != leds:
            leds = nl
            barra(leds)
        novo_estado = estado_de(nivel, estado, limite)
        if novo_estado != estado:
            print("Nivel %d%% -> %s (limite %d%%)" % (nivel, novo_estado, limite))
            if novo_estado == "critico":
                bipes, t_bipe = 6, agora
                som_buzzer(True)
            elif estado == "critico":
                bipes = 0
                som_buzzer(False)
            if estado is not None and novo_estado != "critico":
                enfileirar_evento("nivel_alerta" if novo_estado == "alerta" else "normalizado", nivel)
            estado = novo_estado
            redesenhar = True
        if alarmes.definir("nivel", estado == "critico", nivel):
            tela, atividade = 0, True

        # tampa aberta: luz acima do limiar por 3 s (e some depois de 3 s abaixo)
        if luz is not None:
            acima = luz >= LUZ_TAMPA if "tampa" not in alarmes.ativos else luz >= LUZ_TAMPA - 5
            if acima != ("tampa" in alarmes.ativos):
                t_tampa = t_tampa or agora
                if time.ticks_diff(agora, t_tampa) >= 3000:
                    if alarmes.definir("tampa", acima, luz):
                        atividade = True
                    t_tampa = None
            else:
                t_tampa = None
        if htu.umidade is not None:
            if alarmes.definir("vazamento", htu.umidade > UMIDADE_VAZAMENTO, htu.umidade):
                atividade = True

        # picos de vibração e ruído viram eventos (vibração: 1 a cada 10 s; ruído: 1 por minuto).
        # Nos primeiros 15 s não: o Wi-Fi ligando interfere no microfone e o chiado de
        # fundo ainda está sendo aprendido.
        aquecido = time.ticks_diff(agora, t_boot) >= 15000
        for nome, valor, pico in (("vibracao", v, PICO_VIBRACAO), ("ruido", r, PICO_RUIDO)):
            if aquecido and valor >= pico and time.ticks_diff(agora, t_pico[nome]) >= INTERVALO_PICO[nome]:
                t_pico[nome] = agora
                enfileirar_evento(nome, valor)
        # bomba ligada: vibração e ruído acima do limiar por 2 s
        if v >= BOMBA and r >= BOMBA:
            t_bomba = t_bomba or agora
            if not bomba and time.ticks_diff(agora, t_bomba) >= 2000:
                bomba = True
                enfileirar_evento("bomba_ligada", v)
        else:
            t_bomba = None
            bomba = False

        # ---------- bipes e LED RGB (pisca 1x por segundo)
        if bipes and time.ticks_diff(agora, t_bipe) >= BIPE_MS:
            t_bipe = agora
            bipes -= 1
            som_buzzer(bipes % 2 == 0 and bipes > 0)
        if time.ticks_diff(agora, t_pisca) >= 500:
            t_pisca = agora
            pisca = not pisca
            pendentes = alarmes.pendentes()
            if pendentes:
                rgb(VERMELHO if pisca else DESLIGADO)
            elif alarmes.ativos:
                rgb(VERMELHO)                       # reconhecido: vermelho fixo
            elif estado == "alerta":
                rgb(AMARELO if pisca else DESLIGADO)
            else:
                rgb(DESLIGADO)
            if pendentes:
                redesenhar = True                   # "!" piscando no cabeçalho

        # ---------- o que vai para a nuvem (a cada 250 ms: menos lixo de memória)
        if time.ticks_diff(agora, t_publica) >= 250:
            t_publica = agora
            publicar({
                "nivel": nivel, "limite": limite, "estado": estado, "faixa": leds * 25,
                "temperatura": htu.temperatura, "umidade": htu.umidade,
                "luz": luz, "luzBruta": luz_bruta, "proximidade": prox,
                "vibracao": v, "som": r, "bombaLigada": bomba,
                "alarmes": list(alarmes.ativos) or None,
            })

        # coleta de lixo frequente: a memória do Python não fragmenta nem cresce
        # (se crescer, toma a memória que o TLS do Firebase precisa e a nuvem cai)
        if time.ticks_diff(agora, t_gc) >= 1000:
            t_gc = agora
            gc.collect()

        # ---------- Wi-Fi
        if NUVEM:
            t_wifi = wifi_verificar(agora, t_wifi)

        # ---------- display: acende com presença, apaga após 60 s sem ninguém
        if atividade:
            t_atividade = agora
            if not tela_ligada:
                tela_ligada = True
                oled.poweron()
                redesenhar = True
        elif tela_ligada and not alarmes.pendentes() and time.ticks_diff(agora, t_atividade) >= TELA_APAGA_MS:
            tela_ligada = False
            oled.poweroff()
        if tela_ligada and (redesenhar or time.ticks_diff(agora, t_desenho) >= DESENHO_MS):
            t_desenho = agora
            redesenhar = False
            ult = nuvem["ultimo_ms"]
            desenhar({
                "tela": tela, "nivel": nivel, "limite": limite, "estado": estado,
                "temperatura": htu.temperatura, "umidade": htu.umidade, "luz": luz,
                "vibracao": v, "som": r, "bomba": bomba,
                "alarmes": alarmes.ativos, "pendentes": alarmes.pendentes(), "pisca": pisca,
                "rede": rede_txt(), "mensagem": mensagem,
                "rssi": wlan.status("rssi") if wlan.isconnected() else None,
                "ultimo_envio_s": time.ticks_diff(agora, ult) // 1000 if ult is not None else None,
            })

        time.sleep_ms(10)


try:
    principal()
except KeyboardInterrupt:
    som_buzzer(False)
    rgb(DESLIGADO)
    barra(0)
    oled.fill(0)
    oled.text("Parado (Ctrl-C)", 4, 28)
    oled.show()
