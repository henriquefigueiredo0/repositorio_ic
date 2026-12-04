const ROTULOS_CENARIOS = {
    SENSOR_ORIGINAL: "Sensor original",
    ULTRASSONICO_MQTT: "Ultrassônico / MQTT",
    ULTRASSONICO_OPCUA: "Ultrassônico / OPC UA"
};
const CORES_COMPARACAO = ["#225dc7", "#e97816", "#16a36b"];

function celulaResultado(linha, texto, classe = "") {
    const td = document.createElement("td");
    td.textContent = texto ?? "—";
    if (classe) td.className = classe;
    linha.appendChild(td);
    return td;
}

function duracaoEnsaio(ensaio) {
    if (!ensaio.inicio_utc || !ensaio.fim_utc) return "—";
    return `${Math.max(0, (new Date(ensaio.fim_utc) - new Date(ensaio.inicio_utc)) / 1000).toFixed(2)} s`;
}

async function carregarResultados() {
    const corpo = document.getElementById("corpo-resultados");
    try {
        const ensaios = await apiEnsaios("/api/ensaios");
        corpo.replaceChildren();
        document.getElementById("contador-ensaios").textContent = `${ensaios.length} ${ensaios.length === 1 ? "ensaio" : "ensaios"}`;
        if (!ensaios.length) {
            const tr = document.createElement("tr");
            const td = celulaResultado(tr, "Nenhum ensaio realizado.", "tabela-vazia"); td.colSpan = 8; corpo.appendChild(tr); return;
        }
        ensaios.forEach(ensaio => {
            const tr = document.createElement("tr");
            const tdSelecao = document.createElement("td");
            const selecao = document.createElement("input");
            selecao.type = "checkbox"; selecao.className = "selecao-comparacao"; selecao.value = ensaio.id;
            selecao.disabled = !["CONCLUIDO", "CONCLUIDO_COM_RESSALVAS"].includes(ensaio.status);
            tdSelecao.appendChild(selecao); tr.appendChild(tdSelecao);
            celulaResultado(tr, ensaio.codigo);
            celulaResultado(tr, ROTULOS_CENARIOS[ensaio.cenario] || ensaio.cenario);
            celulaResultado(tr, new Date(ensaio.inicio_utc).toLocaleString("pt-BR"));
            celulaResultado(tr, duracaoEnsaio(ensaio));
            celulaResultado(tr, ensaio.total_amostras);
            celulaResultado(tr, ensaio.status, ensaio.status.includes("RESSALVAS") || ensaio.status === "FALHOU" ? "metrica-invalida" : "metrica-valida");
            const tdAcao = document.createElement("td");
            const botao = document.createElement("button");
            botao.type = "button"; botao.className = "botao pequeno secundario"; botao.textContent = "Visualizar";
            botao.addEventListener("click", () => mostrarResultado(ensaio.id));
            tdAcao.appendChild(botao); tr.appendChild(tdAcao); corpo.appendChild(tr);
        });
    } catch (erro) {
        corpo.replaceChildren();
        const tr = document.createElement("tr"); const td = celulaResultado(tr, erro.message, "tabela-vazia"); td.colSpan = 8; corpo.appendChild(tr);
    }
}

function serie(amostras, campo, nome, cor, deslocamento = 0) {
    return {
        nome, cor,
        pontos: amostras.map(a => ({ x: a.tempo_s - deslocamento, y: a[campo] }))
    };
}

function formatarMetrica(metrica) {
    if (!metrica.valida || !Number.isFinite(metrica.valor)) return "—";
    return `${Number(metrica.valor).toPrecision(6)}${metrica.unidade ? ` ${metrica.unidade}` : ""}`;
}

function adicionarLink(recipiente, id, nome, texto) {
    const link = document.createElement("a");
    link.href = `/api/ensaios/${id}/arquivos/${nome}`; link.className = "link-arquivo"; link.textContent = texto;
    link.target = nome === "grafico" ? "_blank" : "_self";
    recipiente.appendChild(link);
}

