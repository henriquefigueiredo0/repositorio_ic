# Gateway e módulo de ensaios

As definições das métricas de comunicação, recursos, confiabilidade e as
exigências de validação em laboratório estão em
[`METRICAS_EXPERIMENTAIS.md`](METRICAS_EXPERIMENTAIS.md).

O gateway possui três pastas irmãs na raiz:

```text
gateway/
├── Implementação/  # códigos originais do gateway e integração Flask
├── experimentos/   # aquisição, persistência, métricas e exportação
└── testes/          # testes simulados e de regressão
```

Inicie o sistema a partir da pasta `gateway`:

```bash
.venv/bin/python "Implementação/app.py"
```

A interface fica disponível na porta configurada em `Implementação/config.py`.

Na mesma rede local, o gateway anuncia por padrão o endereço:

```text
http://gateway-ic.local:5001
```

O acesso por IP continua disponível. O computador/celular e a TV Box precisam
estar na mesma rede, e o multicast UDP 5353 não pode estar bloqueado. O nome
pode ser alterado com `GATEWAY_MDNS_NOME` e o recurso pode ser desabilitado com
`GATEWAY_MDNS=0`.

## Segurança do coletor

O pacote `experimentos` usa um cliente Snap7 exclusivo com apenas
três operações públicas: conectar, ler um snapshot e desconectar. O cenário
selecionado e o botão **Marcar evento** somente registram metadados; eles não
ativam regras, não publicam mensagens e não escrevem no CLP.

SP, PV e MV precisam ter IP, área, byte, tipo e, quando aplicável, número de DB
preenchidos antes do início. Os sensores são opcionais. Nenhum endereço de
memória é fornecido como padrão.

## Testes

Execute sem acesso à planta:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover \
  -s "testes" -v
```

Os testes usam leitores e clientes Snap7 simulados e não abrem conexão com o
CLP real.
