import unittest

from suporte import PASTA_GATEWAY
from experimentos.estatisticas import analisar_instrumentacao, percentil, resumo_serie
from experimentos.recursos import AmostradorRecursos


def mapa(metricas):
    return {m["nome"]: m for m in metricas}


class TestEstatisticasAvancadas(unittest.TestCase):
    def test_percentis_e_intervalo_confianca(self):
        self.assertEqual(percentil([1, 2, 3, 4, 5], 90), 4.6)
        metricas = mapa(resumo_serie("teste", [1, 2, 3, 4, 5], "ms", "teste"))
        self.assertTrue(metricas["teste_p99"]["valida"])
        self.assertLess(metricas["teste_ic95_inferior"]["valor"], 3)
        self.assertGreater(metricas["teste_ic95_superior"]["valor"], 3)

    def test_perdas_duplicatas_e_fora_de_ordem(self):
        eventos = []
        for indice, seq in enumerate((1, 2, 2, 4, 3)):
            eventos.append({
                "tipo": "mensagem_recebida", "protocolo": "MQTT", "sequencia_esp": seq,
                "boot_id_esp": "a", "monotonic_ns": 1_000_000 * (indice + 1),
                "timestamp_unix_ns": 2_000_000_000 + indice, "tempo_s": indice / 10,
            })
        metricas = mapa(analisar_instrumentacao(eventos, [], {}))
        self.assertEqual(metricas["mensagens_perdidas_por_sequencia"]["valor"], 0)
        self.assertEqual(metricas["mensagens_duplicadas"]["valor"], 1)
        self.assertEqual(metricas["mensagens_fora_de_ordem"]["valor"], 1)

    def test_latencia_entre_dispositivos_bloqueada_sem_confirmacao(self):
        eventos = [{
            "tipo": "mensagem_recebida", "protocolo": "MQTT", "sequencia_esp": 1,
            "boot_id_esp": "a", "monotonic_ns": 1, "timestamp_unix_ns": 10_000_000,
            "timestamp_epoch_us_esp": 5_000, "relogio_esp_sincronizado": True, "tempo_s": 0,
        }]
        metricas = mapa(analisar_instrumentacao(eventos, [], {}))
        self.assertFalse(metricas["latencia_esp_gateway_media"]["valida"])
        self.assertIn("não foram declarados sincronizados", metricas["latencia_esp_gateway_media"]["motivo"])

    def test_latencia_entre_dispositivos_com_confirmacao(self):
        eventos = []
        for i in range(3):
            eventos.append({
                "tipo": "mensagem_recebida", "protocolo": "MQTT", "sequencia_esp": i,
                "boot_id_esp": "a", "monotonic_ns": i + 1,
                "timestamp_unix_ns": (1_000_010 + i * 1000) * 1000,
                "timestamp_epoch_us_esp": 1_000_000 + i * 1000,
                "relogio_esp_sincronizado": True, "tempo_s": i / 10,
            })
        metricas = mapa(analisar_instrumentacao(
            eventos, [], {"relogios_sincronizados_confirmados": True}
        ))
        self.assertTrue(metricas["latencia_esp_gateway_media"]["valida"])
        self.assertAlmostEqual(metricas["latencia_esp_gateway_media"]["valor"], 0.01, places=6)

    def test_amostrador_recursos_nao_falha_fora_do_linux(self):
        amostrador = AmostradorRecursos()
        primeira = amostrador.ler()
        segunda = amostrador.ler()
        self.assertIn("duracao_instrumentacao_ms", primeira)
        self.assertGreaterEqual(segunda["duracao_instrumentacao_ms"], 0)


if __name__ == "__main__":
    unittest.main()
