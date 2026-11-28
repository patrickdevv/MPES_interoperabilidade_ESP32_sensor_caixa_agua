# Monitor da caixa d'água — RoboCore BlackBoard Wisdom (ESP32 / MicroPython)
#
# Interface local (v0.2.0)
#   Slider ....... nível da água (0..100%)
#   Bar graph .... nível, 25% por LED
#   LED RGB ...... apagado = normal · amarelo piscando = atenção (até limite + 25)
#                  vermelho piscando = alarme não reconhecido · vermelho fixo = reconhecido
#   Buzzer ....... 3 bipes ao entrar no crítico (D25, conector SERVO; a placa não tem buzzer)
#   OLED ......... 7 telas: Nível, Ambiente, Bomba, Limite, Conexão, Alarmes, Diag
#   Botão ........ clique = próxima tela · segurar 1 s = reconhecer alarme
#                  (na tela Limite, segurar 1 s = limite + 5)
#   Gestos ....... direita/esquerda = próxima/anterior · cima = reconhecer alarme
#                  (na tela Limite, cima/baixo = limite + 5 / - 5)
#   Proximidade .. acende o display quando alguém chega perto; apaga após 60 s sem ninguém
#   Alarmes ...... nível no limite ou abaixo · tampa aberta (luz forte por 3 s)
#                  · possível vazamento (umidade > 85%)
#   Eventos ...... picos de vibração e de ruído; bomba detectada = vibração + ruído por 2 s
#   Comandos ..... (v1.0.0) do dashboard: limite, mensagem (OLED por 10 s), reconhecer alarme e
#                  bomba (relé D33). A placa executa e marca o comando como executado; um
#                  pendente há mais de 10 min vira "vencido" sem executar (não repete após reinício)
#
# Nuvem (v0.3.0): a thread de rede grava em devices/{torre}/ no Firebase (firebase.py):
#   latest + status a cada 5 s e na hora em que o estado muda, history a cada 30 s,
#   events dos alarmes, o reconhecimento deles e config/limite quando muda na placa.
#   Sem rede tudo o que é local continua (RNF01); o laço nunca espera a rede (RNF02).
#
# Diagnóstico: diagnostico.py guarda o rastro (RTC), o log (flash) e manda o diag, os boots
#   e os logs ao Firebase no mesmo PATCH do estado. Tela DIAG no OLED. Ver o topo daquele arquivo.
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
import diagnostico

try:
    import config
except ImportError:
    config = None

# o diagnóstico nasce antes do hardware: o que der errado daqui em diante fica registrado
diag = diagnostico.Diagnostico(versao="1.1.0")

# ---------------------------------------------------------------- configuração
INVERTER_SLIDER = getattr(config, "INVERTER_SLIDER", True)  # nesta placa o slider lê invertido
TORRE = getattr(config, "DISPOSITIVO_ID", "torre-a")       # precisa ser a torre da conta da placa
NUVEM = bool(config and getattr(config, "FIREBASE_API_KEY", None))

LIMITE_PADRAO, LIMITE_MIN, LIMITE_MAX, LIMITE_PASSO = 25, 10, 60, 5
FAIXA_ATENCAO = 25       # atenção vai do limite até limite + 25
HISTERESE = 4            # ao subir, só sai do estado 4 pontos acima da divisa (com 2, o ruído do
                         # slider parado perto do limite ficava cruzando a divisa e gerando eventos)
URGENTE_MIN_MS = 3000    # envio imediato do estado (ao mudar) no máximo a cada 3 s
LUZ_TAMPA = 90           # luz (%) acima disso por 3 s = tampa aberta
UMIDADE_VAZAMENTO = 85   # umidade (%) acima disso = possível vazamento
PICO_VIBRACAO = 60       # vibração acima disso vira evento
PICO_RUIDO = 85          # ruído acima disso vira evento (numa sala com conversa, 70 disparava toda hora)
INTERVALO_PICO = {"vibracao": 10000, "ruido": 60000}   # no máximo 1 evento por intervalo
BOMBA = 25               # vibração e ruído acima disso por 2 s = bomba detectada
COMANDOS_MS = 5000       # busca de comandos pendentes (RF09: confirmar em até 10 s). Cada busca
                         # abre uma conexão TLS (~33 KB): mais frequente que isso falta memória
