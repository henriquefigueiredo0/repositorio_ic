import json
import sqlite3
import threading

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .modelos import configuracao_vazia


def agora_utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class PersistenciaExperimentos:
    def __init__(self, caminho):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._criar_esquema()
        self.recuperar_interrompidos()

    @contextmanager
    def conexao(self):
        banco = sqlite3.connect(self.caminho, timeout=10)
        banco.row_factory = sqlite3.Row
        banco.execute("PRAGMA foreign_keys = ON")
        try:
            yield banco
            banco.commit()
        except Exception:
            banco.rollback()
            raise
        finally:
            banco.close()

    def _criar_esquema(self):
        with self.lock, self.conexao() as banco:
            banco.execute("PRAGMA journal_mode = WAL")
            banco.execute("PRAGMA synchronous = NORMAL")
            banco.executescript("""
                CREATE TABLE IF NOT EXISTS configuracoes (
                    chave TEXT PRIMARY KEY,
                    valor_json TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ensaios (
                    id TEXT PRIMARY KEY,
                    codigo TEXT NOT NULL,
                    cenario TEXT NOT NULL,
                    operador TEXT NOT NULL,
                    observacoes TEXT NOT NULL,
                    parametros_json TEXT NOT NULL,
                    configuracao_json TEXT NOT NULL,
                    intervalo_nominal_ms INTEGER NOT NULL,
                    criado_em TEXT NOT NULL,
                    inicio_utc TEXT NOT NULL,
                    fim_utc TEXT,
                    status TEXT NOT NULL,
                    total_amostras INTEGER NOT NULL DEFAULT 0,
                    amostras_validas INTEGER NOT NULL DEFAULT 0,
                    erro TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS amostras (
                    ensaio_id TEXT NOT NULL REFERENCES ensaios(id) ON DELETE CASCADE,
                    sequencia INTEGER NOT NULL,
                    timestamp_utc TEXT NOT NULL,
                    monotonic_ns INTEGER NOT NULL,
                    tempo_s REAL NOT NULL,
                    intervalo_real_ms REAL,
                    atraso_ms REAL NOT NULL,
                    duracao_leitura_ms REAL NOT NULL,
                    sp REAL,
                    pv REAL,
                    mv REAL,
                    sensor_original REAL,
                    sensor_ultrassonico REAL,
                    qualidade TEXT NOT NULL,
                    erros_json TEXT NOT NULL,
                    PRIMARY KEY (ensaio_id, sequencia)
                );

                CREATE TABLE IF NOT EXISTS eventos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ensaio_id TEXT NOT NULL REFERENCES ensaios(id) ON DELETE CASCADE,
                    timestamp_utc TEXT NOT NULL,
                    tempo_s REAL,
                    tipo TEXT NOT NULL,
                    descricao TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS metricas (
                    ensaio_id TEXT NOT NULL REFERENCES ensaios(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    valor REAL,
                    unidade TEXT NOT NULL,
                    valida INTEGER NOT NULL,
                    motivo TEXT NOT NULL,
                    metodo_json TEXT NOT NULL,
                    PRIMARY KEY (ensaio_id, nome)
                );

                CREATE TABLE IF NOT EXISTS telemetria (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ensaio_id TEXT NOT NULL REFERENCES ensaios(id) ON DELETE CASCADE,
                    sequencia_gateway INTEGER,
                    tipo TEXT NOT NULL,
                    monotonic_ns INTEGER NOT NULL,
                    timestamp_unix_ns INTEGER,
                    tempo_s REAL NOT NULL,
                    dados_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS recursos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ensaio_id TEXT NOT NULL REFERENCES ensaios(id) ON DELETE CASCADE,
                    monotonic_ns INTEGER NOT NULL,
                    tempo_s REAL NOT NULL,
                    cpu_processo_pct REAL,
                    cpu_sistema_pct REAL,
                    rss_mb REAL,
                    memoria_sistema_pct REAL,
                    memoria_total_mb REAL,
                    temperatura_c REAL,
                    carga_1m REAL,
                    threads INTEGER,
                    descritores INTEGER,
                    uptime_sistema_s REAL,
                    boot_id TEXT,
                    duracao_instrumentacao_ms REAL
                );

                CREATE INDEX IF NOT EXISTS idx_amostras_tempo
                    ON amostras(ensaio_id, sequencia);
                CREATE INDEX IF NOT EXISTS idx_ensaios_status
                    ON ensaios(status, criado_em);
                CREATE INDEX IF NOT EXISTS idx_telemetria_tipo
                    ON telemetria(ensaio_id, tipo, monotonic_ns);
                CREATE INDEX IF NOT EXISTS idx_recursos_tempo
                    ON recursos(ensaio_id, monotonic_ns);
            """)

    def recuperar_interrompidos(self):
        estados = ("INICIANDO", "EM_COLETA", "FINALIZANDO", "ANALISANDO")
        marcadores = ",".join("?" for _ in estados)
        with self.lock, self.conexao() as banco:
            banco.execute(
                f"""UPDATE ensaios
                    SET status = 'INTERROMPIDO', fim_utc = ?,
                        erro = CASE WHEN erro = '' THEN 'Processo encerrado antes da finalização.' ELSE erro END
                    WHERE status IN ({marcadores})""",
                (agora_utc(), *estados),
            )

    def obter_configuracao(self):
        with self.lock, self.conexao() as banco:
            linha = banco.execute(
                "SELECT valor_json FROM configuracoes WHERE chave = 'clp'"
            ).fetchone()
        return json.loads(linha["valor_json"]) if linha else configuracao_vazia()

    def salvar_configuracao(self, configuracao):
        texto = json.dumps(configuracao, ensure_ascii=False, allow_nan=False)
        with self.lock, self.conexao() as banco:
            banco.execute("""
                INSERT INTO configuracoes(chave, valor_json, atualizado_em)
                VALUES ('clp', ?, ?)
                ON CONFLICT(chave) DO UPDATE SET
                    valor_json = excluded.valor_json,
                    atualizado_em = excluded.atualizado_em
            """, (texto, agora_utc()))

    def criar_ensaio(self, dados):
        with self.lock, self.conexao() as banco:
            banco.execute("""
                INSERT INTO ensaios(
                    id, codigo, cenario, operador, observacoes,
                    parametros_json, configuracao_json, intervalo_nominal_ms,
                    criado_em, inicio_utc, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'INICIANDO')
            """, (
                dados["id"], dados["codigo"], dados["cenario"],
                dados["operador"], dados["observacoes"],
                json.dumps(dados["parametros"], ensure_ascii=False, allow_nan=False),
                json.dumps(dados["configuracao"], ensure_ascii=False, allow_nan=False),
                dados["configuracao"]["intervalo_ms"], dados["criado_em"],
                dados["inicio_utc"],
            ))

    def atualizar_estado(self, ensaio_id, status, erro=None, finalizar=False):
        campos = ["status = ?"]
        valores = [status]
        if erro is not None:
            campos.append("erro = ?")
            valores.append(str(erro)[:2000])
        if finalizar:
            campos.append("fim_utc = ?")
            valores.append(agora_utc())
        valores.append(ensaio_id)
        with self.lock, self.conexao() as banco:
            cursor = banco.execute(
                f"UPDATE ensaios SET {', '.join(campos)} WHERE id = ?", valores
            )
            if cursor.rowcount == 0:
                raise KeyError("Ensaio não encontrado.")

    def inserir_amostras(self, ensaio_id, amostras):
        if not amostras:
            return
        linhas = []
        for amostra in amostras:
            linhas.append((
                ensaio_id, amostra["sequencia"], amostra["timestamp_utc"],
                amostra["monotonic_ns"], amostra["tempo_s"],
                amostra["intervalo_real_ms"], amostra["atraso_ms"],
                amostra["duracao_leitura_ms"], amostra.get("sp"),
                amostra.get("pv"), amostra.get("mv"),
                amostra.get("sensor_original"), amostra.get("sensor_ultrassonico"),
                amostra["qualidade"],
                json.dumps(amostra["erros"], ensure_ascii=False, allow_nan=False),
            ))
        with self.lock, self.conexao() as banco:
            banco.executemany("""
                INSERT INTO amostras(
                    ensaio_id, sequencia, timestamp_utc, monotonic_ns, tempo_s,
                    intervalo_real_ms, atraso_ms, duracao_leitura_ms,
                    sp, pv, mv, sensor_original, sensor_ultrassonico,
                    qualidade, erros_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, linhas)
            contagem = banco.execute("""
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN qualidade = 'OK' THEN 1 ELSE 0 END) AS validas
                FROM amostras WHERE ensaio_id = ?
            """, (ensaio_id,)).fetchone()
            banco.execute("""
                UPDATE ensaios SET total_amostras = ?, amostras_validas = ? WHERE id = ?
            """, (contagem["total"], contagem["validas"] or 0, ensaio_id))

    def adicionar_evento(self, ensaio_id, tipo, descricao, tempo_s=None):
        with self.lock, self.conexao() as banco:
            existe = banco.execute(
                "SELECT 1 FROM ensaios WHERE id = ?", (ensaio_id,)
            ).fetchone()
            if not existe:
                raise KeyError("Ensaio não encontrado.")
            cursor = banco.execute("""
                INSERT INTO eventos(ensaio_id, timestamp_utc, tempo_s, tipo, descricao)
                VALUES (?, ?, ?, ?, ?)
            """, (ensaio_id, agora_utc(), tempo_s, tipo, descricao))
            return cursor.lastrowid

    def substituir_metricas(self, ensaio_id, metricas):
        with self.lock, self.conexao() as banco:
            banco.execute("DELETE FROM metricas WHERE ensaio_id = ?", (ensaio_id,))
            banco.executemany("""
                INSERT INTO metricas(
                    ensaio_id, nome, valor, unidade, valida, motivo, metodo_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [(
                ensaio_id, metrica["nome"], metrica.get("valor"),
                metrica.get("unidade", ""), int(metrica["valida"]),
                metrica.get("motivo", ""),
                json.dumps(metrica.get("metodo", {}), ensure_ascii=False, allow_nan=False),
            ) for metrica in metricas])

    def inserir_telemetria(self, ensaio_id, eventos):
        if not eventos:
            return
        colunas_base = {
            "sequencia_gateway", "tipo", "monotonic_ns", "timestamp_unix_ns", "tempo_s"
        }
        linhas = []
        for evento in eventos:
            dados = {chave: valor for chave, valor in evento.items() if chave not in colunas_base}
            linhas.append((
                ensaio_id, evento.get("sequencia_gateway"), evento["tipo"],
                evento["monotonic_ns"], evento.get("timestamp_unix_ns"),
                evento["tempo_s"], json.dumps(dados, ensure_ascii=False, allow_nan=False),
            ))
        with self.lock, self.conexao() as banco:
            banco.executemany("""
                INSERT INTO telemetria(
                    ensaio_id, sequencia_gateway, tipo, monotonic_ns,
                    timestamp_unix_ns, tempo_s, dados_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, linhas)

    def inserir_recursos(self, ensaio_id, amostras):
        if not amostras:
            return
        colunas = (
            "monotonic_ns", "tempo_s", "cpu_processo_pct", "cpu_sistema_pct",
            "rss_mb", "memoria_sistema_pct", "memoria_total_mb", "temperatura_c",
            "carga_1m", "threads", "descritores", "uptime_sistema_s", "boot_id",
            "duracao_instrumentacao_ms",
        )
        with self.lock, self.conexao() as banco:
            banco.executemany(
                f"INSERT INTO recursos(ensaio_id, {', '.join(colunas)}) VALUES (?, {', '.join('?' for _ in colunas)})",
                [(ensaio_id, *(amostra.get(c) for c in colunas)) for amostra in amostras],
            )

    @staticmethod
    def _ensaio(linha):
        if linha is None:
            return None
        resultado = dict(linha)
        resultado["parametros"] = json.loads(resultado.pop("parametros_json"))
        resultado["configuracao"] = json.loads(resultado.pop("configuracao_json"))
        return resultado

    def listar_ensaios(self):
        with self.lock, self.conexao() as banco:
            linhas = banco.execute(
                "SELECT * FROM ensaios ORDER BY criado_em DESC"
            ).fetchall()
        return [self._ensaio(linha) for linha in linhas]

    def obter_ensaio(self, ensaio_id):
        with self.lock, self.conexao() as banco:
            linha = banco.execute("SELECT * FROM ensaios WHERE id = ?", (ensaio_id,)).fetchone()
            if linha is None:
                raise KeyError("Ensaio não encontrado.")
            metricas = banco.execute(
                "SELECT * FROM metricas WHERE ensaio_id = ? ORDER BY nome", (ensaio_id,)
            ).fetchall()
            eventos = banco.execute(
                "SELECT * FROM eventos WHERE ensaio_id = ? ORDER BY id", (ensaio_id,)
            ).fetchall()

        resultado = self._ensaio(linha)
        resultado["metricas"] = []
        for metrica in metricas:
            item = dict(metrica)
            item["valida"] = bool(item["valida"])
            item["metodo"] = json.loads(item.pop("metodo_json"))
            resultado["metricas"].append(item)
        resultado["eventos"] = [dict(evento) for evento in eventos]
        return resultado

    def listar_amostras(self, ensaio_id):
        with self.lock, self.conexao() as banco:
            existe = banco.execute("SELECT 1 FROM ensaios WHERE id = ?", (ensaio_id,)).fetchone()
            if not existe:
                raise KeyError("Ensaio não encontrado.")
            linhas = banco.execute(
                "SELECT * FROM amostras WHERE ensaio_id = ? ORDER BY sequencia",
                (ensaio_id,),
            ).fetchall()
        resultado = []
        for linha in linhas:
            item = dict(linha)
            item["erros"] = json.loads(item.pop("erros_json"))
            resultado.append(item)
        return resultado

    def listar_telemetria(self, ensaio_id):
        with self.lock, self.conexao() as banco:
            linhas = banco.execute(
                "SELECT * FROM telemetria WHERE ensaio_id = ? ORDER BY monotonic_ns, id",
                (ensaio_id,),
            ).fetchall()
        resultado = []
        for linha in linhas:
            item = dict(linha)
            item.update(json.loads(item.pop("dados_json")))
            resultado.append(item)
        return resultado

    def listar_recursos(self, ensaio_id):
        with self.lock, self.conexao() as banco:
            linhas = banco.execute(
                "SELECT * FROM recursos WHERE ensaio_id = ? ORDER BY monotonic_ns, id",
                (ensaio_id,),
            ).fetchall()
        return [dict(linha) for linha in linhas]

