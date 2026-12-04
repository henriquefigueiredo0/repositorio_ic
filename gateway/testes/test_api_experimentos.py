import tempfile
import time
import unittest

from pathlib import Path
from flask import Flask

from suporte import LeitorSimulado, configuracao_completa
from experimentos.api import criar_blueprint
from experimentos.servico import ServicoExperimentos


class TestApiExperimentos(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        raiz = Path(self.temp.name)
        self.servico = ServicoExperimentos(
            banco=raiz / "api.db", pasta_dados=raiz / "dados",
            leitor_factory=LeitorSimulado,
        )
        app = Flask(__name__)
        app.register_blueprint(criar_blueprint(self.servico))
        app.config["TESTING"] = True
        self.cliente = app.test_client()

    def tearDown(self):
        self.servico.encerrar()
        self.temp.cleanup()

    def test_configuracao_incompleta_bloqueia_inicio(self):
        resposta = self.cliente.post("/api/ensaios", json={
            "cenario": "SENSOR_ORIGINAL", "codigo": "X"
        })
        self.assertEqual(resposta.status_code, 400)
        self.assertIn("IPv4", resposta.get_json()["mensagem"])

    def test_fluxo_http_com_evento_manual(self):
        resposta = self.cliente.put("/api/ensaios/configuracao", json=configuracao_completa())
        self.assertEqual(resposta.status_code, 200)
        resposta = self.cliente.post("/api/ensaios", json={
            "cenario": "ULTRASSONICO_OPCUA", "codigo": "API-001",
            "parametros_experimentais": {},
            "parametros_analise": {"permanencia_acomodacao_s": .1},
        })
        self.assertEqual(resposta.status_code, 202)
        ensaio_id = resposta.get_json()["ensaio"]["id"]
        time.sleep(.15)
        resposta = self.cliente.post(
            f"/api/ensaios/{ensaio_id}/eventos", json={"descricao": "Evento API"}
        )
        self.assertEqual(resposta.status_code, 201)
        self.assertEqual(resposta.get_json()["evento"]["descricao"], "Evento API")
        resposta = self.cliente.post(f"/api/ensaios/{ensaio_id}/finalizar", json={})
        self.assertEqual(resposta.status_code, 202)

        limite = time.monotonic() + 6
        while time.monotonic() < limite:
            concluido = self.servico.obter(ensaio_id)["status"] in {"CONCLUIDO", "CONCLUIDO_COM_RESSALVAS"}
            arquivos_prontos = (self.servico.pasta_dados / ensaio_id / "metricas.csv").is_file()
            if concluido and arquivos_prontos:
                break
            time.sleep(.05)
        resposta = self.cliente.get(f"/api/ensaios/{ensaio_id}/arquivos/pacote_csv")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.mimetype, "application/zip")
        self.assertIn("API-001_csvs.zip", resposta.headers["Content-Disposition"])
        resposta.close()


if __name__ == "__main__":
    unittest.main()

