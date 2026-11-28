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
        r = _getaddrinfo_original(host, porta, *args)
        _cache_dns[chave] = (agora, r)
        return r

    _socket.getaddrinfo = _getaddrinfo_com_cache
except (ImportError, AttributeError):
    pass

AGORA_SERVIDOR = {".sv": "timestamp"}  # o Firebase troca pelo horário do servidor
VERSAO_FIRMWARE = "1.0.0"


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
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


class Firebase:
    def __init__(self, api_key, db_url, email, senha, torre, timeout=8):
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

    # ------------------------------------------------------------ login
    def entrar(self):
        url = ("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key="
               + self.api_key)
        corpo = {"email": self.email, "password": self.senha, "returnSecureToken": True}
        r = requests.post(url, data=json.dumps(corpo), headers={"Content-Type": "application/json"},
                          timeout=self.timeout)
        try:
            if r.status_code != 200:
                raise ErroFirebase("login recusado: %d" % r.status_code)
            dados = r.json()
        finally:
            r.close()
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
        r = requests.request(metodo, url, data=corpo, headers={"Content-Type": "application/json"},
                             timeout=self.timeout)
        try:
            if r.status_code != 200:
                texto = r.text or ""
                # o Firebase usa 401 para regra recusada E para token vencido: só refaz o
                # login no segundo caso (senão cada recusa custava um login e uma conexão TLS)
                if r.status_code == 401 and ("xpired" in texto or "oken" in texto):
                    self.token = None
                raise ErroFirebase("%s %s: %d %s" % (metodo, caminho, r.status_code, texto[:60]),
                                   r.status_code)
            return r.json()
        finally:
            r.close()

    def enviar_estado(self, ultimas, rssi=None, extras=None):
        """Estado atual (a cada 5 s). `ultimas` precisa de nivel, limite e estado.
        latest e status vão numa requisição só (atualização de vários caminhos; as regras
        valem para cada caminho): numa rede lenta, cada requisição HTTPS leva segundos."""
        corpo = {
            "latest": ultimas,
            "status": {"online": True, "vistoPorUltimo": AGORA_SERVIDOR,
                       "versaoFirmware": VERSAO_FIRMWARE, "rssi": rssi},
        }
        # extras: outros caminhos gravados na MESMA requisição (eventos, histórico, limite,
        # reconhecimento), ex. {"events/<id>": {...}, "config": {...}}
        if extras:
            corpo.update(extras)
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
