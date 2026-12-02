"""Coletor: assina inatel/<id>/dados, valida cada mensagem e grava no MongoDB.

Rodar (com o venv ativo, dentro de servidor/):  python coletor.py
"""

import json
import logging
import os
import re

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

import db

load_dotenv()

ALUNO_ID = os.getenv("ALUNO_ID", "lucasp")
TOPICO_DADOS = f"inatel/{ALUNO_ID}/dados"
TOPICO_STATUS = f"inatel/{ALUNO_ID}/status"
PROJETO = "solo"

# Faixas válidas (Escopo geral, seção 3). Os sensores individuais
# (solo_bruto_1, solo_pct_2, ...) seguem a faixa da grandeza base.
FAIXAS = {
    "solo_bruto": (0, 4095),
    "solo_pct": (0, 100),
}
OBRIGATORIAS = ("solo_bruto", "solo_pct")
PADRAO_GRANDEZA = re.compile(r"^(solo_bruto|solo_pct)(_\d+)?$")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("coletor")


def validar(payload: bytes):
    """Devolve (dados, None) se a mensagem é válida ou (None, motivo) se não é."""
    try:
        dados = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        return None, f"JSON invalido ({e})"

    if not isinstance(dados, dict):
        return None, "payload nao e um objeto JSON"

    for campo in ("dispositivo", "projeto", "leituras"):
        if campo not in dados:
            return None, f"campo faltando: {campo}"

    if not isinstance(dados["dispositivo"], str) or not dados["dispositivo"].startswith("esp32-"):
        return None, f"dispositivo invalido: {dados['dispositivo']!r}"
    if dados["projeto"] != PROJETO:
        return None, f"projeto inesperado: {dados['projeto']!r}"

    leituras = dados["leituras"]
    if not isinstance(leituras, dict) or not leituras:
        return None, "leituras vazio ou nao e objeto"

    for g in OBRIGATORIAS:
        if g not in leituras:
            return None, f"grandeza faltando: {g}"

    for g, v in leituras.items():
        m = PADRAO_GRANDEZA.match(g)
        if not m:
            return None, f"grandeza desconhecida: {g}"
        # bool é subclasse de int em Python: recusar true/false explicitamente
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None, f"{g} nao numerico: {v!r}"
        lo, hi = FAIXAS[m.group(1)]
        if not lo <= v <= hi:
            return None, f"{g}={v} fora da faixa [{lo}, {hi}]"

    return dados, None


# ------------------------------------------------------------------ MQTT

def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        log.error("conexao MQTT recusada: %s", reason_code)
        return
    # A inscrição fica AQUI: on_connect roda de novo a cada reconexão,
    # então a inscrição sobrevive a quedas do broker.
    client.subscribe([(TOPICO_DADOS, 0), (TOPICO_STATUS, 0)])
    log.info("conectado ao broker; inscrito em %s e %s", TOPICO_DADOS, TOPICO_STATUS)


def on_disconnect(client, userdata, flags, reason_code, properties):
    log.warning("desconectado do broker (%s); o paho tenta reconectar sozinho", reason_code)


def on_message(client, userdata, msg):
    if msg.topic == TOPICO_STATUS:
        log.info("status do ESP: %s", msg.payload.decode(errors="replace"))
        return

    recebido_em = db.agora()
    dados, motivo = validar(msg.payload)
    if motivo:
        log.warning("DESCARTADA: %s | payload=%r", motivo, msg.payload[:200])
        return

    try:
        n = db.gravar_leituras(dados["dispositivo"], dados["projeto"], dados["leituras"], recebido_em)
        log.info("ACEITA: %s %s (%d documentos gravados)", dados["dispositivo"], dados["leituras"], n)
    except Exception as e:  # banco fora do ar, permissão, etc.
        log.error("ERRO ao gravar no banco: %s | payload=%r", e, msg.payload[:200])


def main():
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,   # API de callbacks do paho 2.x
        client_id=f"coletor-{ALUNO_ID}",
    )
    client.username_pw_set(os.getenv("MQTT_USER"), os.getenv("MQTT_PASS"))
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)

    host = os.getenv("MQTT_HOST", "127.0.0.1")
    port = int(os.getenv("MQTT_PORT", "1883"))
    log.info("conectando em %s:%d como %s", host, port, os.getenv("MQTT_USER"))
    # connect_async + retry_first_connection: se o broker ainda não subiu
    # (ex.: VM acabou de iniciar), o coletor espera em vez de morrer.
    client.connect_async(host, port, keepalive=30)
    client.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
