#include <Arduino.h>
#include <WiFi.h>
#include <ESPmDNS.h>
#include <PubSubClient.h>
#include "open62541.h"
#include "esp_timer.h"
#include "esp_system.h"
#include "esp_heap_caps.h"
#include <inttypes.h>
#include <time.h>

enum Protocolos { MQTT, OPCUA };
const Protocolos PROTOCOLO_CONFIGURADO = MQTT;

// Só habilite após configurar e validar NTP também na TV Box.
const bool HABILITAR_SNTP = true;
const char* servidorNtp = "pool.ntp.org";
const char* ssid = "LabMicros";
const char* senha = "seluspeesc@";
// A TV Box anuncia gateway-ic.local. O nome abaixo e consultado por mDNS,
// evitando manter um endereco IP fixo no firmware.
const char* nomeMdnsTvBox = "gateway-ic";
const char* nomeMdnsEsp = "esp32-ic";
const IPAddress ipFallbackTvBox(10, 235, 10, 251);
const int porta_mqtt = 1883;
const int porta_opcua = 4840;
const char* id_dispositivo = "esp32_01";
const char* topico_distancia = "ic/esp/distancia";

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
UA_Client* clienteOPCUA = nullptr;
bool opcuaConectado = false;
bool mdnsIniciado = false;
IPAddress ipTvBox;
char endpointOPCUA[96] = "";
UA_NodeId nodeIdDistancia = UA_NODEID_NUMERIC(2, 2);
UA_NodeId nodeIdTelemetria = UA_NODEID_NUMERIC(2, 3);

const int trigPin = 5;
const int echoPin = 18;
// Calibração linear feita na posição de montagem atual do ultrassônico:
// distância 36 cm -> nível 20 cm; 33 cm -> 50 cm; 30 cm -> 80 cm.
// A equação deve ser revalidada se a posição física do sensor for alterada.
const float inclinacaoNivel = -10.0f;
const float interceptoNivel = 380.0f;
unsigned long ultimaTentativaWiFi = 0, ultimaTentativaMQTT = 0;
unsigned long ultimaTentativaOPCUA = 0, ultimaMedicao = 0;
const unsigned long intervaloReconexao = 2000, intervaloMedicao = 300;

uint64_t sequencia = 0, enviosTentados = 0, enviosSucessoLocal = 0;
uint64_t enviosFalhaLocal = 0, falhasSensor = 0, reconexoesWiFi = 0;
uint64_t reconexoesProtocolo = 0, desconexoesWiFi = 0;
uint64_t desconexoesProtocolo = 0, duracaoEnvioAnteriorUs = 0;
uint32_t bootId = 0, motivoReset = 0;
bool wifiEstavaConectado = false, protocoloJaConectou = false;

static uint64_t agoraMonotonicUs() { return (uint64_t)esp_timer_get_time(); }
static bool relogioSincronizado() { return HABILITAR_SNTP && time(nullptr) > 1700000000; }
static uint64_t agoraEpochUs() {
    if (!relogioSincronizado()) return 0;
    struct timeval tv; gettimeofday(&tv, nullptr);
    return (uint64_t)tv.tv_sec * 1000000ULL + (uint64_t)tv.tv_usec;
}

void conectarWifi() {
    Serial.print("Conectando ao Wi-Fi");
    WiFi.begin(ssid, senha);
    while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
    wifiEstavaConectado = true;
    Serial.println(); Serial.print("IP da ESP32: "); Serial.println(WiFi.localIP());
}

bool iniciarMDNS() {
    if (mdnsIniciado) return true;
    if (!MDNS.begin(nomeMdnsEsp)) {
        Serial.println("Falha ao iniciar mDNS na ESP32.");
        return false;
    }
    mdnsIniciado = true;
    Serial.printf("mDNS iniciado: %s.local\n", nomeMdnsEsp);
    return true;
}

bool resolverTVBox() {
    if (WiFi.status() != WL_CONNECTED) return false;

    IPAddress encontrado;
    if (iniciarMDNS()) {
        Serial.printf("Procurando %s.local...\n", nomeMdnsTvBox);
        encontrado = MDNS.queryHost(nomeMdnsTvBox, 3000);
    }
    if (encontrado[0] == 0 && encontrado[1] == 0 &&
        encontrado[2] == 0 && encontrado[3] == 0) {
        encontrado = ipFallbackTvBox;
        Serial.printf(
            "Nao foi possivel resolver %s.local; usando IP de seguranca %s.\n",
            nomeMdnsTvBox, encontrado.toString().c_str()
        );
    }

    ipTvBox = encontrado;
    mqtt.setServer(ipTvBox, porta_mqtt);

    String ipTexto = ipTvBox.toString();
    int tamanho = snprintf(
        endpointOPCUA, sizeof(endpointOPCUA),
        "opc.tcp://%s:%d/ic/", ipTexto.c_str(), porta_opcua
    );
    if (tamanho < 0 || tamanho >= (int)sizeof(endpointOPCUA)) {
        endpointOPCUA[0] = '\0';
        Serial.println("Endereco OPC UA obtido por mDNS excedeu o limite interno.");
        return false;
    }

    Serial.printf("TV Box encontrada: %s.local -> %s\n", nomeMdnsTvBox, ipTexto.c_str());
    return true;
}

