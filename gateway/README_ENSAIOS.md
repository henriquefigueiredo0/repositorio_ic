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

O Flask fica internamente na porta 5001. O Nginx recebe as conexões na porta
HTTP padrão 80 e as encaminha ao Flask. Assim, não é necessário executar o
Python como administrador nem informar uma porta no navegador.

Na mesma rede local, o gateway anuncia por padrão o endereço:

```text
http://gateway-ic.local
```

O acesso direto por IP também não exige porta, por exemplo `http://192.168.0.20`.
O computador/celular e a TV Box precisam
estar na mesma rede, e o multicast UDP 5353 não pode estar bloqueado. O nome
pode ser alterado com `GATEWAY_MDNS_NOME` e o recurso pode ser desabilitado com
`GATEWAY_MDNS=0`.

## Preparação única da TV Box para acesso sem porta

Em Debian, Ubuntu ou Armbian, instale o Nginx e o Avahi:

```bash
apt update
apt install nginx avahi-daemon
hostnamectl set-hostname gateway-ic
systemctl enable --now nginx avahi-daemon
systemctl restart avahi-daemon
```

Copie a configuração incluída no projeto:

```bash
cp implantacao/nginx-gateway-ic.conf /etc/nginx/sites-available/gateway-ic
ln -sfn /etc/nginx/sites-available/gateway-ic /etc/nginx/sites-enabled/gateway-ic
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload nginx
```

O Nginx apenas encaminha a porta 80 para `127.0.0.1:5001`; MQTT, OPC UA,
Snap7 e o coletor não são alterados. Depois de iniciar o gateway Python, teste:

```text
http://gateway-ic.local
http://IP-DA-TV-BOX
```

Se `gateway-ic.local` não resolver, confira se os equipamentos estão na mesma
rede, se o UDP 5353 não está bloqueado e se `avahi-daemon` e o gateway Python
estão ativos. O acesso pelo IP continuará funcionando independentemente do
mDNS.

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
