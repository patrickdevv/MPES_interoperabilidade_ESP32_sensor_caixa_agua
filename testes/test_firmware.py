"""Regras do firmware que não dependem da placa. Da raiz do repositório:
    python3 -m unittest discover testes

O app.py importa machine e começa o laço já na importação, então o teste carrega dele só
as constantes, funções e classes de NOMES, lidas do próprio código-fonte (nada copiado)."""
import ast
import os
import threading
import unittest

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "src", "app.py")
NOMES = {"FAIXA_ATENCAO", "HISTERESE", "ORDEM", "TIPO_EVENTO", "leds_barra", "estado_de", "Alarmes"}


def carregar(**extras):
    arvore = ast.parse(open(APP, encoding="utf-8").read())
    partes = [n for n in arvore.body
              if (isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in NOMES)
              or (isinstance(n, ast.Assign) and any(getattr(t, "id", None) in NOMES for t in n.targets))]
    ns = dict(extras)
    exec(compile(ast.Module(body=partes, type_ignores=[]), APP, "exec"), ns)
    faltou = NOMES - ns.keys()
    assert not faltou, f"o app.py não tem mais {faltou}"
    return ns


class EstadoDoNivel(unittest.TestCase):
    def setUp(self):
        ns = carregar()
        self.estado_de, self.h = ns["estado_de"], ns["HISTERESE"]

    def test_primeira_leitura_vai_direto_ao_estado(self):
        self.assertEqual(self.estado_de(10, None, 30), "critico")
        self.assertEqual(self.estado_de(40, None, 30), "alerta")
        self.assertEqual(self.estado_de(70, None, 30), "normal")

    def test_descendo_muda_na_divisa(self):
        self.assertEqual(self.estado_de(55, "normal", 30), "alerta")   # limite + 25 já é atenção
        self.assertEqual(self.estado_de(30, "alerta", 30), "critico")  # o limite já é crítico

    def test_subindo_so_sai_histerese_pontos_acima_da_divisa(self):
        h = self.h
        self.assertEqual(self.estado_de(30 + h - 1, "critico", 30), "critico")
        self.assertEqual(self.estado_de(30 + h, "critico", 30), "alerta")
        self.assertEqual(self.estado_de(55 + h - 1, "alerta", 30), "alerta")
        self.assertEqual(self.estado_de(55 + h, "alerta", 30), "normal")

    def test_subindo_de_uma_vez_pula_a_atencao(self):
        self.assertEqual(self.estado_de(90, "critico", 30), "normal")


class BarGraph(unittest.TestCase):
    def setUp(self):
        ns = carregar()
        self.leds, self.h = ns["leds_barra"], ns["HISTERESE"]

    def test_um_led_por_faixa_de_25(self):
        for pct, n in ((0, 1), (25, 1), (26, 2), (50, 2), (51, 3), (75, 3), (76, 4), (100, 4)):
            self.assertEqual(self.leds(pct, None), n, pct)

    def test_subindo_acende_so_histerese_pontos_acima_e_descendo_apaga_na_hora(self):
        h = self.h
        self.assertEqual(self.leds(25 + h - 1, 1), 1)
        self.assertEqual(self.leds(25 + h, 1), 2)
        self.assertEqual(self.leds(25, 2), 1)


