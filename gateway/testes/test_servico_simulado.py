import tempfile
import time
import unittest
import zipfile

from pathlib import Path

from suporte import LeitorSimulado, configuracao_completa
from experimentos.servico import ServicoExperimentos


def aguardar_finalizacao(servico, ensaio_id, timeout=6):
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        ensaio = servico.obter(ensaio_id)
        if ensaio["status"] in {"CONCLUIDO", "CONCLUIDO_COM_RESSALVAS", "FALHOU"}:
            return ensaio
        time.sleep(.05)
    raise AssertionError("Ensaio simulado não finalizou no tempo esperado")


class TestServicoSimulado(unittest.TestCase):
    def test_coleta_evento_analise_e_exportacao(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            servico = ServicoExperimentos(
                banco=raiz / "ensaios.db", pasta_dados=raiz / "dados",
                leitor_factory=LeitorSimulado,
            )
            servico.salvar_configuracao(configuracao_completa())
            ensaio = servico.iniciar({
                "cenario": "ULTRASSONICO_MQTT", "codigo": "SIM-001",
                "operador": "Teste", "observacoes": "Simulado",
                "parametros_experimentais": {"fonte": "fake"},
                "parametros_analise": {"permanencia_acomodacao_s": .1},
            })
            time.sleep(.55)
            evento = servico.marcar_evento(ensaio["id"], "Válvula observada")
            self.assertGreater(evento["tempo_s"], 0)
            time.sleep(.8)
            servico.finalizar(ensaio["id"])
            final = aguardar_finalizacao(servico, ensaio["id"])

            self.assertIn(final["status"], {"CONCLUIDO", "CONCLUIDO_COM_RESSALVAS"})
            self.assertGreaterEqual(final["total_amostras"], 20)
            self.assertTrue(any(e["tipo"] == "MANUAL" for e in final["eventos"]))
            self.assertTrue(final["metricas"])
            self.assertTrue(servico.arquivo(ensaio["id"], "dados").is_file())
            self.assertTrue(servico.arquivo(ensaio["id"], "grafico").is_file())
            pacote = servico.arquivo(ensaio["id"], "pacote_csv")
            self.assertEqual(pacote.name, "SIM-001_csvs.zip")
            with zipfile.ZipFile(pacote) as arquivo_zip:
                self.assertEqual(set(arquivo_zip.namelist()), {
                    "SIM-001/dados_brutos.csv", "SIM-001/metricas.csv",
                    "SIM-001/telemetria.csv", "SIM-001/recursos.csv",
                })
            servico.encerrar()

    def test_falha_de_conexao_e_registrada_sem_travar(self):
        class LeitorFalho:
            def __init__(self, configuracao):
                pass
            def conectar(self):
                raise ConnectionError("CLP simulado indisponível")
            def desconectar(self):
                pass

        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            servico = ServicoExperimentos(
                banco=raiz / "falha.db", pasta_dados=raiz / "dados",
                leitor_factory=LeitorFalho,
            )
            servico.salvar_configuracao(configuracao_completa())
            ensaio = servico.iniciar({
                "cenario": "SENSOR_ORIGINAL", "codigo": "FALHA-001",
                "parametros_experimentais": {}, "parametros_analise": {},
            })
            final = aguardar_finalizacao(servico, ensaio["id"])
            self.assertEqual(final["status"], "FALHOU")
            self.assertIn("indisponível", final["erro"])


if __name__ == "__main__":
    unittest.main()

