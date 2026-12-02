# Configuração do MongoDB Atlas

Banco: `ctiot`. Coleções: `dispositivos` e `leituras` (série temporal), criadas por `criar_banco.js`.

## 1. Papel e usuário da aplicação (menor privilégio)

No Atlas não se cria usuário pelo `mongosh`; é pela interface.

1. **Database Access → Custom Roles → Add New Custom Role**
   - Nome: `ctiot_app_role`
   - Ações: `find` e `insert`
   - Banco: `ctiot`, coleção: deixar em branco (todas as coleções do `ctiot`)
2. **Database Access → Database Users → Add New Database User**
   - Usuário: `ctiot_app`, autenticação por senha
   - Privilégios: **Custom Role → `ctiot_app_role`** (nada de `readWrite` nem `atlasAdmin`)

Por que só `find` e `insert`: o coletor só cadastra dispositivos e insere leituras;
a API só consulta. Sem `update`, `remove` ou `dropCollection`, um vazamento da
senha da aplicação não permite apagar ou alterar o histórico.

Para rodar o `criar_banco.js`, use um usuário separado com `dbAdmin` no `ctiot`
(ou o administrador do projeto). Esse usuário não vai para o `.env`.

## 2. Acesso pela rede

**Network Access → Add IP Address**: adicione o IP público da rede onde a VM está
(o Atlas mostra "Add Current IP Address" quando o navegador está na mesma rede).

- Em hotspot de celular, o IP público muda com frequência: quando o coletor
  der `ServerSelectionTimeoutError`, confira este item primeiro.
- `0.0.0.0/0` (qualquer IP) funciona, mas deixa o banco exposto à internet inteira,
  protegido só pela senha. Se usar, justificar no README.

## 3. Conexão

**Database → Connect → Drivers → Python**: copie a connection string
(`mongodb+srv://...`), troque `<username>`/`<password>` pelo `ctiot_app` e coloque em
`servidor/.env` (`MONGO_URI`). Se a senha tiver caracteres especiais (`@ : / ? # %`),
codifique-os (ex.: `@` vira `%40`).

## 4. Diferenças em relação à referência (MySQL), para o README

| Contrato do banco | Como foi cumprido |
|---|---|
| Leitura com dispositivo, grandeza, valor e horário | Documento `{recebido_em, meta: {dispositivo, grandeza}, valor}` na coleção de série temporal `leituras` |
| Consultas por dispositivo, grandeza e período | `find` com filtro em `meta.dispositivo`, `meta.grandeza` e `recebido_em`, usando o índice `idx_consulta` |
| Mínimo, máximo e média por período | `aggregate` com `$group` (`$min`, `$max`, `$avg`, `$sum`) |
| Usuário que só acessa o que precisa | `ctiot_app` com papel próprio: só `find` e `insert` no banco `ctiot` |
| Consultas parametrizadas | Os filtros são dicionários Python montados no código; o texto recebido (MQTT, URL) só entra como **valor** de um campo, nunca como operador ou consulta. Grandeza e dispositivo são validados antes. |
| Script de criação versionado | `banco/criar_banco.js` |
| Secagem com função de janela | `$setWindowFields` + `$shift` (equivalente ao `LAG`), em `banco/consultas.js` |

Horários: o MongoDB guarda datas em UTC; a conversão para `America/Sao_Paulo`
acontece na leitura (`tz_aware` no pymongo e `timezone` nas agregações).
