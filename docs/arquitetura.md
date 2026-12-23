> **Nota (v1.0.0):** as seções de "Node 1" até "IA como fallback" são um diário
> do que foi construído quando os dados ainda ficavam no Google Sheets, e
> mantêm os nomes de abas e de nodes daquela época. A arquitetura atual, com
> PostgreSQL, está em **"Arquitetura atual (1.0.0 — PostgreSQL)"**, perto do
> fim deste arquivo.

## Node 1 — Webhook (entrada)

Recebe as mensagens simulando o WhatsApp via HTTP POST. Endpoint de teste: `/webhook-test/labflow-registro`.

## Node 2 — Interpretação (Code node)

Extrai amostra, análise e data da mensagem de texto usando expressões regulares (regex).

Abordagem escolhida: regex em vez de IA nesta primeira versão, para manter o fluxo simples e previsível no MVP. IA entra na V3, para lidar com linguagem mais natural e variável.

Limitação conhecida: só reconhece mensagens em formato relativamente estruturado (ex: "Registrar amostra X, analise Y, data Z"). Mensagens muito diferentes desse padrão não são reconhecidas — resolvido na versão com IA.

## Node 3 — Validação (IF)

Verifica se os três campos obrigatórios (amostra, analise, data) foram extraídos com sucesso, usando a condição "is not empty" combinada com AND.

- Se todos os campos estão presentes → segue pela saída True (rumo à gravação no Google Sheets)
- Se algum campo está ausente (null) → segue pela saída False (rumo a uma mensagem de erro para o usuário)

**Testes realizados:**
- Mensagem completa ("Registrar amostra 2458, analise acidofilos, data 09/09/2026") → saiu corretamente pela True Branch
- Mensagem incompleta ("Registrar amostra 3000") → saiu corretamente pela False Branch, com analise e data como null

Isso confirma que o sistema não grava registros incompletos silenciosamente, conforme planejado na seção de segurança e validação do projeto.

## Node 4 — Gravação (Google Sheets)

Conectado via credencial OAuth2, configurada em um projeto próprio no Google Cloud Console (necessário porque o n8n roda self-hosted localmente via Docker, diferente do n8n Cloud que já vem com integração pré-configurada).

Planilha: "LabFlow - Dados", aba "AMOSTRAS", com colunas: ID, Amostra, Analise, Data Entrada, Status, Responsavel, Observacao.

Ação usada: "Append row in sheet" — adiciona uma nova linha a cada registro válido.

## MVP funcional — primeiro teste ponta a ponta

Fluxo completo testado com sucesso: mensagem simulada via webhook → parsing por regex → validação IF (True Branch) → gravação no Google Sheets.

Linha registrada na aba AMOSTRAS: Amostra 2458, Analise acidofilos, Data Entrada 09/09/2026, Status Pendente.

## Node 5 — Mensagem de erro (Edit Fields, caminho False)

Quando a validação falha (algum campo obrigatório ausente), monta um campo "Resposta" com uma mensagem de erro fixa, informando ao usuário que faltam dados.

Mensagem atual: genérica (não indica especificamente qual campo faltou).

Melhoria futura documentada: tornar a mensagem dinâmica, apontando exatamente quais campos (amostra, analise, data) não foram reconhecidos na mensagem original.

## MVP V1 — Concluído

Fluxo completo funcionando de ponta a ponta, testado via requisições HTTP simulando o WhatsApp:

**Cenário de sucesso** (dados completos):
- Entrada: "Registrar amostra 2458, analise acidofilos, data 09/09/2026"
- Resultado: linha gravada na planilha AMOSTRAS + resposta de confirmação retornada diretamente na chamada HTTP

**Cenário de erro** (dados incompletos):
- Entrada: "Registrar amostra 3000"
- Resultado: nenhuma gravação na planilha + mensagem de erro retornada diretamente na chamada HTTP

**Arquitetura final:**
Webhook → Code (parsing por regex) → IF (validação) → [True: Google Sheets + Edit Fields de sucesso | False: Edit Fields de erro] → Respond to Webhook

Configuração do Webhook alterada de "Respond Immediately" para "Using Respond to Webhook Node", permitindo que a resposta HTTP dependa do resultado do processamento — o mesmo padrão usado por qualquer API REST real.

## Incidente e correção — persistência de dados

O container labflow-n8n foi perdido inesperadamente (nome trocado para um aleatório pelo Docker). O workflow foi recuperado sem perdas graças ao volume n8n_data, criado desde o início.

Aproveitando o incidente, o Postgres da Evolution API (que não tinha volume configurado) foi recriado com um volume dedicado (labflow_postgres_data), prevenindo perda de dados em caso de problema semelhante no futuro.

Lição: todo container que guarda estado (n8n, Postgres) deve ter volume configurado desde a criação.

## MVP V2 — Integração real com WhatsApp (Evolution API)

Substituído o webhook simulado por integração real com WhatsApp Business via
Evolution API v2 (self-hosted, Docker + Postgres). Fluxo evoluído para:
Webhook (Evolution API) → Filter → Code (parsing regex + guards) → IF
(validação) → [True: Google Sheets + Edit Fields + HTTP Request (reply) |
False: Edit Fields erro + HTTP Request (reply erro)] → Respond to Webhook.

Adicionados ao registro: ID único por amostra (`AM-<timestamp>`, campo
`idRegistro`) e nome do responsável (`nomeContato`, extraído do `pushName`
da Evolution API), ambos gravados na planilha AMOSTRAS.

## Incidente e correção — loop de mensagens por sync de histórico

A instância `labflow` entrou em loop, reenviando mensagens antigas
(inclusive um teste de dias atrás) como se fossem novas. Causa: a instância
foi conectada primeiro ao número errado, depois reconectada ao número
correto; o histórico da conexão errada ficou persistido no Postgres, e a
cada restart a Evolution API ressincronizava esse histórico como eventos
novos.

