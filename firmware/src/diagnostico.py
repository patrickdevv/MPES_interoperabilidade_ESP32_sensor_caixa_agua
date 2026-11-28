# Diagnóstico da placa: por que ela fica offline (energia, Wi-Fi, memória, flash ou travamento).
#
# O que acontece fica guardado em três lugares, cada um sobrevivendo a um tipo de queda:
#   RTC (memória do relógio, 2 KB) .. o RASTRO: a fase em que a placa está agora ("PATCH /",
#        "dns ...", "sem wifi"), o uptime, a memória e o sinal. Reescrito a cada segundo e a
#        cada troca de fase, sem gastar a flash. Sobrevive ao watchdog, ao machine.reset() e
#        ao pânico; some quando falta energia. No boot, o rastro anterior diz onde ela parou.
#   Flash (diag.log + diag.1.log, até 2 x 16 KB) .. uma linha JSON por evento (boot, Wi-Fi
#        caiu, nuvem caiu, laço parado, reinício, exceção) e uma amostra por minuto. Sobrevive
#        a tudo: a última linha antes do boot diz até quando a placa funcionou.
#        Ler pelo USB: firmware/baixar_log.sh <porta>
#   Firebase .. devices/{torre}/diag (ao vivo, a cada 15 s), boots/{n} (um por boot, com a
#        causa) e logs/{boot-seq} (os eventos e as amostras), todos no mesmo PATCH do estado:
#        nenhuma conexão TLS a mais.
#
# Como ler a causa do reinício (machine.reset_cause() + rastro):
#   wdt ............. travou: o laço ficou 60 s sem rodar. O rastro diz em que fase.
#   soft + motivo ... a própria placa reiniciou (nuvem parada 2,5 min, exceção, thread morta).
#   soft sem motivo . pânico do sistema (erro em C, "Guru Meditation") ou Ctrl-D.
#   pwron ........... a energia caiu OU brownout (queda de tensão no pico do Wi-Fi). O ESP32
#                     informa os dois do mesmo jeito: o firmware/monitorar_serial.py separa
#                     ("Brownout detector was triggered"), e o foraS do boot ajuda: poucos
#                     segundos fora = brownout; minutos = alguém desligou.
#   hard ............ botão reset (EN) ou a porta serial abrindo (macOS).
import gc
import json
import os
import time

try:
    import machine
except ImportError:  # fora da placa (testes)
    machine = None
try:
    import esp32
except ImportError:
    esp32 = None
try:
    import _thread
    _nova_trava = _thread.allocate_lock
except ImportError:
    _nova_trava = None

ARQ, ARQ_ANT, ARQ_CONTA, ARQ_ERRO = "diag.log", "diag.1.log", "diag.cnt", "erro.log"
LOG_MAX = 16 * 1024       # tamanho de cada arquivo de log (são dois, em rodízio)
FLASH_MIN = 48 * 1024     # flash livre abaixo disso: para de gravar o log (e registra)
AMOSTRA_MS = 60000        # uma amostra das métricas por minuto (log e Firebase)
RSSI_MS = 5000
LACO_LENTO_MS = 1500      # o laço principal parado mais que isso vira evento
REDE_PRESA_MS = 20000     # uma requisição há mais que isso vira evento "rede_presa"
FILA_NUVEM_MAX = 40       # eventos esperando para subir (os mais antigos saem)
POR_ENVIO = 4             # eventos por PATCH (o corpo fica pequeno para o TLS)
AGORA_SERVIDOR = {".sv": "timestamp"}

CAUSAS = {}
if machine:
    for _n in ("PWRON_RESET", "HARD_RESET", "WDT_RESET", "DEEPSLEEP_RESET", "SOFT_RESET"):
        if hasattr(machine, _n):
            CAUSAS[getattr(machine, _n)] = _n[:-6].lower()   # "pwron", "wdt", ...

