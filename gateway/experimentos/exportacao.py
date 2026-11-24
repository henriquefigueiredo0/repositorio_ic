import csv
import html
import json
import math
import os

from pathlib import Path


COLUNAS_CSV = (
    "sequencia", "timestamp_utc", "monotonic_ns", "tempo_s",
    "intervalo_real_ms", "atraso_ms", "duracao_leitura_ms",
    "sp", "pv", "mv", "sensor_original", "sensor_ultrassonico",
    "qualidade", "erros",
)


def _escrever_atomico(caminho, escritor):
    caminho = Path(caminho)
    temporario = caminho.with_name(caminho.name + ".tmp")
    with temporario.open("w", encoding="utf-8", newline="") as arquivo:
        escritor(arquivo)
        arquivo.flush()
        os.fsync(arquivo.fileno())
    temporario.replace(caminho)


def _pontos_svg(amostras, campo, x, y):
    segmentos = []
    atual = []
    for amostra in amostras:
        valor = amostra.get(campo)
        tempo = amostra.get("tempo_s")
        if not isinstance(valor, (int, float)) or not math.isfinite(valor):
            if atual:
                segmentos.append(" ".join(atual))
                atual = []
            continue
        atual.append(f"{x(tempo):.2f},{y(valor):.2f}")
    if atual:
        segmentos.append(" ".join(atual))
    return segmentos


def gerar_svg(amostras):
    largura, altura = 1200, 720
    margem = 70
    painel_altura = 250
    tempos = [a["tempo_s"] for a in amostras if isinstance(a.get("tempo_s"), (int, float))]
    if not tempos:
        return "<svg xmlns='http://www.w3.org/2000/svg' width='1200' height='720'><text x='40' y='60'>Sem dados válidos</text></svg>"
    t0, t1 = min(tempos), max(tempos)
    if t1 == t0:
        t1 = t0 + 1

    cores = {
        "sp": "#7c3aed", "pv": "#225dc7", "sensor_original": "#16a36b",
        "sensor_ultrassonico": "#e97816", "mv": "#b42328",
    }

    def painel(campos, topo, titulo):
        valores = [
            a[campo] for a in amostras for campo in campos
            if isinstance(a.get(campo), (int, float)) and math.isfinite(a[campo])
        ]
        if not valores:
            return f"<text x='{margem}' y='{topo + 40}'>{html.escape(titulo)}: sem dados</text>"
        minimo, maximo = min(valores), max(valores)
        if maximo == minimo:
            folga = max(1.0, abs(maximo) * 0.05)
            minimo -= folga
            maximo += folga
        else:
            folga = (maximo - minimo) * 0.08
            minimo -= folga
            maximo += folga

        x = lambda tempo: margem + (tempo - t0) / (t1 - t0) * (largura - 2 * margem)
        y = lambda valor: topo + painel_altura - (valor - minimo) / (maximo - minimo) * painel_altura
        partes = [
            f"<text x='{margem}' y='{topo - 12}' font-weight='bold'>{html.escape(titulo)}</text>",
            f"<rect x='{margem}' y='{topo}' width='{largura - 2*margem}' height='{painel_altura}' fill='white' stroke='#cdd5e1'/>",
            f"<text x='8' y='{topo + 12}' font-size='12'>{maximo:.4g}</text>",
            f"<text x='8' y='{topo + painel_altura}' font-size='12'>{minimo:.4g}</text>",
        ]
        legenda_x = margem
        for campo in campos:
            for pontos in _pontos_svg(amostras, campo, x, y):
                partes.append(
                    f"<polyline points='{pontos}' fill='none' stroke='{cores[campo]}' stroke-width='2'/>"
                )
            partes.append(
                f"<text x='{legenda_x}' y='{topo + painel_altura + 24}' fill='{cores[campo]}' font-size='13'>{html.escape(campo)}</text>"
            )
            legenda_x += 145
        return "".join(partes)

    return "".join([
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{largura}' height='{altura}' viewBox='0 0 {largura} {altura}'>",
        "<rect width='100%' height='100%' fill='#f8fafc'/>",
        "<text x='70' y='32' font-family='Arial' font-size='20' font-weight='bold'>Resposta experimental</text>",
        f"<g font-family='Arial' fill='#243247'>{painel(('sp', 'pv', 'sensor_original', 'sensor_ultrassonico'), 70, 'SP, PV e sensores')}",
        painel(("mv",), 430, "Saída do controlador (MV)"),
        f"<text x='{largura/2 - 50}' y='705' font-size='13'>Tempo (s)</text></g></svg>",
    ])


def _csv_dinamico(caminho, linhas):
    linhas = list(linhas)
    colunas = []
    for linha in linhas:
        for chave in linha:
            if chave not in colunas:
                colunas.append(chave)
    def escrever(arquivo):
        if not colunas:
            arquivo.write("sem_dados\n")
            return
        escritor = csv.DictWriter(arquivo, fieldnames=colunas, extrasaction="ignore")
        escritor.writeheader()
        for linha in linhas:
            convertido = {
                chave: json.dumps(valor, ensure_ascii=False, allow_nan=False)
                if isinstance(valor, (dict, list)) else valor
                for chave, valor in linha.items()
            }
            escritor.writerow(convertido)
    _escrever_atomico(caminho, escrever)


def gerar_arquivos(pasta_raiz, ensaio, amostras, telemetria=None, recursos=None):
    pasta = Path(pasta_raiz) / ensaio["id"]
    pasta.mkdir(parents=True, exist_ok=True)

    caminho_dados = pasta / "dados_brutos.csv"
    def dados_csv(arquivo):
        escritor = csv.DictWriter(arquivo, fieldnames=COLUNAS_CSV, extrasaction="ignore")
        escritor.writeheader()
        for amostra in amostras:
            linha = dict(amostra)
            linha["erros"] = json.dumps(linha.get("erros", {}), ensure_ascii=False)
            escritor.writerow(linha)
    _escrever_atomico(caminho_dados, dados_csv)

    caminho_metricas = pasta / "metricas.csv"
    def metricas_csv(arquivo):
        colunas = ("nome", "valor", "unidade", "valida", "motivo", "metodo")
        escritor = csv.DictWriter(arquivo, fieldnames=colunas)
        escritor.writeheader()
        for metrica in ensaio.get("metricas", []):
            linha = dict(metrica)
            linha["metodo"] = json.dumps(linha.get("metodo", {}), ensure_ascii=False)
            escritor.writerow({chave: linha.get(chave) for chave in colunas})
    _escrever_atomico(caminho_metricas, metricas_csv)

    caminho_metadados = pasta / "metadados.json"
    _escrever_atomico(
        caminho_metadados,
        lambda arquivo: json.dump(ensaio, arquivo, ensure_ascii=False, indent=2, allow_nan=False),
    )

    caminho_grafico = pasta / "grafico_resposta.svg"
    _escrever_atomico(caminho_grafico, lambda arquivo: arquivo.write(gerar_svg(amostras)))

    caminho_telemetria = pasta / "telemetria.csv"
    caminho_recursos = pasta / "recursos.csv"
    _csv_dinamico(caminho_telemetria, telemetria or [])
    _csv_dinamico(caminho_recursos, recursos or [])

    return {
        "dados": caminho_dados,
        "metricas": caminho_metricas,
        "metadados": caminho_metadados,
        "grafico": caminho_grafico,
        "telemetria": caminho_telemetria,
        "recursos": caminho_recursos,
    }

