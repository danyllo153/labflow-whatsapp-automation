# Backlog LabFlow

> **Único lugar do "próximo"** (desde 24/10/2026 no repositório; antes ficava no Obsidian). Fases de longo prazo: o `Roadmap-V1-V6` do Obsidian. O que já foi feito, com data: [`CHANGELOG.md`](CHANGELOG.md) e [`handoff-historico.md`](handoff-historico.md). O app tem a bússola própria em [`specs/lims/rumo-do-app.md`](specs/lims/rumo-do-app.md).
> Legenda: 🤖 bot · 📱 app · 🧪 teste ao vivo · 🛠️ infra e piloto · 🎨 portfólio. "(precisa do Danyllo)" = depende de decisão, foto ou ação dele.

## ▶ Próximos passos (arrumado em 05/11/2026) — retomar daqui
> **23/12/2026:** servidor de demonstração desligado (fim da fase de teste). Itens abertos do bot, do Tailscale e do Power BI pelo túnel só voltam com um servidor novo; o que está em uso é a versão Lite.
> **05/11/2026:** sem teste ao vivo nem tarefa de portfólio em aberto; o Lite está com o Henry (design). Em aberto e com o Danyllo: Power BI online com gateway e domínio próprio antes do piloto do app (abaixo).
> **Estado em 24/10/2026 (tarde):** **v1.4.0 lançada** (23/10). Bot no ar com **263 nós** (`pre79`), banco até a migration **040** do bot e a **064** do app; cargo **Analista** (antes Operador). App com os Marcos 1 a 4, o acabamento visual e os laudos de rastreio no ar. Piloto: por enquanto só o Danyllo testa; dados em dia em lote em 23/10. Detalhe e como publicar: `docs/handoff.md` seção 0 no repositório.

### Leva final30 (07/12, Microbiologia App, Lite; pacote final30)

