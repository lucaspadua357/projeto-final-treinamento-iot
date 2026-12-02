#pragma once
// Configuração do projeto que PODE ir para o Git (nada de senha aqui).

// ---------- Sensores ----------
// Dois sensores resistivos (módulo MH-Sensor-Series, saída AO).
// GPIO34 e GPIO35 são do ADC1 (funcionam com Wi-Fi ligado) e são só entrada.
constexpr int N_SENSORES = 2;
constexpr int PINOS_SOLO[N_SENSORES] = {34, 35};

// Quantas amostras entram na média de cada leitura.
constexpr int N_AMOSTRAS = 16;

// Calibração de CADA sensor (contagem do ADC, 0–4095). Preencher no laboratório
// com o modo de calibração (comandos 's' e 'm' no monitor serial).
// No resistivo o bruto CAI quando a umidade sobe, então SECO > MOLHADO.
constexpr int CAL_SECO[N_SENSORES]    = {4000, 4000};  // TODO: medir (terra seca)
constexpr int CAL_MOLHADO[N_SENSORES] = {1500, 1500};  // TODO: medir (terra saturada)

// Leitura válida: bruto >= BRUTO_MIN_VALIDO.
// Perto de 0 = AO em curto com o GND ou módulo sem alimentação -> não publicar.
// No resistivo, sonda no ar ou desconectada dá ~4095 (igual a solo muito seco):
// não dá para distinguir pelo valor; documentar no README (teste 3 do manual).
constexpr int BRUTO_MIN_VALIDO = 50;

// ---------- Etapa de teste ----------
// Cada parte da rede é provada separadamente (cronograma 1.6 a 1.9):
//   0 = só sensor/calibração (sem rede)
//   1 = Versão final
#define MODO 1

// ---------- Tempos ----------
constexpr unsigned long INTERVALO_SERIAL_MS     = 1000;   // debug no serial
constexpr unsigned long INTERVALO_PUBLICACAO_MS = 60000;  // 60 s (manual)
constexpr unsigned long RETRY_WIFI_MS           = 10000;  // nova tentativa de Wi-Fi
constexpr unsigned long RETRY_MQTT_MS           = 5000;   // nova tentativa de MQTT
constexpr uint16_t      MQTT_KEEPALIVE_S        = 15;     // define em quanto tempo o Last Will dispara
