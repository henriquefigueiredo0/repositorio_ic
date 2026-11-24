import math
import unittest

from suporte import PASTA_IMPLEMENTACAO
from experimentos.metricas import analisar_resposta


def amostras_primeira_ordem():
    dados = []
    dt = 0.1
    for i in range(121):
        t = i * dt
        sp = 0.0 if t < 2 else 1.0
        pv = 0.0 if t < 2 else 1 - math.exp(-(t - 2) / 1.0)
        dados.append({
            "tempo_s": t, "sp": sp, "pv": pv, "mv": sp,
            "intervalo_real_ms": None if i == 0 else 100.0,
            "qualidade": "OK",
        })
    return dados


class TestMetricas(unittest.TestCase):
    def test_resposta_primeira_ordem(self):
        metricas = {m["nome"]: m for m in analisar_resposta(amostras_primeira_ordem())}
        self.assertTrue(metricas["tempo_subida"]["valida"])
        self.assertAlmostEqual(metricas["tempo_subida"]["valor"], 2.2, delta=0.2)
        self.assertTrue(metricas["tempo_acomodacao"]["valida"])
        self.assertTrue(metricas["iae"]["valida"])
        self.assertTrue(metricas["ise"]["valida"])
        self.assertAlmostEqual(metricas["sobre_elevacao"]["valor"], 0, delta=0.1)

    def test_sem_degrau_nao_publica_metricas_falsas(self):
        dados = [{
            "tempo_s": i * .1, "sp": 1.0, "pv": 1.0, "mv": 0.0,
            "intervalo_real_ms": 100.0, "qualidade": "OK",
        } for i in range(50)]
        metricas = {m["nome"]: m for m in analisar_resposta(dados)}
        self.assertFalse(metricas["tempo_subida"]["valida"])
        self.assertIsNone(metricas["tempo_subida"]["valor"])
        self.assertIn("degrau", metricas["tempo_subida"]["motivo"].lower())

    def test_lacuna_excessiva_invalida_metricas_de_resposta(self):
        dados = amostras_primeira_ordem()
        dados = dados[:30] + dados[81:]
        metricas = {m["nome"]: m for m in analisar_resposta(dados)}
        self.assertFalse(metricas["iae"]["valida"])
        self.assertIn("lacunas", metricas["iae"]["motivo"].lower())


if __name__ == "__main__":
    unittest.main()

