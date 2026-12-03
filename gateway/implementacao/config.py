import os
from pathlib import Path


# Pasta da implementacao Python e raiz dos arquivos do gateway
PASTA_IMPLEMENTACAO = Path(__file__).resolve().parent
PASTA_GATEWAY = PASTA_IMPLEMENTACAO.parent

# Banco que armazena as regras cadastradas na interface
BANCO_DADOS = PASTA_GATEWAY / "regras.db"

# Persistencia independente dos ensaios. O caminho pode ser redirecionado
# durante testes sem alterar os dados reais do gateway.
PASTA_DADOS_ENSAIOS = Path(
    os.environ.get("GATEWAY_DADOS_ENSAIOS", PASTA_GATEWAY / "dados_ensaios")
).resolve()
BANCO_ENSAIOS = PASTA_DADOS_ENSAIOS / "ensaios.db"


# MQTT: o Mosquitto sera executado na propria TV Box
BROKER_MQTT = "127.0.0.1"
PORTA_MQTT = 1883


# OPC UA: 0.0.0.0 permite conexoes pelas interfaces de rede
HOST_OPCUA = "0.0.0.0"
PORTA_OPCUA = 4840
ENDPOINT_OPCUA = f"opc.tcp://{HOST_OPCUA}:{PORTA_OPCUA}/ic/"
NAMESPACE_OPCUA = "urn:gateway"


# O Flask permanece em uma porta interna sem privilegios. O Nginx recebe na
# porta HTTP padrao e encaminha as requisicoes para esta porta.
HOST_WEB = "0.0.0.0"
PORTA_WEB = int(os.environ.get("GATEWAY_PORTA_WEB_INTERNA", "5001"))
PORTA_WEB_PUBLICA = int(os.environ.get("GATEWAY_PORTA_WEB_PUBLICA", "80"))

# Descoberta da interface web na rede local por mDNS/DNS-SD.
HABILITAR_MDNS = os.environ.get("GATEWAY_MDNS", "1") != "0"
NOME_MDNS = os.environ.get("GATEWAY_MDNS_NOME", "gateway-ic")
NOME_SERVICO_MDNS = os.environ.get("GATEWAY_MDNS_SERVICO", "Gateway IC")


# Comunicacao com os CLPs Siemens
# Deixe False enquanto estiver sem o equipamento
HABILITAR_CLP = True

# Parametros de conexao padrao do S7-1200
CLP_RACK = 0
CLP_SLOT = 1


# Configuracoes gerais das regras
INTERVALO_PADRAO_MS = 200

# Limites do coletor experimental. Eles limitam a carga de observacao no CLP.
INTERVALO_MINIMO_ENSAIO_MS = 50
INTERVALO_MAXIMO_ENSAIO_MS = 60000
TEMPO_MAXIMO_PARADA_ENSAIO_S = 15

# Tamanho maximo do tipo STRING Siemens
MAX_STRING = 254
