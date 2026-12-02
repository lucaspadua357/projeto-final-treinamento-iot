"""CTIoT — criação do banco no MongoDB (mesmo efeito do criar_banco.js, sem mongosh).

Rodar UMA vez com um usuário ADMIN (não com o ctiot_app), de dentro de servidor/
com o venv ativo:

    python ../banco/criar_banco.py "mongodb+srv://ADMIN:SENHA@cluster0.XXXXX.mongodb.net/"

Idempotente: rodar de novo não apaga nada.
"""

import sys

from pymongo import ASCENDING, MongoClient

if len(sys.argv) != 2:
    sys.exit('uso: python criar_banco.py "mongodb+srv://ADMIN:SENHA@cluster.../"')

db = MongoClient(sys.argv[1], serverSelectionTimeoutMS=10000)["ctiot"]
existentes = db.list_collection_names()

# dispositivos: { nome, projeto, criado_em } — nome único
if "dispositivos" not in existentes:
    db.create_collection("dispositivos", validator={
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["nome", "projeto", "criado_em"],
            "properties": {
                "nome": {"bsonType": "string", "maxLength": 50},
                "projeto": {"bsonType": "string", "maxLength": 30},
                "criado_em": {"bsonType": "date"},
            },
        }
    })
    print("criada: dispositivos")
db.dispositivos.create_index([("nome", ASCENDING)], unique=True)

# leituras: série temporal { recebido_em, meta: {dispositivo, grandeza}, valor }
if "leituras" not in existentes:
    db.create_collection("leituras", timeseries={
        "timeField": "recebido_em",
        "metaField": "meta",
        "granularity": "minutes",
    })
    print("criada: leituras (time-series)")
db.leituras.create_index(
    [("meta.dispositivo", ASCENDING), ("meta.grandeza", ASCENDING), ("recebido_em", ASCENDING)],
    name="idx_consulta",
)

print("colecoes:", ", ".join(sorted(db.list_collection_names())))
print("indices de leituras:", [i["name"] for i in db.leituras.list_indexes()])