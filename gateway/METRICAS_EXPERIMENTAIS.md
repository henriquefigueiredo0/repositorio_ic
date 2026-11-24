# Instrumentação experimental

O módulo de ensaios continua usando uma conexão Snap7 exclusiva e somente de
leitura para SP, PV, MV e sensores. A instrumentação do caminho normal do
gateway observa eventos, mas não cria regras, não altera setpoints e não envia
comandos adicionais ao CLP.

## O que é registrado automaticamente

- timestamps monotônicos de alta resolução na ESP32 e na TV Box;
- sequência, identificação de inicialização e contadores da ESP32;
- duração local do envio anterior da ESP32, recepção/decodificação, fila,
  processamento do gateway e duração da chamada de escrita Snap7;
- perdas inferidas por lacunas de sequência, duplicatas, fora de ordem,
  descartes da fila e falhas da chamada Snap7;
- desconexões, reconexões, timeouts observáveis, recuperação e disponibilidade;
- CPU do processo e do sistema, RSS, memória do sistema, temperatura quando
  exposta pelo kernel, carga, threads, descritores, uptime e boot ID da TV Box;
- RSSI, heap livre/mínimo, reset e reconexões da ESP32;
- sobrecarga do callback e da amostragem de recursos;
- resposta ao degrau, erro transitório, MAE, RMSE, IAE, ISE, ITAE, ITSE e
  dispersão/oscilação em regime.

Cada série de atraso gera média, desvio-padrão amostral, IQR, P90, P95, P99 e
intervalo de confiança de 95%. Métricas sem dados suficientes permanecem no
resultado como inválidas, acompanhadas da justificativa.

## Significado das latências

`latencia_chamada_snap7` termina quando a biblioteca Snap7 retorna. Ela não
prova o ciclo em que o S7-1200 processou o valor. A latência
`gateway_recepcao_ate_retorno_snap7` usa apenas o relógio monotônico da TV Box.
A diferença ESP32→TV Box só é calculada se o firmware informar epoch válido e
o operador marcar a confirmação de sincronismo na tela.

MQTT na ESP32 usa a publicação já existente com QoS 0. O sucesso local significa
que o cliente aceitou o pacote; não é confirmação de entrega. Para medir entrega
fim a fim, é necessário um ACK correlacionado ou uma variável de confirmação do
CLP. A instrumentação não cria esse ACK porque isso alteraria a malha.

## Arquivos de cada ensaio

- `dados_brutos.csv`: SP, PV, MV, sensores e temporização da leitura;
- `telemetria.csv`: eventos brutos do caminho de comunicação;
- `recursos.csv`: série temporal da TV Box;
- `metricas.csv`: valores, validade, motivo e método;
- `metadados.json`: cenário, configuração e parâmetros;
- `grafico_resposta.svg`: resposta da malha.

A interface também mostra gráficos de latência e recursos e permite comparar
ensaios. A comparação estatística por cenário está disponível em
`/api/ensaios/comparacao-estatistica`; intervalos de confiança entre cenários
exigem réplicas independentes.

## Preparação no laboratório

1. Preencher na aba Ensaios os endereços reais de SP, PV, MV e sensores obtidos
   no TIA Portal. O coletor não aceita endereços em branco e não inventa nenhum.
2. Gravar o firmware atualizado e escolher MQTT ou OPC UA em
   `PROTOCOLO_CONFIGURADO`.
3. Confirmar IPs, broker, endpoint e o novo nó OPC UA de telemetria `ns=2;i=3`.
4. Para latência ESP32→TV Box, habilitar SNTP no firmware, sincronizar a TV Box
   com a mesma referência e validar o erro dos relógios antes de marcar a caixa
   de confirmação na tela.
5. Para latência até a execução efetiva do CLP, configurar no TIA Portal uma
   variável de confirmação/eco com contador e timestamp, ou usar aquisição
   externa. Ela deve ser apenas lida pelo módulo de ensaios.
6. Para energia elétrica real, usar um medidor externo sincronizado. CPU, RAM e
   temperatura não permitem deduzir consumo elétrico com validade metrológica.
