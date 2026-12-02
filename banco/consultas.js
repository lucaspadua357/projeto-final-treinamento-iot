// CTIoT — consultas do projeto de umidade do solo (equivalente ao consultas.sql)
// Rodar:  mongosh "<MONGO_URI>" banco/consultas.js
// (o ctiot_app consegue rodar todas: são só leituras)
//
// O banco guarda os horários em UTC; "timezone: FUSO" faz o agrupamento por
// hora e por dia no horário de Brasília.

const DISP = "esp32-lucasp";
const FUSO = "America/Sao_Paulo";
const HORA_MS = 3600 * 1000;
const agora = new Date();
db = db.getSiblingDB("ctiot");

function titulo(t) { print("\n===== " + t + " ====="); }
function mostrar(cursor) { cursor.forEach((d) => printjson(d)); }

// Média de solo_pct por hora (base das consultas 4 e 6)
function mediaPorHora(desde) {
  const filtro = { "meta.dispositivo": DISP, "meta.grandeza": "solo_pct" };
  if (desde) filtro.recebido_em = { $gte: desde };
  return [
    { $match: filtro },
    { $group: {
        _id: { $dateTrunc: { date: "$recebido_em", unit: "hour", timezone: FUSO } },
        media: { $avg: "$valor" },
    } },
    // $shift = LAG do SQL: pega a "media" do documento anterior na ordem da hora
    { $setWindowFields: {
        sortBy: { _id: 1 },
        output: { anterior: { $shift: { output: "$media", by: -1 } } },
    } },
    { $project: {
        _id: 0,
        hora: { $dateToString: { date: "$_id", format: "%Y-%m-%d %H:00", timezone: FUSO } },
        media: { $round: ["$media", 1] },
        variacao: { $round: [{ $subtract: ["$media", "$anterior"] }, 1] },
    } },
  ];
}

// 1) Última leitura de cada grandeza ----------------------------------------
titulo("1) Ultima leitura de cada grandeza");
mostrar(db.leituras.aggregate([
  { $match: { "meta.dispositivo": DISP } },
  { $sort: { recebido_em: -1 } },
  { $group: { _id: "$meta.grandeza", valor: { $first: "$valor" }, recebido_em: { $first: "$recebido_em" } } },
  { $project: { _id: 0, grandeza: "$_id", valor: 1,
      recebido_em: { $dateToString: { date: "$recebido_em", format: "%Y-%m-%d %H:%M:%S", timezone: FUSO } } } },
  { $sort: { grandeza: 1 } },
]));

// 2) Leituras de uma grandeza num período (últimas 24 h; mostra as 5 últimas) -
titulo("2) solo_pct nas ultimas 24 h (5 mais recentes)");
mostrar(db.leituras.find(
  { "meta.dispositivo": DISP, "meta.grandeza": "solo_pct",
    recebido_em: { $gte: new Date(agora - 24 * HORA_MS) } },
  { _id: 0, recebido_em: 1, valor: 1 }
).sort({ recebido_em: -1 }).limit(5));

// 3) Média por hora (últimas 24 h) -------------------------------------------
titulo("3) Media por hora (24 h)");
mostrar(db.leituras.aggregate([
  { $match: { "meta.dispositivo": DISP, "meta.grandeza": "solo_pct",
              recebido_em: { $gte: new Date(agora - 24 * HORA_MS) } } },
  { $group: {
      _id: { $dateTrunc: { date: "$recebido_em", unit: "hour", timezone: FUSO } },
      media: { $avg: "$valor" }, n: { $sum: 1 } } },
  { $sort: { _id: 1 } },
  { $project: { _id: 0,
      hora: { $dateToString: { date: "$_id", format: "%Y-%m-%d %H:00", timezone: FUSO } },
      media: { $round: ["$media", 1] }, n: 1 } },
]));

// 4) SECAGEM: média por hora nas últimas 48 h e variação em relação à hora anterior
titulo("4) Secagem (48 h): media por hora e variacao");
mostrar(db.leituras.aggregate(mediaPorHora(new Date(agora - 48 * HORA_MS))));

// 5) Menor e maior percentual de cada dia (últimos 7 dias) -------------------
titulo("5) Minimo e maximo por dia (7 dias)");
const DIAS = ["", "domingo", "segunda", "terca", "quarta", "quinta", "sexta", "sabado"];
mostrar(db.leituras.aggregate([
  { $match: { "meta.dispositivo": DISP, "meta.grandeza": "solo_pct",
              recebido_em: { $gte: new Date(agora - 7 * 24 * HORA_MS) } } },
  { $group: {
      _id: { $dateTrunc: { date: "$recebido_em", unit: "day", timezone: FUSO } },
      minimo: { $min: "$valor" }, maximo: { $max: "$valor" } } },
  { $sort: { _id: 1 } },
  { $project: { _id: 0,
      dia: { $dateToString: { date: "$_id", format: "%Y-%m-%d", timezone: FUSO } },
      dia_semana: { $arrayElemAt: [DIAS, { $dayOfWeek: { date: "$_id", timezone: FUSO } }] },
      minimo: { $round: ["$minimo", 1] }, maximo: { $round: ["$maximo", 1] } } },
]));

// 6) Horários das regas: horas em que a média subiu mais de 10 pontos ---------
titulo("6) Regas (variacao > +10 pontos)");
mostrar(db.leituras.aggregate([...mediaPorHora(null), { $match: { variacao: { $gt: 10 } } }]));

// 7) Resumo do período (mínimo, máximo, média e quantidade por grandeza) -----
titulo("7) Resumo das ultimas 24 h");
mostrar(db.leituras.aggregate([
  { $match: { "meta.dispositivo": DISP, recebido_em: { $gte: new Date(agora - 24 * HORA_MS) } } },
  { $group: { _id: "$meta.grandeza",
      minimo: { $min: "$valor" }, maximo: { $max: "$valor" },
      media: { $avg: "$valor" }, quantidade: { $sum: 1 } } },
  { $sort: { _id: 1 } },
  { $project: { _id: 0, grandeza: "$_id", minimo: 1, maximo: 1,
      media: { $round: ["$media", 2] }, quantidade: 1 } },
]));