# wlan.status() depois de cair: o motivo do ESP-IDF (wifi_err_reason_t)
WIFI_MOTIVO = {
    1: "nao_especificado", 2: "auth_expirou", 3: "auth_saiu", 4: "assoc_expirou",
    5: "ap_lotado", 6: "nao_autenticado", 7: "nao_associado", 8: "a_placa_saiu",
    15: "handshake_expirou", 200: "sinal_sumiu", 201: "rede_nao_encontrada",
    202: "senha_errada", 203: "assoc_falhou", 204: "handshake_falhou", 205: "conexao_falhou",
    1000: "parado", 1001: "conectando", 1010: "conectado",
}


class _SemTrava:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _trava():
    return _nova_trava() if _nova_trava else _SemTrava()


def _ms():
    try:
        return time.ticks_ms()
    except AttributeError:
        return int(time.time() * 1000)


def _dif(a, b):
    try:
        return time.ticks_diff(a, b)
    except AttributeError:
        return a - b


def _ascii(txt, n=60):
    """O log e o OLED só levam ASCII (a leitura do fim do arquivo corta em qualquer byte)."""
    return "".join(c if 31 < ord(c) < 127 else "?" for c in str(txt))[:n]


def classificar_erro(erro):
    """A classe de uma falha de rede, para contar o que mais derruba a nuvem."""
    t = str(erro).upper()
    if "MEMORY" in t or "ENOMEM" in t or "ALLOC" in t:
        return "memoria"
    if "-202" in t or "GETADDRINFO" in t or "EAI_" in t:
        return "dns"
    if "TIMEDOUT" in t or "TIMEOUT" in t or "TIMED OUT" in t:
        return "timeout"
    if "MBEDTLS" in t or "SSL" in t or "TLS" in t:
        return "tls"
    if "ECONN" in t or "EHOSTUNREACH" in t or "ENOTCONN" in t or "EPIPE" in t:
        return "conexao"
    if "PERMISSION" in t:
        return "permissao"
    if "LOGIN" in t:
        return "login"
    if ": 4" in t or ": 5" in t:
        return "http"
    return "outro"


def suspeita(causa, rastro):
    """Uma frase com a causa provável do último reinício."""
    rastro = rastro or {}
    fase = rastro.get("f") or "?"
    mot = rastro.get("mot")
    if causa == "wdt":
        return "travou (watchdog) na fase: %s" % fase
    if causa == "soft":
        if mot:
            return "a placa reiniciou: %s" % mot
        return "panico do sistema ou Ctrl-D (fase: %s)" % fase
    if causa == "pwron":
        if rastro.get("u"):
            return "energia: brownout provavel (rastro sobreviveu; fase: %s)" % fase
        return "energia: desligou ou brownout (queda de tensao)"
    if causa == "hard":
        return "botao reset ou porta serial aberta"
    if causa == "deepsleep":
        return "acordou do deep sleep"
    return "desconhecida"


def memoria():
    """(livre, maior bloco, mínimo já visto) do heap do ESP-IDF, de onde o TLS aloca."""
    try:
        info = esp32.idf_heap_info(esp32.HEAP_DATA)
        return (sum(i[1] for i in info), max(i[2] for i in info), sum(i[3] for i in info))
    except Exception:
        return (None, None, None)


def heap():
    """(livre, usado) do heap do MicroPython (None fora da placa)."""
    try:
        return gc.mem_free(), gc.mem_alloc()
    except AttributeError:
        return None, None


def flash_livre():
    try:
        s = os.statvfs("/")
        return s[0] * s[3]
    except Exception:
        return None


def temp_chip():
    try:
        if hasattr(esp32, "mcu_temperature"):
            return esp32.mcu_temperature()
        return round((esp32.raw_temperature() - 32) / 1.8)
    except Exception:
        return None


