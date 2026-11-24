const configuracoesGraficos = new WeakMap();

function desenharGrafico(canvas, series, opcoes = {}) {
    configuracoesGraficos.set(canvas, { series, opcoes });
    const caixa = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const largura = Math.max(320, caixa.width || 900);
    const altura = Math.max(220, caixa.height || 310);
    canvas.width = Math.round(largura * dpr);
    canvas.height = Math.round(altura * dpr);
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, largura, altura);

    const pontos = series.flatMap(item => item.pontos).filter(p => Number.isFinite(p.x) && Number.isFinite(p.y));
    if (!pontos.length) {
        ctx.fillStyle = "#718096";
        ctx.font = "14px Arial";
        ctx.fillText("Sem dados válidos para o gráfico.", 24, 36);
        return;
    }

    let xmin = Math.min(...pontos.map(p => p.x));
    let xmax = Math.max(...pontos.map(p => p.x));
    let ymin = Math.min(...pontos.map(p => p.y));
    let ymax = Math.max(...pontos.map(p => p.y));
    if (xmax === xmin) xmax = xmin + 1;
    if (ymax === ymin) { const margem = Math.max(1, Math.abs(ymax) * .05); ymin -= margem; ymax += margem; }
    else { const margem = (ymax - ymin) * .08; ymin -= margem; ymax += margem; }

    const margem = { esquerda: 62, direita: 20, topo: 30, inferior: 48 };
    const w = largura - margem.esquerda - margem.direita;
    const h = altura - margem.topo - margem.inferior;
    const x = valor => margem.esquerda + (valor - xmin) / (xmax - xmin) * w;
    const y = valor => margem.topo + h - (valor - ymin) / (ymax - ymin) * h;

    ctx.strokeStyle = "#e3e8ef";
    ctx.fillStyle = "#5c6e85";
    ctx.font = "11px Arial";
    for (let i = 0; i <= 5; i++) {
        const px = margem.esquerda + w * i / 5;
        const py = margem.topo + h * i / 5;
        ctx.beginPath(); ctx.moveTo(px, margem.topo); ctx.lineTo(px, margem.topo + h); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(margem.esquerda, py); ctx.lineTo(margem.esquerda + w, py); ctx.stroke();
        ctx.fillText((xmin + (xmax - xmin) * i / 5).toFixed(2), px - 12, altura - 18);
        ctx.fillText((ymax - (ymax - ymin) * i / 5).toPrecision(4), 5, py + 4);
    }

    let legendaX = margem.esquerda;
    series.forEach(item => {
        ctx.strokeStyle = item.cor;
        ctx.lineWidth = item.largura || 2;
        ctx.beginPath();
        let iniciou = false;
        item.pontos.forEach(p => {
            if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) { iniciou = false; return; }
            if (!iniciou) { ctx.moveTo(x(p.x), y(p.y)); iniciou = true; }
            else ctx.lineTo(x(p.x), y(p.y));
        });
        ctx.stroke();
        ctx.fillStyle = item.cor;
        ctx.fillRect(legendaX, 10, 16, 3);
        ctx.fillStyle = "#243247";
        ctx.fillText(item.nome, legendaX + 22, 15);
        legendaX += Math.max(100, ctx.measureText(item.nome).width + 44);
    });

    ctx.fillStyle = "#5c6e85";
    ctx.fillText(opcoes.rotuloX || "Tempo (s)", margem.esquerda + w / 2 - 25, altura - 3);
}

window.addEventListener("resize", () => {
    configuracoesGraficos.forEach?.(() => {});
    document.querySelectorAll("canvas").forEach(canvas => {
        const configuracao = configuracoesGraficos.get(canvas);
        if (configuracao) desenharGrafico(canvas, configuracao.series, configuracao.opcoes);
    });
});

