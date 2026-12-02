"""API REST do CTIoT (FastAPI + MongoDB Atlas).

Rodar (com o venv ativo, dentro de servidor/):
    uvicorn api:app --host 0.0.0.0 --port 8000

--host 0.0.0.0 é obrigatório: com o padrão (127.0.0.1) a API só responde
de dentro da VM, e nem o container do Grafana nem outro computador a alcançam.
Documentação automática: http://<ip-da-vm>:8000/docs
"""

import os
from datetime import timedelta

from fastapi import FastAPI, HTTPException, Path, Query
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError

import db

LIMIAR_SECAGEM = float(os.getenv("SECAGEM_LIMIAR_PP", "0.5"))

app = FastAPI(
    title="CTIoT — Monitor de umidade do solo",
    description="Leituras do ESP32 gravadas pelo coletor (MongoDB Atlas). "
                "Horários em ISO 8601 com fuso.",
    version="1.0",
)

NOME = Path(..., description="Nome do dispositivo, ex.: esp32-lucasp", max_length=50)
HORAS = Query(24, ge=1, le=168, description="Período em horas (1 a 168)")


@app.exception_handler(PyMongoError)
def banco_indisponivel(request, exc):
    # Atlas fora do alcance (rede, IP não liberado, senha): 503 em vez de erro 500 genérico
    return JSONResponse(status_code=503, content={"detail": f"banco indisponivel: {type(exc).__name__}"})


def exigir_dispositivo(nome: str) -> None:
    if db.banco().dispositivos.find_one({"nome": nome}, {"_id": 1}) is None:
        raise HTTPException(status_code=404, detail=f"dispositivo '{nome}' nao encontrado")


# ------------------------------------------------------------- endpoints

@app.get("/api/dispositivos", summary="Lista de dispositivos cadastrados")
def listar_dispositivos():
    docs = db.banco().dispositivos.find({}, {"_id": 0}).sort("nome", 1)
    return [
        {"nome": d["nome"], "projeto": d["projeto"], "criado_em": db.com_fuso(d["criado_em"])}
        for d in docs
    ]


@app.get("/api/dispositivos/{nome}/ultima",
         summary="Última leitura de cada grandeza e idade_s (segundos desde a última)")
def ultima(nome: str = NOME):
    exigir_dispositivo(nome)
    linhas = list(db.banco().leituras.aggregate([
        {"$match": {"meta.dispositivo": nome}},
        {"$sort": {"recebido_em": -1}},
        {"$group": {"_id": "$meta.grandeza",
                    "valor": {"$first": "$valor"},
                    "recebido_em": {"$first": "$recebido_em"}}},
        {"$sort": {"_id": 1}},
    ]))

    if not linhas:
        return {"dispositivo": nome, "recebido_em": None, "idade_s": None,
                "valores": {}, "leituras": []}

    mais_recente = max(l["recebido_em"] for l in linhas)
    idade = (db.agora() - mais_recente).total_seconds()
    return {
        "dispositivo": nome,
        "recebido_em": db.com_fuso(mais_recente),
        "idade_s": max(0, round(idade)),
        # "valores": formato plano, fácil de usar num painel Stat do Grafana
        "valores": {l["_id"]: l["valor"] for l in linhas},
        "leituras": [
            {"grandeza": l["_id"], "valor": l["valor"], "recebido_em": db.com_fuso(l["recebido_em"])}
            for l in linhas
        ],
    }


@app.get("/api/dispositivos/{nome}/leituras",
         summary="Série temporal de uma grandeza no período")
def leituras(
    nome: str = NOME,
    grandeza: str = Query(..., max_length=30, description="Ex.: solo_pct"),
    horas: int = HORAS,
):
    exigir_dispositivo(nome)
    inicio = db.agora() - timedelta(hours=horas)
    docs = db.banco().leituras.find(
        {"meta.dispositivo": nome, "meta.grandeza": grandeza, "recebido_em": {"$gte": inicio}},
        {"_id": 0, "recebido_em": 1, "valor": 1},
    ).sort("recebido_em", 1)
    return [{"recebido_em": db.com_fuso(d["recebido_em"]), "valor": d["valor"]} for d in docs]


@app.get("/api/dispositivos/{nome}/resumo",
         summary="Mínimo, máximo, média e quantidade por grandeza no período")
def resumo(nome: str = NOME, horas: int = HORAS):
    exigir_dispositivo(nome)
    inicio = db.agora() - timedelta(hours=horas)
    linhas = db.banco().leituras.aggregate([
        {"$match": {"meta.dispositivo": nome, "recebido_em": {"$gte": inicio}}},
        {"$group": {"_id": "$meta.grandeza",
                    "minimo": {"$min": "$valor"}, "maximo": {"$max": "$valor"},
                    "media": {"$avg": "$valor"}, "quantidade": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ])
    return [
        {"grandeza": l["_id"], "minimo": l["minimo"], "maximo": l["maximo"],
         "media": round(l["media"], 2), "quantidade": l["quantidade"]}
        for l in linhas
    ]


@app.get("/api/dispositivos/{nome}/secagem",
         summary="Compara a média de solo_pct da última hora com a da hora anterior")
def secagem(nome: str = NOME):
    """secando = 1 quando a média da última hora caiu mais que SECAGEM_LIMIAR_PP
    pontos em relação à hora anterior (janelas móveis de 60 min)."""
    exigir_dispositivo(nome)
    agora = db.agora()
    uma_hora = agora - timedelta(hours=1)
    duas_horas = agora - timedelta(hours=2)
    na_ultima_hora = {"$gte": ["$recebido_em", uma_hora]}

    # Uma agregação só: $avg ignora null, então o $cond separa as duas janelas.
    r = next(db.banco().leituras.aggregate([
        {"$match": {"meta.dispositivo": nome, "meta.grandeza": "solo_pct",
                    "recebido_em": {"$gte": duas_horas}}},
        {"$group": {
            "_id": None,
            "media_atual":    {"$avg": {"$cond": [na_ultima_hora, "$valor", None]}},
            "media_anterior": {"$avg": {"$cond": [na_ultima_hora, None, "$valor"]}},
        }},
    ]), {"media_atual": None, "media_anterior": None})

    base = {"dispositivo": nome, "limiar_pp": LIMIAR_SECAGEM, "calculado_em": db.com_fuso(agora)}

    # Sem as duas horas de dados não dá para comparar: responde 0 e avisa.
    if r["media_atual"] is None or r["media_anterior"] is None:
        return {**base, "secando": 0, "variacao": None,
                "media_atual": None if r["media_atual"] is None else round(r["media_atual"], 1),
                "media_anterior": None, "dados_suficientes": False}

    variacao = round(r["media_atual"] - r["media_anterior"], 2)
    return {
        **base,
        "secando": 1 if variacao < -LIMIAR_SECAGEM else 0,
        "variacao": variacao,
        "media_atual": round(r["media_atual"], 1),
        "media_anterior": round(r["media_anterior"], 1),
        "dados_suficientes": True,
    }