Correção inicial: apagar a instância contaminada e recriar do zero
(`labflow2`), conectando direto no número correto.

Descoberta seguinte: mesmo numa instância nova, a sincronização de
histórico ao parear é comportamento **padrão** do protocolo WhatsApp
Multi-Device (via Baileys) — não é bug exclusivo da instância antiga.
Solução definitiva em duas camadas: (1) configuração da instância via
`/settings/set` da Evolution API (`syncFullHistory: false`, `readMessages:
false`, `alwaysOnline: false`); (2) guardas no Code node do n8n, descartando
mensagens com `fromMe: true` ou com `messageTimestamp` mais antigo que 10
minutos — tornando o fluxo resiliente a qualquer sync futuro.

## Incidente e correção — Filter descartando mensagens reais

O node Filter (condição `status is empty`) estava descartando mensagens
reais, porque o campo `status` da Evolution API às vezes já vem preenchido
(`DELIVERY_ACK`) mesmo na primeira notificação de uma mensagem legítima.
Corrigido trocando a condição para `data.message.conversation exists` — um
critério mais confiável de "isso é uma mensagem de verdade".

## Incidente e correção — resposta indo para o número errado

A confirmação de "amostra registrada" chegava no próprio número Business em
vez de voltar para quem enviou. Causa: o campo `number` do HTTP Request de
resposta usava `body.sender`, que na Evolution API representa o número **da
própria instância**, não o remetente — nome de campo enganoso. Corrigido
usando `data.key.remoteJid` (capturado no Code node como `numero`).

## Incidente e correção — planilha gravando fora do lugar

Depois de limpar linhas de teste usando "Limpar conteúdo" (em vez de
"Excluir linhas"), o Google Sheets manteve o intervalo de dados "usado"
inalterado, fazendo o Append Row gravar dezenas de linhas abaixo do
cabeçalho. Lição: sempre excluir as linhas de fato, não só o conteúdo, para
resetar o intervalo de dados da planilha.

## MVP V3 — Coleta de terra e coleta de navio, cálculo de Drops

Adicionado um node Switch (mode: Rules) logo após o Code node, roteando por
um campo `tipo` que o Code node passa a determinar (uma expressão regular
por intenção reconhecida). O fluxo, que antes tinha um único caminho
(amostra), passou a ter múltiplos branches independentes, cada um com seu
próprio trio de validação (If) e resposta (Edit Fields/HTTP Request/Respond
to Webhook).

Branch `coleta_terra`: reconhece mensagens no formato "registrar coleta
tanque terra <número> data <dd/mm/aaaa>". Grava uma linha por coleta na aba
COLETAS e calcula automaticamente 3 datas de análise de "drop" (D5, D10,
D15 — coleta + 5/10/15 dias corridos), gravadas na aba DROPS.

Branch `coleta_navio`: reconhece "Coleta navio <nome> tanques <lista
separada por vírgula> data <dd/mm/aaaa>", aceitando de 1 a 16 tanques numa
única mensagem. Gera uma linha por tanque na aba COLETAS_NAVIO e reaproveita
a mesma função de cálculo de drops do branch de terra, gravando na mesma
aba DROPS (diferenciada por colunas Tipo Tanque/Navio, sem precisar de join
entre abas na hora de consultar).

Decisão de design: os dois branches de coleta reaproveitam a mesma função
`calcularDrops(dataColeta, idColeta, tanque, tipoTanque, navio)` dentro do
Code node, parametrizada por tipo/navio, em vez de duplicar a lógica de
cálculo de data.

Branch `consulta_drops`: reconhece "drops hoje" e variações. Lê a aba DROPS
inteira (Get rows, sem filtro) e um segundo Code node ("Montar resposta
drops", Run Once for All Items) filtra as linhas com Data Prevista = hoje,
agrupa por Dia Drop e separa terra/navio.

Limitação conhecida (corrigida depois): inicialmente só o branch `amostra`
tinha validação de campos obrigatórios antes de gravar; `coleta_terra` e
`coleta_navio` gravavam mesmo com dados incompletos. Resolvido adicionando
um If de validação em cada um dos dois branches, no mesmo padrão do branch
`amostra` (ver MVP V3 — Concluído).

## MVP V3 — Concluído

Testado ponta a ponta via WhatsApp real (Evolution API):
- `coleta_terra`: mensagem completa gravada corretamente em COLETAS + 3
  linhas em DROPS, confirmação recebida com as datas de drop calculadas
  certas.
- `coleta_navio`: mensagem com 5 tanques gerou 5 linhas em COLETAS_NAVIO e
  15 linhas em DROPS (5×3), confirmação recebida com lista de tanques e
  total.
- `consulta_drops`: "drops hoje" retornou corretamente os drops pendentes
  do dia, combinando terra e navio na mesma resposta, sem precisar de join
  entre as abas.
- Validação de formato inválido testada nos dois branches de coleta, cada
  um retornando mensagem de erro específica sem gravar nada.

## MVP V4 — Rastreio de arquivo/descarte (bags de terra e potes de navio)

Nova função `calcularArquivo(dataColetaStr, idColeta, tanque, navio)` no
Code node, no mesmo padrão de `calcularDrops`, calculando uma única data de
descarte previsto (coleta + 365 dias corridos). `coleta_terra` passou a
gravar também na aba nova BAGS_TERRA; `coleta_navio` na aba nova
POTES_NAVIO (uma linha por tanque).

Dois branches de consulta novos no Switch, espelhando `consulta_drops`:
`consulta_bags` ("quais bags posso descartar hoje") e `consulta_potes`
("quais potes navio posso descartar hoje"), cada um lendo sua aba (sem
filtro) e filtrando por Data Descarte Prevista = hoje e Status != Descartado
num Code node dedicado. Consulta é só leitura — a marcação de Status como
Descartado é feita manualmente na planilha.

## MVP V4 — Concluído

Testados os quatro caminhos via WhatsApp: gravação de bag (terra),
gravação de pote (navio), consulta de bags vazia e com item pendente,
consulta de potes vazia e com item pendente — todos bateram com o
esperado.

## MVP V5 — Gerenciamento de usuários e permissões via WhatsApp

Decisão de design: em vez de uma lista de usuários fixa no código (cogitada
inicialmente, mas incompatível com um comando que precisa escrever/alterar
cargos em tempo real), os usuários e seus cargos (Admin/Operador) passaram
a viver numa aba nova USUARIOS (Numero | Nome | Nivel) no Google Sheets,
como fonte única da verdade.

Novo node Get rows USUARIOS, inserido entre Filter e Code in JavaScript,
lendo a aba inteira a cada mensagem recebida. Isso mudou o modo de execução
do Code in JavaScript de "Run Once for Each Item" para "Run Once for All
Items", já que o input principal do node passou a ser as linhas da
USUARIOS em vez do payload do webhook — que agora é referenciado
explicitamente via `$('Webhook').first().json`.

Novo branch `gerenciar_usuario` no Switch, reconhecendo o comando
"adicionar/trocar/mudar cargo <nivel> para o numero <numero> [nome
<nome>]", restrito a remetentes com Nivel = Admin na USUARIOS. Gravação via
operação "Append or Update Row" do node Google Sheets (upsert nativo,
matching column = Numero) — cria a linha se o número for novo, ou atualiza
se já existir, sem precisar de lógica condicional própria pra decidir entre
Append e Update.

