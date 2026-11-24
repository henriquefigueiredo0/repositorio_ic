import math
import threading
import time

from datetime import datetime, timezone

from .leitor_snap7 import LeitorSnap7SomenteLeitura
from .monitor import MonitorInstrumentacao


def timestamp_utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ColetorExperimento:
    def __init__(
        self, ensaio_id, configuracao, persistencia, ao_finalizar,
        leitor_factory=None,
    ):
        self.ensaio_id = ensaio_id
        self.configuracao = configuracao
        self.persistencia = persistencia
        self.ao_finalizar = ao_finalizar
        self.leitor_factory = leitor_factory or LeitorSnap7SomenteLeitura
        self.parada = threading.Event()
        self.thread = None
        self.inicio_monotonic_ns = None
        self.ultima_amostra = None
        self.monitor = None

    def iniciar(self):
        if self.thread is not None:
            raise RuntimeError("O coletor já foi iniciado.")
        self.thread = threading.Thread(
            target=self._executar,
            name=f"ensaio-{self.ensaio_id[:8]}",
            daemon=True,
        )
        self.thread.start()

    def solicitar_parada(self):
        self.parada.set()

    def aguardar(self, timeout=None):
        if self.thread is not None:
            self.thread.join(timeout=timeout)
        return self.thread is None or not self.thread.is_alive()

    def tempo_decorrido(self):
        if self.inicio_monotonic_ns is None:
            return 0.0
        return max(0.0, (time.perf_counter_ns() - self.inicio_monotonic_ns) / 1e9)

    @staticmethod
    def _numero_ou_nulo(valor):
        if isinstance(valor, bool):
            return None
        if isinstance(valor, (int, float)) and math.isfinite(valor):
            return float(valor)
        return None

    def _executar(self):
        leitor = self.leitor_factory(self.configuracao)
        pendentes = []
        erro_fatal = None
        sequencia = 0
        anterior_ns = None
        ultima_gravacao = time.monotonic()
        periodo_ns = int(self.configuracao["intervalo_ms"] * 1_000_000)
        atrasos_graves = 0
        falhas_consecutivas = 0

        try:
            self.inicio_monotonic_ns = time.perf_counter_ns()
            self.monitor = MonitorInstrumentacao(
                self.ensaio_id, self.persistencia, self.inicio_monotonic_ns
            )
            self.monitor.iniciar()
            proximo_prazo = self.inicio_monotonic_ns
            leitor.conectar()
            self.persistencia.atualizar_estado(self.ensaio_id, "EM_COLETA", erro="")
            self.persistencia.adicionar_evento(
                self.ensaio_id, "SISTEMA", "Coleta iniciada.", 0.0
            )

            while not self.parada.is_set():
                agora_ns = time.perf_counter_ns()
                espera_s = (proximo_prazo - agora_ns) / 1e9
                if espera_s > 0 and self.parada.wait(espera_s):
                    break

                inicio_leitura_ns = time.perf_counter_ns()
                valores = {}
                erros = {}
                try:
                    valores, erros = leitor.ler_snapshot()
                    falhas_consecutivas = 0
                except Exception as erro:
                    erros = {"geral": str(erro)}
                    leitor.desconectar()
                    falhas_consecutivas += 1

                fim_leitura_ns = time.perf_counter_ns()
                sequencia += 1
                intervalo_real = None if anterior_ns is None else (fim_leitura_ns - anterior_ns) / 1e6
                anterior_ns = fim_leitura_ns
                atraso_ms = max(0.0, (inicio_leitura_ns - proximo_prazo) / 1e6)
                if atraso_ms > self.configuracao["intervalo_ms"]:
                    atrasos_graves += 1

                obrigatorias_ok = all(
                    self._numero_ou_nulo(valores.get(nome)) is not None
                    for nome in ("sp", "pv", "mv")
                )
                qualidade = "OK" if not erros and obrigatorias_ok else "PARCIAL" if valores else "ERRO"
                amostra = {
                    "sequencia": sequencia,
                    "timestamp_utc": timestamp_utc(),
                    "monotonic_ns": fim_leitura_ns,
                    "tempo_s": (fim_leitura_ns - self.inicio_monotonic_ns) / 1e9,
                    "intervalo_real_ms": intervalo_real,
                    "atraso_ms": atraso_ms,
                    "duracao_leitura_ms": (fim_leitura_ns - inicio_leitura_ns) / 1e6,
                    "sp": self._numero_ou_nulo(valores.get("sp")),
                    "pv": self._numero_ou_nulo(valores.get("pv")),
                    "mv": self._numero_ou_nulo(valores.get("mv")),
                    "sensor_original": self._numero_ou_nulo(valores.get("sensor_original")),
                    "sensor_ultrassonico": self._numero_ou_nulo(valores.get("sensor_ultrassonico")),
                    "qualidade": qualidade,
                    "erros": erros,
                }
                self.ultima_amostra = amostra
                pendentes.append(amostra)

                if len(pendentes) >= 10 or time.monotonic() - ultima_gravacao >= 1:
                    self.persistencia.inserir_amostras(self.ensaio_id, pendentes)
                    pendentes.clear()
                    ultima_gravacao = time.monotonic()

                if "geral" in erros:
                    espera_reconexao = min(10.0, 0.25 * (2 ** min(falhas_consecutivas - 1, 6)))
                    if self.parada.wait(espera_reconexao):
                        break
                    proximo_prazo = time.perf_counter_ns() + periodo_ns
                    continue

                proximo_prazo += periodo_ns
                agora_ns = time.perf_counter_ns()
                if agora_ns > proximo_prazo + periodo_ns:
                    perdidos = (agora_ns - proximo_prazo) // periodo_ns
                    proximo_prazo += perdidos * periodo_ns

            self.persistencia.atualizar_estado(self.ensaio_id, "FINALIZANDO")
            if atrasos_graves:
                self.persistencia.adicionar_evento(
                    self.ensaio_id,
                    "AMOSTRAGEM",
                    f"Foram observados {atrasos_graves} atrasos maiores que o período nominal.",
                    self.tempo_decorrido(),
                )

        except Exception as erro:
            erro_fatal = erro
        finally:
            try:
                leitor.desconectar()
            except Exception as erro:
                if erro_fatal is None:
                    erro_fatal = erro
            try:
                if pendentes:
                    self.persistencia.inserir_amostras(self.ensaio_id, pendentes)
            except Exception as erro:
                if erro_fatal is None:
                    erro_fatal = erro
            try:
                if self.monitor is not None and not self.monitor.parar():
                    raise RuntimeError("O monitor de instrumentação não encerrou no prazo.")
            except Exception as erro:
                if erro_fatal is None:
                    erro_fatal = erro
            self.ao_finalizar(self.ensaio_id, erro_fatal)