async function mostrarResultado(id) {
    try {
        const [ensaio, amostras, telemetria, recursos] = await Promise.all([
            apiEnsaios(`/api/ensaios/${id}`), apiEnsaios(`/api/ensaios/${id}/amostras?limite=3000`),
            apiEnsaios(`/api/ensaios/${id}/telemetria`), apiEnsaios(`/api/ensaios/${id}/recursos`)
        ]);
        const painel = document.getElementById("detalhe-resultado"); painel.classList.remove("oculto");
        document.getElementById("titulo-resultado").textContent = `${ensaio.codigo} — ${ROTULOS_CENARIOS[ensaio.cenario] || ensaio.cenario}`;
        const links = document.getElementById("links-resultado"); links.replaceChildren();
        if (["CONCLUIDO", "CONCLUIDO_COM_RESSALVAS"].includes(ensaio.status)) {
            adicionarLink(links, id, "pacote_csv", "Baixar todos os CSVs (.zip)");
            adicionarLink(links, id, "dados", "CSV bruto"); adicionarLink(links, id, "metricas", "CSV métricas");
            adicionarLink(links, id, "telemetria", "CSV telemetria"); adicionarLink(links, id, "recursos", "CSV recursos");
            adicionarLink(links, id, "metadados", "Metadados"); adicionarLink(links, id, "grafico", "SVG");
        }

        desenharGrafico(document.getElementById("grafico-resposta"), [
            serie(amostras, "sp", "SP", "#7c3aed"), serie(amostras, "pv", "PV", "#225dc7"),
            serie(amostras, "sensor_original", "Sensor original", "#16a36b"),
            serie(amostras, "sensor_ultrassonico", "Sensor ultrassônico", "#e97816")
        ]);
        desenharGrafico(document.getElementById("grafico-mv"), [serie(amostras, "mv", "MV", "#b42328")]);
        const serieEvento = (tipo, campo, rotulo, cor) => ({
            nome: rotulo, cor,
            pontos: telemetria.filter(e => e.tipo === tipo && Number.isFinite(e[campo]))
                .map(e => ({ x: e.tempo_s, y: e[campo] }))
        });
        desenharGrafico(document.getElementById("grafico-latencias"), [
            serieEvento("gateway_fila_saida", "fila_ms", "Fila", "#e97816"),
            serieEvento("gateway_processado", "duracao_ms", "Processamento", "#225dc7"),
            serieEvento("snap7_escrita_fim", "duracao_ms", "Chamada Snap7", "#b42328")
        ]);
        const latenciasSnap7 = telemetria.filter(e => e.tipo === "snap7_escrita_fim" && Number.isFinite(e.duracao_ms)).map(e => e.duracao_ms);
        const pontosHistograma = [];
        if (latenciasSnap7.length) {
            const minimo = Math.min(...latenciasSnap7), maximo = Math.max(...latenciasSnap7);
            const quantidade = Math.max(1, Math.min(20, Math.ceil(Math.sqrt(latenciasSnap7.length))));
            const largura = maximo === minimo ? 1 : (maximo - minimo) / quantidade;
            const contagens = Array(quantidade).fill(0);
            latenciasSnap7.forEach(valor => contagens[Math.min(quantidade - 1, Math.floor((valor - minimo) / largura))]++);
            contagens.forEach((valor, indice) => pontosHistograma.push({ x: minimo + (indice + .5) * largura, y: valor }));
        }
        desenharGrafico(document.getElementById("grafico-distribuicao-latencia"), [
            { nome: "Frequência", cor: "#b42328", pontos: pontosHistograma }
        ], { rotuloX: "Duração da chamada Snap7 (ms)" });
        desenharGrafico(document.getElementById("grafico-recursos"), [
            serie(recursos, "cpu_processo_pct", "CPU processo (%)", "#7c3aed"),
            serie(recursos, "rss_mb", "RSS (MB)", "#16a36b")
        ]);

        const corpoMetricas = document.getElementById("corpo-metricas"); corpoMetricas.replaceChildren();
        const invalidas = ensaio.metricas.filter(m => !m.valida);
        ensaio.metricas.forEach(metrica => {
            const tr = document.createElement("tr"); celulaResultado(tr, metrica.nome.replaceAll("_", " "));
            celulaResultado(tr, formatarMetrica(metrica), "coluna-valor");
            const td = celulaResultado(tr, metrica.valida ? "Válida" : metrica.motivo, metrica.valida ? "metrica-valida" : "metrica-invalida");
            if (!metrica.valida) td.title = metrica.motivo;
            corpoMetricas.appendChild(tr);
        });
        document.getElementById("aviso-resultado").textContent = invalidas.length ? `${invalidas.length} métrica(s) não foram apresentada(s) como resultado válido; consulte as justificativas.` : "Todas as métricas calculadas passaram pelas validações configuradas.";

        const lista = document.getElementById("lista-eventos"); lista.replaceChildren();
        ensaio.eventos.forEach(evento => {
            const div = document.createElement("div"); div.className = `evento ${evento.tipo === "MANUAL" ? "manual" : ""}`;
            const tempo = document.createElement("span"); tempo.textContent = `${evento.tipo} — ${evento.tempo_s == null ? "sem tempo relativo" : `${evento.tempo_s.toFixed(3)} s`}`;
            const descricao = document.createElement("div"); descricao.textContent = evento.descricao;
            div.append(tempo, descricao); lista.appendChild(div);
        });
        painel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (erro) { mostrarMensagem(`Falha ao abrir resultado: ${erro.message}`, true); }
}

async function compararSelecionados() {
    const ids = [...document.querySelectorAll(".selecao-comparacao:checked")].map(item => item.value);
    if (!ids.length || ids.length > 3) { mostrarMensagem("Selecione de um a três ensaios para comparar.", true); return; }
    try {
        const conjuntos = await apiEnsaios(`/api/ensaios/comparar?ids=${encodeURIComponent(ids.join(","))}`);
        const series = conjuntos.map((conjunto, indice) => {
            const degrau = conjunto.ensaio.metricas.find(m => m.nome === "instante_degrau" && m.valida)?.valor || 0;
            return serie(conjunto.amostras, "pv", `${conjunto.ensaio.codigo} — ${ROTULOS_CENARIOS[conjunto.ensaio.cenario]}`, CORES_COMPARACAO[indice], degrau);
        });
        const painel = document.getElementById("comparacao-resultados"); painel.classList.remove("oculto");
        desenharGrafico(document.getElementById("grafico-comparacao"), series, { rotuloX: "Tempo relativo ao degrau (s)" });

        const metricasNomes = ["tempo_subida", "tempo_acomodacao", "sobre_elevacao", "tempo_pico", "erro_estacionario", "erro_transitorio_maximo", "mae", "rmse", "iae", "ise", "itae", "itse", "latencia_fila_gateway_media", "latencia_chamada_snap7_media", "cpu_processo_media", "ram_processo_media"];
        const recipiente = document.getElementById("tabela-comparacao"); recipiente.replaceChildren();
        const tabela = document.createElement("table"); const cabeca = document.createElement("thead"); const trh = document.createElement("tr");
        ["Métrica", ...conjuntos.map(c => c.ensaio.codigo)].forEach(texto => { const th = document.createElement("th"); th.textContent = texto; trh.appendChild(th); });
        cabeca.appendChild(trh); tabela.appendChild(cabeca); const corpo = document.createElement("tbody");
        metricasNomes.forEach(nome => {
            const tr = document.createElement("tr"); celulaResultado(tr, nome.replaceAll("_", " "));
            conjuntos.forEach(conjunto => {
                const metrica = conjunto.ensaio.metricas.find(item => item.nome === nome);
                celulaResultado(tr, metrica ? formatarMetrica(metrica) : "—", metrica?.valida ? "metrica-valida" : "metrica-invalida");
            });
            corpo.appendChild(tr);
        });
        tabela.appendChild(corpo); recipiente.appendChild(tabela); painel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (erro) { mostrarMensagem(`Falha na comparação: ${erro.message}`, true); }
}

document.getElementById("botao-atualizar-resultados").addEventListener("click", carregarResultados);
document.getElementById("botao-comparar").addEventListener("click", compararSelecionados);

