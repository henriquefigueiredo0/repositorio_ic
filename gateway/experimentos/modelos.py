import ipaddress
import math

import config


CENARIOS = {
    "SENSOR_ORIGINAL": "Sensor original da planta, sem gateway",
    "ULTRASSONICO_MQTT": "Sensor ultrassônico, gateway MQTT",
    "ULTRASSONICO_OPCUA": "Sensor ultrassônico, gateway OPC UA",
}

VARIAVEIS = ("sp", "pv", "mv", "sensor_original", "sensor_ultrassonico")
VARIAVEIS_OBRIGATORIAS = {"sp", "pv", "mv"}
AREAS = {"DB", "M", "I", "Q"}
TIPOS = {"REAL", "LREAL", "INT", "DINT", "WORD", "DWORD", "BOOL"}


def configuracao_vazia():
    variaveis = {}
    for nome in VARIAVEIS:
        variaveis[nome] = {
            "habilitada": nome in VARIAVEIS_OBRIGATORIAS,
            "area": "",
            "db": None,
            "byte": None,
            "bit": None,
            "tipo": "",
            "escala": 1.0,
            "offset": 0.0,
            "unidade": "",
        }

    return {
        "ip_clp": "",
        "rack": config.CLP_RACK,
        "slot": config.CLP_SLOT,
        "intervalo_ms": config.INTERVALO_PADRAO_MS,
        "variaveis": variaveis,
    }


def _inteiro(valor, nome, minimo, maximo, permitir_vazio=False):
    if permitir_vazio and valor in (None, ""):
        return None
    if isinstance(valor, bool):
        raise ValueError(f"{nome} deve ser inteiro.")
    try:
        resultado = int(valor)
    except (TypeError, ValueError, OverflowError) as erro:
        raise ValueError(f"{nome} deve ser inteiro.") from erro
    if not minimo <= resultado <= maximo:
        raise ValueError(f"{nome} deve estar entre {minimo} e {maximo}.")
    return resultado


def _numero(valor, nome):
    if isinstance(valor, bool):
        raise ValueError(f"{nome} deve ser numérico.")
    try:
        resultado = float(valor)
    except (TypeError, ValueError, OverflowError) as erro:
        raise ValueError(f"{nome} deve ser numérico.") from erro
    if not math.isfinite(resultado):
        raise ValueError(f"{nome} deve ser finito.")
    return resultado


def normalizar_configuracao(entrada, exigir_completa=False):
    if not isinstance(entrada, dict):
        raise ValueError("A configuração do CLP deve ser um objeto JSON.")

    ip_clp = str(entrada.get("ip_clp", "")).strip()
    if len(ip_clp) > 45:
        raise ValueError("IP do CLP inválido.")
    if exigir_completa:
        try:
            ip = ipaddress.ip_address(ip_clp)
        except ValueError as erro:
            raise ValueError("Informe um IPv4 válido para o CLP.") from erro
        if ip.version != 4:
            raise ValueError("O coletor aceita IPv4 para o CLP.")

    rack = _inteiro(entrada.get("rack", config.CLP_RACK), "Rack", 0, 7)
    slot = _inteiro(entrada.get("slot", config.CLP_SLOT), "Slot", 0, 31)
    intervalo = _inteiro(
        entrada.get("intervalo_ms", config.INTERVALO_PADRAO_MS),
        "Intervalo de amostragem",
        config.INTERVALO_MINIMO_ENSAIO_MS,
        config.INTERVALO_MAXIMO_ENSAIO_MS,
    )

    recebidas = entrada.get("variaveis", {})
    if not isinstance(recebidas, dict):
        raise ValueError("As variáveis devem formar um objeto JSON.")

    variaveis = {}
    for nome in VARIAVEIS:
        dados = recebidas.get(nome, {})
        if not isinstance(dados, dict):
            raise ValueError(f"Configuração inválida para {nome}.")

        habilitada = dados.get("habilitada", nome in VARIAVEIS_OBRIGATORIAS)
        if not isinstance(habilitada, bool):
            raise ValueError(f"O estado de {nome} deve ser booleano.")
        if exigir_completa and nome in VARIAVEIS_OBRIGATORIAS and not habilitada:
            raise ValueError(f"A variável {nome.upper()} é obrigatória.")

        area = str(dados.get("area", "")).upper().strip()
        tipo = str(dados.get("tipo", "")).upper().strip()
        unidade = str(dados.get("unidade", "")).strip()
        if len(unidade) > 30:
            raise ValueError(f"Unidade de {nome} muito longa.")

        preencher = habilitada and exigir_completa
        if area and area not in AREAS:
            raise ValueError(f"Área inválida para {nome}.")
        if tipo and tipo not in TIPOS:
            raise ValueError(f"Tipo inválido para {nome}.")
        if preencher and not area:
            raise ValueError(f"Informe a área de memória de {nome.upper()}.")
        if preencher and not tipo:
            raise ValueError(f"Informe o tipo de {nome.upper()}.")
        if preencher and nome in VARIAVEIS_OBRIGATORIAS and tipo == "BOOL":
            raise ValueError(f"{nome.upper()} deve possuir tipo numérico.")

        db = _inteiro(dados.get("db"), f"DB de {nome}", 1, 65535, permitir_vazio=True)
        byte = _inteiro(dados.get("byte"), f"Byte de {nome}", 0, 65535, permitir_vazio=True)
        bit = _inteiro(dados.get("bit"), f"Bit de {nome}", 0, 7, permitir_vazio=True)

        if preencher and area == "DB" and db is None:
            raise ValueError(f"Informe o número do DB de {nome.upper()}.")
        if preencher and byte is None:
            raise ValueError(f"Informe o byte de {nome.upper()}.")
        if preencher and tipo == "BOOL" and bit is None:
            raise ValueError(f"Informe o bit de {nome.upper()}.")
        tamanhos = {"BOOL": 1, "INT": 2, "WORD": 2, "DINT": 4, "DWORD": 4, "REAL": 4, "LREAL": 8}
        if byte is not None and tipo and byte + tamanhos[tipo] > 65536:
            raise ValueError(f"O endereço de {nome.upper()} ultrapassa a área permitida.")
        if area != "DB":
            db = None
        if tipo != "BOOL":
            bit = None

        variaveis[nome] = {
            "habilitada": habilitada,
            "area": area,
            "db": db,
            "byte": byte,
            "bit": bit,
            "tipo": tipo,
            "escala": _numero(dados.get("escala", 1), f"Escala de {nome}"),
            "offset": _numero(dados.get("offset", 0), f"Offset de {nome}"),
            "unidade": unidade,
        }

    return {
        "ip_clp": ip_clp,
        "rack": rack,
        "slot": slot,
        "intervalo_ms": intervalo,
        "variaveis": variaveis,
    }

