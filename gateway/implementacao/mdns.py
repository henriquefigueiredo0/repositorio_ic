import ipaddress
import threading

import ifaddr
from zeroconf import ServiceInfo, Zeroconf

import config


TIPO_SERVICO = "_http._tcp.local."


def obter_ipv4_lan():
    """Retorna enderecos IPv4 utilizaveis, sem loopback ou interfaces inativas."""
    enderecos = set()
    for adaptador in ifaddr.get_adapters():
        for endereco_interface in adaptador.ips:
            valor = endereco_interface.ip
            if not isinstance(valor, str):
                continue
            try:
                endereco = ipaddress.ip_address(valor)
            except ValueError:
                continue
            if (
                endereco.version == 4
                and not endereco.is_loopback
                and not endereco.is_unspecified
                and not endereco.is_multicast
            ):
                enderecos.add(str(endereco))
    return sorted(enderecos)


class ServicoMDNS:
    def __init__(
        self,
        resolver_enderecos=None,
        zeroconf_factory=None,
        service_info_factory=None,
    ):
        self.resolver_enderecos = resolver_enderecos or obter_ipv4_lan
        self.zeroconf_factory = zeroconf_factory or Zeroconf
        self.service_info_factory = service_info_factory or ServiceInfo
        self.lock = threading.RLock()
        self.zeroconf = None
        self.informacao = None
        self.enderecos = []
        self.ultimo_erro = ""

    @staticmethod
    def _nome_host():
        nome = config.NOME_MDNS.strip().lower()
        if not nome or len(nome) > 63:
            raise ValueError("O nome mDNS deve possuir entre 1 e 63 caracteres.")
        permitidos = set("abcdefghijklmnopqrstuvwxyz0123456789-")
        if any(caractere not in permitidos for caractere in nome):
            raise ValueError("O nome mDNS aceita apenas letras, números e hífen.")
        if nome.startswith("-") or nome.endswith("-"):
            raise ValueError("O nome mDNS não pode começar ou terminar com hífen.")
        return nome

    @classmethod
    def url(cls):
        endereco = f"http://{cls._nome_host()}.local"
        if config.PORTA_WEB_PUBLICA != 80:
            endereco += f":{config.PORTA_WEB_PUBLICA}"
        return endereco

    def iniciar(self):
        with self.lock:
            if not config.HABILITAR_MDNS:
                return None
            if self.zeroconf is not None:
                return self.url()

            enderecos = self.resolver_enderecos()
            if not enderecos:
                self.ultimo_erro = "Nenhum endereço IPv4 de rede local foi encontrado."
                raise RuntimeError(self.ultimo_erro)

            nome_host = self._nome_host()
            servidor = f"{nome_host}.local."
            nome_instancia = f"{config.NOME_SERVICO_MDNS}.{TIPO_SERVICO}"
            informacao = self.service_info_factory(
                TIPO_SERVICO,
                nome_instancia,
                # Anuncia a porta vista pelo navegador, nao a porta interna
                # utilizada entre o Nginx e o Flask.
                port=config.PORTA_WEB_PUBLICA,
                properties={
                    "path": "/",
                    "description": "Gateway industrial e ensaios EESC-USP",
                },
                server=servidor,
                parsed_addresses=enderecos,
            )
            zeroconf = self.zeroconf_factory()
            try:
                zeroconf.register_service(informacao)
            except Exception as erro:
                zeroconf.close()
                self.ultimo_erro = str(erro)
                raise

            self.zeroconf = zeroconf
            self.informacao = informacao
            self.enderecos = list(enderecos)
            self.ultimo_erro = ""
            return self.url()

    def parar(self):
        with self.lock:
            zeroconf = self.zeroconf
            informacao = self.informacao
            self.zeroconf = None
            self.informacao = None
            self.enderecos = []

        if zeroconf is None:
            return
        try:
            if informacao is not None:
                zeroconf.unregister_service(informacao)
        finally:
            zeroconf.close()

    def estado(self):
        with self.lock:
            ativo = self.zeroconf is not None
            return {
                "habilitado": config.HABILITAR_MDNS,
                "ativo": ativo,
                "url": self.url() if config.HABILITAR_MDNS else None,
                "enderecos": list(self.enderecos),
                "erro": self.ultimo_erro,
            }

