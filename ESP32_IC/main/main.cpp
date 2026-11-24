#include <Arduino.h>
#include <WiFi.h>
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
const bool HABILITAR_SNTP = false;
const char* servidorNtp = "pool.ntp.org";
const char* ssid = "Henrique_IC";
const char* senha = "henrique";
const char* broker = "192.168.0.123";
const int porta_mqtt = 1883;
const char* endpoint_opcua = "opc.tcp://192.168.0.123:4840/ic/";
const char* id_dispositivo = "esp32_01";
const char* topico_distancia = "ic/esp/distancia";

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
UA_Client* clienteOPCUA = nullptr;
bool opcuaConectado = false;
UA_NodeId nodeIdDistancia = UA_NODEID_NUMERIC(2, 2);
UA_NodeId nodeIdTelemetria = UA_NODEID_NUMERIC(2, 3);

const int trigPin = 5;
const int echoPin = 18;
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

void conectarMQTT() {
    if (WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
    if (millis() - ultimaTentativaMQTT < intervaloReconexao) return;
    ultimaTentativaMQTT = millis();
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

int montarTelemetria(char* destino, size_t capacidade, float distancia, bool incluirDados) {
    uint64_t monotonicUs = agoraMonotonicUs(), epochUs = agoraEpochUs();
    const char* sincronizado = relogioSincronizado() ? "true" : "false";
    const char* protocolo = PROTOCOLO_CONFIGURADO == MQTT ? "MQTT" : "OPCUA";
    char dados[96] = "";
    if (incluirDados) snprintf(dados, sizeof(dados),
        ",\"dados\":{\"distancia\":{\"tipo\":\"REAL\",\"valor\":%.2f}}", distancia);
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

void enviarMQTT(float distancia) {
    if (!mqtt.connected()) return;
    enviosTentados++;
    char mensagem[1200];
    int tamanho = montarTelemetria(mensagem, sizeof(mensagem), distancia, true);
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
    clienteOPCUA = UA_Client_new();
    if (clienteOPCUA == nullptr) { Serial.println("Erro ao criar cliente OPC UA."); return; }
    UA_StatusCode status = UA_Client_connect(clienteOPCUA, endpoint_opcua);
    if (status == UA_STATUSCODE_GOOD) {
        opcuaConectado = true;
        if (protocoloJaConectou) reconexoesProtocolo++;
        protocoloJaConectou = true; Serial.println("OPC UA conectado!");
    } else { Serial.printf("Erro OPC UA: 0x%08lX\n", (unsigned long)status); desconectarOPCUA(); }
}

void enviarOPCUA(float distancia) {
    if (!opcuaConectado || clienteOPCUA == nullptr) return;
    enviosTentados++;
    char telemetria[1050];
    int tamanho = montarTelemetria(telemetria, sizeof(telemetria), distancia, false);
    if (tamanho < 0 || tamanho >= (int)sizeof(telemetria)) {
        enviosFalhaLocal++; Serial.println("Erro ao montar telemetria OPC UA."); return;
    }
    uint64_t inicioUs = agoraMonotonicUs();
    UA_String texto = UA_STRING(telemetria);
    UA_StatusCode st = UA_Client_writeValueAttribute_scalar(
        clienteOPCUA, nodeIdTelemetria, &texto, &UA_TYPES[UA_TYPES_STRING]);
    UA_Double valor = (UA_Double)distancia;
    UA_StatusCode sd = UA_Client_writeValueAttribute_scalar(
        clienteOPCUA, nodeIdDistancia, &valor, &UA_TYPES[UA_TYPES_DOUBLE]);
    duracaoEnvioAnteriorUs = agoraMonotonicUs() - inicioUs;
    if (st == UA_STATUSCODE_GOOD && sd == UA_STATUSCODE_GOOD) {
        enviosSucessoLocal++; Serial.printf("Distância OPC UA: %.2f cm\n", distancia);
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
    if (HABILITAR_SNTP) configTime(0, 0, servidorNtp);
    if (PROTOCOLO_CONFIGURADO == MQTT) {
        mqtt.setServer(broker, porta_mqtt); mqtt.setBufferSize(1400);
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
            sequencia++; Serial.printf("Distância: %.2f cm\n", distancia);
            if (PROTOCOLO_CONFIGURADO == MQTT) enviarMQTT(distancia); else enviarOPCUA(distancia);
        } else { falhasSensor++; Serial.println("Erro na medição."); }
    }
    delay(1);
}