COMANDO_VENCE_MS = 10 * 60 * 1000   # comando pendente há mais que isso é descartado
MENSAGEM_MS = 10000      # mensagem do dashboard fica 10 s na tela
PROX_PERTO = 60          # proximidade (0..255) que acende o display
TELA_APAGA_MS = 60000

ESTADO_MS = 5000         # latest + status (RF04)
HISTORICO_MS = 30000     # history (RF05)
AMBIENTE_MS = 2000
WIFI_TENTATIVA_MS = 15000   # tempo para cada rede conectar antes de tentar a próxima
NUVEM_FALHA_MS = 45000      # AUTO: nuvem falhando há 45 s seguidos -> próxima rede
WIFI_TXPOWER = 13           # dBm (padrão ~20): o pico de corrente do rádio derrubava a tensão
                            # da placa (brownout) numa porta USB fraca; com o roteador perto basta
WDT_MS = 60000              # watchdog de hardware: laço travado por 60 s -> o chip reinicia a placa
REINICIO_NUVEM_MS = 150000  # nenhum envio bem-sucedido há 2,5 min (com Wi-Fi) -> reinicia a placa
NUVEM_PARADA_MS = 60000     # nenhum envio bem-sucedido há 60 s (falha ou chamada travada):
                            # AUTO troca de rede; modo fixo reconecta na mesma
DIAG_MS = 15000             # devices/{torre}/diag (o diagnóstico ao vivo) vai a cada 15 s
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
rele = machine.Pin(33, machine.Pin.OUT, value=0)   # conector RELAY: "bomba" (um LED no lugar da bomba)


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
diag.wlan = wlan
_trava = _thread.allocate_lock()
leitura = {}                 # o laço escreve, a rede lê
fila_eventos = []            # (tipo, valor, chave do alarme ou None)
fila_reconhecer = []         # chaves de alarme reconhecidas na placa
evento_do_alarme = {}        # chave do alarme -> id do evento no Firebase
limite_pendente = [None]     # (limite, origem) a gravar em config
limite_remoto = [None]       # limite lido de config no boot (o laço aplica)
fila_comandos = []           # (id, tipo, valor) a executar no laço principal
fila_confirmar = []          # (id, estado) a confirmar no Firebase
_urgente = [False]
rede_viva = [True]           # a thread de rede marca False se morrer (o laço reinicia a placa)
nuvem = {"ok": False, "ultimo_ms": None, "erro": None, "falha_desde": None}


# Redes em ordem de prioridade (config.WIFI_REDES); sem a lista, usa WIFI_SSID/WIFI_SENHA.
REDES = [(ssid, senha) for ssid, senha in
         (getattr(config, "WIFI_REDES", None) or
          ([(config.WIFI_SSID, config.WIFI_SENHA)] if config else []))
         if ssid]                                   # rede sem nome (não preenchida) fica de fora
wifi = {"idx": 0, "conectou": False, "desde": 0}

# Seletor de rede (tela Conexão): 0 = AUTO (prioridade + contingência); 1..n = só REDES[n-1].
# A escolha fica num arquivo da placa e vale depois de reiniciar.
ARQ_MODO = "rede.cfg"


def modo_ler():
    try:
        with open(ARQ_MODO) as f:
            m = int(f.read().strip())
        return m if 0 <= m <= len(REDES) else 0
    except (OSError, ValueError):
        return 0


def modo_gravar(m):
    try:
        with open(ARQ_MODO, "w") as f:
            f.write(str(m))
    except OSError:
        pass


def modo_nome(m):
    return "AUTO" if m == 0 else REDES[m - 1][0]


wifi["modo"] = modo_ler()


def wifi_conectar(idx, motivo):
    """Dispara a conexão com REDES[idx] sem bloquear; o laço segue funcionando."""
    if not REDES:
        return
    wifi["idx"] = idx
    wlan.active(True)
    try:
        wlan.config(txpower=WIFI_TXPOWER)
    except (ValueError, OSError):
        pass
    try:
        wlan.disconnect()
    except OSError:
        pass
    ssid, senha = REDES[idx]
    print("Wi-Fi: tentando %s (%d/%d)" % (ssid, idx + 1, len(REDES)))
    diag.wifi_tentando(ssid, motivo)
    wlan.connect(ssid, senha)


