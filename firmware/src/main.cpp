// CTIoT — monitor de umidade do solo — firmware do ESP32 (2 sensores)
// Escolha o modo em include/config.h (MODO 0 = calibração, 1 = operação).
//
// Calibração: funciona nos dois modos, sem recompilar.
// Os valores ficam salvos na flash (NVS) e sobrevivem a reinícios.
// Os valores do config.h são só o padrão usado se nada foi salvo.
//
// Comandos no monitor serial (115200):
//   l -> liga/desliga a leitura contínua dos sensores (1 s)
//   s -> bruto atual dos 2 sensores vira SECO     (salva na flash)
//   m -> bruto atual dos 2 sensores vira MOLHADO  (salva na flash)
//   c -> mostra a calibração em uso (pronta para colar no config.h)
//   r -> apaga a calibração salva e volta ao padrão do config.h
//   p -> publica uma leitura agora (modo 1)

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include "config.h"
#include "secrets.h"

// ---------- Identificação (padrão do Escopo geral, seção 3) ----------
const char* DISPOSITIVO   = "esp32-" ALUNO_ID;          // também é o client ID MQTT
const char* TOPICO_DADOS  = "inatel/" ALUNO_ID "/dados";
const char* TOPICO_STATUS = "inatel/" ALUNO_ID "/status";
const char* PROJETO       = "solo";

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

// =====================================================================
// Sensores
// =====================================================================
int calSeco[N_SENSORES];
int calMolhado[N_SENSORES];

struct Leitura {
  int bruto;    // média das amostras (0–4095)
  int mV;       // tensão média no pino
  float pct;    // 0–100 %, relativo à calibração deste sensor
  bool valida;
};

Leitura lerSolo(int i) {
  const int pino = PINOS_SOLO[i];
  long somaBruto = 0, somaMV = 0;
  for (int k = 0; k < N_AMOSTRAS; k++) {
    somaBruto += analogRead(pino);
    somaMV += analogReadMilliVolts(pino);
  }
  Leitura l;
  l.bruto = somaBruto / N_AMOSTRAS;
  l.mV = somaMV / N_AMOSTRAS;
  l.valida = (l.bruto >= BRUTO_MIN_VALIDO);

  // O bruto cai quando a umidade sobe: (seco - bruto) / (seco - molhado)
  float pct = 100.0f * (calSeco[i] - l.bruto) / float(calSeco[i] - calMolhado[i]);
  pct = constrain(pct, 0.0f, 100.0f);
  l.pct = roundf(pct * 10.0f) / 10.0f;  // 1 casa decimal
  return l;
}

void mostrarCalibracao() {
  Serial.printf("constexpr int CAL_SECO[N_SENSORES]    = {%d, %d};\n", calSeco[0], calSeco[1]);
  Serial.printf("constexpr int CAL_MOLHADO[N_SENSORES] = {%d, %d};\n", calMolhado[0], calMolhado[1]);
  for (int i = 0; i < N_SENSORES; i++)
    if (calSeco[i] <= calMolhado[i])
      Serial.printf("!! Sensor %d: SECO deve ser maior que MOLHADO. Confira.\n", i + 1);
}

// ---------- Persistência da calibração (NVS) ----------
Preferences prefs;
const char* NVS_NS = "calib";

void carregarCalibracao() {
  prefs.begin(NVS_NS, true);  // só leitura
  for (int i = 0; i < N_SENSORES; i++) {
    char k[8];
    snprintf(k, sizeof(k), "s%d", i); calSeco[i]    = prefs.getInt(k, CAL_SECO[i]);
    snprintf(k, sizeof(k), "m%d", i); calMolhado[i] = prefs.getInt(k, CAL_MOLHADO[i]);
  }
  bool salva = prefs.isKey("s0") || prefs.isKey("m0");
  prefs.end();
  Serial.println(salva ? "[CAL] calibracao carregada da flash" : "[CAL] usando padrao do config.h");
}

void salvarCalibracao() {
  prefs.begin(NVS_NS, false);
  for (int i = 0; i < N_SENSORES; i++) {
    char k[8];
    snprintf(k, sizeof(k), "s%d", i); prefs.putInt(k, calSeco[i]);
    snprintf(k, sizeof(k), "m%d", i); prefs.putInt(k, calMolhado[i]);
  }
  prefs.end();
  Serial.println("[CAL] salva na flash");
}

