import struct
import unittest

from suporte import PASTA_IMPLEMENTACAO
from experimentos.enderecos import decodificar, tamanho_tipo
from experimentos.modelos import normalizar_configuracao


class TestEnderecos(unittest.TestCase):
    def test_decodifica_real_com_escala(self):
        definicao = {"tipo": "REAL", "escala": 2.0, "offset": -1.0, "bit": None}
        self.assertAlmostEqual(decodificar(struct.pack(">f", 3.5), definicao), 6.0)

    def test_decodifica_bool(self):
        definicao = {"tipo": "BOOL", "escala": 1.0, "offset": 0.0, "bit": 3}
        self.assertTrue(decodificar(bytes([0b00001000]), definicao))
        self.assertEqual(tamanho_tipo("LREAL"), 8)

    def test_decodifica_word_sem_sinal(self):
        definicao = {"tipo": "WORD", "escala": 1.0, "offset": 0.0, "bit": None}
        self.assertEqual(tamanho_tipo("WORD"), 2)
        self.assertEqual(decodificar(bytes([0xFF, 0xFF]), definicao), 65535)

    def test_int_e_word_preservam_sinalidades_distintas(self):
        base = {"escala": 1.0, "offset": 0.0, "bit": None}
        self.assertEqual(decodificar(bytes([0xFF, 0xFF]), {**base, "tipo": "INT"}), -1)
        self.assertEqual(decodificar(bytes([0xFF, 0xFF]), {**base, "tipo": "WORD"}), 65535)

    def test_configuracao_incompleta_nao_inventa_endereco(self):
        config = normalizar_configuracao({}, exigir_completa=False)
        self.assertEqual(config["ip_clp"], "")
        self.assertIsNone(config["variaveis"]["sp"]["byte"])
        self.assertEqual(config["variaveis"]["sp"]["area"], "")

    def test_configuracao_incompleta_impede_inicio(self):
        with self.assertRaisesRegex(ValueError, "IPv4"):
            normalizar_configuracao({}, exigir_completa=True)


if __name__ == "__main__":
    unittest.main()

