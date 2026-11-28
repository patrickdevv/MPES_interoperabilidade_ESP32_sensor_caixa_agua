# Cliente do Firebase para a placa (MicroPython), pela API REST.
#
# A placa entra com a conta dela (e-mail e senha do config.py) no Firebase
# Authentication e recebe um token de 1 hora, renovado sozinho antes de vencer.
# As regras do banco só deixam essa conta gravar na própria torre.
#
# Uso (o app.py faz assim, na thread de rede):
#     import config, firebase
#     fb = firebase.Firebase(config.FIREBASE_API_KEY, config.FIREBASE_DB_URL,
#                            config.PLACA_EMAIL, config.PLACA_SENHA, config.DISPOSITIVO_ID)
#     fb.enviar_estado({"nivel": 72, "limite": 30, "estado": "normal"}, rssi=wlan.status("rssi"))
#     fb.gravar_historico({"nivel": 72, "temperatura": 24.1, "umidade": 60})
#     fb.registrar_evento("nivel_critico", 18)
#     for cid, cmd in fb.comandos_pendentes().items():
#         ...executa cmd["tipo"] com cmd["valor"]...
#         fb.confirmar(cid)
#
# Cada chamada é uma requisição HTTPS e leva de 0,3 a 1 s. Para o botão não
# travar, chame a partir de uma thread de rede (_thread) ou em intervalos longos.
import json
import time

try:
    import requests
except ImportError:  # MicroPython antigo
    import urequests as requests

# DNS guardado: o requests consulta o DNS a cada requisição, e no MicroPython essa consulta
# não tem tempo limite (numa rede ruim ela trava a thread de rede). Cada endereço é
# resolvido uma vez e reaproveitado por 10 min.
# Diagnóstico: ao_fase(texto) recebe a fase da rede ("PATCH /", "dns ...") para o rastro
# (firmware/src/diagnostico.py). Uma placa travada numa chamada mostra onde parou.
ao_fase = None
_op = [""]


def _fase(txt):
    if ao_fase:
        ao_fase(txt)


try:
    import socket as _socket
    _getaddrinfo_original = _socket.getaddrinfo
    _cache_dns = {}

    def _getaddrinfo_com_cache(host, porta, *args):
        chave = (host, porta)
        agora = _ms()
        item = _cache_dns.get(chave)
        if item and not _passou(item[0], 600000):
            return item[1]
        _fase("dns %s" % host)
        r = _getaddrinfo_original(host, porta, *args)
        _fase(_op[0] + " tls")      # resolvido: agora conecta (TLS) e troca os dados
        _cache_dns[chave] = (agora, r)
        return r

    _socket.getaddrinfo = _getaddrinfo_com_cache
except (ImportError, AttributeError):
    pass

AGORA_SERVIDOR = {".sv": "timestamp"}  # o Firebase troca pelo horário do servidor
VERSAO_FIRMWARE = "1.1.0"


def _ms():
    try:
        return time.ticks_ms()
    except AttributeError:  # fora da placa, no simulador (firebase/simular_torre.py)
        return int(time.time() * 1000)


def _passou(desde_ms, intervalo_ms):
    try:
        return time.ticks_diff(time.ticks_ms(), desde_ms) >= intervalo_ms
    except AttributeError:
        return _ms() - desde_ms >= intervalo_ms


class ErroFirebase(Exception):
    pass