Sincronização automática de nome: um segundo caminho, paralelo ao Switch
(dois fios saindo da mesma saída do Code in JavaScript, não em série),
atualiza sozinho o campo Nome de qualquer remetente já cadastrado sempre
que o pushName do WhatsApp daquela mensagem difere do que está salvo — sem
nunca criar cadastro novo por essa via.

## MVP V5 — Concluído

Testado via WhatsApp real: alteração de cargo por Admin (sucesso),
atualização de cargo já existente sem duplicar linha (upsert), cargo
inválido rejeitado, usuário Operador bloqueado de alterar cargos (inclusive
o próprio, evitando autopromoção), sincronização automática do nome
validada, e regressão dos branches antigos (amostra, coleta_navio,
consulta_drops) confirmada sem mudança de comportamento após a troca de
modo do Code node.

## Coleta de terra com vários tanques

`coleta_terra` passou a aceitar uma lista de até 8 tanques numa única
mensagem, no mesmo padrão já usado pelo `coleta_navio` (lista no Code
node + `Split Out` para gravar uma linha por tanque). Mensagem com um
tanque só continua funcionando. Com 9 ou mais tanques, a mensagem é
recusada inteira, sem gravação parcial.

Testado: lista de 3 tanques, tanque único (compatibilidade) e recusa com
9 tanques. Gravação conferida em `COLETAS_TERRA`, `DROPS` e `BAGS_TERRA`.

## Registro e consulta de análises de tanque

**Modelo de dados.** Nova aba `ANALISES` com as colunas: ID, ID Coleta,
Tanque, Tipo Tanque, Navio, Tipo Frasco, Sub-Analise, Metodo, Data
Analise, Data Pre-Leitura, Data Leitura Final, Status, Responsavel.

Cada comando de análise (frasco Normal ou Stress) gera 4 linhas por
tanque, seguindo o laudo oficial do laboratório e a prática interna:

| Sub-análise | Método | Pré-leitura | Leitura final |
|---|---|---|---|
| CT | Profundidade | — | 48h |
| BL | Profundidade | 72h | 120h |
| WORT | Profundidade | 120h | 240h |
| WORT | Superfície | 120h | 240h |

A pré-leitura de BL em 72h não consta no laudo oficial, mas é feita
internamente para identificação prévia de microrganismos, por isso é
rastreada.

**Decisão de design — um único campo Status.** Em vez de um status para
a pré-leitura e outro para a leitura final, cada linha tem um único
`Status` que descreve o estágio atual (Aguardando Pré-Leitura →
Aguardando Leitura Final → Concluído). Isso deixa a planilha mais simples
de ler e de filtrar.

**Consulta do dia.** "Quais analises de tanques terra/navio saem hoje?"
lê a aba `ANALISES` e agrupa por sub-análise + estágio (prazo em horas) +
tipo de frasco. A mesma sub-análise pode aparecer em mais de uma linha
no mesmo dia se os tanques estiverem em estágios diferentes (ex: BL 72h
para uns, BL 120h para outros). WORT Profundidade e Superfície são
juntados numa linha só, exibida como "Psicrotroficos".

**Limitação conhecida:** a palavra `navio` é obrigatória no comando de
análise de navio para diferenciar de terra sem ambiguidade. Aceitar
variações livres fica para a fase de IA.

## Permissões por cargo e bloqueio de coleta duplicada

**Número não cadastrado bloqueado.** Antes, só o `gerenciar_usuario`
checava o cargo do remetente. Qualquer número conseguia registrar e
consultar, o que foi percebido quando um analista sem cadastro usou o
bot. Agora o Code node principal checa o remetente na `USUARIOS` antes de
qualquer comando: número não cadastrado recebe uma mensagem pedindo
cadastro e nada é executado.

**Cargo Consultor.** Terceiro cargo, além de Admin e Operador: pode usar
todas as consultas, mas é bloqueado de registrar coleta e análise.

**Bloqueio de duplicata.** Antes de gravar uma coleta, um `Get rows` lê
`COLETAS_TERRA` (ou `COLETAS_NAVIO`) e um Code node checa se já existe o
mesmo tanque na mesma data de coleta (e no mesmo navio, no caso de
navio). Se algum tanque da mensagem já existir, a mensagem inteira é
recusada e a resposta informa quem já registrou. Os dois `Get rows` usam
**Always Output Data**, para a checagem funcionar com a aba vazia (ver
Bug 14 em `docs/troubleshooting.md`).

