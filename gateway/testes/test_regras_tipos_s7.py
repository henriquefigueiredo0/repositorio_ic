import struct
import unittest

from suporte import PASTA_IMPLEMENTACAO
from clp import ComunicacaoCLP
from regras import conferir_valor, endereco_memoria


class TestTiposEEnderecosS7(unittest.TestCase):
    def setUp(self):
        self.clp = ComunicacaoCLP()

    def test_enderecos_de_leitura_por_area(self):
        casos = [
            ("IW64", "WORD", ("I", 64, 2, None)),
            ("MW6", "WORD", ("M", 6, 2, None)),
            ("MD12", "REAL", ("M", 12, 4, None)),
            ("Q0.0", "BOOL", ("Q", 0, 1, 0)),
            ("I0.7", "BOOL", ("I", 0, 1, 7)),
            ("DB3.DBW10", "WORD", ("DB3", 10, 2, None)),
            ("DB3.DBX2.4", "BOOL", ("DB3", 2, 1, 4)),
        ]
        for endereco, tipo, esperado in casos:
            with self.subTest(endereco=endereco, tipo=tipo):
                self.assertEqual(
                    endereco_memoria(endereco, tipo, "CLP_PARA_SERVIDOR", 32),
                    esperado,
                )

    def test_escrita_continua_restrita_a_memoria_m(self):
        self.assertEqual(
            endereco_memoria("MW6", "WORD", "SERVIDOR_PARA_CLP", 32),
            ("M", 6, 2, None),
        )
        for endereco in ("IW64", "QW0", "DB1.DBW0"):
            with self.subTest(endereco=endereco):
                with self.assertRaisesRegex(ValueError, "apenas na memoria M"):
                    endereco_memoria(endereco, "WORD", "SERVIDOR_PARA_CLP", 32)

    def test_word_e_int_tem_sinalidades_distintas(self):
        dados = bytes([0xFF, 0xFF])
        self.assertEqual(self.clp.decodificar_valor("WORD", dados, 32), 65535)
        self.assertEqual(self.clp.decodificar_valor("INT", dados, 32), -1)
        self.assertEqual(self.clp.codificar_valor("WORD", 65535, 32), bytearray(dados))
        self.assertEqual(self.clp.codificar_valor("DINT", -1, 32), bytearray(struct.pack(">i", -1)))

    def test_limites_dos_novos_tipos(self):
        self.assertTrue(conferir_valor("BYTE", 255))
        self.assertTrue(conferir_valor("WORD", 65535))
        self.assertTrue(conferir_valor("DWORD", 4294967295))
        self.assertTrue(conferir_valor("DINT", -2147483648))
        self.assertFalse(conferir_valor("WORD", -1))
        self.assertFalse(conferir_valor("DINT", 2147483648))

    def test_interpretacao_db_preserva_numero_do_bloco(self):
        self.assertEqual(
            self.clp.interpretar_endereco("DB7.DBW20", "WORD", "CLP_PARA_SERVIDOR"),
            ("DB", 7, 20, None),
        )


if __name__ == "__main__":
    unittest.main()
