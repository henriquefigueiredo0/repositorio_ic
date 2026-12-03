import math
import sys

from pathlib import Path


PASTA_GATEWAY = Path(__file__).resolve().parents[1]
PASTA_IMPLEMENTACAO = PASTA_GATEWAY / "implementacao"
if str(PASTA_IMPLEMENTACAO) not in sys.path:
    sys.path.insert(0, str(PASTA_IMPLEMENTACAO))
if str(PASTA_GATEWAY) not in sys.path:
    sys.path.insert(0, str(PASTA_GATEWAY))


def configuracao_completa(intervalo_ms=50):
    variaveis = {}
    for indice, nome in enumerate(("sp", "pv", "mv", "sensor_original", "sensor_ultrassonico")):
        variaveis[nome] = {
            "habilitada": nome in {"sp", "pv", "mv"},
            "area": "DB", "db": 1, "byte": indice * 4, "bit": None,
            "tipo": "REAL", "escala": 1.0, "offset": 0.0, "unidade": "u",
        }
    return {
        "ip_clp": "127.0.0.1", "rack": 0, "slot": 1,
        "intervalo_ms": intervalo_ms, "variaveis": variaveis,
    }


class LeitorSimulado:
    def __init__(self, configuracao):
        self.configuracao = configuracao
        self.indice = 0
        self.conectado = False

    def conectar(self):
        self.conectado = True

    def desconectar(self):
        self.conectado = False

    def ler_snapshot(self):
        self.indice += 1
        dt = self.configuracao["intervalo_ms"] / 1000
        tempo = self.indice * dt
        instante_degrau = 0.4
        sp = 0.0 if tempo < instante_degrau else 1.0
        resposta = 0.0 if tempo < instante_degrau else 1 - math.exp(-(tempo - instante_degrau) / 0.18)
        return {
            "sp": sp, "pv": resposta, "mv": 0.5 + sp,
            "sensor_original": None, "sensor_ultrassonico": None,
        }, {}