Testado: número não cadastrado bloqueado, Consultor bloqueado de
registrar e com consulta normal, duplicata recusada em terra e navio,
mesmo tanque em navios diferentes aceito.

## Conclusão de drops em lote

Novo comando "Concluir drops [D5/D10/D15] terra/navio [nome do navio]".
O fluxo lê a aba `DROPS`, filtra por Tipo Tanque + Status = Pendente +
Data Prevista = hoje (mais dia e navio, quando informados) e atualiza
todas as linhas encontradas para `Concluído` com `Update Row`. A resposta
lista os tanques e as datas de coleta concluídos.

Testado criando coletas com data retroativa (5, 10 e 15 dias atrás) para
gerar drops vencendo hoje, concluindo e confirmando que o item some da
consulta "drops hoje" em seguida.

## IA como fallback da regex (V3, parte 1)

> Na 1.0.0 os nodes citados abaixo ganharam os nomes `BD · Salvar pendência
> IA`, `Validar resposta da IA`, `IA entendeu?`, `Reenviar comando da IA?` e
> `Reenviar ao webhook`, e a pendência fica na tabela `confirmacoes` (uma
> por usuário), no lugar da aba `CONFIRMACOES_PENDENTES`. A lógica é a mesma.

**Objetivo.** Aceitar mensagens livres ("coletei os tanques 42 e 43 hoje", "quais drops tenho hoje?") sem trocar as regras de negócio, que continuam nas regex. A IA só traduz a frase num comando no formato padrão.

**Fluxo.**

```
Code in JavaScript (nenhuma regex bateu)
  → Switch (tipo = interpretar_ia)
  → Message a model Interpretar IA   Gemini, temperatura 0, resposta em JSON
  → Validar IA                        Code node: valida e monta o comando padrão
      ├─ If Tem Resposta IA            (textoResposta não vazio)
      │     ├─ true  → HTTP Request IA provisorio → Respond to Webhook14
      │     │          "🤖 Entendi: <comando> — responda sim ou não" (ou a mensagem de erro)
      │     └─ false → Respond to Webhook14 (consulta / leitura: sem texto)
      ├─ If IA Entendeu. (comando_ia não vazio)
      │     → Salvar Pendencia IA      CONFIRMACOES_PENDENTES (IDs = IA, Resumo = comando)
      └─ If Reenviar Consulta (reenviarComando não vazio)
            → HTTP Reenvio IA           consulta e concluir leitura vão direto

Resposta "sim"
  → Get rows CONFIRMACOES_PENDENTES → Processar Confirmacao
      ├─ If Tem Resposta → (com texto) HTTP Request Confirmar Resposta → Respond to Webhook
      │                  → (sem texto) Respond to Webhook direto
      ├─ If Limpar Pendencia → Limpar Pendencia
      └─ If Reenviar Comando. → HTTP Reenvio IA
            POST no próprio webhook, com labflowReenvio: true e o comando como mensagem
            → o Code node reconhece por regex e executa
```

**O que a IA reconhece.** Coleta de terra e de navio, registro de análise (normal ou stress), concluir drops, concluir leitura, troca de cargo e cinco consultas (drops, análises de terra, análises de navio, bags e potes). O Gemini devolve um JSON (`intencao`, `tanques`, `navio`, `data`, `tipo`, `dia`, `fase`, `leitura`, `analise`, `cargo`, `telefone`, `nome`), e o prompt traz 10 exemplos de mensagem com a resposta esperada.

**Decisões de design.**

- **A IA devolve texto padrão, não aciona ramos.** O `Validar IA` confere o JSON e monta o mesmo texto que uma pessoa digitaria (`registrar coleta tanque terra 42,43 data 29/09/2026`). Quem grava é a regex de sempre. Assim as regras de cargo, limite e duplicata existem num lugar só, e uma resposta errada da IA não consegue gravar nada sem passar por elas.
- **Confirmação só onde faz falta.** Gravação pede "sim". Consulta só lê a planilha, então roda direto. Concluir leitura já lista as leituras e pergunta "tem certeza?" no fluxo normal (seção de conclusão), e uma segunda pergunta da IA seria confirmar duas vezes. Por isso a leitura também vai direto.
- **Validação do que a IA devolve.** Tanques de terra só numéricos, tanques de navio número com letra opcional, limites de 8 e 16, data no formato `dd/mm/aaaa`, nome do navio obrigatório, normal ou stress obrigatório, dia de drop em D5/D10/D15. O que não passa vira mensagem de erro específica. A IA não recebe o número de telefone de ninguém, só o texto da mensagem e a data de hoje em São Paulo.
- **Permissão não é decidida pela IA.** O Code node passa `nivelAtual` ao `Validar IA`, que recusa antes do "sim" o Consultor que tenta gravar e o não-Admin que tenta trocar cargo. A barreira final continua na regex, que confere o cargo de quem enviou quando o comando é reenviado. Na troca de cargo, o código exige que o cargo (Admin/administrador, Operador, Consultor) e os dígitos do telefone apareçam na mensagem original; se a IA devolver um cargo que o usuário não escreveu, o pedido é recusado (ver Bug 23). Mudar cargo é a única ação em que um erro de interpretação vira concessão de privilégio, por isso ela tem essa conferência a mais.
- **Confirmação reaproveitada.** A pendência usa a aba `CONFIRMACOES_PENDENTES` e o `Processar Confirmacao` da conclusão de leituras, com `IDs = IA` e o comando em `Resumo`. A expiração de 10 minutos e o "não" funcionam sem código novo.
- **Sem loop.** O comando reenviado leva `labflowReenvio: true`. Se, mesmo assim, nenhuma regex o reconhecer, o Code node responde `erro_ia` em vez de mandar de novo para a IA.
- **Resposta vazia de propósito.** Depois do "sim", a única mensagem que o analista vê é a do próprio comando ("Registro de tanque terra efetuado..."). Uma mensagem intermediária ("Executando...") só poluía o chat. Os `If Tem Resposta` pulam o envio quando o texto é vazio, mas ainda respondem ao webhook (ver Bug 20).
- **Falha do Gemini.** `Retry On Fail` com 5 tentativas e 3 s entre elas, `On Error = Continue`. Se ainda falhar, o `Validar IA` reconhece o item de erro e responde "A IA está indisponível" (ver Bug 21).
- **Modelo.** Foi trocado para uma variante Flash-Lite depois de falhas frequentes de disponibilidade (menos disputada e mais barata). Modelo leve interpreta pior quando o prompt cresce, e a mitigação foi regra explícita mais exemplos (ver Bug 24).

