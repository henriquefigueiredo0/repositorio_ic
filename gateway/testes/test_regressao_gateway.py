import unittest

from unittest.mock import patch

from suporte import PASTA_IMPLEMENTACAO
import app as modulo_app


class TestRegressaoGateway(unittest.TestCase):
    def setUp(self):
        modulo_app.app.config["TESTING"] = True
        self.cliente = modulo_app.app.test_client()

    def test_pagina_preserva_regras_e_adiciona_abas(self):
        resposta = self.cliente.get("/")
        self.assertEqual(resposta.status_code, 200)
        pagina = resposta.get_data(as_text=True)
        self.assertIn("Regras de comunicação", pagina)
        self.assertIn("Ensaios", pagina)
        self.assertIn("Resultados", pagina)
        self.assertIn("Marcar evento", pagina)

    @patch.object(modulo_app.main, "listar_regras", return_value=[])
    def test_contrato_da_listagem_de_regras(self, _listar):
        resposta = self.cliente.get("/api/regras")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.get_json(), [])

    @patch.object(modulo_app.main, "obter_servicos", return_value={
        "mqtt": True, "opcua": True, "clp_habilitado": True, "eventos_descartados": 0
    })
    def test_contrato_dos_servicos(self, _servicos):
        resposta = self.cliente.get("/api/servicos")
        self.assertEqual(resposta.status_code, 200)
        self.assertTrue(resposta.get_json()["mqtt"])


if __name__ == "__main__":
    unittest.main()