void resetarCalibracao() {
  prefs.begin(NVS_NS, false);
  prefs.clear();
  prefs.end();
  for (int i = 0; i < N_SENSORES; i++) { calSeco[i] = CAL_SECO[i]; calMolhado[i] = CAL_MOLHADO[i]; }
  Serial.println("[CAL] calibracao apagada; voltou ao padrao do config.h");
  mostrarCalibracao();
}

// ---------- Leitura contínua no serial (modo calibração) ----------
bool leituraContinua = (MODO == 0);

void mostrarLeituras() {
  static unsigned long ultimo = 0;
  if (!leituraContinua || millis() - ultimo < INTERVALO_SERIAL_MS) return;
  ultimo = millis();
  for (int i = 0; i < N_SENSORES; i++) {
    Leitura l = lerSolo(i);
    Serial.printf("S%d: bruto=%4d  %4d mV  pct=%5.1f %%%s   ", i + 1, l.bruto, l.mV, l.pct,
                  l.valida ? "" : " (INVALIDO)");
  }
  Serial.println("");
}

// =====================================================================
// Wi-Fi (modo 1) — não bloqueante
// =====================================================================
#if MODO == 1
bool wifiEstavaConectado = false;
unsigned long ultimaTentativaWifi = 0;

void iniciarWifi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  ultimaTentativaWifi = millis();
  Serial.printf("[WiFi] conectando em \"%s\"...\n", WIFI_SSID);
}

void manterWifi() {
  bool conectado = WiFi.status() == WL_CONNECTED;

  if (conectado && !wifiEstavaConectado)
    Serial.printf("[WiFi] conectado. IP=%s RSSI=%d dBm\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI());
  if (!conectado && wifiEstavaConectado)
    Serial.println("[WiFi] conexao perdida");
  wifiEstavaConectado = conectado;

  // Se o auto-reconnect não resolver, força nova tentativa periodicamente
  if (!conectado && millis() - ultimaTentativaWifi >= RETRY_WIFI_MS) {
    ultimaTentativaWifi = millis();
    Serial.println("[WiFi] tentando de novo...");
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASS);
  }
}
#endif

// =====================================================================
// MQTT (modo 1) — Last Will + status retido, reconexão não bloqueante
// =====================================================================
#if MODO == 1
unsigned long ultimaTentativaMqtt = 0;

const char* descreverEstadoMqtt(int s) {
  switch (s) {
    case -4: return "timeout";
    case -3: return "conexao perdida";
    case -2: return "falha de rede (IP/porta do broker?)";
    case -1: return "desconectado";
    case  1: return "protocolo recusado";
    case  2: return "client ID recusado";
    case  3: return "broker indisponivel";
    case  4: return "usuario/senha errados";
    case  5: return "nao autorizado (ACL?)";
    default: return "?";
  }
}

void manterMqtt() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqtt.connected()) return;
  if (millis() - ultimaTentativaMqtt < RETRY_MQTT_MS && ultimaTentativaMqtt != 0) return;
  ultimaTentativaMqtt = millis();

  Serial.printf("[MQTT] conectando em %s:%d como %s (user %s)...\n",
                MQTT_HOST, MQTT_PORT, DISPOSITIVO, MQTT_USER);

  // Last Will: se o ESP sumir, o broker publica "offline" retido no status
  bool ok = mqtt.connect(DISPOSITIVO, MQTT_USER, MQTT_PASS,
                         TOPICO_STATUS, 0, true, "offline");
  if (ok) {
    mqtt.publish(TOPICO_STATUS, "online", true);  // retido
    Serial.printf("[MQTT] conectado. %s = online\n", TOPICO_STATUS);
  } else {
    int s = mqtt.state();
    Serial.printf("[MQTT] falhou: estado %d (%s). Nova tentativa em %lu s\n",
                  s, descreverEstadoMqtt(s), RETRY_MQTT_MS / 1000);
  }
}
#endif

// =====================================================================
// Publicação do JSON (modo 1)
// =====================================================================
#if MODO == 1
unsigned long ultimaPublicacao = 0;
bool jaPublicou = false;

