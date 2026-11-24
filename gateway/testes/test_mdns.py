import unittest

from suporte import PASTA_IMPLEMENTACAO
from mdns import ServicoMDNS, TIPO_SERVICO


class ZeroconfFalso:
    def __init__(self):
        self.registrados = []
        self.removidos = []
        self.fechado = False

    def register_service(self, informacao):
        self.registrados.append(informacao)

    def unregister_service(self, informacao):
        self.removidos.append(informacao)

    def close(self):
        self.fechado = True


class TestMDNS(unittest.TestCase):
    def test_registra_http_e_encerra_com_seguranca(self):
        instancia = ZeroconfFalso()
        servico = ServicoMDNS(
            resolver_enderecos=lambda: ["192.168.10.20"],
            zeroconf_factory=lambda: instancia,
        )

        self.assertEqual(servico.iniciar(), "http://gateway-ic.local:5001")
        self.assertEqual(len(instancia.registrados), 1)
        informacao = instancia.registrados[0]
        self.assertEqual(informacao.type, TIPO_SERVICO)
        self.assertEqual(informacao.server, "gateway-ic.local.")
        self.assertEqual(informacao.port, 5001)
        self.assertEqual(informacao.parsed_addresses(), ["192.168.10.20"])
        self.assertTrue(servico.estado()["ativo"])

        servico.parar()
        self.assertEqual(instancia.removidos, [informacao])
        self.assertTrue(instancia.fechado)
        self.assertFalse(servico.estado()["ativo"])

        # O encerramento pode ser chamado novamente pelo atexit/finally.
        servico.parar()

    def test_sem_endereco_lan_falha_sem_criar_anuncio(self):
        criado = []
        servico = ServicoMDNS(
            resolver_enderecos=lambda: [],
            zeroconf_factory=lambda: criado.append(True),
        )
        with self.assertRaisesRegex(RuntimeError, "Nenhum endereço IPv4"):
            servico.iniciar()
        self.assertEqual(criado, [])
        self.assertFalse(servico.estado()["ativo"])


if __name__ == "__main__":
    unittest.main()

