import math
import statistics


def _metrica(nome, unidade="", valor=None, valida=False, motivo="", metodo=None):
    return {
        "nome": nome,
        "valor": valor,
        "unidade": unidade,
        "valida": valida,
        "motivo": motivo,
        "metodo": metodo or {},
    }


def _finito(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor)


def _cruzamento(pontos, alvo, direcao, inicio):
    anteriores = [p for p in pontos if p[0] >= inicio]
    for (t0, v0), (t1, v1) in zip(anteriores, anteriores[1:]):
        a = direcao * (v0 - alvo)
        b = direcao * (v1 - alvo)
        if a <= 0 <= b:
            if v1 == v0:
                return t1
            fracao = (alvo - v0) / (v1 - v0)
            return t0 + fracao * (t1 - t0)
    return None


def analisar_resposta(amostras, parametros=None):
    parametros = dict(parametros or {})
    banda_subida_inferior = float(parametros.get("banda_subida_inferior_pct", 10)) / 100
    banda_subida_superior = float(parametros.get("banda_subida_superior_pct", 90)) / 100
    banda_acomodacao = float(parametros.get("banda_acomodacao_pct", 2)) / 100
    permanencia = float(parametros.get("permanencia_acomodacao_s", 1))
    limiar_usuario = float(parametros.get("limiar_degrau", 0) or 0)

    metodo_base = {
        "banda_subida_pct": [banda_subida_inferior * 100, banda_subida_superior * 100],
        "banda_acomodacao_pct": banda_acomodacao * 100,
        "permanencia_acomodacao_s": permanencia,
        "integracao": "trapezoidal com timestamps reais",
    }

    intervalos = [a["intervalo_real_ms"] for a in amostras if _finito(a.get("intervalo_real_ms"))]
    qualidade = [a for a in amostras if a.get("qualidade") == "OK"]
    metricas = []
    if intervalos:
        metricas.extend([
            _metrica("intervalo_medio", "ms", statistics.fmean(intervalos), True, metodo={"grupo": "amostragem"}),
            _metrica("intervalo_desvio_padrao", "ms", statistics.pstdev(intervalos), True, metodo={"grupo": "amostragem"}),
            _metrica("intervalo_maximo", "ms", max(intervalos), True, metodo={"grupo": "amostragem"}),
        ])
    else:
        for nome in ("intervalo_medio", "intervalo_desvio_padrao", "intervalo_maximo"):
            metricas.append(_metrica(nome, "ms", motivo="Não há intervalos registrados.", metodo={"grupo": "amostragem"}))

    cobertura = len(qualidade) / len(amostras) * 100 if amostras else 0
    metricas.append(_metrica(
        "amostras_validas", "%", cobertura, bool(amostras),
        "" if amostras else "Não há amostras.", {"grupo": "amostragem"}
    ))

    nomes_resposta = (
        ("instante_degrau", "s"), ("tempo_subida", "s"),
        ("tempo_acomodacao", "s"), ("sobre_elevacao", "%"),
        ("tempo_pico", "s"), ("erro_estacionario", ""),
        ("erro_transitorio_maximo", ""), ("mae", ""), ("rmse", ""),
        ("iae", "unidade·s"), ("ise", "unidade²·s"),
        ("itae", "unidade·s²"), ("itse", "unidade²·s²"),
        ("desvio_pv_regime", ""), ("indice_oscilacao_regime", "%"),
    )

    validas = [
        a for a in amostras
        if _finito(a.get("tempo_s")) and _finito(a.get("sp")) and _finito(a.get("pv"))
    ]
    if len(validas) < 20:
        motivo = "São necessárias ao menos 20 amostras válidas de SP e PV."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas

    tempos = [a["tempo_s"] for a in validas]
    duracao = tempos[-1] - tempos[0]
    if duracao <= 0 or any(t1 <= t0 for t0, t1 in zip(tempos, tempos[1:])):
        motivo = "Os timestamps não formam uma janela temporal válida."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas
    cobertura_numerica = len(validas) / len(amostras)
    deltas = [t1 - t0 for t0, t1 in zip(tempos, tempos[1:])]
    mediana_delta = statistics.median(deltas)
    if cobertura_numerica < 0.8 or max(deltas) > max(1.0, mediana_delta * 5):
        motivo = "A cobertura temporal possui perdas ou lacunas excessivas para métricas de resposta."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas

    diferencas = [abs(validas[i]["sp"] - validas[i - 1]["sp"]) for i in range(1, len(validas))]
    if max(diferencas, default=0) <= max(limiar_usuario, 1e-9):
        motivo = "Não foi detectado um degrau de SP acima do limiar configurado."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas
    indice = max(range(1, len(validas)), key=lambda i: diferencas[i - 1])
    pre = validas[:indice]
    pos = validas[indice:]
    if len(pre) < 5 or len(pos) < 10:
        motivo = "Não há dados suficientes antes e depois da possível mudança de SP."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas

    janela_pre = pre[-max(5, min(len(pre), len(validas) // 10)):]
    janela_pos = pos[-max(5, min(len(pos), len(validas) // 10)):]
    sp_inicial = statistics.median(a["sp"] for a in janela_pre)
    sp_final = statistics.median(a["sp"] for a in janela_pos)
    amplitude = sp_final - sp_inicial
    ruido_sp = statistics.pstdev(a["sp"] for a in janela_pre) if len(janela_pre) > 1 else 0
    limiar = max(limiar_usuario, ruido_sp * 6, 1e-9)
    if abs(amplitude) <= limiar:
        motivo = "Não foi detectado um degrau de SP acima do ruído/limiar configurado."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas

    mudancas_relevantes = sum(1 for valor in diferencas if valor > max(abs(amplitude) * 0.25, limiar))
    if mudancas_relevantes > 1:
        motivo = "Foram detectadas múltiplas mudanças relevantes de SP."
        metricas.extend(_metrica(nome, unidade, motivo=motivo, metodo=metodo_base) for nome, unidade in nomes_resposta)
        return metricas

    t_degrau = validas[indice]["tempo_s"]
    direcao = 1 if amplitude > 0 else -1
    pv_inicial = statistics.median(a["pv"] for a in janela_pre)
    pontos_pv = [(a["tempo_s"], a["pv"]) for a in validas]
    alvo_10 = pv_inicial + banda_subida_inferior * (sp_final - pv_inicial)
    alvo_90 = pv_inicial + banda_subida_superior * (sp_final - pv_inicial)
    t10 = _cruzamento(pontos_pv, alvo_10, direcao, t_degrau)
    t90 = _cruzamento(pontos_pv, alvo_90, direcao, t_degrau)

    metodo = dict(metodo_base, sp_inicial=sp_inicial, sp_final=sp_final, amplitude=amplitude)
    metricas.append(_metrica("instante_degrau", "s", t_degrau, True, metodo=metodo))
    if t10 is not None and t90 is not None and t90 >= t10:
        metricas.append(_metrica("tempo_subida", "s", t90 - t10, True, metodo=metodo))
    else:
        metricas.append(_metrica("tempo_subida", "s", motivo="A PV não cruzou validamente os limiares de subida.", metodo=metodo))

    banda = abs(amplitude) * banda_acomodacao
    posteriores = [(t, v) for t, v in pontos_pv if t >= t_degrau]
    t_acomodacao = None
    for i, (tempo, _) in enumerate(posteriores):
        if posteriores[-1][0] - tempo < permanencia:
            break
        if all(abs(valor - sp_final) <= banda for _, valor in posteriores[i:]):
            t_acomodacao = tempo
            break
    if t_acomodacao is None:
        metricas.append(_metrica("tempo_acomodacao", "s", motivo="A PV não permaneceu na banda até o final do ensaio.", metodo=metodo))
    else:
        metricas.append(_metrica("tempo_acomodacao", "s", t_acomodacao - t_degrau, True, metodo=metodo))

    pico_direcional = max(direcao * (valor - sp_final) for _, valor in posteriores)
    sobre_elevacao = max(0.0, pico_direcional) / abs(amplitude) * 100
    metricas.append(_metrica("sobre_elevacao", "%", sobre_elevacao, True, metodo=metodo))
    tempo_pico, _ = max(posteriores, key=lambda p: direcao * (p[1] - sp_final))
    metricas.append(_metrica("tempo_pico", "s", tempo_pico - t_degrau, True, metodo=metodo))

    janela_tail = posteriores[-max(5, len(posteriores) // 10):]
    erros_tail = [sp_final - valor for _, valor in janela_tail]
    dispersao_tail = statistics.pstdev(valor for _, valor in janela_tail) if len(janela_tail) > 1 else 0
    if t_acomodacao is not None or dispersao_tail <= abs(amplitude) * 0.05:
        metricas.append(_metrica("erro_estacionario", "", statistics.fmean(erros_tail), True, metodo=metodo))
    else:
        metricas.append(_metrica("erro_estacionario", "", motivo="A janela final não está estável.", metodo=metodo))
    metricas.append(_metrica("desvio_pv_regime", "", dispersao_tail, True, metodo=metodo))
    indice_oscilacao = dispersao_tail / abs(amplitude) * 100
    metricas.append(_metrica("indice_oscilacao_regime", "%", indice_oscilacao, True, metodo=metodo))

    pontos_erro = [(a["tempo_s"], a["sp"] - a["pv"]) for a in validas if a["tempo_s"] >= t_degrau]
    erros = [e for _, e in pontos_erro]
    metricas.append(_metrica("erro_transitorio_maximo", "", max(map(abs, erros)), True, metodo=metodo))
    metricas.append(_metrica("mae", "", statistics.fmean(map(abs, erros)), True, metodo=metodo))
    metricas.append(_metrica("rmse", "", math.sqrt(statistics.fmean(e * e for e in erros)), True, metodo=metodo))

    iae = ise = itae = itse = 0.0
    for (t0, e0), (t1, e1) in zip(pontos_erro, pontos_erro[1:]):
        dt = t1 - t0
        if dt <= 0:
            continue
        tau0, tau1 = t0 - t_degrau, t1 - t_degrau
        iae += (abs(e0) + abs(e1)) * 0.5 * dt
        ise += (e0 * e0 + e1 * e1) * 0.5 * dt
        itae += (tau0 * abs(e0) + tau1 * abs(e1)) * 0.5 * dt
        itse += (tau0 * e0 * e0 + tau1 * e1 * e1) * 0.5 * dt
    cobertura_resposta = len(pontos_erro) / len(pos)
    if len(pontos_erro) >= 2 and cobertura_resposta >= 0.8:
        metodo_integral = dict(metodo, inicio_s=t_degrau, fim_s=pontos_erro[-1][0], cobertura=cobertura_resposta)
        metricas.append(_metrica("iae", "unidade·s", iae, True, metodo=metodo_integral))
        metricas.append(_metrica("ise", "unidade²·s", ise, True, metodo=metodo_integral))
        metricas.append(_metrica("itae", "unidade·s²", itae, True, metodo=metodo_integral))
        metricas.append(_metrica("itse", "unidade²·s²", itse, True, metodo=metodo_integral))
    else:
        motivo = "Cobertura insuficiente para integrar o erro com segurança."
        metricas.append(_metrica("iae", "unidade·s", motivo=motivo, metodo=metodo))
        metricas.append(_metrica("ise", "unidade²·s", motivo=motivo, metodo=metodo))
        metricas.append(_metrica("itae", "unidade·s²", motivo=motivo, metodo=metodo))
        metricas.append(_metrica("itse", "unidade²·s²", motivo=motivo, metodo=metodo))

    return metricas

