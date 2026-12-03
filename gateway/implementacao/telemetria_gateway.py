"""Barramento leve de telemetria para instrumentação experimental.

Os produtores apenas copiam um pequeno dicionário para os assinantes. Nenhuma
operação de banco ou rede é feita no caminho crítico do gateway.
"""

import threading
import time


class BarramentoTelemetria:
    def __init__(self):
        self._lock = threading.RLock()
        self._assinantes = set()
        self._sequencia = 0
        self._estados = {}

    def assinar(self, callback):
        with self._lock:
            self._assinantes.add(callback)

    def desassinar(self, callback):
        with self._lock:
            self._assinantes.discard(callback)

    def estados(self):
        with self._lock:
            return dict(self._estados)

    def publicar(self, tipo, **dados):
        inicio_ns = time.perf_counter_ns()
        with self._lock:
            self._sequencia += 1
            sequencia = self._sequencia
            assinantes = tuple(self._assinantes)
            protocolo = dados.get("protocolo")
            if protocolo and tipo.endswith("_conectado"):
                self._estados[protocolo] = True
            elif protocolo and tipo.endswith("_desconectado"):
                self._estados[protocolo] = False
        if not assinantes:
            return
        evento = {
            "sequencia_gateway": sequencia,
            "tipo": tipo,
            "monotonic_ns": inicio_ns,
            "timestamp_unix_ns": time.time_ns(),
            "thread": threading.current_thread().name,
            **dados,
        }
        for callback in assinantes:
            try:
                callback(evento)
            except Exception:
                # A instrumentação nunca pode interromper o gateway.
                pass


barramento = BarramentoTelemetria()


def registrar(tipo, **dados):
    barramento.publicar(tipo, **dados)