> Pacote final30 (`lite-20261207-1948-da37961`, zip "Microbiologia App - atualizacao 07-12 (final30).zip" no OneDrive; final29 fica de reserva). Correções de tela a partir de fotos do PC do laboratório (PR #478, sem migration).

- [x] Tanques navio (Leituras > Navios): lista em grade rótulo | campo | Excluir, com os campos alinhados e sem corte à direita; "Vence hoje" virou "De hoje", sem a largura mínima do selo (PR #478)
- [x] Pendências para o próximo turno: campo com a mesma altura e base dos botões Preparar/Esterilizar (antes 32 × 40 px) (PR #478)
- [x] Segurança aprovou; vitest com 715 testes passando; build limpo (PR #478, merge `da37961`)
- [ ] O dono atualiza o PC do laboratório com o final30 e confere as duas telas (zip no OneDrive, fora do Git)
- [ ] Próxima migration livre: 152

### Leva final29 (07/12, Microbiologia App, Lite; pacote final29)

> Pacote final29 (`lite-20261207-1332-d165472`, zip "Microbiologia App - atualizacao 07-12 (final29).zip" no OneDrive; final28 fica de reserva). Leva 4 de desempenho (PR #476, migration 151).

- [x] Leva 4: `bi.contagens` em UNION ALL (recebimento e embarque), sem o OU no join; mesmas linhas (EXCEPT ALL nos dois sentidos); Recebimento sem filtro de 344 s para 0,66 s e resumo de 431 s para 0,26 s em dados fictícios grandes; segurança aprovou sem itens (PR #476, merge `d165472`)
- [x] Testado: o Danyllo testou o final28 no PC do laboratório, tudo certo
- [ ] O final29 fica de reserva (substituído pelo final30, seção acima; não foi testado no PC do laboratório)
- [ ] Pendência: 2 testes antigos falham só depois do laço desfazer/reaplicar da 050 (`test_banco::test_le_usuarios_ficticios_do_banco_de_teste` e `test_pessoas_gestao::test_nao_deixa_o_sistema_sem_admin`); em banco recém-montado passam
- [ ] Próxima migration livre: 152

### Leva final28 (07/12, Microbiologia App, Lite; pacote final28)

> Pacote final28 (`lite-20261207-1307-c92ccf6`, zip "Microbiologia App - atualizacao 07-12 (final28).zip" no OneDrive; final27 fica de reserva). Leva de desempenho (PRs #470, #471, #472) e leva de achados do catálogo (PR #474).

- [x] Leva 1: abertura mais rápida (janela antes da 1ª cópia), sessão renova 1x por hora, fim do backup a cada minuto, restauração com `pg_restore -j 4` e `ANALYZE`, `compileall` no `montar.ps1`, uvicorn sem access log, giro de log com trava (PR #471)
- [x] Correção A: banco restaurado do G: marcado como em dia (PR #471)
- [x] Leva 2: migration 150 só com índices (a 150 repetida de achados foi retirada; a de desempenho já cria o índice de compostas(embarque_id)); pool `psycopg_pool`, espera de 5 s e 503 "Sistema ocupado"; importações pesadas em threadpool; faixa 150–199 no `CLAUDE.md` (PR #470)
- [x] Leva 3: Início e pendências de 15,8 s para 0,1 s (dados fictícios de 8 anos); listas sem ler o histórico inteiro; Drops e Coletas numa chamada; atualização pausa com a aba escondida; caixa do Arquivo numa chamada; impressão agrupada acima de 2000 linhas pede filtro ou Excel (PR #472)
- [x] Achados do catálogo D4, D21, V13, S14 e D25–D29, sem migration nova (PR #474)
- [x] O dono testou o final28 no PC do laboratório pelo zip do OneDrive: tudo certo (07/12)
- [x] Leva 4: view `bi.contagens` em UNION ALL (recebimento e embarque), migration 151 (PR #476; detalhes na seção Leva final29)
- [ ] Corrigir 2 testes antigos (esperam papel Consultor; desde 30/11 todos são Admin): `test_banco.py::test_le_usuarios_ficticios_do_banco_de_teste` e `test_pessoas_gestao.py::test_nao_deixa_o_sistema_sem_admin` (confirmar: o QA da final28 rodou com exit 0)
- [ ] Catálogo de telas: hub PR #227 a mesclar (dono: design)
- [ ] Opcional: logout contar como escrita para ir ao G: antes de 10 min
- [ ] Opcional: resumo de página até 59 s defasado

### Leva final27 (05/12, Microbiologia App, Lite; pacote final27)

> Registrado a partir dos relatórios da sessão do app do LabFlow (05/12). Pacote final27 (`lite-20261205-2229-79b7d91`), sem migration (PR #468, mesclado em 05/12).

- [x] D22: aviso de limite em linha própria (PR #468)
- [x] D23: Escolher e Confirmar da importação juntos (PR #468)
- [x] S13: dica de botão desligado abre pelo teclado, com `aria-disabled` (PR #468)
- [x] D24: estilo do botão desligado por `aria-disabled`, igual ao `:disabled` (PR #468)
- [ ] Catálogo de telas: pendências D4, D19, D20, D21, V13 e S14 (dono: design, `TELAS.md`)
- [ ] Catálogo de telas: os prints da tela 076 são de antes da correção D24 (refazer; dono: design)

### Leva final26 (05/12, Microbiologia App, Lite; pacote final26)

> Registrado a partir dos relatórios da sessão do app do LabFlow (05/12). Pacote final26 (`lite-20261205-2100-a8be674`), sem migration (PR #467, mesclado em 05/12).

- [x] S10 completo: "Próxima ação" do navio com pendência por composta ("Falta TAB da composta #12 (+3)"), ordem TAB, Coliformes, Howard (PR #467)
- [ ] Ressalva da segurança (opcional): índice em `compostas(embarque_id)` numa migration futura

### Leva final25 (05/12, Microbiologia App, Lite; pacote final25)

> Registrado a partir dos relatórios da sessão do app do LabFlow (05/12). Pacote final25 (`lite-20261205-1811-f84cc46`), sem migration (PR #465, mesclado em 05/12).

- [x] Sugestões S1 a S12: Leituras em 4 grupos; Recebido/Lançado hoje; concluir drops em lote até 50 (`POST /analises/concluir-lote`); aviso de limite nos Tanquinhos e Swab (`GET /fcoj-micro/limites-vigentes`); dica da Lixeira no Excluir; textos "Lançar resultado" e "Receber e lançar" no NFC; aviso de fim de turno; busca por navio, apelido e destino, com última busca; "Próxima ação" no cartão do navio; prévia da importação de lotes; Esc não apaga, Enter vale uma vez só, `?load=` preenche (PR #465)
- [x] Enter pula para a linha de baixo nas tabelas de digitar resultado (PR #465)
- [x] "Registrar agora" do Início retirado, a pedido do Danyllo (PR #465)
- [x] S10 "TAB individual da composta": feito na final26 (PR #467, sem migration)
- [ ] Tela de leituras de tanque não usa o concluir em lote (decisão: precisa de resultado)
- [ ] O dono testa o final25 no lab (substitui o final24)
- [ ] Catálogo de telas desatualizado: Início, Leituras, Análises (drops), Tanquinhos e Swab, NFC, Navios e importação de lotes (dono: design, `TELAS.md`)

### Leva final24 (05/12, Microbiologia App, Lite; pacote final24)

> Registrado a partir dos relatórios da sessão do app do LabFlow (05/12). Pacote final24 (`lite-20261205-1701-512603f`), PR #464, mesclado em 05/12.

- [x] Kit visual: `kit-visual.css`, Dica, BotaoIcone e `datas.ts` (PR #464)
- [x] Dicas nos botões (PR #464)
- [x] Correção dos desconexos D1 a D20 (PR #464)
- [x] Melhorias V1 a V12 (PR #464)
- [ ] O dono testa o final24 no lab (substituído pelo final25)

### Leva final23 (05/12, Microbiologia App, Lite; pacote final23)

> Registrado a partir dos relatórios da sessão do app do LabFlow (05/12). Pacote final23 (`lite-20261205-1431-e464e22`), migration 149 (PR #462, mesclado em 05/12).

- [x] TAB com uma composta por amostra junto com Coliformes e Howard, em grupos de 5 (migration 149; PR #462)
- [x] Ressalva de segurança em `rotas_apps_analise.py` (`.fetchone()[0]` sem checar None): resolvida (PR #462)
- [x] Falhas de pytest de ambiente: pytest completo 1462 passou, 0 falhou (PR #462)
- [ ] O dono testa o final23 no lab (substituído pelo final24 e final25)
- [ ] Botão "Cadastrar navio" ainda cinza (pré-existente)
- [ ] Botão Cadastrar/Salvar aparece cinza no modo escuro (pré-existente)
- [ ] Catálogo de telas desatualizado: Navios › Destinos, página do load e Compostas (TAB individual) (dono: design)

### Leva final22 (05/12, Microbiologia App, Lite; pacote final22)

> Registrado a partir do relatório da sessão do app do LabFlow (05/12). Pacote final22 (`lite-20261205-1258-fa0d807`), só front, sem migration (PR #460).

- [x] Navios › Destinos: caixinha "TAB individual (sem composta)" ao lado do texto (PR #460)
- [x] Página do load: botão "Corrigir ou excluir" (só com permissão de corrigir ou excluir registro e load com lote FCOJ), abre Corrigir recebimento com o load já buscado (PR #460)
- [ ] O dono testa o final22 no lab (substituído pelo final23)

### Leva final21 (05/12, Microbiologia App, Lite; pacote final21)

> Registrado a partir do relatório da sessão do app do LabFlow (05/12). Pacote final21 (`lite-20261205-1050-ef654bd`), migration 148 (PR #458).

- [x] Tanque terra: "Navio de destino"; "Navio atracado" só com revisão ativa; "Navio que vai embarcar" com a frota inteira (PR #458)
- [x] Nome de navio terminado em número recusado (422) (PR #458)
- [x] Nossos navios: etiqueta, Reativar e "Excluir navio" pela Lixeira (migration 148; PR #458)
- [x] Página do navio: aba "Previsão de análise" (PR #458)
- [x] Embarque FCOJ: pré-marca TAB e Howard, conta por linha e fase, compostas só com a linha completa (PR #458)
- [ ] O dono testa o final21 no lab (substitui o final20)
- [ ] Pendência do laboratório: cadastrar os navios da frota que faltam (só o nome) e excluir os criados com a viagem no nome

### Leva final20 (04/12, Microbiologia App, Lite; pacote final20)
- [x] Viagem: o rótulo mostra só o número, sem destino (o destino é por tanque) (PR #456)
- [x] Reabrir a viagem reativa o navio nos selects do Embarque e da Coletas de tanque navio (migration 147, PR #456)
- [x] 0 em contagem UFC vira "<10" (Recebimento FCOJ, Embarque, Tanquinhos) e "<1" (swab dos Tanquinhos); NFC segue a diluição (PR #456)
- [x] Menu: Desvios vira item próprio abaixo de Navios, com ícone "gráfico caindo" (PR #456)
- [x] Teste de tela: `asyncUtilTimeout` de 5 s em `testes-preparo.ts` (PR #456)
- [ ] O dono testa o final20 no lab (substitui o final19)
- [ ] A 147 também reativa navio que o cliente desativou de propósito, se ainda tiver viagem aberta: observar
- [ ] O 0 → "<10" ainda não vale nas placas TAB/Coliformes, nem em Águas e importações: perguntar ao cliente se deve valer
- [ ] O Excel e o PDF dos Tanquinhos com "<1" não têm teste automático

### Leva 04/12 (pedidos do lab, Microbiologia App, Lite; pacote final19)
- [x] Coleta de tanque terra: destino "navio que vai embarcar (sem revisão)" e coleta ligada sozinha na revisão (migration 145; PR #454)
- [x] Coleta de tanque navio: só tanques com item 129 (NFC); "2001/129" conta, "129A" e "1290" não (PR #454)
- [x] Pendências do turno: "Já resolvi" para pendência do próprio turno, no relatório e no Excel (PR #454)
- [x] Embarque: load/item com ponto de milhar gravado sem o ponto (PR #454)
- [x] Apagar folha TAB/Coliformes: "Só a folha" e "Folha e análises" (migration 146; PR #454)
- [x] Formulários de registro voltam limpos depois de gravar, com "Registrado" (PR #454)
- [x] Teste instável DesvioEmAnalise corrigido (PR #455)
- [ ] O dono testa o final19 no lab (substitui o final17)
- [ ] POST de coleta tanque navio aceita tanque sem item 129: decidir se o servidor recusa
- [ ] A Prévia da revisão (`/navios/revisao/montar` sem viagem) não lista os TT que estão esperando antes de a viagem existir
- [ ] O pacote saiu com o rótulo "-sujo" por causa de node_modules fora do Git na worktree: montar a partir de worktree limpa ou ignorar node_modules
- [ ] Pytest local: usar 127.0.0.1 em vez de localhost (IPv6 faz cada conexão levar ~10 s)

### Leva 03/12 (pedidos do lab, Microbiologia App, Lite)
- [x] Embarque pela revisão do navio, planta, botão Voltar e cores de destino (PRs #444 a #449)
- [x] Desvios: aba "Desvio em análise" e drops para Em repetição (migration 139)
- [x] Apelidos de fábrica na importação (migration 140)
- [x] Navios: sobrescrever e excluir revisão (migration 141)
- [x] Contra-amostras: descartar em lote (migration 142)
- [x] Tanquinhos e Bombas: cores de alerta e ação no app e no Excel
- [ ] O dono testa o final17 no lab (substitui o final14 da leva 02/12)
- [ ] Compostas do embarque: pular tanques de destino sem análise
- [ ] Rodar de novo com banco o `test_caixas_embarque.py` (ajustado para o app sem níveis)
- [ ] Opcional: registrar quem remove um apelido de fábrica

### Leva 02/12 (pedidos do lab, Microbiologia App)
- [x] P01 a P36 da leva 02/12 no ar (PRs #413 a #442; migrations 120 a 138; final14 testado sem perda)
- [ ] Danyllo testa o final14 no lab e atualiza o PC (pacote no OneDrive, fora do Git); depois apaga os `.bat`/`.vbs` antigos (com o dono)
- [ ] Compostas do embarque ainda não pulam os tanques ligados à amostra do embarque (precisa ligar amostra do embarque ao tanque)
- [ ] Nomes reais de navio em mensagens e testes antigos: trocar em leva própria (repositório público)
- [ ] Regras por item: o dono define depois

### Lite simples (28/11)
- [x] Onda 0: PostgreSQL 17.12 padrão e trava de versão; Lite só em 127.0.0.1 (#393)
- [x] Onda 1: entrar por nome sem senha (só na Lite), Admin vira o nome digitado (088), equipe do turno (089), nomes no laudo (086 e 087) (#396)
- [x] Onda 2: instalador "Abrir LabFlow.exe" de um arquivo, sem console e sem administrador (#400)
- [x] Tanques e Drops com tabelas lado a lado (#395); Tanques só com a tabela (#399); pendências herdadas só de turno com uso (#398); tema claro mais legível (#394 e #397)
- [ ] Atualizar o PC do laboratório com o instalador 28-11 e apagar os arquivos velhos da pasta de rede (com o dono)
- [ ] Excel no formato novo das tabelas Tanques e Drops (precisa SQL no servidor)
- [ ] Logo do topo do menu quase invisível no tema claro (detalhe)
- [ ] Plano B do instalador (lançador em C# com barra de progresso), só se os ~20 s sem janela na 1ª instalação incomodarem
- [ ] CSP da Lite: a Lite ainda não envia o cabeçalho CSP
- [ ] Aplicar o mesmo contraste no app Documentos (perguntado, sem resposta)
- [ ] Limpeza local (fora do Git): pastas temporárias de teste e worktrees já mescladas

### Varredura desktop da Lite (28/11)
- [x] PR #402: PostgreSQL esquecido de abertura anterior travava a abertura; API órfã; religar a API até 3x em 10 min
- [x] PR #403: Coletas só em Colunas; Desvios sem IT e Vídeo
- [x] PR #404: botão "Adicionar" ao turno; Lite sem WhatsApp e sem app mobile; Início reorganizado; "Sair do turno" escolhendo quem sai
- [x] PR #405: varredura de densidade para desktop (levas A a E); estufas em 2 colunas; Administração recolhível; logo, ícones e bolinhas do menu mantidos
- [ ] Próxima leva: aplicar o visual do Kit I/EA no app (manter a logo de `dados\marca`, os ícones e as bolinhas do menu)

### 🤖 Bot
- [x] **PB10 (dia da incubação) no ar** (24/10, #225, migration 038 aplicada; `bi.incubacao` conferida)
- [x] **PB8 e PB9** feitos (ver abaixo)
- [x] **Resultado do TAB pela foto** (23/10, PR #205): "+" positivo já confirmado, "—" negativo, em branco = caldo; só o novo. Testado ao vivo em 24/10 com a folha do 43701 (#10, #4, #5 negativos), com as correções do aviso de data (#246) e do item lido errado (#247, `pre79`)
- [x] **PB11, funções do recebimento de FCOJ para o app** (24/10, #244, migration 040): `registrar_recebimento` e `lancar_contagem`, com prévia e o mesmo alarme
- [x] **O bot chama a 040** (24/10, migration 041) no recebimento (`BD · Gravar recebimento`) e no lançamento de C.T/B.L, no lugar do SQL próprio (mesma regra do app)
- [x] **PB14, tanques** (24/10, migration 042): coleta, análise, leituras e placas por funções do banco, o bot já usando
- [x] **PB13, compostas, TAB, Coliformes e Howard** (24/10, migration 043), o bot já usando; falta passar as fotos de TAB/Coliformes e o TAB de tanque "completo" pelas funções
- [x] **PB15, drops e desvio de drop** (24/10, migration 044), o bot já usando
- [x] **PB12, embarque** (24/10, migration 045), o bot já usando
- [x] **PB16, recebimento de NFC** (24/10, migration 046), o bot já usando
- [x] **PB17, desvio de tanque, repetição e leitura do dia** (24/10, migration 047), o bot já usando
- [x] **Fase E no bot concluída** (24/10, migration 048, PR aberto): foto de TAB, foto de Coliformes e TAB de tanque "completo" pelas funções do banco; falta aplicar a 048 e publicar
- [x] **PB8 e PB9 no bot** (24/10, migration 049, PR #266): esterilização, água do processo, baias e linhas por frase, pelas funções da 067; 048 e 049 no ar (`pre81`). A regressão na IA está em andamento (25/10: a frase de esterilização passou)
- [x] **Baias e linhas são análise** (25/10, #271, migration 100, primeira da faixa nova 100–149): frase `analisei baia 8,9`, só Admin e Analista, prévia "análise de ..."; no ar (`pre82`)
- [x] **Regressão da IA das frases novas** (25/10): feita pelo Danyllo pelo WhatsApp (esterilização, água, baias e linhas)
- [x] **Apagar o que os testes de 24 e 25/10 gravaram** (25/10, a pedido do Danyllo, sem backup): esterilização 14 e 15 (ciclo A1095/26), água do processo 7 e baias 15 e 16, apagados de vez com trava de contagem
- [x] **TAB do load 43699 gravado à mão** (23/10): 10 compostas positivas confirmadas, feito em 13/10; criadas #87 (1-3) e #88 (4-6)
- [x] **Corrigir resultado de C.T/B.L com um comando curto** (24/10, #240, migration 039, `pre77`): `corrigir ct do load 43755 para <1 motivo ...`; motivo obrigatório para o Analista, opcional para o Admin (#238); testado ao vivo até a prévia
- [x] **Recebimento pelas funções do banco e pelo WhatsApp** (23/10, PRs #197 e #198, migrations 036 e 037, `pre75`): corrigir load/item/fábrica, lote e data, apagar lote (arquiva); testado ao vivo
- [x] **Load de teste 99902 apagado** (25/10, a pedido do Danyllo; backup antes `labflow_2026-10-25_1404.dump`): load, lote 1, a linha do laudo do app, 5 registros do histórico e 1 da lixeira de 23/10
- [x] **PB18, PB19 e PB20 do app** (25/10, #286 e #289, migrations 101, 102 e 103, no ar `pre85`; o Coliformes do embarque fica pendente até o comando): modelo do relatório na doc; embarque com vários loads e itens (`43783/43784`); Coliformes nasce com a composta do embarque e `criar_teste_da_composta` para TAB/Howard; falta testar ao vivo (embarque com dois loads e compostas do navio)
- [x] **Coliformes obrigatório** (regra do Danyllo de 25/10, migration 104, #295): embarque, toda composta; recebimento, a primeira composta de cada load; COL, toda composta; o que já estava no banco não é obrigatório
- [ ] **Relatório do dia numa função do banco** para o bot e o app, contando também água do processo, baias, linhas e esterilização (hoje o bot não conta)
- [ ] **Corrigir resultado (039) numa função geral** (`corrigir_resultado(quem, ...)`) para o app também chamar
- [ ] Registrar por frase o que hoje só o app faz: material asséptico, lote de meio (receber e trocar o em uso) e temperatura das estufas (funções do app)
- [x] **PB21, arquivo de contra-amostras** (25/10, migration 105): caixas, reserva do navio, arquivar o recebimento, descartar com sim, consultas; carga inicial da planilha fora do Git (`C:\Dev\estudos\ia\arquivo`)
- [x] **PB24, data inicial da caixa de navio** (01/11, migration 109): última amostra + 5 dias ou escolhida à mão; dela contam 1 e 2 anos; `caixa N começa em DD/MM`; no ar (`pre89`); botão **Data inicial** no app e teste ao vivo de `caixa N começa em ...` e `começa automático`: feitos (confirmado pelo Danyllo em 05/11)
- [ ] **PB21 parte 2:** a caixa do recebimento lida pela **foto** da folha e `caixa N` no próprio comando de recebimento
- [x] **PB22, pendências do dia** e **apelidos de navio** (25/10, migration 106): `pendências do dia` no bot, `vw_pendencias_do_dia` para o app; O.BLOSSOM vira o nome oficial (apelido fora do Git)
- [ ] **PB6:** canal `app` no webhook (assistente do app pelo mesmo workflow), só na Fase D do app
- [x] **C.T/B.L do recebimento de FCOJ pela foto** (25/10): lê o resultado de cada lote, traço por cima = já digitado (ignora sem comentar), só o novo, um sim; no ar (#280, `pre83`); o traço marca um bloco; falta testar ao vivo com a folha do load 43599 (lotes 9-20)
- [ ] **Fase seguinte da foto:** o "+" da confirmação (legenda com `confirmação`); TAB/Coliformes de embarque
- [ ] Ajustar o prompt da foto com o que a IA errar nas fotos reais (letra de mão, risco diagonal)
- [ ] **Regressão do prompt de texto:** repetir só as 14 frases que nunca tiveram resposta em 14/10 (46 de 60 acertadas, 0 erradas), em hora calma; depois apagar o workflow de teste do prompt pela tela do n8n
- [ ] Ampliar os testes dos nodes `Montar ...` (texto das respostas)
- [x] ~~Se as pendências do piloto voltarem a acumular: `C:\Dev\estudos\ia\em-dia-2026-10-23.sql` (ensaio com `-v fim=ROLLBACK`; o `COMMIT` em massa o Danyllo roda no servidor)~~ (cancelado em 23/12/2026: servidor desligado)

### 📱 App (sessão da nuvem)
- **LabFlow Lite** (spec 12): o Henry está ajustando o design (05/11); depois: testar o pacote nos PCs da micro (servidor = o PC ligado 24 h, Windows 10), TI com a porta 8000, Henry descompacta no G:; depois: assistente dentro do app e acesso por Wi-Fi
- [ ] 📱 **Coletor só na página Coletas** (pedido do Danyllo, 01/11; **para 02/11**, substitui a ideia de 28/10): tirar o **Registrar coleta** das páginas Tanques terra e Tanques navio; a página **Coletas** ganha uma aba para registrar a coleta de **tanque terra ou navio** (formulário igual ao de hoje); o **Coletor não vê o gráfico** da página Coletas (pendente) e **não vê mais nada** além dessa página; nela ele vê **as últimas coletas dele** e pode **excluir com motivo** ou **editar o número do tanque e a data da coleta** das próprias coletas
- [x] 📱 **Lite: telefone opcional em Nova pessoa** (01/11, feito sem migration: marcador `55000000NNNNN`) (pedido do Danyllo, 01/11): na Lite não há bot, então o telefone não é obrigatório (tela e API); conferir se `usuarios.telefone` é NOT NULL e, se for, migration **082** só para a Lite (o servidor com bot continua exigindo)
- [x] 📱 **Lite: `--redefinir-admin` com o LabFlow aberto** (01/11, feito: avisa e não redefine): hoje só abre a tela do servidor; deve avisar "feche o LabFlow em todos os PCs e rode de novo"
- [x] 📱 **Coletor só na página Coletas** (01/11, PR da sessão do app; feito: aba Registrar coleta em Coletas, fora dos tanques; Coletor só em Coletas e Turno, sem gráfico, corrige tanque e data, exclui com motivo) (pedido do Danyllo, 01/11, substitui a ideia de 28/10): tirar o **Registrar coleta** das páginas Tanques terra e Tanques navio; a página **Coletas** ganha uma aba para registrar a coleta de **tanque terra ou navio** (formulário igual ao de hoje); o **Coletor não vê o gráfico** da página Coletas (pendente) e **não vê mais nada** além dessa página; nela ele vê **as últimas coletas dele** e pode **excluir com motivo** ou **editar o número do tanque e a data da coleta** das próprias coletas
- [x] **Testado ao vivo pelo Danyllo** (27/10, tudo ok): o #339 e os gráficos novos: Lotes lidos (tocar na coluna) e Com crescimento no Recebimento FCOJ e no Embarque; marcas "também semanal" no mensal da água de consumo; um laudo físico-químico e um microbiológico (datas entre as barras, traço por bloco); Iniciar análise e No caldo e incubados do TAB e do Coliformes; compostas do navio com TAB/Coliformes/Howard; Desvios da água do processo; várias fábricas no gráfico
- [x] **#341, #343 e #344 no ar** (27/10, commit `b6be510`): "para estriar", uma linha por lote no Recebimento FCOJ e no Embarque, e os gráficos Lotes lidos e Com crescimento
- [x] **Loads de teste apagados** (27/10, pelo Danyllo: 33333 e 44444, 4 loads, 54 lotes, 9 compostas): script `~/labflow/apagar_loads_teste.sql` no servidor (fora do Git), com trava de contagem; ensaio com `-v fim=ROLLBACK`, depois `-v fim=COMMIT`, sempre `-d labflow` e com backup antes
- [x] **Ajustes depois do teste de 27/10** (#339, migrations 080 e 081, no ar): água de consumo (mensal com pH e cloro, quem coletou/analisou, laudos semanais pelo modelo), leitura só em Leituras, Desvios da água do processo, TAB/Coliformes com Iniciar análise e No caldo, compostas do navio marcáveis, várias fábricas, painel dos tanques, meios coloridos, apagar de vez a coleta excluída, atividade opcional, estufas em cartões
- [ ] Padronizar as telas (revisão de 26/10, o Danyllo escolhe a ordem): (1) cabeçalho único com ícone colorido, título, subtítulo e "← Análises" também nos Registros diários, Esterilização, Leituras, Arquivo e páginas de dados; (2) gráfico de resultado em Tanques (placas, limite da `limites_nfc`), Coliformes/Howard e Água/Baias/Linhas, tirando o Dashboard de contagem; (3) painel igual em todos os apps (Embarque abre no painel; "Não ok por fábrica/tanque"); (4) laudo sempre numa aba "Laudo"; (5) Imprimir/Excel sempre em ícone, ações da lista como botão ("abrir desvio" igual em Drops e Desvios), abas sublinhadas, cor dos números com regra (vermelho atrasado, laranja atenção, verde ok)
- [ ] Mesclar e publicar o **#322** (cores do gráfico de resultado) quando o Danyllo pedir
- [ ] Limites por análise para o gráfico (NFC recebido, tanques...): o Danyllo passa os valores; tabela com vigência no banco, valores fora do Git
- [x] **Gráficos de resultado com Chart.js** (26/10, #320, no ar): Tendência no Recebimento FCOJ, Embarque e Recebimento NFC; TAB positivos no ano
- [x] **Laudos que faltavam e contra-amostras** (26/10, #316, migration 076, no ar) e **Registros diários só em Análises, busca de load no Arquivo** (#315, no ar)
- [ ] **"Análises a fazer hoje" com as pendências**, não só as leituras: TAB/Coliformes no caldo para espalhar/estriar, confirmatório, composta esperando TAB/Coliformes (obrigatório da 104), Stress de tanque e o atrasado de outro turno em vermelho (pedido de 25/10, detalhe no rumo)
- [x] **Esterilização com ícone e cor** em cada material (ponteira, meio, frasco, água de diluição, descarte, outro; pedido de 25/10)
- [x] **Página Arquivo** (caixas, vencido em vermelho, arquivar e descartar) e os **laudos por caixa** (25 e 26/10, #305 e #316), pela migration 105 do bot
- [x] **Pedidos de 25/10 (29 itens) e o visual novo** (APP-065 a APP-067, #282, #283 e a leva 3): menu escuro com ícones, Análises com ícone e cor
  por família, Excel/Imprimir em ícone, IT, atividades com a caixa, TAB/Coliformes/Howard separados, Wort numa linha, compostas no Registrar,
  sininho, <10 no FCOJ, Relatório do dia, Dashboard, branco automático, incubação sem lotes; no ar em 25/10 (`6c041c3`, com o #285)
- [x] **Laudos novos** (26/10, #316, migration 076; modelos recebidos em 25/10; detalhe na tabela "Laudos automáticos" do rumo): Recebimento NFC (mesmo modelo do FCOJ, item 129), NFC de tanques e navios, Embarque, TAB, Coliformes e Howard; drops e estufas não têm laudo
- [x] Mostrar como pendência só o **Coliformes obrigatório** (27/10, #339: o Para fazer conta o que cada composta pede) (`vw_coliformes_pendentes.obrigatorio`, migration 104 do bot)
- [ ] **Recuperar lote apagado do recebimento** pelo Admin (`recuperar_recebimento`, 036)
- [x] **TAB / Coliformes / Howard** marcáveis na composta do embarque (27/10, #339, `app.compostas_testes`)
- [ ] Relatório do dia no formato do relatório diário do bot, quando o bot responder o PB18
- [ ] Embarque com vários loads/itens na tela, quando o bot fizer o PB19
- [x] **Compostas no Recebimento FCOJ** (24/10, APP-058): recomendado de ~5 por composta e prévia
- [x] **Laudo do Recebimento FCOJ** (24/10, APP-059, migration 070): como o papel (deitado, um lote por linha, faltantes com *), envio do modelo na aba Laudo
- [ ] **Arquivo de amostras** (bot e app): caixa de cada load ("CX: 128" na Observação do laudo), bags, potes, recebimento e embarque
- [x] **Aviso de amostra pulada** (24/10, APP-059): na prévia do registro e no Painel do Recebimento, até o lote chegar; sem "finalizar load" (decisão de 24/10)
- [x] **Fase E, E3 a E8** (24/10, APP-061): apps de Tanques, TAB/Coliformes/Howard, Drops, Embarque, Recebimento NFC e Desvios, pelas funções da 042 a 047
- [x] **E9, Instrução e vídeo** (24/10, APP-062, migration 071): abas Instrução e Vídeo em todos os apps; o Admin escreve a instrução e cola o link do vídeo (versões no banco)
- [ ] Escrever a instrução de cada app no app, como Admin (o Danyllo vai escrever, combinado em 26/10)
- [x] **Vídeos por grupo** (01/11): 9 vídeos com voz de IA (`app/tour/roteiros/`, workflow "Vídeo do tour")
- [ ] Baixar os vídeos do Actions, subir (YouTube não listado ou Drive) e colar o link na aba **Vídeo** de cada app (Danyllo, como Admin)
- [x] Botões dos destaques do Início ligados aos apps novos (24/10): "Espalhei todos", "Lançar leituras" etc. abrem o app na aba certa, com a lista marcada e o Confirmar
- [x] **Fase E, E1 e E2** (24/10, APP-057, migration 068): Páginas como tela de apps e o Recebimento FCOJ como app (painel, registrar e lançar pelas funções da 040). Próximo: E3 em diante, um app por análise, conforme o bot entregar PB12 a PB17
- [x] **Marcos 3 e 4 mesclados** (23/10): turno com atividades fixas, relatório e encerrar (#181, #183, #185), esterilização com o G4 (#188), estufas (#189), Admin de turnos/atividades/estufas (#190) e **corrigir/excluir/recuperar coleta pelo app** (APP-029, #191)
- [x] Marcos 3 e 4, acabamento visual (APP-030 a APP-034), laudo de esterilização (APP-035) e os laudos de rastreio (APP-036 a APP-043) **no ar** no servidor (23 e 24/10, migrations 054 a 064)
- [x] **APP-040, laudo de incubação e leitura** no ar (#231, migration 065), no padrão de escrita do laboratório (#233), com o lote de cada dia sozinho (#234) e a correção da data do lote em uso (#235)
- [x] **Material asséptico:** resultado pendente, "<1 em todos" e excluir dia (#236, migration 066), no ar
- [x] **Visual repaginado** no ar (#228, 24/10): menu claro, Inter, avatar, botões em pílula, blocos coloridos
- [x] **Visual, parte 2** (APP-055, 24/10): gráfico da semana, cartão das folhas no menu, largura toda e blocos mais suaves no escuro
- [x] **Início e Turno no layout do canvas** (APP-056, 24/10): cartão "Agora", destaques do dia, equipe e estufas lado a lado, "Quem fez o quê" com filtro
- [x] **▶ Fase E, o app faz tudo o que o bot faz** (pedido de 24/10): tela de apps com a busca e o filtro (E1 ✔) e Recebimento FCOJ completo (E2 ✔, #253); E3 a E8 (#264) e E9 (APP-062) feitos em 24/10. Plano e tabela "bot × app" no rumo-do-app, seção "Fase E"
- [x] Botões que gravam em lote nos destaques: abrem o app com a lista toda marcada e o "Confirmar" (decisão de 24/10)
- [x] **Drops e leituras de tanque todos marcados** e **baias e linhas só Admin e Analista** (25/10, APP-063, migration 072,
  com o GRANT das funções da 048 pedido pela sessão do bot; #272 mesclado); conferir se a 072 foi publicada (pedida à sessão do bot)
- [x] **Histórico de lotes importado** pelo Danyllo (24/10; 30 lotes de meio no app)
- [x] **Modelos em PDF dos laudos enviados** pelo Danyllo (23/10: esterilização, material asséptico, meios de cultura, fluxo laminar, limpeza de superfícies e água do processo)
- [x] **Editar e excluir clicando no app:** coletas (APP-029) e recebimento de FCOJ (migration 064, funções 036), com histórico e recuperar pelo Admin
- [x] **App no celular** pelo Tailscale e na tela inicial, em uso pelo Danyllo (conferido em 24/10)
- [x] Acabamento visual do app (APP-030 a APP-032: ícones, etiquetas, modo escuro, layout profissional)
- [ ] Ideia para depois do piloto: importar do Excel com "antes → depois" no app (tudo pelas funções, com histórico)
- [ ] Futuro: **barreiras de segurança no celular** (localização da fábrica, horário do turno, aparelho autorizado, nada guardado no aparelho; aviso de LGPD antes de ligar), depois do piloto do app
- [x] **Adicionar laudo preenchido à caixa** (pedido do Danyllo, 01/11; app: o PDF do laudo pronto, migration 085): botão na caixa de navio que não tem laudo, para as caixas da planilha mostrarem quais amostras têm; o vencimento continua o da planilha (recado no `rumo-do-app.md`)

### 🧪 Testes ao vivo (pelo WhatsApp)
- [x] **Foto da folha de TAB com resultado** do load **43701** depois da leitura: testada pelo Danyllo em 24/10, tudo certo
- [ ] Foto de **embarque com resultados** (grava só se o embarque existe; riscado não vale)
- [ ] Foto de **NFC com placa acima do limite** (ver o 🚨 e o comando de desvio)
- [ ] Testar o **Coletor** com um celular real
- [x] **Perguntar ao laboratório** se "10 x 3" ou outra notação aparece na diluição: não escrevem (Danyllo, 26/10); nada a fazer

### 🛠️ Infra e piloto
- [ ] **Power BI online com gateway** (decidido 16/10, precisa do Danyllo): no desktop, publicar o `.pbip` em "Meu workspace" (conta da faculdade), instalar o gateway em modo pessoal, credenciais do `labflow_leitura` e atualização agendada (até 8/dia); ver pelo app.powerbi.com e pelo app do celular. Não compartilhar nem "Publicar na Web". Na migração para a empresa, apagar o painel e o modelo publicados junto com a limpeza dos dados. **Não salvar** o `.pbip` depois de abrir (o Desktop tira o `$schema` dos arquivos)
- [ ] **Domínio próprio** antes do piloto do app (precisa do Danyllo)
- [ ] **Plano pago do Gemini** com teto de gasto (o 503 do plano gratuito oscila) e painel de uso da IA (decisão do Danyllo)
- [x] **Cópia do backup para fora do servidor:** cópia final feita e testada em 23/12/2026, antes de desligar o servidor
- [ ] Guardar a mensagem escrita do gestor (autorização do piloto)
- [ ] **Fim do piloto (~13/11/2026):** `fim-do-piloto.sh` e apagar os backups, só com a confirmação do Danyllo
- [ ] Apagar a branch local antiga `docs/handoff-piloto` (2 commits de 13/10 que nunca viraram PR, superados pelo handoff atual), se não precisar
- [ ] Arquivar a planilha do Google Sheets quando o plano B (workflow antigo) não for mais necessário
- [ ] Repo: padronizar autor dos commits e prefixo de branch (`feat/` vs `feature/`)
- [ ] Skills do Claude: `/novo-comando`; hook de pré-commit (acento corrompido, ID real, `.env`); ferramenta de migration (`dbmate`)

### 🎨 Portfólio
- [ ] Refazer os prints e o GIF do painel (modo claro, 10 páginas) e o carrossel do LinkedIn; postar no LinkedIn com os GIFs do README
- [x] **README completo, vídeo e GIFs** (03/11: #374, #378, #380, #381, #382): topo com o vídeo de 90 s, duas formas de usar (Completa e Lite), piloto, GIF do app e GIF do bot com prints de 03/11
- [x] **Textos do LinkedIn e página de oferta de serviços** (03/11, #374, #376, #377, em `docs/portfolio/`); LinkedIn e README de perfil do GitHub atualizados pela sessão do bot
- [x] **Vídeo de portfólio de 90 s** (03/11, #379): `10-portfolio`, com gráfico do Recebimento NFC comparando CON e TMG em Fresh (dados fictícios de `app/tour/demo-nfc.sql`)
- [x] 📱 Postar o vídeo no LinkedIn e passar o link para o README (feito, confirmado pelo Danyllo em 05/11)
- [x] 📱 GitHub: descrição e tópicos do repositório LabFlow (`postgresql`, `n8n`, `fastapi`, `react`, `whatsapp`, `power-bi`, `automacao`, `laboratorio`) e fixar no perfil (precisa do Danyllo)
- [ ] Vídeo do bot gravado no celular, opcional, com os comandos de `docs/portfolio/` (precisa do Danyllo)
- [ ] 🤖 Texto do desvio de drop termina com `(ou: não confirmou)`, que parece modelo: sugerir à sessão do bot
- [ ] Seção "Como usei IA neste projeto" revisar no README

## Especificação do LIMS (Spec-Driven Development)
- [ ] Refinar os documentos de [Especificação do LIMS](specs/lims/index.md) até `v1.0`, na ordem do `index.md`. As specs da Fase 1 (02 audit trail, 03 especificações, 04 liberação, 05 migrations) estão em v0.2; perguntas abertas que travam a v1.0: o que é *cliente* numa especificação, limites oficiais restantes, cargo Revisor, prazo de resultado ruim parado, retenção da auditoria, dbmate
- [ ] Com cada documento `v1.0`, gerar as tarefas (`LIMS-001`...) pelas regras do `guia-pratico.md`

## Fase 1 — Base de LIMS no banco (ISO/IEC 17025)
- [ ] **Audit trail**: tabela `auditoria` por triggers (quem, quando, tabela, valor antigo e novo). Já existe o `historico_alteracoes` das coletas (033)
- [ ] **Especificações**: limites por análise × produto/item/cliente, substituindo os limites fixos (B.L ≥ 50, C.T ≥ 200)
- [ ] **Revisão e liberação**: lançado → revisado → liberado, aprovação por outra pessoa *(a decidir: só Admin ou cargo novo?)*

## Fases 2 a 6 (detalhes no Roadmap-V1-V6 do Obsidian)
- [x] Fase 2 — API própria: **FastAPI** + login, começando só leitura, acesso pelo **Tailscale** (no ar desde 19/10, Fase B do app)
- [x] Fase 3 — Plataforma própria (web e celular, **React + TypeScript**): login, páginas, pendências e o turno (Fases C do app, em andamento); o WhatsApp continua como canal
- [ ] Fase 4 — Escrita pelo app (chat com o mesmo pipeline do n8n, depois formulários) = Fase D do app e o PB6
- [x] Fase 5 — IA avançada: **áudio** e **foto de laudo**, sempre com confirmação (no ar desde a v1.3.0)
- [ ] **RAG das instruções de trabalho** (IA responde citando o documento em vigor; documentos no servidor da empresa) e **laudo preenchido automaticamente** a partir dos resultados (proposta enviada ao gerente em 08/10)
- [ ] Fase 6 — Extras de LIMS: laudo PDF, meios/reagentes, equipamentos, QR code, não conformidades, Arquitetura-Navio-Futura
- [ ] Power BI no ambiente da empresa (Pro + gateway), quando o laboratório pedir, com a TI
- [ ] Guia de implantação do LabFlow para a TI da empresa

## Ideias (sem data)
- [ ] E. coli e Coliformes de amostras fora do concentrado (Coliformes-Ecoli)
- [ ] Monitoramento ambiental (Listeria / Salmonella / Agua-Processo) — exige cadastro de "pontos de coleta"

## Baixa prioridade (avaliado e descartado por ora)
- Controles-Equipamento — pelo WhatsApp, não; no app, esterilização, material asséptico, fluxo laminar e estufas já existem (falta Sanitização TMG e Troca de Filtros)

## ✅ Feito (resumo; detalhe com data e motivo no decisoes-log)
- **23/10:** v1.4.0 lançada (#186); Operador → Analista (PB7, #182, migration 035, `pre74`) e a 053 do app (check-in); pergunta curta do `tq` sem coleta (#171, `pre73`, testada ao vivo); Excel com a cara do Power BI (#166, também no PC); dados do piloto postos em dia em lote (sem leitura real; fora o recebimento NFC)
- **22/10:** corrigir/apagar coleta pelo WhatsApp com as funções do banco (#156, `pre72`; apagar arquiva), testado ao vivo; skill `bom-dia` com a hora de Brasília (#161)
- **21/10:** PB5 e PB1 no ar (#84 e #82, migrations 031 e 030); PB4 parte 1, Coletas (033 e 034); respostas das fotos objetivas (#144, `pre71`); backup do banco corrigido (#135); Excel só de leitura (#152); túnel permanente e psqlODBC no notebook; foto de TAB com tanques só com o novo (#131, `pre69`); Coliformes sem os avisos de barulho (#129, `pre68`); app: Marco 1 (APP-012 a APP-016, migration 051)
- **19 a 23/10, app:** Fase B no ar (APP-001 a APP-011, API pelo Tailscale); Marco 2 (APP-017 a APP-020, todas as páginas do Power BI e o gráfico G2); Marco 3 começado (APP-021, APP-022 e APP-022b, migrations 052 e 053)
- **19/10:** Coliformes pela foto com resultado em branco (#123, `pre67`), testado ao vivo; as Actions seguem verdes depois da troca para o Ubuntu 26
- **16 e 17/10:** folha de Coliformes pela foto (#118, `pre66`); recebimento NFC só com o novo (#105, `pre65`); TAB de tanque "completo" (#101, `pre64`); mensagem repetida descartada e NFC com o número do laudo (#94, migration 032); "todos" de uma vez e leitura antecipada (#88, `pre63`); Admin abre composta pelo TAB/Coliformes (#86, #90)
- **15/10:** v1.3.0 lançada (#80); Recebimento NFC no ar (migration 027); "coletado por" e cargo Coletor (migrations 028 e 029); teste do Coletor limpo
- **14/10:** IA resiliente (Gemini → Groq, limite diário, migration 020); leitura de laudo por foto (#47 a #53); ajuda completa (#43); fala com vírgula e milhar (#44); dados de teste apagados e `ORANGE SKY 189` unificado no `O.SKY 189`
- **13/10:** piloto de 1 mês no ar (autorizado pelo gestor), Guia-de-uso-do-bot entregue, Caderno-do-piloto; melhoria das placas importada (#40); monitor externo (healthchecks.io)
- **Até 09/10:** v1.2.0 (NFC placa a placa, desvio de tanque, relatório com ok/não ok), comando por áudio, painel em modo claro, alerta de erro no WhatsApp, Actions na v7, `CLAUDE.md`, testes dos Code nodes, regressão do prompt (`scripts/gerar-teste-prompt-ia.js`)