void publicarLeitura() {
  JsonDocument doc;
  doc["dispositivo"] = DISPOSITIVO;
  doc["projeto"] = PROJETO;
  JsonObject leituras = doc["leituras"].to<JsonObject>();

  // Individuais (solo_bruto_1, solo_pct_1, ...) + média dos válidos
  // em solo_bruto / solo_pct, que são as grandezas do padrão do projeto.
  long somaBruto = 0;
  float somaPct = 0;
  int validos = 0;
  for (int i = 0; i < N_SENSORES; i++) {
    Leitura l = lerSolo(i);
    if (!l.valida) {
      Serial.printf("[PUB] sensor %d invalido (bruto=%d) — fora do JSON\n", i + 1, l.bruto);
      continue;
    }
    char chave[16];
    snprintf(chave, sizeof(chave), "solo_bruto_%d", i + 1);
    leituras[chave] = l.bruto;
    snprintf(chave, sizeof(chave), "solo_pct_%d", i + 1);
    leituras[chave] = l.pct;
    somaBruto += l.bruto;
    somaPct += l.pct;
    validos++;
  }
  if (validos == 0) {
    Serial.println("[PUB] nenhum sensor valido — nada publicado");
    return;
  }
  leituras["solo_bruto"] = (int)(somaBruto / validos);
  leituras["solo_pct"] = roundf(somaPct / validos * 10.0f) / 10.0f;

  char buf[256];
  size_t n = serializeJson(doc, buf, sizeof(buf));

  if (mqtt.publish(TOPICO_DADOS, buf, false))   // QoS 0, não retido
    Serial.printf("[PUB] %s %s\n", TOPICO_DADOS, buf);
  else
    Serial.printf("[PUB] falhou (%u bytes)\n", (unsigned)n);
}

void agendarPublicacao(bool forcar) {
  if (!mqtt.connected()) return;
  // Publica logo na primeira conexão e depois a cada INTERVALO_PUBLICACAO_MS
  if (forcar || !jaPublicou || millis() - ultimaPublicacao >= INTERVALO_PUBLICACAO_MS) {
    ultimaPublicacao = millis();
    jaPublicou = true;
    publicarLeitura();
  }
}
#endif

// =====================================================================
// Serial
// =====================================================================
void tratarSerial() {
  if (!Serial.available()) return;
  char c = Serial.read();
  switch (c) {
    case 's':  // os dois sensores na terra SECA
      for (int i = 0; i < N_SENSORES; i++) calSeco[i] = lerSolo(i).bruto;
      Serial.printf(">> SECO = {%d, %d}\n", calSeco[0], calSeco[1]);
      salvarCalibracao();
      break;
    case 'm':  // os dois sensores na terra SATURADA
      for (int i = 0; i < N_SENSORES; i++) calMolhado[i] = lerSolo(i).bruto;
      Serial.printf(">> MOLHADO = {%d, %d}\n", calMolhado[0], calMolhado[1]);
      salvarCalibracao();
      break;
    case 'c': mostrarCalibracao(); break;
    case 'r': resetarCalibracao(); break;
    case 'l':
      leituraContinua = !leituraContinua;
      Serial.printf(">> leitura continua %s\n", leituraContinua ? "LIGADA" : "DESLIGADA");
      break;
#if MODO == 1
    case 'p': agendarPublicacao(true); break;
#endif
    default: break;
  }
}

// =====================================================================
void setup() {
  Serial.begin(115200);
  delay(200);
  analogReadResolution(12);
  for (int i = 0; i < N_SENSORES; i++) {
    analogSetPinAttenuation(PINOS_SOLO[i], ADC_11db);  // faixa ~0–3,1 V
  }

  Serial.printf("\n== CTIoT solo — %s — MODO %s ==\n", DISPOSITIVO,
                MODO == 0 ? "CALIBRACAO (sem rede)" : "OPERACAO");
  Serial.println("Comandos: l (leitura continua), s (seco), m (molhado), c (ver), r (reset), p (publicar)");
  carregarCalibracao();
  mostrarCalibracao();

#if MODO == 1
  iniciarWifi();
#endif
#if MODO == 1
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setKeepAlive(MQTT_KEEPALIVE_S);
  mqtt.setSocketTimeout(5);  // limita a espera pela resposta do broker
#endif
}

void loop() {
  tratarSerial();

#if MODO == 1
  manterWifi();
#endif
#if MODO == 1
  manterMqtt();
  mqtt.loop();  // mantém o keepalive; precisa rodar sempre
#endif
#if MODO == 1
  agendarPublicacao(false);
#endif

  mostrarLeituras();  // ligada por padrão no modo 0; comando l no modo 1
}