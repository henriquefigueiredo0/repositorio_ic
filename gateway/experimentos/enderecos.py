import math
import struct


TAMANHOS = {
    "BOOL": 1,
    "INT": 2,
    "WORD": 2,
    "DINT": 4,
    "DWORD": 4,
    "REAL": 4,
    "LREAL": 8,
}


def tamanho_tipo(tipo):
    try:
        return TAMANHOS[tipo]
    except KeyError as erro:
        raise ValueError(f"Tipo Snap7 não suportado: {tipo}") from erro


def decodificar(dados, definicao):
    tipo = definicao["tipo"]
    if len(dados) != tamanho_tipo(tipo):
        raise ValueError(f"Quantidade de bytes inválida para {tipo}.")

    if tipo == "BOOL":
        valor = bool(dados[0] & (1 << definicao["bit"]))
    else:
        formatos = {
            "INT": ">h",
            "WORD": ">H",
            "DINT": ">i",
            "DWORD": ">I",
            "REAL": ">f",
            "LREAL": ">d",
        }
        valor = struct.unpack(formatos[tipo], bytes(dados))[0]

    if isinstance(valor, bool):
        return valor

    convertido = valor * definicao["escala"] + definicao["offset"]
    if not math.isfinite(convertido):
        raise ValueError("Valor convertido não finito.")
    return convertido

