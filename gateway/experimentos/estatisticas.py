"""Estatísticas experimentais com validação explícita de aplicabilidade."""

import math
import statistics

from .metricas import _finito, _metrica


def percentil(valores, percentual):
    ordenados = sorted(valores)
    if not ordenados:
        return None
    if len(ordenados) == 1:
        return ordenados[0]
    posicao = (len(ordenados) - 1) * percentual / 100
    inferior = math.floor(posicao)
    superior = math.ceil(posicao)
    if inferior == superior:
        return ordenados[inferior]
    fracao = posicao - inferior
    return ordenados[inferior] * (1 - fracao) + ordenados[superior] * fracao


def _t_95(n):
    tabela = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571,
              7: 2.447, 8: 2.365, 9: 2.306, 10: 2.262, 15: 2.145,
              20: 2.093, 25: 2.064, 30: 2.045}
    if n >= 30:
        return 1.96
    return tabela[min(tabela, key=lambda k: abs(k - n))]


def resumo_serie(prefixo, valores, unidade, grupo, minimo=2):
    valores = [float(v) for v in valores if _finito(v)]
    metodo = {"grupo": grupo, "n": len(valores), "percentil": "interpolação linear"}
    nomes = ("media", "desvio_padrao", "iqr", "p90", "p95", "p99", "ic95_inferior", "ic95_superior")
    if len(valores) < minimo:
        motivo = f"São necessárias ao menos {minimo} observações válidas; há {len(valores)}."
        return [_metrica(f"{prefixo}_{nome}", unidade, motivo=motivo, metodo=metodo) for nome in nomes]
    media = statistics.fmean(valores)
    desvio = statistics.stdev(valores) if len(valores) > 1 else 0.0
    iqr = percentil(valores, 75) - percentil(valores, 25)
    margem = _t_95(len(valores)) * desvio / math.sqrt(len(valores))
    resultados = {
        "media": media, "desvio_padrao": desvio, "iqr": iqr,
        "p90": percentil(valores, 90), "p95": percentil(valores, 95),
        "p99": percentil(valores, 99), "ic95_inferior": media - margem,
        "ic95_superior": media + margem,
    }
    return [_metrica(f"{prefixo}_{nome}", unidade, valor, True, metodo=metodo)
            for nome, valor in resultados.items()]


def _sequencias(eventos):
    por_boot = {}
    for evento in eventos:
        seq = evento.get("sequencia_esp")
        if not isinstance(seq, int):
            continue
        chave = (evento.get("protocolo", ""), evento.get("boot_id_esp", "desconhecido"))
        por_boot.setdefault(chave, []).append(seq)
    recebidas = duplicadas = fora_ordem = perdas = 0
    for valores in por_boot.values():
        vistos = set()
        maior = None
        for seq in valores:
            recebidas += 1
            if seq in vistos:
                duplicadas += 1
            elif maior is not None and seq < maior:
                fora_ordem += 1
            vistos.add(seq)
            maior = seq if maior is None else max(maior, seq)
        if vistos:
            perdas += max(0, max(vistos) - min(vistos) + 1 - len(vistos))
    return recebidas, perdas, duplicadas, fora_ordem


def _contagem(nome, valor, grupo="confiabilidade", motivo=""):
    return _metrica(nome, "contagem", float(valor), True, motivo=motivo, metodo={"grupo": grupo})