def wifi_verificar(agora, t_tentativa):
    """Prioridade: a 1ª rede. Se a tentativa não conectar em 15 s, passa para a próxima;
    se a conexão cair, recomeça pela 1ª. Conectada, não troca (trocar derruba a nuvem)."""
    fixo = wifi["modo"] - 1 if wifi["modo"] else None   # índice da rede fixa, ou None (AUTO)
    if wlan.isconnected():
        if not wifi["conectou"]:
            wifi["conectou"] = True
            wifi["desde"] = agora
            print("Wi-Fi: conectado a %s" % REDES[wifi["idx"]][0])
        # AUTO: Wi-Fi conectado mas a nuvem falhando há 45 s SEGUIDOS (rede lotada, sem
        # internet...): passa para a próxima rede. Uma falha isolada não troca.
        falha = nuvem["falha_desde"]
        trocar = fixo is None and len(REDES) > 1 and falha is not None and \
            time.ticks_diff(agora, falha) >= NUVEM_FALHA_MS and \
            time.ticks_diff(agora, wifi["desde"]) >= NUVEM_FALHA_MS
        # Vigia: nenhum envio bem-sucedido há 60 s, nem falha (a thread pode estar presa
        # numa chamada de rede). Derrubar o Wi-Fi destrava a chamada.
        ult = nuvem["ultimo_ms"]
        ref = wifi["desde"] if ult is None or time.ticks_diff(ult, wifi["desde"]) < 0 else ult
        parada = time.ticks_diff(agora, ref) >= NUVEM_PARADA_MS
        if trocar or parada:
            wifi["conectou"] = False
            nuvem["falha_desde"] = None
            motivo = "nuvem falhando 45 s" if trocar else "nuvem parada 60 s"
            if fixo is None and len(REDES) > 1:
                print("Wi-Fi: %s sem internet util, trocando de rede" % REDES[wifi["idx"]][0])
                wifi_conectar((wifi["idx"] + 1) % len(REDES), motivo)
            else:
                print("Wi-Fi: nuvem parada em %s, reconectando" % REDES[wifi["idx"]][0])
                wifi_conectar(wifi["idx"], motivo)
        return agora
    if time.ticks_diff(agora, t_tentativa) < WIFI_TENTATIVA_MS:
        return t_tentativa
    if fixo is not None:
        wifi["conectou"] = False
        wifi_conectar(fixo, "modo fixo, sem conexao")      # modo fixo: insiste na mesma rede
    elif wifi["conectou"]:
        wifi["conectou"] = False
        wifi_conectar(0, "conexao caiu")                   # caiu: volta à prioridade
    else:
        wifi_conectar((wifi["idx"] + 1) % len(REDES), "nao conectou em 15 s")  # próxima rede
    return agora


def trocar_modo():
    """Tela Conexão: AUTO -> rede 1 -> rede 2 -> ... -> AUTO. Reconecta na hora."""
    wifi["modo"] = (wifi["modo"] + 1) % (len(REDES) + 1)
    modo_gravar(wifi["modo"])
    print("Rede: modo", modo_nome(wifi["modo"]))
    wifi["conectou"] = False
    nuvem["falha_desde"] = None
    wifi_conectar(wifi["modo"] - 1 if wifi["modo"] else 0, "troca de modo na placa")


def publicar(dados):
    with _trava:
        leitura.update(dados)


def enfileirar_evento(tipo, valor, chave=None):
    print("Evento:", tipo, valor)
    with _trava:
        fila_eventos.append((tipo, valor, chave))
        _urgente[0] = True


def _rede():
    # uma exceção fora do try do laço mataria a thread em silêncio (a placa seguiria sem nuvem
    # até o reinício de 2,5 min, sem saber por quê): fica registrada, e o laço reinicia a placa
    try:
        _rede_laco()
    except BaseException as e:
        diag.excecao(e, "thread de rede")
        rede_viva[0] = False