**Ajuda por assunto (sem IA).** `comandos` e `consultar <assunto>` são resolvidos por regex num trecho do Code node, antes das demais intenções, e respondem pela mesma rota de texto simples (`erro_ia` → `HTTP Request IA provisorio`). Não passam pelo Gemini: respondem na hora e continuam funcionando se o Gemini cair. A mensagem de "não entendi" da IA ficou curta e aponta para essa ajuda, em vez de listar todos os formatos.

**Remoção do registro de amostra.** O comando `amostra <número> ...` deixou de existir na 0.8.0. O `else` final do Code node, que antes transformava qualquer mensagem em amostra, agora envia a mensagem para a IA. Os nodes do ramo `amostra` foram apagados do workflow na 0.9.0.

**Testado (29/09/2026).** Coleta de terra e de navio por frase livre, coleta sem data, saudação sem relação com comandos, "não" cancelando e limpando a pendência, "sim" sem pendência, coleta duplicada bloqueada depois do "sim", consultas (drops, análises de terra, bags, potes), pergunta ambígua ("qual análise sai hoje?") caindo na ajuda, registro de análise normal por frase livre com "sim", concluir drops e concluir leitura sem pendência do dia, troca de cargo com "sim" (Operador) e recusa de "gerente", ajuda por assunto, e regressão dos comandos por regex.

**Limitações conhecidas.** A pendência é uma só por número: uma nova mensagem entendida pela IA substitui a anterior. O modelo leve pode errar a interpretação, e por isso a confirmação mostra o comando montado antes de gravar. A prévia de datas de análise só aparece no registro de análise, não na coleta.

## Migração para o PostgreSQL (1.0.0)

**Objetivo.** Trocar só a camada de dados (Google Sheets → PostgreSQL), sem
mudar o que o usuário vê: mesmos comandos, mesmas respostas, mesma IA. O
plano completo e as decisões do schema estão em `docs/postgres-migracao.md`.

**Por que migrar.** Cada consulta lia a aba inteira (`Get rows` sem filtro)
e filtrava num Code node; no banco, vira um `WHERE` com `CURRENT_DATE`. A
planilha também quebrava com operações manuais (apagar o cabeçalho, zerar a
aba `USUARIOS`; ver Bug 22), e o módulo de suco concentrado tem relações
(load → lotes → compostas) que não cabem em abas.

**O banco.** Banco `labflow` dentro do container `labflow-postgres` que a
stack já tinha, separado do banco da Evolution API. Dois usuários:
`labflow_app` (o n8n usa, lê e escreve) e `labflow_leitura` (somente leitura,
para o DBeaver e para o Power BI). O fuso do banco é `America/Sao_Paulo`,
então `CURRENT_DATE` é o "hoje" de Brasília e o Bug 12 deixou de depender de
cada Code node. O schema está em `db/migrations/001_tanques.sql`.

**O modelo.** A coleta é o centro: drops, amostra de arquivo e análises
apontam para ela por `coleta_id`.

| Aba antiga | Tabela |
|---|---|
| `USUARIOS` | `usuarios` (telefone único e só dígitos; cargo validado por `CHECK`) |
| — | `navios` (`O.SKY 123` = nome `O.SKY` + viagem `123`) |
| `COLETAS_TERRA` + `COLETAS_NAVIO` | `coletas` (com `origem`) |
| `DROPS` | `drops` (dia 5, 10 ou 15) |
| `BAGS_TERRA` + `POTES_NAVIO` | `arquivo_amostras` (`tipo` bag ou pote) |
| `ANALISES` | `analises` |
| `CONFIRMACOES_PENDENTES` | `confirmacoes` (uma por usuário) |

**O que o banco passou a garantir.** Além das regras que continuam no
código, o banco confere de novo: cargo válido (`CHECK`), coleta duplicada
(`UNIQUE NULLS NOT DISTINCT` em origem + navio + tanque + data), vínculo
entre coleta, drop, arquivo e análise (chave estrangeira com `ON DELETE
CASCADE`), CT sem pré-leitura e Superfície só no WORT (`CHECK`). A checagem de
duplicata do workflow continua, porque é ela que responde quem já registrou;
o `UNIQUE` é a barreira final.

**No workflow.**

- 22 nodes Postgres, todos com parâmetros (`$1`, `$2`...), nunca com texto
  da mensagem concatenado no SQL.
- A coleta grava coleta + 3 drops + bag ou pote numa única instrução (`WITH
  ... INSERT`), então ou grava tudo ou nada.
- A expiração de 10 minutos é calculada pelo banco (`now() - criado_em`), o
  que elimina o parse de data em texto do bug da 0.7.0.
- Quem registrou, concluiu ou leu é guardado como usuário (`registrado_por`,
  `concluido_por`, `pre_leitura_por`, `leitura_final_por`).
- 8 blocos coloridos no canvas (entrada, consultas, coletas, análise,
  concluir, "sim"/"não", IA e cargos) e nomes padronizados: `BD ·` banco,
  `Zap ·` envia no WhatsApp, `Fim ·` responde ao webhook, `Montar resposta
  ...` formata o texto.

**Mudanças de comportamento.**

