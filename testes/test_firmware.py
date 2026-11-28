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
