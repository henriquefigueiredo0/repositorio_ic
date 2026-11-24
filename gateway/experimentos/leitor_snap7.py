import threading

import snap7

from .enderecos import decodificar, tamanho_tipo

try:
    from snap7.type import Area as AreaSnap7
except ImportError:  # compatibilidade com python-snap7 3.1
    from snap7.type import Areas as AreaSnap7


MAPA_AREAS = {
    "DB": AreaSnap7.DB,
    "M": AreaSnap7.MK,
    "I": AreaSnap7.PE,
    "Q": AreaSnap7.PA,
}


class LeitorSnap7SomenteLeitura:
    """Cliente deliberadamente sem qualquer operação de escrita."""

    def __init__(self, configuracao, cliente_factory=None):
        self.configuracao = configuracao
        self.cliente_factory = cliente_factory or snap7.client.Client
        self.cliente = None
        self.lock = threading.RLock()

    def conectar(self):
        with self.lock:
            if self.cliente is None:
                self.cliente = self.cliente_factory()
            if not self.cliente.get_connected():
                self.cliente.connect(
                    self.configuracao["ip_clp"],
                    self.configuracao["rack"],
                    self.configuracao["slot"],
                )
            if not self.cliente.get_connected():
                raise ConnectionError("Não foi possível conectar ao CLP para leitura.")

    def desconectar(self):
        with self.lock:
            if self.cliente is not None and self.cliente.get_connected():
                self.cliente.disconnect()

    def _blocos(self):
        grupos = {}
        for nome, definicao in self.configuracao["variaveis"].items():
            if not definicao["habilitada"]:
                continue
            chave = (definicao["area"], definicao.get("db") or 0)
            inicio = definicao["byte"]
            fim = inicio + tamanho_tipo(definicao["tipo"])
            grupos.setdefault(chave, []).append((inicio, fim, nome, definicao))

        resultado = []
        for (area, db), itens in grupos.items():
            itens.sort(key=lambda item: item[0])
            bloco = []
            inicio_bloco = fim_bloco = None
            for item in itens:
                inicio, fim = item[0], item[1]
                if bloco and (inicio - fim_bloco > 32 or fim - inicio_bloco > 512):
                    resultado.append((area, db, inicio_bloco, fim_bloco, bloco))
                    bloco = []
                    inicio_bloco = fim_bloco = None
                if not bloco:
                    inicio_bloco, fim_bloco = inicio, fim
                else:
                    fim_bloco = max(fim_bloco, fim)
                bloco.append(item)
            if bloco:
                resultado.append((area, db, inicio_bloco, fim_bloco, bloco))
        return resultado

    def ler_snapshot(self):
        self.conectar()
        valores = {}
        erros = {}

        with self.lock:
            for area, db, inicio, fim, itens in self._blocos():
                try:
                    dados = self.cliente.read_area(MAPA_AREAS[area], db, inicio, fim - inicio)
                except Exception as erro:
                    for _, _, nome, _ in itens:
                        valores[nome] = None
                        erros[nome] = str(erro)
                    continue

                for inicio_item, fim_item, nome, definicao in itens:
                    try:
                        trecho = dados[inicio_item - inicio:fim_item - inicio]
                        valores[nome] = decodificar(trecho, definicao)
                    except Exception as erro:
                        valores[nome] = None
                        erros[nome] = str(erro)

        for nome in self.configuracao["variaveis"]:
            valores.setdefault(nome, None)
        return valores, erros

