const NOMES_VARIAVEIS = {
    sp: "Setpoint (SP)", pv: "Processo (PV)", mv: "Controlador (MV)",
    sensor_original: "Sensor original", sensor_ultrassonico: "Sensor ultrassônico"
};
let ensaioAtivoId = null;

async function apiEnsaios(url, metodo = "GET", dados = null) {
    const opcoes = { method: metodo };
    if (dados !== null) {
        opcoes.headers = { "Content-Type": "application/json" };
        opcoes.body = JSON.stringify(dados);
    }
    const resposta = await fetch(url, opcoes);
    const resultado = await resposta.json().catch(() => ({}));
    if (!resposta.ok) throw new Error(resultado.mensagem || `Erro HTTP ${resposta.status}`);
    return resultado;
}

function criarCamposVariaveis() {
    const recipiente = document.getElementById("configuracao-variaveis");
    Object.entries(NOMES_VARIAVEIS).forEach(([chave, nome]) => {
        const linha = document.createElement("div");
        linha.className = "linha-variavel";
        linha.dataset.variavel = chave;
        linha.innerHTML = `
            <div class="nome-variavel">${nome}</div>
            <label class="habilitar-variavel"><input id="${chave}-habilitada" type="checkbox"> Ler</label>
            <div class="campo"><label>Área</label><select id="${chave}-area"><option value="">—</option><option>DB</option><option>M</option><option>I</option><option>Q</option></select></div>
            <div class="campo"><label>DB</label><input id="${chave}-db" type="number" min="1" max="65535" placeholder="—"></div>
            <div class="campo"><label>Byte</label><input id="${chave}-byte" type="number" min="0" max="65535" placeholder="—"></div>
            <div class="campo"><label>Bit</label><input id="${chave}-bit" type="number" min="0" max="7" placeholder="—"></div>
            <div class="campo"><label>Tipo</label><select id="${chave}-tipo"><option value="">—</option><option>REAL</option><option>LREAL</option><option>INT</option><option>DINT</option><option>WORD</option><option>DWORD</option><option>BOOL</option></select></div>
            <div class="campo"><label>Escala</label><input id="${chave}-escala" type="number" step="any" value="1"></div>
            <div class="campo"><label>Offset</label><input id="${chave}-offset" type="number" step="any" value="0"></div>
            <div class="campo"><label>Unidade</label><input id="${chave}-unidade" maxlength="30"></div>`;
        recipiente.appendChild(linha);
        document.getElementById(`${chave}-area`).addEventListener("change", () => atualizarCamposVariavel(chave));
        document.getElementById(`${chave}-tipo`).addEventListener("change", () => atualizarCamposVariavel(chave));
        document.getElementById(`${chave}-habilitada`).addEventListener("change", () => atualizarCamposVariavel(chave));
    });
}

function atualizarCamposVariavel(chave) {
    const habilitada = document.getElementById(`${chave}-habilitada`).checked;
    const area = document.getElementById(`${chave}-area`).value;
    const tipo = document.getElementById(`${chave}-tipo`).value;
    document.getElementById(`${chave}-db`).disabled = !habilitada || area !== "DB";
    document.getElementById(`${chave}-bit`).disabled = !habilitada || tipo !== "BOOL";
    document.querySelectorAll(`[id^="${chave}-"]`).forEach(campo => {
        if (!campo.id.endsWith("habilitada") && ![`${chave}-db`, `${chave}-bit`].includes(campo.id)) campo.disabled = !habilitada;
    });
}

function numeroOuNulo(id) {
    const valor = document.getElementById(id).value;
    return valor === "" ? null : Number(valor);
}

function obterConfiguracaoTela() {
    const variaveis = {};
    Object.keys(NOMES_VARIAVEIS).forEach(chave => {
        variaveis[chave] = {
            habilitada: document.getElementById(`${chave}-habilitada`).checked,
            area: document.getElementById(`${chave}-area`).value,
            db: numeroOuNulo(`${chave}-db`), byte: numeroOuNulo(`${chave}-byte`), bit: numeroOuNulo(`${chave}-bit`),
            tipo: document.getElementById(`${chave}-tipo`).value,
            escala: Number(document.getElementById(`${chave}-escala`).value || 1),
            offset: Number(document.getElementById(`${chave}-offset`).value || 0),
            unidade: document.getElementById(`${chave}-unidade`).value.trim()
        };
    });
    return {
        ip_clp: document.getElementById("ensaio-ip-clp").value.trim(),
        rack: Number(document.getElementById("ensaio-rack").value),
        slot: Number(document.getElementById("ensaio-slot").value),
        intervalo_ms: Number(document.getElementById("ensaio-intervalo").value),
        variaveis
    };
}

function preencherConfiguracao(configuracao) {
    document.getElementById("ensaio-ip-clp").value = configuracao.ip_clp || "";
    document.getElementById("ensaio-rack").value = configuracao.rack;
    document.getElementById("ensaio-slot").value = configuracao.slot;
    document.getElementById("ensaio-intervalo").value = configuracao.intervalo_ms;
    Object.keys(NOMES_VARIAVEIS).forEach(chave => {
        const dados = configuracao.variaveis[chave];
        document.getElementById(`${chave}-habilitada`).checked = dados.habilitada;
        ["area", "tipo", "unidade"].forEach(campo => document.getElementById(`${chave}-${campo}`).value = dados[campo] || "");
        ["db", "byte", "bit"].forEach(campo => document.getElementById(`${chave}-${campo}`).value = dados[campo] ?? "");
        document.getElementById(`${chave}-escala`).value = dados.escala;
        document.getElementById(`${chave}-offset`).value = dados.offset;
        atualizarCamposVariavel(chave);
    });
}