class AlarmesDaPlaca(unittest.TestCase):
    def setUp(self):
        self.eventos, self.reconhecidos = [], []
        ns = carregar(enfileirar_evento=lambda tipo, valor, chave=None: self.eventos.append((tipo, valor, chave)),
                      _trava=threading.Lock(), fila_reconhecer=self.reconhecidos, print=lambda *a: None)
        self.alarmes = ns["Alarmes"]()

    def test_alarme_novo_gera_um_evento_so(self):
        self.assertTrue(self.alarmes.definir("tampa", True, 95))
        self.assertFalse(self.alarmes.definir("tampa", True, 96))
        self.assertEqual(self.eventos, [("tampa_aberta", 95, "tampa")])

    def test_reconhecer_tira_dos_pendentes_e_avisa_a_nuvem(self):
        self.alarmes.definir("nivel", True, 20)
        self.assertEqual(self.alarmes.pendentes(), ["nivel"])
        self.assertEqual(self.alarmes.reconhecer(), 1)
        self.assertEqual(self.alarmes.pendentes(), [])
        self.assertIn("nivel", self.alarmes.ativos)  # reconhecido continua ativo até a causa sumir
        self.assertEqual(self.reconhecidos, ["nivel"])

    def test_alarme_que_some_e_volta_gera_evento_de_novo(self):
        self.alarmes.definir("vazamento", True, 90)
        self.alarmes.definir("vazamento", False, 60)
        self.assertNotIn("vazamento", self.alarmes.ativos)
        self.alarmes.definir("vazamento", True, 91)
        self.assertEqual([e[0] for e in self.eventos], ["vazamento", "vazamento"])


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------ diagnóstico (firmware/src/diagnostico.py)
import json  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "firmware", "src")
sys.path.insert(0, SRC)
import diagnostico  # noqa: E402  (sem machine/esp32: as partes da placa ficam de fora)
import firebase  # noqa: E402


class ClassesDeErro(unittest.TestCase):
    def test_classes(self):
        c = diagnostico.classificar_erro
        self.assertEqual(c(OSError("[Errno 12] ENOMEM")), "memoria")
        self.assertEqual(c("(-17040, 'MBEDTLS_ERR_MPI_ALLOC_FAILED')"), "memoria")
        self.assertEqual(c(OSError(-202)), "dns")
        self.assertEqual(c(OSError("[Errno 116] ETIMEDOUT")), "timeout")
        self.assertEqual(c("(-29312, 'MBEDTLS_ERR_SSL_CONN_EOF')"), "tls")
        self.assertEqual(c(OSError("[Errno 104] ECONNRESET")), "conexao")
        self.assertEqual(c("PATCH : 401 {\"error\" : \"Permission denied\"}"), "permissao")
        self.assertEqual(c("GET commands: 503"), "http")


class Suspeita(unittest.TestCase):
    def test_causas(self):
        s = diagnostico.suspeita
        self.assertIn("PATCH / tls", s("wdt", {"f": "PATCH / tls"}))
        self.assertIn("nuvem parada", s("soft", {"mot": "nuvem parada 2,5 min"}))
        self.assertIn("panico", s("soft", {"f": "ocioso"}))
        self.assertIn("brownout provavel", s("pwron", {"u": 300, "f": "ocioso"}))
        self.assertIn("desligou", s("pwron", None))


