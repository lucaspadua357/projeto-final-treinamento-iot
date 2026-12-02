"""Acesso ao MongoDB (Atlas), usado pelo coletor e pela API.

O MongoClient já mantém um pool de conexões e reconecta sozinho: se o Atlas
ficar inacessível, a operação falha com ServerSelectionTimeoutError (depois de
alguns segundos) e a próxima operação tenta de novo.
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError

load_dotenv()

FUSO = ZoneInfo(os.getenv("FUSO", "America/Sao_Paulo"))

_client = None


def banco():
    """Banco 'ctiot'. A conexão é criada no primeiro uso."""
    global _client
    if _client is None:
        _client = MongoClient(
            os.environ["MONGO_URI"],
            tz_aware=True,      # datas voltam com fuso...
            tzinfo=FUSO,        # ...já convertidas para America/Sao_Paulo
            serverSelectionTimeoutMS=5000,
            appname="ctiot",
        )
    return _client[os.getenv("MONGO_DB", "ctiot")]


def agora() -> datetime:
    """Horário atual com fuso. O MongoDB guarda em UTC e o pymongo converte."""
    return datetime.now(FUSO)


def com_fuso(dt: datetime) -> str:
    """datetime -> ISO 8601 com fuso. Ex.: 2026-11-04T15:20:31.123-03:00"""
    return dt.astimezone(FUSO).isoformat(timespec="milliseconds")


# ---------------------------------------------------------------- escrita

_cadastrados: set[str] = set()


def cadastrar_dispositivo(nome: str, projeto: str) -> None:
    """Cadastra o dispositivo na primeira vez que ele aparece.
    Usa find + insert (e não upsert) porque o ctiot_app não tem permissão de update."""
    if nome in _cadastrados:
        return
    col = banco().dispositivos
    if col.find_one({"nome": nome}, {"_id": 1}) is None:
        try:
            col.insert_one({"nome": nome, "projeto": projeto, "criado_em": agora()})
        except DuplicateKeyError:
            pass  # outro processo cadastrou ao mesmo tempo; tudo bem
    _cadastrados.add(nome)


def gravar_leituras(nome: str, projeto: str, leituras: dict, recebido_em: datetime) -> int:
    """Grava um documento por grandeza.

    Os valores recebidos entram só como VALORES de campos de um dicionário
    montado aqui; nada vindo do MQTT vira operador ($...) ou consulta.
    É o equivalente às consultas parametrizadas do SQL.
    """
    cadastrar_dispositivo(nome, projeto)
    docs = [
        {"recebido_em": recebido_em,
         "meta": {"dispositivo": nome, "grandeza": g},
         "valor": float(v)}
        for g, v in leituras.items()
    ]
    banco().leituras.insert_many(docs)
    return len(docs)