def analisar_instrumentacao(eventos, recursos, parametros_experimentais=None):
    parametros = parametros_experimentais or {}
    metricas = []
    por_tipo = {}
    for evento in eventos:
        por_tipo.setdefault(evento.get("tipo"), []).append(evento)

    series = (
        ("latencia_decodificacao_mqtt", "mqtt_decodificado", "duracao_ms"),
        ("latencia_fila_gateway", "gateway_fila_saida", "fila_ms"),
        ("latencia_processamento_gateway", "gateway_processado", "duracao_ms"),
        ("latencia_chamada_snap7", "snap7_escrita_fim", "duracao_ms"),
        ("latencia_recepcao_opcua", "opcua_notificacao", "duracao_callback_ms"),
        ("sobrecarga_instrumentacao_callback", None, "sobrecarga_callback_ns"),
    )
    for prefixo, tipo, campo in series:
        fonte = eventos if tipo is None else por_tipo.get(tipo, [])
        valores = [e.get(campo) for e in fonte]
        if campo.endswith("_ns"):
            valores = [v / 1e6 for v in valores if _finito(v)]
        metricas.extend(resumo_serie(prefixo, valores, "ms", "latência e jitter"))

    envios_esp = [e.get("duracao_envio_anterior_us_esp") / 1000 for e in por_tipo.get("mensagem_recebida", [])
                  if _finito(e.get("duracao_envio_anterior_us_esp")) and e.get("duracao_envio_anterior_us_esp") >= 0]
    metricas.extend(resumo_serie("latencia_envio_local_esp", envios_esp, "ms", "latência e jitter"))

    chegadas = {e.get("correlacao"): e for e in por_tipo.get("mensagem_recebida", []) if e.get("correlacao")}
    recepcao_ate_snap7 = []
    for fim in por_tipo.get("snap7_escrita_fim", []):
        inicio = chegadas.get(fim.get("correlacao"))
        if inicio and fim.get("monotonic_ns", 0) >= inicio.get("monotonic_ns", 0):
            recepcao_ate_snap7.append((fim["monotonic_ns"] - inicio["monotonic_ns"]) / 1e6)
    metricas.extend(resumo_serie(
        "latencia_gateway_recepcao_ate_retorno_snap7", recepcao_ate_snap7, "ms", "latência ponta a ponta local"
    ))

    recebidos = por_tipo.get("mensagem_recebida", [])
    total, perdas, duplicadas, fora_ordem = _sequencias(recebidos)
    metricas.extend([
        _contagem("mensagens_recebidas_gateway", total, "perda de mensagens"),
        _contagem("mensagens_perdidas_por_sequencia", perdas, "perda de mensagens",
                  "Calculada apenas entre a menor e a maior sequência observadas de cada inicialização."),
        _contagem("mensagens_duplicadas", duplicadas, "perda de mensagens"),
        _contagem("mensagens_fora_de_ordem", fora_ordem, "perda de mensagens"),
        _contagem("mensagens_descartadas_fila_gateway", len(por_tipo.get("gateway_descartado", [])), "perda de mensagens"),
        _contagem("falhas_entrega_clp", sum(not bool(e.get("sucesso")) for e in por_tipo.get("snap7_escrita_fim", [])), "perda de mensagens"),
    ])
    boots_esp = {e.get("boot_id_esp") for e in recebidos if e.get("boot_id_esp")}
    metricas.append(_contagem("reinicializacoes_esp_detectadas", max(0, len(boots_esp) - 1), "operação prolongada"))
    firmware = [e for e in recebidos if isinstance(e.get("contadores_esp"), dict)]
    for chave, nome in (("envios_tentados", "mensagens_enviadas_esp"),
                        ("envios_sucesso_local", "envios_aceitos_localmente_esp"),
                        ("envios_falha_local", "falhas_envio_local_esp"),
                        ("falhas_sensor", "falhas_sensor_esp"),
                        ("reconexoes_wifi", "reconexoes_wifi_esp"),
                        ("reconexoes_protocolo", "reconexoes_protocolo_esp")):
        valores = [e["contadores_esp"].get(chave) for e in firmware if _finito(e["contadores_esp"].get(chave))]
        if valores:
            metricas.append(_contagem(nome, max(valores), "firmware ESP32"))
        else:
            metricas.append(_metrica(nome, "contagem", motivo="O firmware não forneceu este contador.", metodo={"grupo": "firmware ESP32"}))

    desconexoes = [e for e in eventos if e.get("tipo") in {"mqtt_desconectado", "opcua_desconectado"}]
    reconexoes = [e for e in eventos if e.get("tipo") in {"mqtt_conectado", "opcua_conectado"}]
    timeouts = [e for e in eventos if e.get("timeout")]
    falhas = [e for e in eventos if e.get("tipo", "").endswith("_falha")]
    metricas.extend([
        _contagem("desconexoes", len(desconexoes)), _contagem("reconexoes", len(reconexoes)),
        _contagem("timeouts", len(timeouts)), _contagem("falhas_comunicacao", len(falhas)),
    ])
    recuperacoes = []
    for desconexao in desconexoes:
        protocolo = desconexao.get("protocolo")
        posterior = next((e for e in reconexoes if e.get("protocolo") == protocolo and
                          e.get("monotonic_ns", 0) > desconexao.get("monotonic_ns", 0)), None)
        if posterior:
            recuperacoes.append((posterior["monotonic_ns"] - desconexao["monotonic_ns"]) / 1e6)
    metricas.extend(resumo_serie("tempo_recuperacao", recuperacoes, "ms", "confiabilidade", minimo=1))

    todos_tempos = [e.get("monotonic_ns") for e in eventos if isinstance(e.get("monotonic_ns"), int)]
    fim_janela = max(todos_tempos) if todos_tempos else None
    for protocolo in ("MQTT", "OPCUA"):
        estado = next((e for e in eventos if e.get("tipo") == "estado_inicial" and e.get("protocolo") == protocolo), None)
        if estado is None or fim_janela is None or fim_janela <= estado["monotonic_ns"]:
            metricas.append(_metrica(f"disponibilidade_{protocolo.lower()}", "%", motivo="Estado inicial ou janela de observação indisponível.", metodo={"grupo": "confiabilidade"}))
            continue
        atual = bool(estado.get("conectado")); ultimo = estado["monotonic_ns"]; conectado_ns = 0
        mudancas = sorted([
            e for e in eventos if e.get("protocolo") == protocolo and
            e.get("tipo") in {f"{protocolo.lower()}_conectado", f"{protocolo.lower()}_desconectado"} and
            e["monotonic_ns"] >= ultimo
        ], key=lambda e: e["monotonic_ns"])
        for evento in mudancas:
            if atual: conectado_ns += evento["monotonic_ns"] - ultimo
            atual = evento["tipo"].endswith("_conectado"); ultimo = evento["monotonic_ns"]
        if atual: conectado_ns += fim_janela - ultimo
        disponibilidade = conectado_ns / (fim_janela - estado["monotonic_ns"]) * 100
        metricas.append(_metrica(f"disponibilidade_{protocolo.lower()}", "%", disponibilidade, True, metodo={"grupo": "confiabilidade", "base": "eventos monotônicos de conexão"}))

    # Latência entre ESP e gateway só é válida com confirmação explícita e epoch sincronizado.
    sincronizados = parametros.get("relogios_sincronizados_confirmados") is True
    ponta_a_ponta = []
    if sincronizados:
        for evento in recebidos:
            epoch_us = evento.get("timestamp_epoch_us_esp")
            if _finito(epoch_us) and evento.get("relogio_esp_sincronizado") is True:
                atraso = evento["timestamp_unix_ns"] / 1e6 - epoch_us / 1000
                if 0 <= atraso <= 60000:
                    ponta_a_ponta.append(atraso)
    if sincronizados:
        metricas.extend(resumo_serie("latencia_esp_gateway", ponta_a_ponta, "ms", "latência ponta a ponta"))
    else:
        motivo = "Relógios não foram declarados sincronizados; a diferença entre dispositivos não foi calculada."
        for sufixo in ("media", "desvio_padrao", "iqr", "p90", "p95", "p99", "ic95_inferior", "ic95_superior"):
            metricas.append(_metrica(f"latencia_esp_gateway_{sufixo}", "ms", motivo=motivo, metodo={"grupo": "latência ponta a ponta"}))

    campos_recursos = (
        ("cpu_processo", "cpu_processo_pct", "%"), ("cpu_sistema", "cpu_sistema_pct", "%"),
        ("ram_processo", "rss_mb", "MB"), ("memoria_sistema", "memoria_sistema_pct", "%"),
        ("temperatura", "temperatura_c", "°C"),
        ("sobrecarga_amostragem_recursos", "duracao_instrumentacao_ms", "ms"),
    )
    for prefixo, campo, unidade in campos_recursos:
        metricas.extend(resumo_serie(prefixo, [r.get(campo) for r in recursos], unidade, "recursos computacionais"))
    for prefixo, campo, unidade in (("rssi_esp", "rssi_dbm_esp", "dBm"),
                                    ("heap_livre_esp", "heap_livre_bytes_esp", "bytes"),
                                    ("heap_minimo_esp", "heap_minimo_bytes_esp", "bytes")):
        metricas.extend(resumo_serie(prefixo, [e.get(campo) for e in recebidos], unidade, "recursos ESP32"))
    boot_ids = {r.get("boot_id") for r in recursos if r.get("boot_id")}
    metricas.append(_contagem("reinicializacoes_tv_box_detectadas", max(0, len(boot_ids) - 1), "operação prolongada"))
    uptime = [r.get("uptime_sistema_s") for r in recursos if _finito(r.get("uptime_sistema_s"))]
    if uptime:
        metricas.append(_metrica("uptime_tv_box_final", "s", uptime[-1], True, metodo={"grupo": "operação prolongada"}))
    else:
        metricas.append(_metrica("uptime_tv_box_final", "s", motivo="Uptime não disponível neste sistema.", metodo={"grupo": "operação prolongada"}))

    duracao = recursos[-1]["tempo_s"] - recursos[0]["tempo_s"] if len(recursos) >= 2 else 0
    for nome, campo, unidade in (("degradacao_latencia_snap7", None, "ms/h"),
                                 ("crescimento_ram", "rss_mb", "MB/h")):
        if duracao < 60:
            metricas.append(_metrica(nome, unidade, motivo="Ensaio inferior a 60 s; tendência prolongada não é confiável.", metodo={"grupo": "operação prolongada"}))
            continue
        if campo:
            pontos = [(r["tempo_s"], r.get(campo)) for r in recursos if _finito(r.get(campo))]
        else:
            pontos = [(e["tempo_s"], e.get("duracao_ms")) for e in por_tipo.get("snap7_escrita_fim", []) if _finito(e.get("duracao_ms"))]
        if len(pontos) < 10:
            metricas.append(_metrica(nome, unidade, motivo="Menos de 10 pontos para estimar tendência.", metodo={"grupo": "operação prolongada"}))
            continue
        xm = statistics.fmean(p[0] for p in pontos); ym = statistics.fmean(p[1] for p in pontos)
        denominador = sum((x - xm) ** 2 for x, _ in pontos)
        inclinacao = sum((x - xm) * (y - ym) for x, y in pontos) / denominador if denominador else 0
        metricas.append(_metrica(nome, unidade, inclinacao * 3600, True, metodo={"grupo": "operação prolongada", "regressao": "linear", "n": len(pontos)}))
    return metricas


