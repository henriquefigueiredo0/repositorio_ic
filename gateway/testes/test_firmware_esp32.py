import unittest

from suporte import PASTA_GATEWAY


class TestFirmwareESP32(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codigo = (PASTA_GATEWAY.parent / "ESP32_IC" / "main" / "main.cpp").read_text(encoding="utf-8")

    def test_timestamp_monotonico_e_contadores(self):
        self.assertIn("esp_timer_get_time", self.codigo)
        self.assertIn("enviosTentados", self.codigo)
        self.assertIn("reconexoesProtocolo", self.codigo)
        self.assertIn("boot_id", self.codigo)

    def test_relogio_parede_habilitado_para_sincronizacao(self):
        self.assertIn("const bool HABILITAR_SNTP = true", self.codigo)
        self.assertIn("relogio_sincronizado", self.codigo)

    def test_mdns_com_ip_de_seguranca(self):
        self.assertIn("#include <ESPmDNS.h>", self.codigo)
        self.assertIn('MDNS.queryHost(nomeMdnsTvBox', self.codigo)
        self.assertIn("IPAddress ipFallbackTvBox(10, 235, 10, 251)", self.codigo)

    def test_formato_anterior_preservado(self):
        self.assertIn('\\"dados\\":{\\"distancia\\"', self.codigo)
        self.assertIn('\\"tipo\\":\\"REAL\\"', self.codigo)
        self.assertIn("nodeIdDistancia = UA_NODEID_NUMERIC(2, 2)", self.codigo)

    def test_no_de_telemetria_separado(self):
        self.assertIn("nodeIdTelemetria = UA_NODEID_NUMERIC(2, 3)", self.codigo)
        self.assertIn("duracao_envio_anterior_us", self.codigo)


if __name__ == "__main__":
    unittest.main()