def _uptime_txt(s):
    if s < 3600:
        return "%dm%02ds" % (s // 60, s % 60)
    if s < 86400:
        return "%dh%02dm" % (s // 3600, s % 3600 // 60)
    return "%dd%02dh" % (s // 86400, s % 86400 // 3600)


class Diagnostico:
    def __init__(self, versao=""):
        self._t = _trava()          # filas e contadores (as duas threads mexem)
        self._t_arq = _trava()      # arquivos
        self.versao = versao
        self.boot_ms = _ms()
        self.rtc = None
        cod = None
        if machine:
            try:
                self.rtc = machine.RTC()
                cod = machine.reset_cause()
            except Exception:
                pass
        self.causa = CAUSAS.get(cod, "desconhecida" if cod is None else str(cod))
        self.boot = self._contar_boot()
        self.anterior = self._ler_rtc()
        self.ultima = self._ultima_linha()
        self.excecao_anterior = self._ler_erro()
        self.suspeita = suspeita(self.causa, self.anterior)
        self.relogio = None         # (horário do servidor em ms, ticks naquele instante)
        self.wlan = None
        self.mot = None
        self.seq = 0
        self.fila_arq = []
        self.fila_nuvem = []        # [(caminho, registro, ticks)]
        self._enviando = []
        self.descartados = 0
        self.sem_espaco = 0
        self.erro_flash = None
        self.flash = flash_livre()
        # rede
        self.fase_txt, self.fase_ms, self._em_req, self._presa_avisada = "boot", self.boot_ms, False, False
        self.req_ok = self.req_falha = 0
        self.erros = {}
        self.ultimo_erro = None
        self._log_falha = (None, 0)
        self.ultimo_ok_ms = None
        # Wi-Fi
        self.wifi_conectado = None
        self.wifi_quedas = 0
        self.wifi_motivo = None
        self.wifi_desde = self.wifi_tentativa_ms = self.boot_ms
        self.ssid = None
        self.rssi = None
        self.canal = None
        self.txpower = None
        # laço
        self._ult_volta = None
        self._t_rtc = self._t_amostra = self._t_rssi = self.boot_ms
        self._zerar_janela()

        with self._t:
            self.fila_nuvem.append(("boots/%05d" % self.boot, {
                "boot": self.boot, "causa": self.causa, "suspeita": self.suspeita,
                "anterior": self.anterior, "ultima": self.ultima, "versao": versao,
                "excecao": self.excecao_anterior, "flashLivre": self.flash,
            }, self.boot_ms))
        self.evento("boot", causa=self.causa, suspeita=self.suspeita, anterior=self.anterior,
                    ultima=self.ultima, flash=self.flash)
        self._gravar_rtc(self.boot_ms)

    # ------------------------------------------------------------ o que ficou do boot anterior
    def _contar_boot(self):
        try:
            with open(ARQ_CONTA) as f:
                n = int(f.read().strip())
        except (OSError, ValueError):
            n = 0
        try:
            with open(ARQ_CONTA, "w") as f:
                f.write(str(n + 1))
        except OSError:
            pass
        return n + 1

    def _ler_rtc(self):
        if not self.rtc:
            return None
        try:
            bruto = self.rtc.memory()
            self.rtc.memory(b"")
            d = json.loads(bruto) if bruto else None
        except Exception:
            return None
        if not isinstance(d, dict):
            return None
        if d.get("b") is not None and d.get("b") != self.boot - 1:
            return None      # lixo ou rastro de outra gravação
        return d

    def _ultima_linha(self):
        for arq in (ARQ, ARQ_ANT):
            try:
                tam = os.stat(arq)[6]
                with open(arq, "rb") as f:
                    f.seek(max(0, tam - 800))
                    linhas = f.read().decode().split("\n")
            except (OSError, UnicodeError):
                continue
            for linha in reversed(linhas):
                if linha.startswith("{"):
                    try:
                        d = json.loads(linha)
                    except ValueError:
                        continue
                    return {k: d[k] for k in ("b", "u", "t", "k") if k in d}
        return None

    def _ler_erro(self):
        try:
            tam = os.stat(ARQ_ERRO)[6]
            with open(ARQ_ERRO, "rb") as f:
                f.seek(max(0, tam - 400))
                txt = f.read().decode()
            try:
                os.remove(ARQ_ERRO + ".ant")
            except OSError:
                pass
            os.rename(ARQ_ERRO, ARQ_ERRO + ".ant")
            return _ascii(txt, 400)
        except (OSError, UnicodeError):
            return None

    # ------------------------------------------------------------ relógio
    def definir_relogio(self, srv_ms, ticks):
        self.relogio = (srv_ms, ticks)

    def epoch(self, ticks):
        if not self.relogio:
            return None
        return self.relogio[0] + _dif(ticks, self.relogio[1])

    def uptime(self, agora=None):
        return _dif(agora if agora is not None else _ms(), self.boot_ms) // 1000

    # ------------------------------------------------------------ eventos
    def evento(self, tipo, **campos):
        agora = _ms()
        reg = {"k": tipo, "b": self.boot, "u": self.uptime(agora)}
        t = self.epoch(agora)
        if t:
            reg["t"] = t
        reg.update(campos)
        try:
            linha = json.dumps(reg)
        except Exception:
            linha = '{"k": "%s", "erro": "json"}' % tipo
        print("[diag]", linha)
        with self._t:
            self.seq += 1
            self.fila_arq.append(linha)
            if len(self.fila_arq) > 60:
                del self.fila_arq[0]
            self.fila_nuvem.append(("logs/%05d-%05d" % (self.boot, self.seq), reg, agora))
            if len(self.fila_nuvem) > FILA_NUVEM_MAX:
                # o registro do boot é o mais valioso: sai o evento mais antigo depois dele
                del self.fila_nuvem[1 if self.fila_nuvem[0][0].startswith("boots/") else 0]
                self.descartados += 1

    def excecao(self, e, onde):
        """Uma exceção que ia parar a placa: vai para o log, o erro.log e o rastro."""
        txt = str(e)
        try:
            import io
            import sys
            buf = io.StringIO()
            sys.print_exception(e, buf)
            txt = buf.getvalue()
        except Exception:
            pass
        self.evento("excecao", onde=onde, erro=_ascii(txt[-300:], 300))
        try:
            with open(ARQ_ERRO, "a") as f:
                f.write("--- boot %d, %ds, %s\n%s\n" % (self.boot, self.uptime(), onde, txt))
        except OSError:
            pass

    def reiniciar(self, motivo):
        """machine.reset() deixando o motivo no rastro e o log na flash."""
        self.mot = _ascii(motivo, 50)
        self.evento("reinicio", motivo=self.mot)
        self._gravar_rtc(_ms())
        self.descarregar()
        time.sleep_ms(200)
        machine.reset()

    # ------------------------------------------------------------ rede (chamado pelo firebase.py)
    def fase(self, txt):
        if txt != self.fase_txt:
            self.fase_txt, self.fase_ms, self._presa_avisada = txt, _ms(), False
            self._gravar_rtc(self.fase_ms)

    def inicio(self, op):
        self._em_req = True
        self.fase(op)

    def fim(self, op, ms, erro=None):
        self._em_req = False
        agora = _ms()
        with self._t:
            if erro is None:
                self.req_ok += 1
                self.ultimo_ok_ms = agora
                self.j_lat_soma += ms
                self.j_lat_n += 1
                if ms > self.j_lat_max:
                    self.j_lat_max = ms
            else:
                self.req_falha += 1
                classe = classificar_erro(erro)
                self.erros[classe] = self.erros.get(classe, 0) + 1
                self.ultimo_erro = "%s %s: %s" % (classe, op, _ascii(erro, 50))
        if erro is not None:
            # a primeira falha de cada classe e depois no máximo uma por minuto (o resto conta)
            ult_classe, t_ult = self._log_falha
            if classe != ult_classe or _dif(agora, t_ult) >= 60000:
                self._log_falha = (classe, agora)
                livre, bloco, minimo = memoria()
                self.evento("req_falha", op=op, classe=classe, erro=_ascii(erro, 60), ms=ms,
                            idfBloco=bloco, idfLivre=livre, heapLivre=heap()[0], rssi=self.rssi)
        elif ms >= 5000:
            self.evento("req_lenta", op=op, ms=ms, rssi=self.rssi)
        self.fase("ocioso")

    # ------------------------------------------------------------ Wi-Fi (chamado pelo laço)
    def wifi_tentando(self, ssid, motivo):
        self.wifi_tentativa_ms = _ms()
        try:
            self.txpower = self.wlan.config("txpower")
        except Exception:
            pass
        self.evento("wifi_tentando", ssid=_ascii(ssid, 24), motivo=motivo, txpower=self.txpower)

    def wifi(self, agora, conectado, ssid):
        if conectado == self.wifi_conectado:
            return
        antes, self.wifi_conectado = self.wifi_conectado, conectado
        if conectado:
            self.ssid = _ascii(ssid, 24)
            try:
                self.canal = self.wlan.config("channel")
            except Exception:
                self.canal = None
            self.rssi = self._ler_rssi()
            self.evento("wifi_conectou", ssid=self.ssid, ms=_dif(agora, self.wifi_tentativa_ms),
                        rssi=self.rssi, canal=self.canal)
        elif antes:          # caiu (a falta de conexão no boot não é queda)
            self.wifi_quedas += 1
            try:
                cod = self.wlan.status()
            except Exception:
                cod = None
            self.wifi_motivo = WIFI_MOTIVO.get(cod, str(cod))
            self.evento("wifi_caiu", motivo=self.wifi_motivo, cod=cod, rssi=self.rssi,
                        conectadoS=_dif(agora, self.wifi_desde) // 1000)
        self.wifi_desde = agora

    def _ler_rssi(self):
        try:
            if self.wlan.isconnected():
                return self.wlan.status("rssi")
        except Exception:
            pass
        return None

    # ------------------------------------------------------------ a cada volta do laço principal
    def _zerar_janela(self):
        self.j_laco_max = 0
        self.j_lat_soma = self.j_lat_n = self.j_lat_max = 0
        self.j_rssi_min = None

    def volta(self, agora):
        if self._ult_volta is not None:
            gap = _dif(agora, self._ult_volta)
            if gap > self.j_laco_max:
                self.j_laco_max = gap
            if gap >= LACO_LENTO_MS:
                self.evento("laco_parou", ms=gap, fase=self.fase_txt)
        self._ult_volta = agora
        if _dif(agora, self._t_rssi) >= RSSI_MS:
            self._t_rssi = agora
            self.rssi = self._ler_rssi()
            if self.rssi is not None and (self.j_rssi_min is None or self.rssi < self.j_rssi_min):
                self.j_rssi_min = self.rssi
        if _dif(agora, self._t_rtc) >= 1000:
            self._t_rtc = agora
            self._gravar_rtc(agora)
        idade = _dif(agora, self.fase_ms)
        if self._em_req and not self._presa_avisada and idade >= REDE_PRESA_MS:
            self._presa_avisada = True
            self.evento("rede_presa", fase=self.fase_txt, s=idade // 1000)
        if _dif(agora, self._t_amostra) >= AMOSTRA_MS:
            self._t_amostra = agora
            self.flash = flash_livre()
            self.evento("amostra", **self.metricas(agora))
            self._zerar_janela()

    def metricas(self, agora):
        livre, bloco, minimo = memoria()
        h_livre, h_usado = heap()
        return {
            "heapLivre": h_livre, "heapUsado": h_usado,
            "idfLivre": livre, "idfBloco": bloco, "idfMin": minimo, "flashLivre": self.flash,
            "rssi": self.rssi, "rssiMin": self.j_rssi_min, "wifiQuedas": self.wifi_quedas,
            "reqOk": self.req_ok, "reqFalha": self.req_falha,
            "latMedia": self.j_lat_soma // self.j_lat_n if self.j_lat_n else None,
            "latMax": self.j_lat_max or None, "lacoMax": self.j_laco_max,
            "tempChip": temp_chip(),
        }

    def _gravar_rtc(self, agora):
        if not self.rtc:
            return
        livre, bloco, minimo = memoria()
        r = {"b": self.boot, "u": self.uptime(agora), "t": self.epoch(agora), "f": self.fase_txt,
             "fs": _dif(agora, self.fase_ms) // 1000, "ib": bloco, "im": minimo,
             "hl": heap()[0], "rs": self.rssi, "wq": self.wifi_quedas,
             "e": self.ultimo_erro, "ok": None if self.ultimo_ok_ms is None else self.uptime(self.ultimo_ok_ms)}
        if self.mot:
            r["mot"] = self.mot
        try:
            self.rtc.memory(json.dumps(r).encode()[:2000])
        except Exception:
            pass

    # ------------------------------------------------------------ flash (thread de rede)
    def descarregar(self):
        with self._t:
            if not self.fila_arq:
                return
            linhas, self.fila_arq = self.fila_arq, []
        with self._t_arq:
            try:
                livre = flash_livre()
                if livre is not None and livre < FLASH_MIN:
                    self.sem_espaco += len(linhas)
                    return
                try:
                    tam = os.stat(ARQ)[6]
                except OSError:
                    tam = 0
                if tam > LOG_MAX:
                    try:
                        os.remove(ARQ_ANT)
                    except OSError:
                        pass
                    os.rename(ARQ, ARQ_ANT)
                with open(ARQ, "a") as f:
                    for linha in linhas:
                        f.write(linha)
                        f.write("\n")
            except OSError as e:
                self.erro_flash = _ascii(e, 40)

    # ------------------------------------------------------------ Firebase (thread de rede)
    def estado(self):
        """devices/{torre}/diag: o diagnóstico ao vivo."""
        agora = _ms()
        d = self.metricas(agora)
        d.update({
            "boot": self.boot, "uptime": self.uptime(agora), "causa": self.causa,
            "suspeita": self.suspeita, "versao": self.versao, "ssid": self.ssid, "canal": self.canal,
            "txpower": self.txpower, "wifiMotivo": self.wifi_motivo, "erros": self.erros or None,
            "ultimoErro": self.ultimo_erro, "fase": self.fase_txt,
            "faseS": _dif(agora, self.fase_ms) // 1000, "logsDescartados": self.descartados,
            "logSemEspaco": self.sem_espaco, "erroFlash": self.erro_flash, "ts": AGORA_SERVIDOR,
        })
        return d

    def pacote(self, com_diag, com_logs):
        """Os caminhos extras do PATCH do estado. Os eventos só sobem com o relógio conhecido
        (o horário de cada um sai dos ticks), e saem da fila só depois de enviados."""
        extra = {}
        if com_diag:
            extra["diag"] = self.estado()
        self._enviando = []
        if com_logs and self.relogio:
            with self._t:
                itens = self.fila_nuvem[:POR_ENVIO]
            for caminho, reg, ticks in itens:
                r = dict(reg)
                r["ts"] = self.epoch(ticks)
                if caminho.startswith("boots/"):
                    r["inicio"] = r["ts"]
                    # o rastro da RTC (1 s de precisão) vale mais que a última linha da flash (até 1 min)
                    ult = (self.anterior or {}).get("t") or (self.ultima or {}).get("t")
                    if ult:
                        r["foraS"] = (r["ts"] - ult) // 1000
                extra[caminho] = r
                self._enviando.append(caminho)
        return extra or None

    def enviado(self):
        if not self._enviando:
            return
        with self._t:
            feitos = self._enviando
            self.fila_nuvem = [i for i in self.fila_nuvem if i[0] not in feitos]
        self._enviando = []

    # ------------------------------------------------------------ OLED (tela DIAG)
    def tela(self):
        livre, bloco, minimo = memoria()
        k = lambda v: "--" if v is None else "%dk" % (v // 1024)
        falhas = max(self.erros, key=self.erros.get) if self.erros else "-"
        return [
            ("Boot %d %s" % (self.boot, self.causa))[:16],
            ("Up %s Wq%d" % (_uptime_txt(self.uptime()), self.wifi_quedas))[:16],
            ("Bl %s mn %s" % (k(bloco), k(minimo)))[:16],
            ("Fl %s F%d %s" % (k(self.flash), self.req_falha, falhas))[:16],
            _ascii(self.fase_txt, 16),
        ]
