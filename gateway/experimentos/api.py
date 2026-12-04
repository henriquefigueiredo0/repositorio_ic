from flask import Blueprint, jsonify, request, send_file


def criar_blueprint(servico):
    api = Blueprint("experimentos", __name__, url_prefix="/api")

    def dados_json():
        dados = request.get_json(silent=True)
        if not isinstance(dados, dict):
            raise ValueError("Envie um objeto JSON válido.")
        return dados

    def erro_api(erro):
        if isinstance(erro, KeyError):
            mensagem = str(erro.args[0]) if erro.args else "Recurso não encontrado."
            return jsonify({"sucesso": False, "mensagem": mensagem}), 404
        if isinstance(erro, ValueError):
            return jsonify({"sucesso": False, "mensagem": str(erro)}), 400
        if isinstance(erro, RuntimeError):
            return jsonify({"sucesso": False, "mensagem": str(erro)}), 409
        print(f"Erro interno na API de ensaios: {erro}")
        return jsonify({"sucesso": False, "mensagem": "Erro interno no módulo de ensaios."}), 500

    @api.route("/ensaios/configuracao", methods=["GET"])
    def obter_configuracao():
        try:
            return jsonify(servico.obter_configuracao())
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/configuracao", methods=["PUT"])
    def salvar_configuracao():
        try:
            configuracao = servico.salvar_configuracao(dados_json())
            return jsonify({"sucesso": True, "configuracao": configuracao})
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios", methods=["POST"])
    def iniciar_ensaio():
        try:
            ensaio = servico.iniciar(dados_json())
            return jsonify({"sucesso": True, "ensaio": ensaio}), 202
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios", methods=["GET"])
    def listar_ensaios():
        try:
            return jsonify(servico.listar())
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/ativo", methods=["GET"])
    def ensaio_ativo():
        try:
            return jsonify({"ensaio": servico.obter_ativo()})
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/comparar", methods=["GET"])
    def comparar_ensaios():
        try:
            ids = [item for item in request.args.get("ids", "").split(",") if item]
            return jsonify(servico.comparar(ids))
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/comparacao-estatistica", methods=["GET"])
    def comparacao_estatistica():
        try:
            return jsonify(servico.comparacao_estatistica())
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>", methods=["GET"])
    def obter_ensaio(ensaio_id):
        try:
            return jsonify(servico.obter(ensaio_id))
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/amostras", methods=["GET"])
    def obter_amostras(ensaio_id):
        try:
            limite = request.args.get("limite", 2000, type=int)
            if limite is None or not 100 <= limite <= 10000:
                raise ValueError("O limite deve estar entre 100 e 10000 pontos.")
            return jsonify(servico.amostras(ensaio_id, limite))
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/telemetria", methods=["GET"])
    def obter_telemetria(ensaio_id):
        try:
            return jsonify(servico.telemetria(ensaio_id))
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/recursos", methods=["GET"])
    def obter_recursos(ensaio_id):
        try:
            return jsonify(servico.recursos(ensaio_id))
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/finalizar", methods=["POST"])
    def finalizar_ensaio(ensaio_id):
        try:
            return jsonify({"sucesso": True, "ensaio": servico.finalizar(ensaio_id)}), 202
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/eventos", methods=["POST"])
    def marcar_evento(ensaio_id):
        try:
            dados = dados_json()
            evento = servico.marcar_evento(ensaio_id, dados.get("descricao", ""))
            return jsonify({"sucesso": True, "evento": evento}), 201
        except Exception as erro:
            return erro_api(erro)

    @api.route("/ensaios/<ensaio_id>/arquivos/<nome>", methods=["GET"])
    def baixar_arquivo(ensaio_id, nome):
        try:
            caminho = servico.arquivo(ensaio_id, nome)
            return send_file(
                caminho,
                as_attachment=nome != "grafico",
                download_name=caminho.name,
            )
        except Exception as erro:
            return erro_api(erro)

    return api