void conectarMQTT() {
    if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
    if (millis() - ultimaTentativaMQTT < intervaloReconexao) return;
    ultimaTentativaMQTT = millis();
    if (!resolverTVBox()) return;
    if (mqtt.connect(id_dispositivo)) {
        if (protocoloJaConectou) reconexoesProtocolo++;
        protocoloJaConectou = true; Serial.println("MQTT conectado!");
    } else { Serial.printf("Erro MQTT: %d\n", mqtt.state()); }
}

float medirDistancia() {
    digitalWrite(trigPin, LOW); delayMicroseconds(2);
    digitalWrite(trigPin, HIGH); delayMicroseconds(10); digitalWrite(trigPin, LOW);
    long duracao = pulseIn(echoPin, HIGH, 30000);
    return duracao == 0 ? -1 : duracao * 0.0343f / 2.0f;
}

float converterDistanciaParaNivel(float distanciaCm) {
    return inclinacaoNivel * distanciaCm + interceptoNivel;
}

int montarTelemetria(char* destino, size_t capacidade, float nivelCm, bool incluirDados) {
    uint64_t monotonicUs = agoraMonotonicUs(), epochUs = agoraEpochUs();
    const char* sincronizado = relogioSincronizado() ? "true" : "false";
    const char* protocolo = PROTOCOLO_CONFIGURADO == MQTT ? "MQTT" : "OPCUA";
    char dados[96] = "";
    // O nome "distancia" é mantido no JSON para preservar as regras já cadastradas
    // no gateway; a partir desta calibração, o valor publicado é o nível em cm.
    if (incluirDados) snprintf(dados, sizeof(dados),
        ",\"dados\":{\"distancia\":{\"tipo\":\"REAL\",\"valor\":%.2f}}", nivelCm);
    return snprintf(destino, capacidade,
        "{\"dispositivo\":\"%s\",\"sequencia\":%" PRIu64 ",\"timestamp_ms\":%lu%s,"
        "\"telemetria\":{\"versao\":1,\"protocolo\":\"%s\",\"boot_id\":\"%08" PRIx32 "\","
        "\"motivo_reset\":%" PRIu32 ",\"monotonic_us\":%" PRIu64 ",\"epoch_us\":%" PRIu64 ","
        "\"relogio_sincronizado\":%s,\"duracao_envio_anterior_us\":%" PRIu64 ","
        "\"rssi_dbm\":%ld,\"heap_livre_bytes\":%u,\"heap_minimo_bytes\":%u,"
        "\"contadores\":{\"envios_tentados\":%" PRIu64 ",\"envios_sucesso_local\":%" PRIu64 ","
        "\"envios_falha_local\":%" PRIu64 ",\"falhas_sensor\":%" PRIu64 ","
        "\"reconexoes_wifi\":%" PRIu64 ",\"reconexoes_protocolo\":%" PRIu64 ","
        "\"desconexoes_wifi\":%" PRIu64 ",\"desconexoes_protocolo\":%" PRIu64 "}}}",
        id_dispositivo, sequencia, millis(), dados, protocolo, bootId, motivoReset,
        monotonicUs, epochUs, sincronizado, duracaoEnvioAnteriorUs, (long)WiFi.RSSI(),
        (unsigned)ESP.getFreeHeap(), (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT),
        enviosTentados, enviosSucessoLocal, enviosFalhaLocal, falhasSensor,
        reconexoesWiFi, reconexoesProtocolo, desconexoesWiFi, desconexoesProtocolo);
}

void enviarMQTT(float nivelCm) {
    if (!mqtt.connected()) return;
    enviosTentados++;
    char mensagem[1200];
    int tamanho = montarTelemetria(mensagem, sizeof(mensagem), nivelCm, true);
    if (tamanho < 0 || tamanho >= (int)sizeof(mensagem)) {
        enviosFalhaLocal++; Serial.println("Erro ao montar JSON de telemetria."); return;
    }
    uint64_t inicioUs = agoraMonotonicUs();
    bool aceitoLocalmente = mqtt.publish(topico_distancia, mensagem);
    duracaoEnvioAnteriorUs = agoraMonotonicUs() - inicioUs;
    if (aceitoLocalmente) { enviosSucessoLocal++; Serial.println(mensagem); }
    else { enviosFalhaLocal++; Serial.println("Falha local MQTT; QoS 0 não confirma entrega fim a fim."); }
}

void desconectarOPCUA() {
    if (clienteOPCUA != nullptr) {
        UA_Client_disconnect(clienteOPCUA); UA_Client_delete(clienteOPCUA); clienteOPCUA = nullptr;
    }
    if (opcuaConectado) desconexoesProtocolo++;
    opcuaConectado = false;
}