def analisar_amostragem(amostras):
    metricas = []
    metricas.extend(resumo_serie(
        "jitter_intervalo_amostragem",
        [a.get("intervalo_real_ms") for a in amostras], "ms", "amostragem Snap7"
    ))
    metricas.extend(resumo_serie(
        "latencia_leitura_snap7_experimental",
        [a.get("duracao_leitura_ms") for a in amostras], "ms", "amostragem Snap7"
    ))
    metricas.extend(resumo_serie(
        "atraso_agendamento_coletor",
        [a.get("atraso_ms") for a in amostras], "ms", "amostragem Snap7"
    ))
    falhas = sum(a.get("qualidade") == "ERRO" for a in amostras)
    parciais = sum(a.get("qualidade") == "PARCIAL" for a in amostras)
    metricas.extend([
        _contagem("falhas_leitura_snap7_experimental", falhas, "amostragem Snap7"),
        _contagem("leituras_parciais_experimentais", parciais, "amostragem Snap7"),
    ])
    return metricas


def comparar_grupos(ensaios):
    """Agrega réplicas por cenário; não fabrica IC com uma única réplica."""
    grupos = {}
    for ensaio in ensaios:
        validas = {m["nome"]: m["valor"] for m in ensaio.get("metricas", []) if m.get("valida") and _finito(m.get("valor"))}
        grupos.setdefault(ensaio["cenario"], []).append(validas)
    resultado = {}
    for cenario, replicas in grupos.items():
        nomes = set.intersection(*(set(r) for r in replicas)) if replicas else set()
        resultado[cenario] = {nome: resumo_serie(nome, [r[nome] for r in replicas], "", "comparação entre réplicas")
                              for nome in sorted(nomes)}
    return resultado