def _rede_laco():
    import firebase
    firebase.ao_fase = diag.fase
    fb = firebase.Firebase(config.FIREBASE_API_KEY, config.FIREBASE_DB_URL,
                           config.PLACA_EMAIL, config.PLACA_SENHA, TORRE, rastro=diag)
    t_estado = t_hist = t_cmd = time.ticks_add(time.ticks_ms(), -HISTORICO_MS)
    t_diag = time.ticks_add(time.ticks_ms(), -DIAG_MS)
    caiu_em = None          # quando a nuvem começou a falhar (para o evento de volta)
    relogio = None          # (horário do servidor em ms, ticks locais naquele instante)
    config_lida = False
    em_execucao = set()     # comandos já entregues ao laço e ainda não confirmados
    while True:
        diag.descarregar()      # o log da flash é gravado por esta thread, fora do laço do botão
        if not wlan.isconnected():
            nuvem["ok"] = False
            diag.fase("sem wifi")
            time.sleep_ms(500)
            continue
        try:
            # memória limpa antes de cada rodada: cada requisição abre uma conexão TLS nova
            # e precisa de ~33 KB livres de uma vez (sem isso: MBEDTLS_ERR_MPI_ALLOC_FAILED)
            gc.collect()
            with _trava:
                eventos = fila_eventos[:]
                del fila_eventos[:]
                reconhecer = fila_reconhecer[:]
                del fila_reconhecer[:]
                limite = limite_pendente[0]
                limite_pendente[0] = None
                confirmar = fila_confirmar[:]
                del fila_confirmar[:]
                l = dict(leitura)
                urgente = _urgente[0]
                _urgente[0] = False
            if not l:
                time.sleep_ms(200)
                continue
            agora = time.ticks_ms()
            enviou = False
            desde_estado = time.ticks_diff(agora, t_estado)
            if (urgente and desde_estado >= URGENTE_MIN_MS) or desde_estado >= ESTADO_MS:
                t_estado = agora
                com_diag = time.ticks_diff(agora, t_diag) >= DIAG_MS
                srv = fb.enviar_estado(l, rssi=wlan.status("rssi"),
                                       extra=diag.pacote(com_diag, com_logs=True))
                if fb.extra_enviado:
                    diag.enviado()
                    if com_diag:
                        t_diag = agora
                if isinstance(srv, int):
                    relogio = (srv, time.ticks_ms())
                    diag.definir_relogio(*relogio)
                enviou = True
            if not config_lida:
                # no boot, volta com o último limite configurado (placa ou dashboard)
                lim = fb.ler_config().get("limite")
                if isinstance(lim, int) and LIMITE_MIN <= lim <= LIMITE_MAX:
                    limite_remoto[0] = lim
                config_lida = True
            for i, (cid, estado) in enumerate(confirmar):
                try:
                    fb.confirmar(cid, estado)
                    em_execucao.discard(cid)
                    print("Comando %s: %s" % (cid, estado))
                except Exception:
                    with _trava:
                        fila_confirmar[:0] = confirmar[i:]
                    raise
            # comandos só nas rodadas em que o estado não foi enviado: cada requisição leva
            # 1-3 s, e o estado tem prioridade (o latest chega mais perto dos 5 s)
            if not enviou and time.ticks_diff(agora, t_cmd) >= COMANDOS_MS:
                t_cmd = agora
                pendentes = fb.comandos_pendentes()
                agora_srv = None if relogio is None else relogio[0] + time.ticks_diff(time.ticks_ms(), relogio[1])
                for cid in sorted(pendentes, key=lambda k: pendentes[k].get("criadoEm", 0)):
                    if cid in em_execucao:
                        continue
                    cmd = pendentes[cid]
                    criado = cmd.get("criadoEm")
                    if agora_srv is not None and isinstance(criado, int) and agora_srv - criado > COMANDO_VENCE_MS:
                        fb.confirmar(cid, "vencido")
                        print("Comando %s: vencido (%s)" % (cid, cmd.get("tipo")))
                        continue
                    em_execucao.add(cid)
                    with _trava:
                        fila_comandos.append((cid, cmd.get("tipo"), cmd.get("valor")))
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
                    fb.gravar_limite(limite[0], limite[1])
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
                if caiu_em is not None:
                    diag.evento("nuvem_voltou", foraS=time.ticks_diff(time.ticks_ms(), caiu_em) // 1000)
                    caiu_em = None
            nuvem["ok"], nuvem["erro"], nuvem["falha_desde"] = True, None, None
            diag.fase("ocioso")
            time.sleep_ms(100)
        except Exception as e:
            if nuvem["ok"] or nuvem["erro"] != str(e):
                print("Nuvem: falha:", e)
            if nuvem["ok"]:
                caiu_em = time.ticks_ms()
                diag.evento("nuvem_caiu", erro=diagnostico._ascii(e, 60),
                            classe=diagnostico.classificar_erro(e))
            nuvem["ok"], nuvem["erro"] = False, str(e)
            if nuvem["falha_desde"] is None:
                nuvem["falha_desde"] = time.ticks_ms()
            diag.fase("espera apos falha")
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
    try:
        _thread.start_new_thread(_rede, ())
    except Exception as e:     # sem memória para a thread: a placa segue só local, registrada
        diag.excecao(e, "iniciar a thread de rede")
        rede_viva[0] = False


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
TELAS = ["NIVEL", "AMBIENTE", "BOMBA", "LIMITE", "CONEXAO", "ALARMES", "DIAG"]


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


ACENTOS = {"á": "a", "à": "a", "â": "a", "ã": "a", "é": "e", "ê": "e", "í": "i", "ó": "o",
           "ô": "o", "õ": "o", "ú": "u", "ü": "u", "ç": "c", "Á": "A", "À": "A", "Â": "A",
           "Ã": "A", "É": "E", "Ê": "E", "Í": "I", "Ó": "O", "Ô": "O", "Õ": "O", "Ú": "U", "Ç": "C"}


def ascii_oled(txt):
    """A fonte do OLED só tem ASCII: troca letras acentuadas pela versão sem acento."""
    return "".join(ACENTOS.get(c, c if ord(c) < 128 else "?") for c in txt)


def quebrar(txt, largura=16):
    linhas, atual = [], ""
    for palavra in txt.split():
        while len(palavra) > largura:
            if atual:
                linhas.append(atual)
                atual = ""
            linhas.append(palavra[:largura])
            palavra = palavra[largura:]
        if not atual:
            atual = palavra
        elif len(atual) + 1 + len(palavra) <= largura:
            atual += " " + palavra
        else:
            linhas.append(atual)
            atual = palavra
    if atual:
        linhas.append(atual)
    return linhas


def desenhar(s):
    """s: dicionário com o estado atual (montado no laço principal)."""
    oled.fill(0)
    if s["msg_ativa"]:
        oled.fill_rect(0, 0, 128, 11, 1)
        oled.text("MENSAGEM", 32, 2, 0)
        for i, linha in enumerate(quebrar(s["mensagem"])[:5]):
            centro(linha, 16 + i * 10)
        oled.show()
        return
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
        centro("Bomba " + ("LIGADA" if s["bomba"] else "parada") +
               (" *" if s["bomba_detectada"] else ""), 55)
    elif nome == "LIMITE":
        centro("limite minimo", 14)
        texto_grande("%d%%" % s["limite"], 26)
        centro("gesto ^/v ou", 48)
        centro("segure botao", 56)
    elif nome == "CONEXAO":
        oled.text(("Modo " + modo_nome(wifi["modo"]))[:16], 0, 13)
        rede = REDES[wifi["idx"]][0] if REDES else "-"
        sinal = ("%d" % s["rssi"]) if s["rssi"] is not None else "--"
        oled.text((rede[:11] + " " + sinal)[:16], 0, 23)
        ult = s["ultimo_envio_s"]
        oled.text(("Nuvem " + s["rede"].replace("nuvem ", ""))[:16], 0, 33)
        oled.text("Envio " + ("ha %ds" % ult if ult is not None else "--"), 0, 43)
        centro("segure: modo", 55)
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
    elif nome == "DIAG":
        for i, linha in enumerate(diag.tela()):
            oled.text(linha, 0, 13 + i * 10)
    oled.show()


# ---------------------------------------------------------------- laço principal
def principal():
    wifi_conectar(wifi["modo"] - 1 if wifi["modo"] else 0, "boot")
    print("Rede: modo", modo_nome(wifi["modo"]))
    apds = apds9960.Apds9960(i2c)
    vib = vibracao_som.Vibracao(i2c)
    mic = vibracao_som.Som()
    htu = Htu21d()
    alarmes = Alarmes()
    gc.collect()
    iniciar_rede()
    # A thread de rede às vezes trava numa chamada que não retorna e segura o interpretador
    # (o laço para junto). O watchdog de hardware reinicia a placa se o laço parar 60 s.
    wdt = machine.WDT(timeout=WDT_MS)
    t_boot_rede = time.ticks_ms()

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
    t_msg = None          # quando a mensagem do dashboard chegou (fica MENSAGEM_MS na tela)
    bomba_rele = False    # estado do relé, comandado pelo dashboard
    # botão
    b_ant, t_press, longo_feito = 1, 0, False

    while True:
        agora = time.ticks_ms()
        atividade = False
        wdt.feed()
        diag.volta(agora)
        if NUVEM:
            diag.wifi(agora, wlan.isconnected(), REDES[wifi["idx"]][0] if REDES else "")
        else:
            diag.descarregar()      # sem a thread de rede, o laço grava o log
        # thread de rede morta (ou que nem iniciou): reinicia, mas só depois de 5 min ligada,
        # para um erro que se repete no boot não virar um laço de reinícios sem interface local
        if not rede_viva[0] and NUVEM and diag.uptime(agora) >= 300:
            diag.reiniciar("thread de rede morreu (%s)" % (diag.ultimo_erro or "ver excecao"))
        # laço rodando mas a nuvem parada há 2,5 min mesmo com Wi-Fi: reinicia (volta em ~30 s)
        if NUVEM and wlan.isconnected():
            ref = nuvem["ultimo_ms"] if nuvem["ultimo_ms"] is not None else t_boot_rede
            if time.ticks_diff(agora, ref) >= REINICIO_NUVEM_MS:
                print("Nuvem parada ha 2,5 min: reiniciando a placa")
                diag.reiniciar("nuvem parada 2,5 min (ultimo erro: %s)" % (diag.ultimo_erro or "-"))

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
            elif TELAS[tela] == "CONEXAO" and acao in ("longo", "g_cima", "g_baixo") and REDES:
                trocar_modo()
                t_wifi = agora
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
                        limite_pendente[0] = (limite, "placa")
                        _urgente[0] = True
            elif acao in ("longo", "g_cima"):
                if alarmes.reconhecer():
                    tela = TELAS.index("ALARMES")
            redesenhar = True

        # ---------- comandos do dashboard (a thread de rede busca; o laço executa)
        if limite_remoto[0] is not None:
            with _trava:
                lim, limite_remoto[0] = limite_remoto[0], None
            if lim != limite:
                limite = lim
                print("Limite restaurado de config:", limite)
                redesenhar = True
        if fila_comandos:
            with _trava:
                comandos = fila_comandos[:]
                del fila_comandos[:]
            for cid, tipo, valor in comandos:
                print("Comando:", tipo, valor)
                if tipo == "limite" and isinstance(valor, (int, float)):
                    limite = max(LIMITE_MIN, min(LIMITE_MAX, int(valor)))
                    with _trava:
                        limite_pendente[0] = (limite, "dashboard")
                elif tipo == "mensagem":
                    mensagem = ascii_oled(str(valor))[:40]
                    t_msg = agora
                    atividade = True
                elif tipo == "reconhecer":
                    alarmes.reconhecer()
                elif tipo == "bomba":
                    bomba_rele = bool(valor)
                    rele.value(1 if bomba_rele else 0)
                with _trava:
                    fila_confirmar.append((cid, "executado"))
                    _urgente[0] = True
            redesenhar = True
        msg_ativa = t_msg is not None and time.ticks_diff(agora, t_msg) < MENSAGEM_MS
        if t_msg is not None and not msg_ativa:
            t_msg = None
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
                "vibracao": v, "som": r, "bombaLigada": bomba_rele, "bombaDetectada": bomba,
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
                "vibracao": v, "som": r, "bomba": bomba_rele, "bomba_detectada": bomba,
                "msg_ativa": msg_ativa,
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
except Exception as e:
    # sem isto a placa caía no REPL e ficava offline até o watchdog (ou para sempre, se o
    # erro viesse antes dele): o erro fica no erro.log e no log, e a placa reinicia
    som_buzzer(False)
    diag.excecao(e, "laco principal")
    diag.reiniciar("excecao no laco principal")