async function salvarConfiguracao(evento = null, notificar = true) {
    evento?.preventDefault();
    const resposta = await apiEnsaios("/api/ensaios/configuracao", "PUT", obterConfiguracaoTela());
    preencherConfiguracao(resposta.configuracao);
    if (notificar) mostrarMensagem("Configuração experimental salva.");
    return resposta.configuracao;
}

async function carregarConfiguracaoEnsaios() {
    try { preencherConfiguracao(await apiEnsaios("/api/ensaios/configuracao")); }
    catch (erro) { mostrarMensagem(`Falha ao carregar configuração: ${erro.message}`, true); }
}

function atualizarPainelColeta(ensaio) {
    const ativo = Boolean(ensaio);
    const coletando = ativo && ["INICIANDO", "EM_COLETA"].includes(ensaio.status);
    ensaioAtivoId = ensaio?.id || null;
    document.getElementById("botao-iniciar-coleta").disabled = ativo;
    document.getElementById("botao-finalizar-coleta").disabled = !coletando;
    document.getElementById("botao-marcar-evento").disabled = !ativo || ensaio.status !== "EM_COLETA";
    document.getElementById("coleta-status").textContent = ativo ? `${ensaio.codigo} — ${ensaio.status}` : "Nenhuma coleta ativa";
    document.getElementById("coleta-duracao").textContent = ativo ? `${(ensaio.tempo_decorrido_s || 0).toFixed(2)} s` : "—";
    document.getElementById("coleta-amostras").textContent = ativo ? ensaio.total_amostras : "—";
    document.getElementById("coleta-validas").textContent = ativo ? ensaio.amostras_validas : "—";
    const intervalo = ensaio?.ultima_amostra?.intervalo_real_ms;
    document.getElementById("coleta-intervalo").textContent = Number.isFinite(intervalo) ? `${intervalo.toFixed(2)} ms` : "—";
    document.getElementById("coleta-erro").textContent = ensaio?.erro || "";
}

async function consultarEnsaioAtivo() {
    try {
        const resposta = await apiEnsaios("/api/ensaios/ativo");
        const tinhaAtivo = Boolean(ensaioAtivoId);
        atualizarPainelColeta(resposta.ensaio);
        if (tinhaAtivo && !resposta.ensaio && typeof carregarResultados === "function") carregarResultados();
    } catch (erro) { document.getElementById("coleta-erro").textContent = erro.message; }
}

async function iniciarColeta(evento) {
    evento.preventDefault();
    const botao = document.getElementById("botao-iniciar-coleta");
    botao.disabled = true;
    try {
        await salvarConfiguracao(null, false);
        let experimentais;
        try { experimentais = JSON.parse(document.getElementById("parametros-experimentais").value || "{}"); }
        catch { throw new Error("Os parâmetros experimentais não contêm JSON válido."); }
        experimentais.relogios_sincronizados_confirmados = document.getElementById("relogios-sincronizados").checked;
        const dados = {
            cenario: document.getElementById("ensaio-cenario").value,
            codigo: document.getElementById("ensaio-codigo").value.trim(),
            operador: document.getElementById("ensaio-operador").value.trim(),
            observacoes: document.getElementById("ensaio-observacoes").value.trim(),
            parametros_experimentais: experimentais,
            parametros_analise: {
                banda_subida_inferior_pct: 10, banda_subida_superior_pct: 90,
                banda_acomodacao_pct: Number(document.getElementById("analise-banda").value),
                permanencia_acomodacao_s: Number(document.getElementById("analise-permanencia").value),
                limiar_degrau: Number(document.getElementById("analise-limiar").value)
            }
        };
        const resposta = await apiEnsaios("/api/ensaios", "POST", dados);
        atualizarPainelColeta(resposta.ensaio);
        mostrarMensagem("Coleta iniciada. Nenhum comando foi enviado ao CLP.");
    } catch (erro) { mostrarMensagem(`Não foi possível iniciar: ${erro.message}`, true); }
    finally { if (!ensaioAtivoId) botao.disabled = false; }
}

async function finalizarColeta() {
    if (!ensaioAtivoId) return;
    try {
        await apiEnsaios(`/api/ensaios/${ensaioAtivoId}/finalizar`, "POST", {});
        document.getElementById("botao-finalizar-coleta").disabled = true;
        mostrarMensagem("Finalização solicitada; os dados estão sendo consolidados.");
    } catch (erro) { mostrarMensagem(`Falha ao finalizar: ${erro.message}`, true); }
}

async function marcarEvento() {
    if (!ensaioAtivoId) return;
    const campo = document.getElementById("descricao-evento");
    try {
        const resposta = await apiEnsaios(`/api/ensaios/${ensaioAtivoId}/eventos`, "POST", { descricao: campo.value.trim() });
        campo.value = "";
        mostrarMensagem(`Evento registrado em ${resposta.evento.tempo_s.toFixed(3)} s. Nenhum comando foi enviado ao CLP.`);
    } catch (erro) { mostrarMensagem(`Falha ao marcar evento: ${erro.message}`, true); }
}

criarCamposVariaveis();
document.getElementById("formulario-config-clp").addEventListener("submit", evento => salvarConfiguracao(evento).catch(erro => mostrarMensagem(erro.message, true)));
document.getElementById("formulario-ensaio").addEventListener("submit", iniciarColeta);
document.getElementById("botao-finalizar-coleta").addEventListener("click", finalizarColeta);
document.getElementById("botao-marcar-evento").addEventListener("click", marcarEvento);
carregarConfiguracaoEnsaios();
consultarEnsaioAtivo();
setInterval(consultarEnsaioAtivo, 1000);