void conectarOPCUA() {
    if (WiFi.status() != WL_CONNECTED) return;
    ultimaTentativaOPCUA = millis(); desconectarOPCUA();
    if (!resolverTVBox()) return;
    clienteOPCUA = UA_Client_new();
    if (clienteOPCUA == nullptr) { Serial.println("Erro ao criar cliente OPC UA."); return; }
    UA_StatusCode status = UA_Client_connect(clienteOPCUA, endpointOPCUA);
    if (status == UA_STATUSCODE_GOOD) {
        opcuaConectado = true;
        if (protocoloJaConectou) reconexoesProtocolo++;
        protocoloJaConectou = true; Serial.println("OPC UA conectado!");
    } else { Serial.printf("Erro OPC UA: 0x%08lX\n", (unsigned long)status); desconectarOPCUA(); }
}

void enviarOPCUA(float nivelCm) {
    if (!opcuaConectado || clienteOPCUA == nullptr) return;
    enviosTentados++;
    char telemetria[1050];
    int tamanho = montarTelemetria(telemetria, sizeof(telemetria), nivelCm, false);
    if (tamanho < 0 || tamanho >= (int)sizeof(telemetria)) {
        enviosFalhaLocal++; Serial.println("Erro ao montar telemetria OPC UA."); return;
    }
    uint64_t inicioUs = agoraMonotonicUs();
    UA_String texto = UA_STRING(telemetria);
    UA_StatusCode st = UA_Client_writeValueAttribute_scalar(
        clienteOPCUA, nodeIdTelemetria, &texto, &UA_TYPES[UA_TYPES_STRING]);
    UA_Double valor = (UA_Double)nivelCm;
    UA_StatusCode sd = UA_Client_writeValueAttribute_scalar(
        clienteOPCUA, nodeIdDistancia, &valor, &UA_TYPES[UA_TYPES_DOUBLE]);
    duracaoEnvioAnteriorUs = agoraMonotonicUs() - inicioUs;
    if (st == UA_STATUSCODE_GOOD && sd == UA_STATUSCODE_GOOD) {
        enviosSucessoLocal++; Serial.printf("Nível OPC UA: %.2f cm\n", nivelCm);
    } else {
        enviosFalhaLocal++;
        Serial.printf("Erro OPC UA (telemetria=0x%08lX, distância=0x%08lX)\n",
                      (unsigned long)st, (unsigned long)sd);
        desconectarOPCUA();
    }
}

void setup() {
    Serial.begin(115200); pinMode(trigPin, OUTPUT); pinMode(echoPin, INPUT);
    bootId = esp_random(); motivoReset = (uint32_t)esp_reset_reason(); conectarWifi();
    iniciarMDNS();
    if (HABILITAR_SNTP) configTime(0, 0, servidorNtp);
    if (PROTOCOLO_CONFIGURADO == MQTT) {
        mqtt.setBufferSize(1400);
        ultimaTentativaMQTT = millis() - intervaloReconexao;
        Serial.println("Protocolo configurado: MQTT");
    } else {
        ultimaTentativaOPCUA = millis() - intervaloReconexao;
        Serial.println("Protocolo configurado: OPC UA");
    }
}

void loop() {
    bool wifiConectado = WiFi.status() == WL_CONNECTED;
    if (!wifiConectado) {
        if (wifiEstavaConectado) { desconexoesWiFi++; wifiEstavaConectado = false; }
        if (millis() - ultimaTentativaWiFi >= intervaloReconexao) {
            ultimaTentativaWiFi = millis(); WiFi.reconnect();
        }
        if (opcuaConectado) desconectarOPCUA();
        delay(10); return;
    }
    if (!wifiEstavaConectado) { reconexoesWiFi++; wifiEstavaConectado = true; }
    if (PROTOCOLO_CONFIGURADO == MQTT) {
        if (!mqtt.connected()) conectarMQTT(); else mqtt.loop();
    } else if (!opcuaConectado) {
        if (millis() - ultimaTentativaOPCUA >= intervaloReconexao) conectarOPCUA();
    } else if (clienteOPCUA != nullptr) {
        UA_StatusCode status = UA_Client_run_iterate(clienteOPCUA, 0);
        if (status != UA_STATUSCODE_GOOD) { desconectarOPCUA(); ultimaTentativaOPCUA = millis(); }
    }
    if (millis() - ultimaMedicao >= intervaloMedicao) {
        ultimaMedicao = millis(); float distancia = medirDistancia();
        if (distancia >= 0) {
            float nivel = converterDistanciaParaNivel(distancia);
            sequencia++;
            Serial.printf("Distância bruta: %.2f cm | Nível calculado: %.2f cm\n", distancia, nivel);
            if (PROTOCOLO_CONFIGURADO == MQTT) enviarMQTT(nivel); else enviarOPCUA(nivel);
        } else { falhasSensor++; Serial.println("Erro na medição."); }
    }
    delay(1);
}
