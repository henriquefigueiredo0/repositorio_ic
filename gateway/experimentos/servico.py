import json
import re
import threading
import unicodedata
import uuid
import zipfile

from datetime import datetime, timezone
from pathlib import Path

import config

from .coletor import ColetorExperimento
from .exportacao import gerar_arquivos
from .metricas import analisar_resposta
from .estatisticas import analisar_amostragem, analisar_instrumentacao, comparar_grupos
from .modelos import CENARIOS, normalizar_configuracao
from .persistencia import PersistenciaExperimentos, agora_utc


class ServicoExperimentos:
    def __init__(self, banco=None, pasta_dados=None, leitor_factory=None):
        self.pasta_dados = Path(pasta_dados or config.PASTA_DADOS_ENSAIOS)
        self.persistencia = PersistenciaExperimentos(banco or config.BANCO_ENSAIOS)
        self.leitor_factory = leitor_factory
        self.lock = threading.RLock()
        self.coletor = None

    def obter_configuracao(self):
        return self.persistencia.obter_configuracao()

    def salvar_configuracao(self, entrada):
        configuracao = normalizar_configuracao(entrada, exigir_completa=False)
        with self.lock:
            if self.coletor is not None and self.coletor.thread.is_alive():
                raise RuntimeError("Não altere a configuração durante uma coleta.")
            self.persistencia.salvar_configuracao(configuracao)
        return configuracao

    @staticmethod
    def _texto(dados, nome, limite, obrigatorio=False):
        valor = str(dados.get(nome, "")).strip()
        if obrigatorio and not valor:
            raise ValueError(f"O campo {nome} é obrigatório.")
        if len(valor) > limite:
            raise ValueError(f"O campo {nome} excede {limite} caracteres.")
        return valor

    @staticmethod
    def _parametros(dados):
        analise = dados.get("parametros_analise", {})
        experimentais = dados.get("parametros_experimentais", {})
        if not isinstance(analise, dict) or not isinstance(experimentais, dict):
            raise ValueError("Os parâmetros experimentais e de análise devem ser objetos.")

        def numero(nome, padrao, minimo, maximo):
            try:
                valor = float(analise.get(nome, padrao))
            except (TypeError, ValueError, OverflowError) as erro:
                raise ValueError(f"Parâmetro de análise inválido: {nome}.") from erro
            if not minimo <= valor <= maximo:
                raise ValueError(f"Parâmetro de análise fora da faixa: {nome}.")
            return valor

        normalizados = {
            "banda_subida_inferior_pct": numero("banda_subida_inferior_pct", 10, 0, 49),
            "banda_subida_superior_pct": numero("banda_subida_superior_pct", 90, 51, 100),
            "banda_acomodacao_pct": numero("banda_acomodacao_pct", 2, 0.1, 50),
            "permanencia_acomodacao_s": numero("permanencia_acomodacao_s", 1, 0, 3600),
            "limiar_degrau": numero("limiar_degrau", 0, 0, 1e12),
        }
        try:
            json.dumps(experimentais, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as erro:
            raise ValueError("Parâmetros experimentais não são JSON válido.") from erro
        return {"analise": normalizados, "experimentais": experimentais}

    def iniciar(self, dados):
        if not isinstance(dados, dict):
            raise ValueError("Envie um objeto JSON.")
        cenario = str(dados.get("cenario", "")).upper().strip()
        if cenario not in CENARIOS:
            raise ValueError("Selecione um cenário experimental válido.")

        configuracao = normalizar_configuracao(
            self.persistencia.obter_configuracao(), exigir_completa=True
        )
        parametros = self._parametros(dados)
        instante = agora_utc()
        ensaio = {
            "id": str(uuid.uuid4()),
            "codigo": self._texto(dados, "codigo", 100, obrigatorio=True),
            "cenario": cenario,
            "operador": self._texto(dados, "operador", 100),
            "observacoes": self._texto(dados, "observacoes", 2000),
            "parametros": parametros,
            "configuracao": configuracao,
            "criado_em": instante,
            "inicio_utc": instante,
        }

        with self.lock:
            if self.coletor is not None and self.coletor.thread.is_alive():
                raise RuntimeError("Já existe um ensaio em coleta.")
            self.persistencia.criar_ensaio(ensaio)
            self.coletor = ColetorExperimento(
                ensaio["id"], configuracao, self.persistencia,
                self._ao_finalizar, leitor_factory=self.leitor_factory,
            )
            self.coletor.iniciar()
        return self.persistencia.obter_ensaio(ensaio["id"])

    def obter_ativo(self):
        with self.lock:
            coletor = self.coletor
            if coletor is None or coletor.thread is None or not coletor.thread.is_alive():
                return None
            ensaio = self.persistencia.obter_ensaio(coletor.ensaio_id)
            ensaio["tempo_decorrido_s"] = coletor.tempo_decorrido()
            ensaio["ultima_amostra"] = coletor.ultima_amostra
            return ensaio

    def finalizar(self, ensaio_id):
        with self.lock:
            if self.coletor is None or self.coletor.ensaio_id != ensaio_id:
                ensaio = self.persistencia.obter_ensaio(ensaio_id)
                if ensaio["status"] in {"CONCLUIDO", "CONCLUIDO_COM_RESSALVAS", "FALHOU", "INTERROMPIDO"}:
                    return ensaio
                raise RuntimeError("O ensaio informado não está em coleta.")
            ensaio = self.persistencia.obter_ensaio(ensaio_id)
            if ensaio["status"] in {"FINALIZANDO", "ANALISANDO"}:
                return ensaio
            self.persistencia.atualizar_estado(ensaio_id, "FINALIZANDO")
            self.coletor.solicitar_parada()
        return self.persistencia.obter_ensaio(ensaio_id)

    def marcar_evento(self, ensaio_id, descricao):
        descricao = str(descricao or "Evento manual").strip()
        if not descricao:
            descricao = "Evento manual"
        if len(descricao) > 500:
            raise ValueError("A descrição do evento deve ter até 500 caracteres.")
        with self.lock:
            if self.coletor is None or self.coletor.ensaio_id != ensaio_id:
                raise RuntimeError("O ensaio informado não está em coleta.")
            if self.persistencia.obter_ensaio(ensaio_id)["status"] != "EM_COLETA":
                raise RuntimeError("Eventos manuais só podem ser marcados durante a coleta.")
            tempo_s = self.coletor.tempo_decorrido()
            evento_id = self.persistencia.adicionar_evento(
                ensaio_id, "MANUAL", descricao, tempo_s
            )
        return {"id": evento_id, "descricao": descricao, "tempo_s": tempo_s}

    def _ao_finalizar(self, ensaio_id, erro_fatal):
        try:
            if erro_fatal is not None:
                self.persistencia.adicionar_evento(
                    ensaio_id, "ERRO", f"Falha fatal na coleta: {erro_fatal}"
                )
                self.persistencia.atualizar_estado(
                    ensaio_id, "FALHOU", erro=erro_fatal, finalizar=True
                )
                return

            self.persistencia.atualizar_estado(ensaio_id, "ANALISANDO")
            ensaio = self.persistencia.obter_ensaio(ensaio_id)
            amostras = self.persistencia.listar_amostras(ensaio_id)
            telemetria = self.persistencia.listar_telemetria(ensaio_id)
            recursos = self.persistencia.listar_recursos(ensaio_id)
            metricas = analisar_resposta(amostras, ensaio["parametros"]["analise"])
            metricas.extend(analisar_amostragem(amostras))
            metricas.extend(analisar_instrumentacao(
                telemetria, recursos, ensaio["parametros"]["experimentais"]
            ))
            self.persistencia.substituir_metricas(ensaio_id, metricas)
            resposta_invalidas = [
                m for m in metricas
                if m["nome"] in {"tempo_subida", "tempo_acomodacao", "sobre_elevacao", "erro_estacionario", "iae", "ise"}
                and not m["valida"]
            ]
            status = "CONCLUIDO_COM_RESSALVAS" if resposta_invalidas else "CONCLUIDO"
            motivo = "; ".join(m["motivo"] for m in resposta_invalidas[:3])
            self.persistencia.adicionar_evento(
                ensaio_id, "SISTEMA", "Coleta finalizada e análise executada."
            )
            self.persistencia.atualizar_estado(
                ensaio_id, status, erro=motivo, finalizar=True
            )
            ensaio = self.persistencia.obter_ensaio(ensaio_id)
            gerar_arquivos(self.pasta_dados, ensaio, amostras, telemetria, recursos)
        except Exception as erro:
            self.persistencia.atualizar_estado(
                ensaio_id, "CONCLUIDO_COM_RESSALVAS",
                erro=f"Dados preservados, mas a finalização falhou: {erro}", finalizar=True,
            )
        finally:
            with self.lock:
                if self.coletor is not None and self.coletor.ensaio_id == ensaio_id:
                    self.coletor = None

    def listar(self):
        return self.persistencia.listar_ensaios()

    def obter(self, ensaio_id):
        return self.persistencia.obter_ensaio(ensaio_id)

    def amostras(self, ensaio_id, limite=2000):
        dados = self.persistencia.listar_amostras(ensaio_id)
        if limite and len(dados) > limite:
            passo = max(1, len(dados) // (limite - 1))
            reduzidos = dados[::passo]
            if reduzidos[-1]["sequencia"] != dados[-1]["sequencia"]:
                reduzidos.append(dados[-1])
            return reduzidos
        return dados

    def telemetria(self, ensaio_id, limite=5000):
        dados = self.persistencia.listar_telemetria(ensaio_id)
        return dados[-limite:] if limite and len(dados) > limite else dados

    def recursos(self, ensaio_id, limite=5000):
        dados = self.persistencia.listar_recursos(ensaio_id)
        return dados[-limite:] if limite and len(dados) > limite else dados

    def arquivo(self, ensaio_id, nome):
        if nome == "pacote_csv":
            return self._gerar_pacote_csv(ensaio_id)

        permitidos = {
            "dados": "dados_brutos.csv", "metricas": "metricas.csv",
            "telemetria": "telemetria.csv", "recursos": "recursos.csv",
            "metadados": "metadados.json", "grafico": "grafico_resposta.svg",
        }
        if nome not in permitidos:
            raise KeyError("Arquivo inválido.")
        self.persistencia.obter_ensaio(ensaio_id)
        caminho = self.pasta_dados / ensaio_id / permitidos[nome]
        if not caminho.is_file():
            raise KeyError("Arquivo ainda não está disponível.")
        return caminho

    def _gerar_pacote_csv(self, ensaio_id):
        ensaio = self.persistencia.obter_ensaio(ensaio_id)
        pasta_ensaio = self.pasta_dados / ensaio_id
        arquivos = (
            "dados_brutos.csv", "metricas.csv", "telemetria.csv", "recursos.csv",
        )
        ausentes = [nome for nome in arquivos if not (pasta_ensaio / nome).is_file()]
        if ausentes:
            raise KeyError("Os CSVs deste ensaio ainda não estão disponíveis.")

        codigo = unicodedata.normalize("NFKD", ensaio.get("codigo") or "ensaio")
        codigo = codigo.encode("ascii", "ignore").decode("ascii")
        codigo = re.sub(r"[^A-Za-z0-9._-]+", "_", codigo).strip("._-") or "ensaio"
        caminho = pasta_ensaio / f"{codigo}_csvs.zip"
        temporario = caminho.with_suffix(".zip.tmp")
        try:
            with zipfile.ZipFile(temporario, "w", compression=zipfile.ZIP_DEFLATED) as pacote:
                for nome in arquivos:
                    pacote.write(pasta_ensaio / nome, arcname=f"{codigo}/{nome}")
            temporario.replace(caminho)
        finally:
            if temporario.exists():
                temporario.unlink()
        return caminho

    def comparar(self, ids):
        if not 1 <= len(ids) <= 3:
            raise ValueError("Selecione de um a três ensaios.")
        return [
            {"ensaio": self.obter(ensaio_id), "amostras": self.amostras(ensaio_id, 1500)}
            for ensaio_id in ids
        ]

    def comparacao_estatistica(self):
        completos = [
            self.obter(item["id"]) for item in self.listar()
            if item["status"] in {"CONCLUIDO", "CONCLUIDO_COM_RESSALVAS"}
        ]
        return comparar_grupos(completos)

    def encerrar(self):
        with self.lock:
            coletor = self.coletor
            if coletor is None:
                return
            coletor.solicitar_parada()
        terminou = coletor.aguardar(config.TEMPO_MAXIMO_PARADA_ENSAIO_S)
        if not terminou:
            self.persistencia.atualizar_estado(
                coletor.ensaio_id, "INTERROMPIDO",
                erro="Tempo limite ao encerrar o coletor.", finalizar=True,
            )