- **A análise exige coleta.** O registro liga cada tanque à coleta mais
  recente com data até a data da análise (e do mesmo navio, no navio). Se
  algum tanque não tiver coleta, nada é gravado e o bot responde que não há
  coleta e pede para registrá-la primeiro. Na planilha, a análise era
  aceita sem coleta.
- O nome do navio é separado em nome e viagem: o último número da frase é a
  viagem.

**Como foi feito.** Numa cópia do workflow (`LabFlow (Postgres)`), um ramo
por vez, começando por uma consulta simples (drops de hoje) e testando no
WhatsApp a cada troca. Testados: drops de hoje, coleta e duplicata, análise
com e sem coleta, consulta de análises, concluir leitura com "sim",
concluir drops, troca de cargo e frase livre pela IA com "sim" e com "não".
O workflow antigo ficou desativado, como plano B.

**Fluxo atual.**

```
Webhook WhatsApp
  → Filtrar mensagens válidas (fromMe = false e texto existe)
  → BD · Buscar usuários
  → Interpretar comando (Code, Run Once for All Items: guards, bloqueio de
    número não cadastrado, regex de cada intenção, checagem de cargo)
      ├─ Rotear comando (Switch)
      │    ├─ Consultas:  drops | bags | potes | análises de terra e de navio
      │    ├─ Coletas:    BD · Coleta ... já existe? → Duplicada? → BD · Gravar coleta ...
      │    ├─ Análise:    BD · Gravar análise
      │    ├─ Concluir:   BD · Concluir drops | BD · Leituras ... de hoje → BD · Salvar pendência ...
      │    ├─ Sim/Não:    BD · Buscar pendência → Processar sim ou não
      │    ├─ IA:         Gemini · Interpretar mensagem → Validar resposta da IA
      │    └─ Cargos:     Pode trocar cargo? → BD · Gravar cargo
      └─ Nome do contato mudou? → BD · Atualizar nome (paralelo, sem resposta)
  (cada ramo termina em Zap · ... → Fim · ...: HTTP Request + Respond to Webhook)
```

**Limitações e próximos passos.** O módulo de suco concentrado
(`db/migrations/002_concentrado.sql`) está em rascunho e ainda não foi
aplicado. Views para relatório (Power BI) também faltam. O backup diário
roda no servidor, mas a cópia fora dele ainda é manual.

## Módulo de concentrado (1.1.0)

**Objetivo.** Registrar pelo WhatsApp o suco concentrado (FCOJ), do recebimento ao embarque, e
gerar o **relatório diário de microbiologia**. Desenho, regras e ciclos em
[`concentrado.md`](concentrado.md); comandos em [`comandos.md`](comandos.md) (12.1 a 15).

**Modelo de dados** (migrations `002` e `004` a `010`). A ordem é sempre *recebimento → compostas → testes*.

```
loads (número + item, fábrica opcional)
  └─ recebimento_lotes (lote, data)
embarques (navio + linha + fase) ─ embarque_amostras (A1, A2... de um load)
compostas (de load OU de embarque)
  └─ composta_lotes (lote OU amostra, no máximo uma composta)
testes (TAB, COLIFORMES, HOWARD) — de exatamente um alvo: composta, tanque (coleta), lote ou amostra
contagens (C.T, B.L 72h, B.L 120h por lote ou por amostra)
```

**O que o banco faz.** `vw_compostas` junta as duas origens de composta com o rótulo
(`load 77001` ou `O.SKY 133 linha 2 fase 2`) e o prefixo (`A` nas amostras). `vw_contagens`
calcula o alarme (B.L ≥ 50, C.T ≥ 200; `<` nunca alarma) e `vw_contagens_previstas` calcula os
prazos (+2, +3, +5 dias do recebimento ou do embarque). Os checks garantem: composta de load
**ou** de embarque, teste de um alvo só, Howard par (`percentual = campos_positivos × 2`).

**No workflow.** São 159 nodes, no mesmo bloco "Concentrado" do canvas. Decisões de desenho:

- **Uma pendência para tudo o que pede "sim".** TAB, Coliformes, Howard e C.T/B.L reaproveitam a
  pendência do tipo `TAB` (tabela `confirmacoes`), com `{acao, ...}` no payload (`espalhar`,
  `negativos`, `resultado`, `abrir`, `howard`, `contagem`). Uma única gravação,
  `BD · Atualizar TABs`, executa a ação depois do "sim". O que o analista confirma é exatamente
  o que foi resolvido antes (os ids de lote/amostra vão no payload).
- **Consultas e telas compartilhadas.** As mesmas consultas do TAB servem para compostas de load,
  compostas de embarque e tanques de NFC: o rótulo vem do banco (`rotulo`, `prefixo`, `tanque`,
  `data_coleta`) e o texto é montado num lugar só.
- **A IA ainda não conhece o concentrado.** O prompt do Gemini não tem essas intenções: mensagem
  livre sobre elas cai em "comando inválido". Os comandos usam o formato padrão (regex).
- **Parser de C.T/B.L por grupos.** `ct load 77001 lote 4 deu 10, lotes 5-10 deu <10`: o texto é
  quebrado em grupos onde começa "lote(s)/amostra(s)"; cada grupo vira `{numeros, sinal, valor}`.
  Número em dois grupos, valor ausente ou lote/amostra inexistente cancelam tudo antes do "sim".
- **Relatório do dia.** Uma consulta de NFC (`BD · Relatório NFC`) e uma do concentrado
  (`BD · Relatório concentrado`), em série, e um node que monta as quatro seções. O node do
  concentrado vem **depois** de um node que devolve várias linhas: sem `executeOnce` o n8n
  rodaria a consulta uma vez por linha e o relatório sairia duplicado.
- **Fábrica opcional.** O embarque de um load antigo, que nunca foi recebido, cadastra o load
  sem fábrica; se o recebimento for registrado depois, a fábrica é preenchida.

