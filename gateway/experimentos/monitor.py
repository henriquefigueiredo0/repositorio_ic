"""Captura telemetria do gateway e recursos durante um ensaio."""

import json
import queue
import threading
import time

from telemetria_gateway import barramento

from .recursos import AmostradorRecursos


class MonitorInstrumentacao:
    def __init__(self, ensaio_id, persistencia, inicio_ns, intervalo_recursos_s=1.0):
        self.ensaio_id = ensaio_id
        self.persistencia = persistencia
        self.inicio_ns = inicio_ns
        self.intervalo = intervalo_recursos_s
        self.fila = queue.Queue(maxsize=20000)
        self.parada = threading.Event()
        self.thread = None
        self.descartados = 0

    def _receber(self, evento):
        inicio = time.perf_counter_ns()
        item = dict(evento)
        item["sobrecarga_callback_ns"] = time.perf_counter_ns() - inicio
        try:
            self.fila.put_nowait(item)
        except queue.Full:
            self.descartados += 1

    def iniciar(self):
        barramento.assinar(self._receber)
        agora_ns = time.perf_counter_ns()
        for protocolo, conectado in barramento.estados().items():
            self._receber({
                "sequencia_gateway": None, "tipo": "estado_inicial",
                "monotonic_ns": agora_ns, "timestamp_unix_ns": time.time_ns(),
                "thread": threading.current_thread().name,
                "protocolo": protocolo, "conectado": conectado,
            })
        self.thread = threading.Thread(target=self._executar, name="monitor-experimento", daemon=True)
        self.thread.start()

    def parar(self, timeout=5):
        barramento.desassinar(self._receber)
        self.parada.set()
        if self.thread:
            self.thread.join(timeout)
        return not self.thread or not self.thread.is_alive()

    def _executar(self):
        amostrador = AmostradorRecursos()
        eventos = []
        recursos = []
        proximo = time.monotonic()
        while not self.parada.is_set() or not self.fila.empty():
            agora = time.monotonic()
            if agora >= proximo and not self.parada.is_set():
                amostra = amostrador.ler()
                amostra["tempo_s"] = max(0.0, (amostra["monotonic_ns"] - self.inicio_ns) / 1e9)
                recursos.append(amostra)
                proximo = agora + self.intervalo
            try:
                evento = self.fila.get(timeout=0.1)
                evento["tempo_s"] = max(0.0, (evento["monotonic_ns"] - self.inicio_ns) / 1e9)
                eventos.append(evento)
            except queue.Empty:
                pass
            if len(eventos) >= 100:
                self.persistencia.inserir_telemetria(self.ensaio_id, eventos)
                eventos.clear()
            if len(recursos) >= 10:
                self.persistencia.inserir_recursos(self.ensaio_id, recursos)
                recursos.clear()
        if eventos:
            self.persistencia.inserir_telemetria(self.ensaio_id, eventos)
        if recursos:
            self.persistencia.inserir_recursos(self.ensaio_id, recursos)
        if self.descartados:
            self.persistencia.adicionar_evento(
                self.ensaio_id, "INSTRUMENTACAO",
                f"A fila de instrumentação descartou {self.descartados} eventos.",
            )
