document.querySelectorAll(".aba-botao").forEach(botao => {
    botao.addEventListener("click", () => {
        const nome = botao.dataset.aba;
        document.querySelectorAll(".aba-botao").forEach(item => item.classList.toggle("ativa", item === botao));
        document.querySelectorAll(".conteudo-aba").forEach(item => item.classList.toggle("ativo", item.id === `aba-${nome}`));
        if (nome === "resultados" && typeof carregarResultados === "function") {
            carregarResultados();
        }
    });
});