**Como foi testado.** O SQL só roda no servidor, mas o código dos nodes foi executado fora do
n8n: o `Interpretar comando` real, extraído do arquivo exportado, rodou com dezenas de mensagens
(novas e antigas) e as telas de resposta rodaram com dados de exemplo, no navegador. Isso pegou
erros de regex e de texto antes de importar. Depois, cada etapa foi testada pelo WhatsApp.

**Limitações conhecidas.** O "✅ Feito" depois do "sim" sai antes da gravação (ver [Bug 29](troubleshooting.md));
`leitura de hoje finalizada` (liberação por analista), e-mail e Excel ainda não existem; Howard e
NFC não têm limite nem Situação; o alarme de C.T/B.L aparece na confirmação, nas consultas e no
relatório, mas não é enviado sozinho.

## Alerta de erro no WhatsApp

Antes, um ramo do bot que falhava só era percebido olhando **Executions** no n8n. Agora o n8n avisa sozinho.

Um segundo workflow, **`LabFlow · Alerta de erro`** (`LabFlow_Alerta_Erro.json`), é ligado ao bot em *Settings → Error workflow*. Quando uma execução automática do bot falha, o n8n dispara este workflow:

```
Error Trigger → BD · Buscar Admins → Montar alerta de erro → Zap · Alerta de erro
```

- **Quem recebe:** todos os usuários com cargo `Admin` na tabela `usuarios`. Nenhum telefone fica no arquivo (o repositório é público).
- **O que a mensagem traz:** workflow, node que falhou, erro (cortado em 300 caracteres), número da execução e hora de Brasília. **Nunca** o texto das mensagens dos usuários, e sequências de 8 ou mais dígitos no erro (por exemplo um telefone citado pelo banco) viram `***`.
- **Sem enxurrada:** o mesmo erro, no mesmo node, só avisa de novo depois de 10 minutos (memória do próprio workflow, `staticData`). Isso evita dezenas de mensagens quando a Evolution API reenvia uma mensagem que falha.
- **Sem Admin cadastrado:** não envia nada (e não gasta a janela de 10 minutos).
- **Limites:** só execuções automáticas disparam o Error Workflow (teste manual no editor não dispara). Se o próprio servidor, o n8n ou o WhatsApp estiverem fora do ar, o alerta também não sai: para isso o próximo passo seria um monitor externo (Uptime Kuma).

**Validado de ponta a ponta em 05/10/2026** com um workflow descartável que falha de propósito (webhook `labflow-teste-erro` → node `Falha proposital`), ligado ao alerta: a primeira falha gerou um alerta no WhatsApp do Admin com o node, o erro, a execução e a hora; a segunda, 25 segundos depois, não gerou outro (janela de 10 minutos). O webhook desse teste respondeu `200 Workflow was started` (e não 500), porque responde antes de executar o node que falha; o Error Workflow dispara do mesmo jeito.

A auditoria (`scripts/audit-workflow.py`) só cobra "Respond to Webhook" de workflows que têm Webhook; este não tem. O código do node é coberto por `tests/alerta-erro.test.js` (ver [`scripts.md`](scripts.md)).

## IA resiliente: tempo máximo, reserva e limite diário

No piloto de 13/10/2026 o Gemini respondeu `503 Service unavailable` em cerca de 1 de cada 7 chamadas, e algumas ficaram penduradas por mais de 5 minutos (sem tempo máximo, e com até 5 tentativas seguidas). Efeito: "A IA está indisponível" e áudio lento. O bot em si ficou de pé: o comando no formato padrão continuou gravando. A cadeia de IA agora é assim:

```
Texto livre:  atalho "já entendi?" → limite diário → montar pedido → Gemini 3.1 Flash Lite (20 s)
              → [falhou] Groq / gpt-oss-120b (20 s) → [falhou] Gemini 3.8 Flash (25 s) → normalizar → Validar resposta da IA
Áudio:        limite diário → Gemini (30 s) → [falhou] Whisper do Groq (25 s) → normalizar → Montar transcrição
```

- **Tempo máximo e reserva:** cada chamada tem tempo máximo de 20 a 30 s e **não repete sozinha**; se falhar, o próximo provedor é a nova tentativa (saída de erro do node HTTP). Se todos falharem, o `Normalizar` devolve `{ error }` e o bot diz que a IA está indisponível, como antes. Os provedores são independentes: o Groq não depende do Google.
- **Resposta padronizada:** o node `IA · Normalizar` converte a resposta de qualquer provedor para `{ content: { parts: [{ text }] }, provedor }`, o formato que `Validar resposta da IA` e `Montar transcrição` já liam. Por isso o resto do fluxo quase não mudou (só trata `limite` e `error`).
- **Limite diário** (migration `020_uso_ia.sql`): cada pedido de IA soma 1 em `uso_ia` (dia, pessoa, tipo) **antes** de chamar qualquer provedor, e só soma se ainda estiver dentro de **100 por pessoa e 500 no total por dia**. Passou do limite: o bot avisa "limite diário de IA atingido, use o formato do comando" e não chama ninguém. Os números estão no SQL dos nodes `BD · Limite IA texto` e `BD · Limite IA áudio`. Isto protege a cota gratuita do Gemini (limite por minuto e por dia) e qualquer custo futuro.
- **Atalho "já entendi?":** áudio cuja fala (já tratada) é um comando completo de C.T/B.L, recebimento ou compostas **não chama a IA**: segue como se a IA tivesse devolvido esse comando, e o `Validar` continua pedindo "sim" antes de gravar. Funciona mesmo com o Gemini fora do ar e economiza cota.
- **Pré-tratamento da fala** (no `Interpretar comando`, sem IA): "menor que 10" vira `<10`, "lotes 11 a 16" vira `11-16`, número por extenso vira algarismo ("cento e vinte" = 120, "um" só depois de lote/amostra/tanque), "Lod 43 699" vira `load 43699`, "ente 2655" vira `item 2655`, "fábrica AQA item 2655" vira "item 2655 fábrica AQA", lista de lotes por espaço ou "e" vira `35,36,37,38`, vírgula depois de cada palavra e milhar na transcrição (`load, 46,699,` vira `load 46699`), e o ditado de contagens ("Leitura do CT do lote 43668. Lote 3 menor que 10, lote 4 20...") vira o comando padrão. Comando que já está certo passa **sem mudar**. A IA recebe o texto já tratado.
- **Chaves:** a do Gemini fica na credencial do n8n (tipo Google Gemini/PaLM), e a do Groq numa credencial "Groq API" (cabeçalho `Authorization: Bearer ...`). Nenhuma chave no arquivo (`tests/ia-resiliente.test.js` confere).
- **Reenvio do áudio:** o node `Reenviar áudio como texto` espera o fluxo inteiro; agora com tempo de 120 s e sem derrubar a execução (a mensagem já foi tratada pelo fluxo reenviado), para não gerar alerta de erro por lentidão.
- **Privacidade:** no plano gratuito o Google (e o Groq, conferir os termos) pode usar o conteúdo para melhorar produtos. No piloto vale a autorização do gestor; para uso definitivo, plano pago com teto de gasto.