class DiagnosticoNaFlash(unittest.TestCase):
    def setUp(self):
        self.antes = os.getcwd()
        self.dir = tempfile.TemporaryDirectory()
        os.chdir(self.dir.name)
        diagnostico.print = lambda *a: None

    def tearDown(self):
        del diagnostico.print
        os.chdir(self.antes)
        self.dir.cleanup()

    def test_boot_conta_e_le_a_ultima_linha_do_boot_anterior(self):
        d1 = diagnostico.Diagnostico("t")
        d1.definir_relogio(1_700_000_000_000, diagnostico._ms())
        d1.evento("wifi_caiu", motivo="sinal_sumiu")
        d1.descarregar()
        d2 = diagnostico.Diagnostico("t")
        self.assertEqual((d1.boot, d2.boot), (1, 2))
        self.assertEqual(d2.ultima["k"], "wifi_caiu")
        self.assertIsNotNone(d2.ultima["t"])
        linhas = [json.loads(l) for l in open(diagnostico.ARQ)]
        self.assertEqual([l["k"] for l in linhas], ["boot", "wifi_caiu"])  # o boot 2 ainda não descarregou

    def test_pacote_so_leva_logs_com_relogio_e_tira_da_fila_depois_de_enviado(self):
        d = diagnostico.Diagnostico("t")
        d.evento("nuvem_caiu", erro="x")
        self.assertEqual(set(d.pacote(com_diag=True, com_logs=True)), {"diag"})   # sem relógio
        d.definir_relogio(1_700_000_000_000, diagnostico._ms())
        p = d.pacote(com_diag=False, com_logs=True)
        self.assertIn("boots/00001", p)
        self.assertEqual(p["boots/00001"]["causa"], "desconhecida")
        self.assertTrue(all(isinstance(v["ts"], int) for v in p.values()))
        self.assertEqual(len(p), 3)                       # boot, evento boot, nuvem_caiu
        d.enviado()
        self.assertIsNone(d.pacote(com_diag=False, com_logs=True))

    def test_fila_cheia_descarta_os_mais_antigos_mas_guarda_o_boot(self):
        d = diagnostico.Diagnostico("t")
        for i in range(diagnostico.FILA_NUVEM_MAX + 10):
            d.evento("amostra", i=i)
        self.assertEqual(len(d.fila_nuvem), diagnostico.FILA_NUVEM_MAX)
        self.assertTrue(d.fila_nuvem[0][0].startswith("boots/"))
        self.assertGreater(d.descartados, 0)

    def test_requisicao_com_falha_conta_por_classe(self):
        d = diagnostico.Diagnostico("t")
        d.inicio("PATCH /")
        d.fim("PATCH /", 900, OSError("[Errno 12] ENOMEM"))
        d.inicio("PATCH /")
        d.fim("PATCH /", 1200)
        self.assertEqual((d.req_ok, d.req_falha, d.erros), (1, 1, {"memoria": 1}))
        self.assertEqual(d.fase_txt, "ocioso")
        self.assertIn("req_falha", [r.get("k") for _, r, _ in d.fila_nuvem])


class _Resp:
    def __init__(self, status, corpo):
        self.status_code, self._corpo, self.text = status, corpo, json.dumps(corpo)

    def json(self):
        return self._corpo

    def close(self):
        pass


class FirebaseComDiagnostico(unittest.TestCase):
    def setUp(self):
        self.pedidos = []
        teste = self

        class Requests:
            def post(self, url, **kw):
                return _Resp(200, {"idToken": "tok", "expiresIn": "3600"})

            def request(self, metodo, url, data=None, **kw):
                corpo = json.loads(data)
                teste.pedidos.append(corpo)
                if "diag" in corpo and teste.negar:
                    return _Resp(401, {"error": "Permission denied"})
                return _Resp(200, {"status": {"vistoPorUltimo": 123}})

        self.original = firebase.requests
        firebase.requests = Requests()
        self.negar = False

    def tearDown(self):
        firebase.requests = self.original

    def test_diagnostico_vai_no_mesmo_patch(self):
        fb = firebase.Firebase("k", "https://x.firebaseio.com", "e", "s", "torre-a")
        self.assertEqual(fb.enviar_estado({"nivel": 1}, extra={"diag": {"boot": 1}}), 123)
        self.assertTrue(fb.extra_enviado)
        self.assertEqual(len(self.pedidos), 1)
        self.assertIn("diag", self.pedidos[0])

    def test_regras_antigas_recusam_o_diagnostico_e_o_estado_vai_sem_ele(self):
        self.negar = True
        fb = firebase.Firebase("k", "https://x.firebaseio.com", "e", "s", "torre-a")
        self.assertEqual(fb.enviar_estado({"nivel": 1}, extra={"diag": {"boot": 1}}), 123)
        self.assertFalse(fb.extra_enviado)
        self.assertNotIn("diag", self.pedidos[-1])
        fb.enviar_estado({"nivel": 1}, extra={"diag": {"boot": 1}})   # nos próximos 10 min nem tenta
        self.assertNotIn("diag", self.pedidos[-1])
        self.assertEqual(len(self.pedidos), 3)
