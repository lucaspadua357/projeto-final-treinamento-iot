// CTIoT — criação do banco no MongoDB (equivalente ao schema.sql da referência)
//
// Rodar UMA vez, com um usuário ADMIN (não com o ctiot_app):
//   mongosh "mongodb+srv://<cluster>.mongodb.net/" --username <admin> banco/criar_banco.js
//
// O script é idempotente: rodar de novo não apaga nada.

const BANCO = "ctiot";
db = db.getSiblingDB(BANCO);
const existentes = db.getCollectionNames();

// ---- dispositivos: um documento por ESP -----------------------------------
// { nome: "esp32-lucasp", projeto: "solo", criado_em: ISODate(...) }
if (!existentes.includes("dispositivos")) {
  db.createCollection("dispositivos", {
    validator: {
      $jsonSchema: {
        bsonType: "object",
        required: ["nome", "projeto", "criado_em"],
        properties: {
          nome:      { bsonType: "string", maxLength: 50 },
          projeto:   { bsonType: "string", maxLength: 30 },
          criado_em: { bsonType: "date" },
        },
      },
    },
  });
  print("criada: dispositivos");
}
// nome único = o UNIQUE da tabela do MySQL
db.dispositivos.createIndex({ nome: 1 }, { unique: true });

// ---- leituras: uma leitura por grandeza (mesmo "formato longo" do MySQL) --
// Coleção de SÉRIE TEMPORAL: o MongoDB agrupa internamente as leituras do
// mesmo dispositivo/grandeza por tempo, o que economiza espaço e acelera
// consultas por período.
// { recebido_em: ISODate(...), meta: { dispositivo, grandeza }, valor: 62.0 }
if (!existentes.includes("leituras")) {
  db.createCollection("leituras", {
    timeseries: {
      timeField: "recebido_em",   // horário em que o coletor recebeu (UTC no banco)
      metaField: "meta",          // o que identifica a série: dispositivo + grandeza
      granularity: "minutes",     // uma leitura por minuto
    },
  });
  print("criada: leituras (time-series)");
}
// Índice das consultas por dispositivo, grandeza e período
// (o mesmo idx_consulta do MySQL).
db.leituras.createIndex(
  { "meta.dispositivo": 1, "meta.grandeza": 1, recebido_em: 1 },
  { name: "idx_consulta" }
);

print("colecoes:", db.getCollectionNames().join(", "));
printjson(db.leituras.getIndexes().map((i) => i.name));