Limites do Groq no plano gratuito (tela de limites da conta, 14/10): texto **30 pedidos e 8 mil tokens por minuto, 1.000 pedidos e 200 mil tokens por dia**; áudio (`whisper-large-v3-turbo`) 20 pedidos por minuto e 28,8 mil segundos por dia. Como o prompt de texto tem alguns milhares de tokens, o Groq de texto aguenta cerca de **1 pedido por minuto**: é reserva, não principal (encurtar o prompt para o Groq é um próximo passo). O modelo `llama-3.3-70b-versatile` **não existe** nessa conta, por isso o texto usa `openai/gpt-oss-120b`.`n`nLimites conhecidos: o Groq e o Gemini 3.8 Flash entram como reserva, mas só a regressão do prompt e a medição de tempo com frases reais dizem qual vale como principal; o nome do modelo do Groq (`openai/gpt-oss-120b`, que consta na lista de limites da conta) e do Google (`gemini-3.8-flash`) deve ser conferido nas contas.
## Arquitetura no tempo do Google Sheets (resumo, até a 0.9.0)

```
Webhook (Evolution API)
  → Filter (fromMe = false AND message.conversation exists)
  → Get rows USUARIOS (lê aba inteira)
  → Code in JavaScript (Run Once for All Items — guards, bloqueio de
    número não cadastrado, parsing por regex de cada intenção, checagem
    de cargo, cálculo de drops/arquivo/análises, sinalização de
    sincronização de nome)
      ├─ Switch
      │    ├─ Registro:  coleta_terra | coleta_navio |
      │    │             análise de tanque (terra/navio)
      │    ├─ Consulta:  drops hoje | bags | potes | análises do dia
      │    │             (terra/navio)
      │    ├─ Atualização: concluir drops
      │    ├─ Confirmação: sim | não (pendência de leitura ou de comando da IA)
      │    ├─ IA:        interpretar_ia (Gemini) | erro_ia (também usado
      │    │             pela ajuda por assunto, sem IA)
      │    └─ Admin:     gerenciar_usuario
      │    (coletas passam antes por Get rows + checagem de duplicata;
      │     cada branch termina em HTTP Request → Respond to Webhook)
      └─ If sincronizarNome → Append or Update Row (USUARIOS, só Nome) —
          caminho paralelo, não retorna resposta ao WhatsApp
```

**Abas da planilha:** `COLETAS_TERRA`, `COLETAS_NAVIO`, `DROPS`,
`BAGS_TERRA`, `POTES_NAVIO`, `ANALISES`, `USUARIOS`,
`CONFIRMACOES_PENDENTES` e `Painel` (só leitura, fórmulas com `FILTER`).
A aba `AMOSTRAS` está sem uso desde a remoção do comando de amostra e
pode ser apagada.

**Regra de manutenção:** depois de qualquer mudança estrutural no fluxo
(inserir node, religar conexões), exportar o workflow em JSON e revisar
as conexões antes de dar como concluído (ver Bug 15 em
`docs/troubleshooting.md`).

Detalhes de cada branch, bugs encontrados e lições de debugging estão
documentados em `docs/troubleshooting.md`.

---

## Infraestrutura de deploy (VPS)

> **Desligada em 23/12/2026**, no fim da fase de teste. A seção fica como registro.

A partir de 21/09/2026, o LabFlow deixou de rodar em Docker local e passou
a rodar numa stack própria e isolada num VPS Linux compartilhado (cedido
por um administrador externo, que também hospeda outros serviços dele no
mesmo servidor).

**Resumo da mudança:**
- n8n, Postgres e Evolution API próprios, numa rede Docker isolada
  (`labflow-net`), sem nenhum serviço compartilhado com o resto do
  servidor.
- Nenhuma porta exposta publicamente — todo acesso administrativo (editor
  do n8n, Manager do Evolution) é feito por túnel SSH.
- Segredos (senha do Postgres, chave da API, chave de criptografia do
  n8n) gerados diretamente no servidor via `openssl`, nunca transmitidos
  por fora do terminal.
- Credencial do Evolution migrada de "chave fixa no node" para uma
  Credencial Header Auth do n8n; credencial do Google Sheets migrada de
  OAuth2 (expira a cada 7 dias em modo de teste) para conta de serviço
  (não expira).
- A lógica do workflow (nodes, regex, regras de negócio descritas acima
  nesta página) **não mudou** na migração — só a infraestrutura por trás
  dela.

A arquitetura completa da infraestrutura (diagrama de rede, gestão de
segredos, processo de migração passo a passo e troubleshooting específico
de infraestrutura) está documentada em `docs/deploy-vps.md`.