class Firebase:
    def __init__(self, api_key, db_url, email, senha, torre, timeout=8, rastro=None):
        self.api_key = api_key
        self.db = db_url.rstrip("/")
        self.email = email
        self.senha = senha
        self.torre = torre
        self.token = None
        self.obtido_em = 0
        self.validade_ms = 0
        # sem tempo limite, uma conexão que trava no meio deixaria a placa esperando para
        # sempre (F13 / RNF02); com ele, a chamada falha e é tentada de novo depois
        self.timeout = timeout
        # rastro: um objeto com inicio(op) e fim(op, ms, erro), que mede cada requisição
        # (diagnostico.Diagnostico na placa; None no simulador)
        self.rastro = rastro
        self.extra_enviado = False
        self._extra_negado_em = None

    # ------------------------------------------------------------ rastro
    def _inicio(self, op):
        _op[0] = op
        if self.rastro:
            self.rastro.inicio(op)
        return _ms()

    def _fim(self, op, t0, erro=None):
        if self.rastro:
            self.rastro.fim(op, _ms() - t0, erro)

    @staticmethod
    def _motivo(r):
        # o corpo do erro diz o porquê ("Permission denied", "Auth token is expired")
        try:
            return " " + r.text[:60]
        except Exception:
            return ""

    # ------------------------------------------------------------ login
    def entrar(self):
        url = ("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key="
               + self.api_key)
        corpo = {"email": self.email, "password": self.senha, "returnSecureToken": True}
        t0 = self._inicio("login")
        try:
            r = requests.post(url, data=json.dumps(corpo), headers={"Content-Type": "application/json"},
                              timeout=self.timeout)
            try:
                if r.status_code != 200:
                    raise ErroFirebase("login recusado: %d%s" % (r.status_code, self._motivo(r)))
                dados = r.json()
            finally:
                r.close()
        except Exception as e:
            self._fim("login", t0, e)
            raise
        self._fim("login", t0)
        self.token = dados["idToken"]
        self.obtido_em = _ms()
        # renova 5 min antes de vencer (o token vale 3600 s)
        self.validade_ms = (int(dados.get("expiresIn", "3600")) - 300) * 1000

    def _garantir_login(self):
        if self.token is None or _passou(self.obtido_em, self.validade_ms):
            self.entrar()

    # ------------------------------------------------------------ banco
    def _pedir(self, metodo, caminho, dados=None, consulta=""):
        self._garantir_login()
        base = "%s/devices/%s" % (self.db, self.torre) + ("/" + caminho if caminho else "")
        url = "%s.json?auth=%s%s" % (base, self.token, consulta)
        corpo = json.dumps(dados) if dados is not None else None
        op = "%s /%s" % (metodo, caminho.split("/")[0])
        t0 = self._inicio(op)
        try:
            r = requests.request(metodo, url, data=corpo, headers={"Content-Type": "application/json"},
                                 timeout=self.timeout)
            try:
                if r.status_code == 401:
                    self.token = None  # token vencido ou recusado: entra de novo na próxima
                if r.status_code != 200:
                    raise ErroFirebase("%s %s: %d%s" % (metodo, caminho, r.status_code, self._motivo(r)))
                resposta = r.json()
            finally:
                r.close()
        except Exception as e:
            self._fim(op, t0, e)
            raise
        self._fim(op, t0)
        return resposta

    def enviar_estado(self, ultimas, rssi=None, extra=None):
        """Estado atual (a cada 5 s). `ultimas` precisa de nivel, limite e estado.
        latest e status vão numa requisição só (atualização de vários caminhos; as regras
        valem para cada caminho): numa rede lenta, cada requisição HTTPS leva segundos.
        `extra`: outros caminhos da torre no mesmo PATCH (o diagnóstico: diag, logs/..., boots/...).
        Se as regras publicadas ainda não aceitam esses caminhos, o estado vai sem eles e o
        diagnóstico fica de fora por 10 min: o diagnóstico nunca derruba a torre."""
        corpo = {
            "latest": ultimas,
            "status": {"online": True, "vistoPorUltimo": AGORA_SERVIDOR,
                       "versaoFirmware": VERSAO_FIRMWARE, "rssi": rssi},
        }
        self.extra_enviado = False
        if extra and (self._extra_negado_em is None or _passou(self._extra_negado_em, 600000)):
            corpo.update(extra)
            try:
                resp = self._pedir("PATCH", "", corpo)
                self.extra_enviado = True
                self._extra_negado_em = None
            except ErroFirebase as e:
                if "ermission" not in str(e):
                    raise
                print("Diagnostico recusado pelas regras do banco (publique as regras novas)")
                self._extra_negado_em = _ms()
                for k in extra:
                    del corpo[k]
                resp = self._pedir("PATCH", "", corpo)
        else:
            resp = self._pedir("PATCH", "", corpo)
        # a resposta traz o horário do servidor já resolvido: serve de relógio para a placa
        try:
            return resp["status"]["vistoPorUltimo"]
        except (KeyError, TypeError):
            return None

    def gravar_historico(self, leitura):
        """Um ponto do histórico (a cada 30 s). Precisa de nivel, temperatura e umidade."""
        ponto = dict(leitura)
        ponto["ts"] = AGORA_SERVIDOR
        return self._pedir("POST", "history", ponto)["name"]

    def registrar_evento(self, tipo, valor=None, reconhecido=False):
        evento = {"ts": AGORA_SERVIDOR, "tipo": tipo, "valor": valor, "reconhecido": reconhecido}
        return self._pedir("POST", "events", evento)["name"]

    def reconhecer_evento(self, evento_id):
        self._pedir("PATCH", "events/" + evento_id,
                    {"reconhecido": True, "reconhecidoEm": AGORA_SERVIDOR})

    def gravar_limite(self, limite, origem="placa"):
        self._pedir("PUT", "config", {"limite": limite, "atualizadoEm": AGORA_SERVIDOR,
                                      "origem": origem})

    def ler_config(self):
        return self._pedir("GET", "config") or {}

    def comandos_pendentes(self):
        """Os comandos ainda não executados, por id. Nunca repete um já confirmado."""
        consulta = '&orderBy="estado"&equalTo="pendente"'.replace('"', "%22")
        return self._pedir("GET", "commands", consulta=consulta) or {}

    def confirmar(self, comando_id, estado="executado"):
        self._pedir("PATCH", "commands/" + comando_id,
                    {"estado": estado, "executadoEm": AGORA_SERVIDOR})
