"""Leitura local e não invasiva dos recursos da TV Box/Linux."""

import os
import time
from pathlib import Path


def _texto(caminho):
    try:
        return Path(caminho).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return None


def _inteiro(caminho):
    texto = _texto(caminho)
    try:
        return int(texto) if texto is not None else None
    except ValueError:
        return None


class AmostradorRecursos:
    def __init__(self):
        self._clk = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self._cpu_anterior = None
        self._proc_anterior = None

    @staticmethod
    def _proc_stat():
        texto = _texto("/proc/stat")
        if not texto:
            return None
        campos = texto.splitlines()[0].split()[1:]
        try:
            valores = [int(v) for v in campos]
        except ValueError:
            return None
        total = sum(valores)
        ocioso = sum(valores[3:5]) if len(valores) >= 5 else valores[3]
        return total, ocioso

    @staticmethod
    def _processo():
        texto = _texto("/proc/self/stat")
        status = _texto("/proc/self/status")
        if not texto:
            return None
        # O nome do processo pode conter espaços; a parte numérica começa após ') '.
        campos = texto[texto.rfind(")") + 2:].split()
        try:
            ticks = int(campos[11]) + int(campos[12])
            threads = int(campos[17])
        except (ValueError, IndexError):
            return None
        rss_kb = None
        if status:
            for linha in status.splitlines():
                if linha.startswith("VmRSS:"):
                    try:
                        rss_kb = int(linha.split()[1])
                    except (ValueError, IndexError):
                        pass
        return ticks, threads, rss_kb

    @staticmethod
    def _memoria():
        texto = _texto("/proc/meminfo")
        if not texto:
            return None, None
        valores = {}
        for linha in texto.splitlines():
            chave, _, restante = linha.partition(":")
            try:
                valores[chave] = int(restante.split()[0])
            except (ValueError, IndexError):
                continue
        total = valores.get("MemTotal")
        disponivel = valores.get("MemAvailable")
        if total and disponivel is not None:
            return total / 1024, (total - disponivel) / total * 100
        return None, None

    @staticmethod
    def _temperatura():
        valores = []
        for caminho in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
            valor = _inteiro(caminho)
            if valor is None:
                continue
            celsius = valor / 1000 if abs(valor) > 500 else float(valor)
            if -40 <= celsius <= 150:
                valores.append(celsius)
        return max(valores) if valores else None

    def ler(self):
        inicio_ns = time.perf_counter_ns()
        agora_ns = inicio_ns
        cpu = self._proc_stat()
        proc = self._processo()
        cpu_sistema = cpu_processo = None
        if cpu and self._cpu_anterior:
            dt = cpu[0] - self._cpu_anterior[0]
            didle = cpu[1] - self._cpu_anterior[1]
            if dt > 0:
                cpu_sistema = max(0.0, min(100.0, (dt - didle) / dt * 100))
        if proc and self._proc_anterior:
            dt_s = (agora_ns - self._proc_anterior[0]) / 1e9
            if dt_s > 0:
                cpu_processo = max(0.0, (proc[0] - self._proc_anterior[1]) / self._clk / dt_s * 100)
        if cpu:
            self._cpu_anterior = cpu
        if proc:
            self._proc_anterior = (agora_ns, proc[0])
        memoria_total, memoria_usada = self._memoria()
        uptime = _texto("/proc/uptime")
        try:
            uptime_s = float(uptime.split()[0]) if uptime else None
        except (ValueError, IndexError):
            uptime_s = None
        try:
            carga_1m = os.getloadavg()[0]
        except (AttributeError, OSError):
            carga_1m = None
        try:
            fds = len(os.listdir("/proc/self/fd"))
        except OSError:
            fds = None
        return {
            "monotonic_ns": agora_ns,
            "cpu_processo_pct": cpu_processo,
            "cpu_sistema_pct": cpu_sistema,
            "rss_mb": proc[2] / 1024 if proc and proc[2] is not None else None,
            "memoria_sistema_pct": memoria_usada,
            "memoria_total_mb": memoria_total,
            "temperatura_c": self._temperatura(),
            "carga_1m": carga_1m,
            "threads": proc[1] if proc else None,
            "descritores": fds,
            "uptime_sistema_s": uptime_s,
            "boot_id": _texto("/proc/sys/kernel/random/boot_id"),
            "duracao_instrumentacao_ms": (time.perf_counter_ns() - inicio_ns) / 1e6,
        }
