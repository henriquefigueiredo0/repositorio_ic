import inspect
import struct
import unittest

from suporte import configuracao_completa
from experimentos.leitor_snap7 import LeitorSnap7SomenteLeitura
import experimentos.leitor_snap7 as modulo_leitor


class ClienteFalso:
    def __init__(self):
        self.conectado = False
        self.leituras = 0
        self.escritas = 0

    def connect(self, ip, rack, slot):
        self.conectado = True

    def get_connected(self):
        return self.conectado

    def disconnect(self):
        self.conectado = False

    def read_area(self, area, db, inicio, tamanho):
        self.leituras += 1
        dados = struct.pack(">fff", 1.5, 2.5, 3.5)
        return bytearray(dados[inicio:inicio + tamanho])

    def write_area(self, *args, **kwargs):
        self.escritas += 1
        raise AssertionError("Escrita proibida")

    db_write = write_area
    mb_write = write_area
    ab_write = write_area
    eb_write = write_area


class TestLeitorSomenteLeitura(unittest.TestCase):
    def test_snapshot_usa_apenas_leitura(self):
        cliente = ClienteFalso()
        leitor = LeitorSnap7SomenteLeitura(configuracao_completa(), lambda: cliente)
        valores, erros = leitor.ler_snapshot()
        self.assertEqual(erros, {})
        self.assertEqual(cliente.escritas, 0)
        self.assertGreater(cliente.leituras, 0)
        self.assertAlmostEqual(valores["sp"], 1.5)
        self.assertAlmostEqual(valores["pv"], 2.5)
        self.assertAlmostEqual(valores["mv"], 3.5)

    def test_codigo_nao_contem_api_de_escrita(self):
        fonte = inspect.getsource(modulo_leitor)
        for nome in ("write_area(", "db_write(", "mb_write(", "ab_write(", "eb_write("):
            self.assertNotIn(nome, fonte)
        self.assertFalse(hasattr(LeitorSnap7SomenteLeitura, "escrever"))


if __name__ == "__main__":
    unittest.main()

