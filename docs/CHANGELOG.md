# Changelog

Todas as mudanças relevantes deste projeto (LabFlow — automação de registro
de amostras via WhatsApp) são documentadas aqui. Formato baseado em
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

Pra detalhes de *como* cada bug foi encontrado e resolvido, ver
`docs/troubleshooting.md`. Pra entender a arquitetura atual do sistema, ver
`docs/arquitetura.md`. Pra detalhes da infraestrutura de deploy, ver
`docs/deploy-vps.md`. Este arquivo é só o resumo cronológico do que mudou.


## [Não lançado]

### Removido
- **Servidor de demonstração (23/12):** bot, API pelo Tailscale, banco, backup diário e monitor externo saíram do ar no fim da fase de teste, com cópia final testada antes. Segue em uso a versão Lite. O código e o passo a passo do deploy ficam no repositório.

### Adicionado
- **Repetição FQ no Recebimento e no Embarque FCOJ (15/12, migration 160):** lote ou amostra já registrado ganha o botão **Criar repetição** (ao lado de Salvar e Cancelar, na prévia do Registrar). A repetição é uma linha nova do laudo, com resultados próprios (C.T, B.L 72h e 120h, aceita `<10` e `>N`) e sempre "Repetição FQ" na Observação (sem número); fica em `app.repeticoes_fcoj`, sem mexer no lote, na amostra nem nas compostas. No laudo, **Editar linhas** ganha a linha da repetição com **Editar** (data e resultados) e **Excluir** (vai para a Lixeira e pode ser restaurada; excluir o lote ou a amostra leva a repetição junto). Conta como amostra normal em Atrasados e Para hoje (painéis do Recebimento e do Embarque, Leituras e Pendências), com o mesmo prazo a partir da data da análise dela. Laudo finalizado não muda (a repetição entra numa folha aberta; editar, lançar e mudar data recusam folha finalizada, com a mesma trava das distribuições de folha).
- **Laudo: "Editar linhas" e ordem por data da análise (11/12, migration 155):** no cartão da folha em preenchimento, o botão abre a lista das linhas; em cada uma, mudar a data da análise (muda o registro, então o app e o laudo ficam iguais; histórico guardado) e excluir (vai para a Lixeira por 30 dias, como em toda tela). Vale para Recebimento FCOJ, Recebimento NFC, Meios de cultura, Superfícies e Água do processo. As linhas das folhas em preenchimento saem ordenadas pela data (empate: ordem de registro); no Recebimento NFC as folhas abertas se refazem de 15 em 15. Folha finalizada não muda.

### Corrigido
- **Telas do Microbiologia App (07/12, PR #478, sem migration):** Tanques navio em grade rótulo | campo | Excluir, sem corte à direita; "Vence hoje" virou "De hoje"; campo de Pendências do próximo turno com a altura dos botões Preparar/Esterilizar (pacote final30 `lite-20261207-1948-da37961`)
- **Achados do catálogo (07/12, PR #474, sem migration):** D4, D21, V13, S14 e D25–D29 (pacote final28, `lite-20261207-1307-c92ccf6`)
- **Aviso de limite, importação e botão desligado (05/12, PR #468, sem migration):** D22 aviso de limite em linha própria; D23 Escolher e Confirmar juntos; D24 botão desligado com `aria-disabled` igual ao `:disabled`; S13 dica de botão desligado pelo teclado
- **Desconexos D1 a D20 (05/12, PR #464):** correção dos desconexos do Microbiologia App
- **Viagem do texto (05/12, PR #462):** `viagem-do-texto` devolve 404 quando a viagem não existe, no lugar de erro de servidor (ressalva do `fetchone` resolvida)
- **Viagem (04/12, PR #456):** o rótulo do navio mostra só o número da viagem; o destino fica por tanque
- **Reabrir viagem (04/12, PR #456, migration 147):** reabrir a viagem reativa o navio nos selects do Embarque e das Coletas de tanque navio
- **Testes de tela (04/12, PR #456):** `asyncUtilTimeout` de 5 s em `testes-preparo.ts`, contra a instabilidade com a máquina ocupada

### Alterado
- **Desempenho, leva 4 (07/12, PR #476, migration 151):** `bi.contagens` em UNION ALL (recebimento e embarque), sem o OU no join; mesmas linhas; pacote final29 `lite-20261207-1332-d165472`
- **Desempenho, leva 2 (07/12, PR #470, migration 150):** 6 índices novos; pool `psycopg_pool` com reset da sessão, espera de 5 s e 503 "Sistema ocupado"; importações pesadas em threadpool; `ANALYZE` após importar; faixa de migrations 150–199 no `CLAUDE.md`
- **Desempenho, leva 1 (07/12, PR #471, sem migration):** abertura abre a janela antes da 1ª cópia; sessão renova 1x por hora e não dispara cópia; contador ignora `app.sessoes`; restauração copia o dump para o disco local, `pg_restore -j 4` e `ANALYZE`; ícone refeito só se a logo muda; `compileall` no `montar.ps1`; uvicorn sem access log; giro de log com trava; correção A: banco restaurado do G: marcado como em dia
- **Desempenho, leva 3 (07/12, PR #472, sem migration):** consultas das telas que pioram com os anos. `/pendencias-hoje` e `/leituras/pendentes` leem as leituras não lidas por `NOT EXISTS` (a view `bi.contagens` junta com OU e compara tudo com tudo) e podam cada ramo com condições implicadas pela situação; as páginas passam a contar na mesma consulta da página (`count(*) OVER ()`), podam a data prevista antes de agrupar por lote e aceitam `resumo=false` e `tudo=true` (até 2000 linhas numa chamada; impressão, Dashboard e telas agrupadas deixam de fazer 10 chamadas); o detalhe das bags de uma caixa vem numa chamada (`/arquivo/bags-da-caixa/{numero}`); a atualização automática das telas pausa com a aba escondida (`atualizacaoAutomatica.ts`)
- **Próxima ação do navio por composta (05/12, PR #467, sem migration):** S10 completo, com a pendência por composta na ordem TAB, Coliformes, Howard
- **Kit visual e dicas nos botões (05/12, PR #464):** `kit-visual.css`, componentes Dica e BotaoIcone, `datas.ts`; dicas nos botões do Microbiologia App
- **Melhorias V1 a V12 (05/12, PR #464)**
- **Sugestões S1 a S12 (05/12, PR #465, sem migration):** Leituras em 4 grupos; Recebido/Lançado hoje; concluir drops em lote até 50; aviso de limite nos Tanquinhos e Swab; dica da Lixeira; textos do NFC; aviso de fim de turno; busca por navio, apelido e destino; "Próxima ação" no cartão do navio; prévia da importação de lotes; Esc, Enter e `?load=`
- **Enter nas tabelas de digitar resultado (05/12, PR #465):** Enter pula para a linha de baixo
- **TAB com uma composta por amostra (05/12, PR #462, migration 149):** o TAB individual gera uma composta por amostra junto com Coliformes e Howard em grupos de 5; a amostra não entra em duas compostas da mesma análise; desfazer recusa se houver conflito (com `forcar=1` guarda backup)
- **API de compostas (05/12, PR #462):** `POST /analises/embarque/compostas` aceita `tab_1x1`; novo `compostas-sugeridas?analise=`; `sugestao-analises` devolve `tab_1x1` e `texto_grupos`; amostras trazem `compostas[]`; PUT de testes responde 409 nos conflitos
- **Tela Compostas (05/12, PR #462):** o destino TAB individual mostra as duas partes (TAB por amostra; Coliformes e Howard em grupos de 5), com um só Revisar
- **Tanque terra (05/12, PR #458):** destino "Navio de destino"; "Navio atracado" só com revisão ativa; "Navio que vai embarcar" lista a frota inteira, com o desativado marcado
- **Cadastro de navio (05/12, PR #458):** nome terminado em número recusado (422)
- **Resultado UFC (04/12, PR #456):** 0 em contagem vira "<10" (Recebimento FCOJ, Embarque, Tanquinhos) e "<1" (swab dos Tanquinhos); NFC segue a diluição
- **Menu (04/12, PR #456):** Desvios vira item próprio abaixo de Navios

### Adicionado
- **Página do load (05/12, PR #460):** botão "Corrigir ou excluir" (só com permissão e load com lote FCOJ), abre Corrigir recebimento com o load já buscado
- **Navios › Destinos (05/12, PR #460):** caixinha "TAB individual (sem composta)" ao lado do texto
- **Nossos navios (05/12, PR #458, migration 148):** etiqueta Atracado, Ativo ou Desativado, Reativar e "Excluir navio" pela Lixeira (recusa se houver amostra, coleta, embarque, caixa, água ou anexo)
- **Previsão de análise (05/12, PR #458):** aba na página do navio com meios FCOJ e NFC, água de diluição em frascos de 90 ml, UPEB e Chr. ES arredondados para cima, Caldo/Meio BAT por amostra TAB
- **Embarque FCOJ (05/12, PR #458):** pré-marca TAB e Howard pela revisão; conta amostras esperadas × registradas por linha e fase; sugere compostas só com a linha completa, com botão "Ir para as compostas"
- **Coleta de tanque terra e navio (04/12, PR #454, migration 145):** destino "navio que vai embarcar (sem revisão)" com navio da lista e viagem digitada, coleta ligada sozinha ao criar a revisão; coleta de tanque navio lista só os tanques com item 129 (NFC)
- **Pendências do turno (04/12, PR #454):** "Já resolvi" para pendência passada no próprio turno, com quem e quando no relatório e no Excel
- **Apagar folha TAB/Coliformes (04/12, PR #454, migration 146):** aviso com as amostras em caldo e "Só a folha" ou "Folha e análises" (a segunda oculta das listas; a Lixeira restaura)
- **Formulários de registro (04/12, PR #454):** voltam limpos depois de gravar, com "Registrado" no topo
- **Correção (04/12, PR #454):** load e item com ponto de milhar gravados sem o ponto, no embarque
- **Correção (04/12, PR #455):** teste instável de DesvioEmAnalise corrigido (era o teste, não o código)
- **Embarque e navios (03/12, PRs #444 a #449):** Registrar pela revisão do navio (Linha e Fase, tanques, amostras A1 a A5, "Digitar à mão"); planta com grade simétrica e quadros no formato da revisão; sobrescrever revisão e "Excluir revisão" (migration 141)
- **Desvios (03/12, migration 139):** aba "Desvio em análise" (rascunho; Finalizar vai para Laudo e Histórico); desvios dos drops vão para Em repetição
- **Apelidos de fábrica (03/12, migration 140):** guardados no banco e tela "Apelidos de fábrica" na importação de planilhas
- **Arquivo (03/12, migration 142):** descarte de contra-amostras em lote ("Descartar e liberar")
- **Telas (03/12):** botão "← Voltar" nas páginas internas; formulários alinhados
- **Navios (02/12 e 03/12, PRs #413 a #442):** cadastro e revisão por arquivo com leitor; montagem de amostras por destino; Destinos; aba Navios; página do navio (Planta, Revisões, Anexos); coleta por botões; tanque terra prévia/definitivo; embarque Fase/Linha 1 a 9; compostas sugeridas; água dos navios; filtros TAB/Coli; contra amostra automática
- **Laudos (02/12 e 03/12, PRs #413 a #442):** Coliformes, água, meios e contra amostra; CIPs; Tanquinhos/Swab e Admin › Limites; Desvios (laudo novo e histórico); Bombas (importar/exportar); Água FQ (pH/CRL); modelos novos de laudo pela tela "Trocar o modelo (PDF)"
- **Recebimento e usuários (02/12 e 03/12, PRs #413 a #442):** faixas do recebimento; arquivado só à mão; usuários editar e excluir; "quem leu" nas leituras; estufas Painel/Field; NFC desde 2018 e fábricas; e-mail do Relatório do dia pelo Outlook
- **Leituras (02/12 e 03/12, migrations 120 a 138):** número do ciclo de esterilização; B.L 72h aos 48h; TAB estriado; drops em prévia
- **Correção (03/12, PR #442):** envio da revisão por arquivo e telas (auditoria do final13, que saiu com erro e foi substituído pelo final14)
- **Tanquinhos de FCOJ: importar o histórico das bombas** (02/12, C34, migration 127): botão "Importar planilha" com prévia e Confirmar, sem duplicar ao reimportar, desfazível pela Lixeira; "<10" entra com o sinal; as importadas não vão para o laudo
- **Lite: botão Adicionar ao turno e Sair do turno** (28/11, #404): Lite sem WhatsApp e sem app mobile; Início reorganizado; "Sair do turno" ao lado do Adicionar, escolhendo quem sai
- **Instalador da Lite de um arquivo, sem console** (28/11, #400): "Abrir LabFlow.exe" extrai no PC (`%LOCALAPPDATA%\LabFlowLite`), cria o atalho com `pythonw`, atualiza trocando um arquivo e não pede administrador; cerca de 30 s para instalar, abrir e atualizar
- **Lite: entrar por nome, sem senha** (28/11, #396, migrations 086 a 089): só no modo Lite; o Admin vira o nome digitado (088); equipe do turno com quem colocou (089); nomes no laudo (086 e 087)
- **Lite: PostgreSQL 17.12 padrão e trava de versão** (28/11, #393); a Lite escuta só em 127.0.0.1
- **Tanques e Drops com tabelas lado a lado** (28/11, #395): uma linha por tanque ou coleta, análises em colunas, no modelo do Recebimento NFC
- **Tanques só com a tabela** (28/11, #399): sem gráfico de tendência e sem o cartão "Por situação"
- **Skill `/revisar-pr`** (07/11): revisão por agentes com contexto zerado (domínio, segurança/LGPD, n8n e migrations, app back e front) antes de mesclar; só lê e relata. Modelo para outros projetos em `docs/revisao-por-agentes.md`. Ideia vinda do `google/elephant-goldfish-model`.
- **Vídeo de portfólio de 90 s** (03/11, #379): roteiro `10-portfolio` do tour, com o dia a dia do analista (Início, Leituras, relatório do dia e gráfico de tendência do Recebimento NFC comparando CON e TMG em Fresh); os dados fictícios do gráfico vêm de `app/tour/demo-nfc.sql`, carregado só no banco de teste do workflow
- **README refeito** (03/11, #374, #378, #380, #382): vídeo de 90 s no topo, "Em resumo", duas formas de usar (Completa e Lite), piloto, funcionalidades do app, arquitetura com API e React, números atualizados e GIF novo do bot; textos do LinkedIn e página de oferta de serviços em `docs/portfolio/`
- **Um vídeo por grupo do app** (01/11): o tour guiado com voz de IA virou **9 vídeos** de 2 a 4 minutos (Início e Turno; NFC; FCOJ concentrado; TAB, Coliformes e Howard; Drops e Desvios; Águas e superfícies; Registros diários; Leituras, Coletas e Arquivo; Administração), cada um mostrando todas as abas das telas do grupo, com capa e fim próprios, além do tour geral. Os vídeos **usam** as funções: busca, filtros com etiquetas, comparar fábricas, trocar as visões dos gráficos e dashboards, tocar numa coluna, **Exportar Excel**, imprimir, abrir a página do load/navio, **Importar CSV** dos meios e o Excel das leituras do dia. O workflow "Vídeo do tour" gera todos em paralelo ou só o escolhido; os vídeos vão para a aba **Vídeo** de cada app. Roteiros em `app/tour/roteiros/`.
- **Laudo em PDF na caixa de navio da planilha** (01/11, migration **085**, que troca a 084): as caixas que vieram da planilha (carga inicial) não têm laudo gerado pelo app. Na caixa, **Subir o laudo (PDF)** guarda o laudo pronto que já existe (até 10 MB, só no banco) e o botão **Laudo** passa a abrir esse PDF, como as outras caixas abrem a folha do laudo de contra-amostra. **Trocar o PDF do laudo** sobe outro (o antigo fica no banco). Admin e Analista. A 084 (digitar o conteúdo da caixa) não era o pedido: a tabela dela sai na 085.
- **Data inicial da caixa de navio no Arquivo** (01/11, PB24 do bot): a caixa de navio mostra a **data inicial** (a última amostra do navio + 5 dias, ou a escolhida à mão), de onde contam o 1 ano do pote e os 2 anos do FCOJ. O botão **Data inicial** escolhe outra data e mostra a prévia com o descarte que ela vai dar antes do Confirmar; **Voltar à automática** desfaz. Usa a função do bot `arquivo_data_inicial_navio` (Admin e Analista). Migration **083** repete o GRANT da função do lado do app, como a 074.
- **Apagar folha de laudo de vez** (01/11, migration **082**): em todo laudo (incubação, branco do dia, esterilização, material asséptico, águas, NFC, TAB, contra-amostra...), o **Admin** tem o botão **Apagar**, com um Confirmar. A folha sai do banco; o que estava nela continua nas telas de análise, mas fica fora do laudo e não volta para nenhuma folha. O **Refazer folha** também passa a apagar a folha antiga, que ficava guardada como excluída.
- **Prazo de guarda dos laudos** (01/11): o app lê no rodapé do modelo enviado o prazo de guarda ("período mínimo de 1 mês"). A folha finalizada que passou desse prazo sai da lista, o laudo avisa quantas saíram, e o Admin as apaga de uma vez com **Apagar as vencidas**. O arquivo mostra "guardar por no mínimo ...". Laudo sem a frase no modelo não vence.
- **Excel das leituras do dia** (01/11): botão **Exportar Excel** nas Leituras do dia (`GET /relatorio-do-dia/excel?dia=`): aba **Resumo** (dia, leituras, lidas, não ok, falta ler, quem finalizou) e uma aba por bloco (FCOJ Recebimento, FCOJ Embarque, NFC Tank farm, NFC Navio, Desvios), uma linha por leitura com o resultado e a situação (Lido, Não ok, Falta ler), com filtro no cabeçalho
- **Recebimento NFC com C.T e B.L lado a lado** (01/11): a tabela da página tem uma linha por load, lote e amostra, com as colunas **C.T 48h**, **B.L 72h** e **B.L 120h** já com a diluição, igual ao Recebimento FCOJ e ao Embarque (também no Excel); a situação da linha é a pior das três ou **Lido** quando as três foram lidas; o gráfico continua por análise
- **Lite oculta** (01/11): a janela preta aparece só na primeira vez em cada PC (preparo e senha do primeiro acesso); depois o LabFlow abre oculto, com o **ícone perto do relógio** (Abrir, Endereço para os outros PCs, Encerrar) e avisos em janelinha; a senha provisória não fica mais no `lite.log`
- **LabFlow Lite** (01/11, spec 12): o app inteiro rodando da pasta de rede G:, com a **marca da instalação** em `dados\marca` (nome, logo, cores e estilo extra, lidos ao abrir e mantidos nas atualizações; os laudos seguem nos modelos da empresa); sem servidor nem Docker: `Abrir LabFlow.bat` (o primeiro PC vira o servidor com PostgreSQL local; os outros abrem o navegador nele), cópia do banco no G: a cada minuto e ao fechar, backup diário de 30 dias, troca de servidor quando um PC cai, migrations aplicadas sozinhas na atualização, banco começando vazio com Admin provisório; pacote montado e testado no Windows pelo GitHub Actions (`app-lite.yml`)
- **Busca de rastreio no topo** (01/11): digite um load, tanque ou navio e aparece tudo dele: recebimento de FCOJ e de NFC, embarque, tanques terra e de navio e o arquivo de contra-amostras, inclusive o já descartado; as páginas do load, do navio e do tanque mostram em que caixa a contra-amostra está ou esteve (`GET /busca`)
- **Ajustes depois de testar o app** (27/10, PR #339, migrations **080** e **081** do app):
  - **Água de consumo:** no **mensal**, os pontos marcados "também semanal" medem **pH e cloro** e a coleta mensal vale como a semanal (entra nos laudos físico-químico e microbiológico só com esses pontos); na leitura, **quem coletou**, **quem analisou** e a data e hora da análise (guardados à parte para a físico-química e a microbiológica); nos laudos semanais o cabeçalho é achado no **próprio modelo** enviado e cada parte (dia, mês, ano, hora, minuto, nome) vai no seu espaço, as colunas se ajustam às linhas do modelo, o "-" impresso nas observações some das linhas vazias e a folha finalizada leva o **traço em cada bloco**; salvar o nome do ponto com o **disquete**; a coleta com o **Registrar coleta** verde, separado dos pontos
  - **Água do processo:** aba **Desvios** no lugar do gráfico (a coleta com crescimento, com os pontos e os valores; encerrar com a ação feita)
  - **TAB e Coliformes:** **Iniciar análise** (as compostas que vão para o caldo), **No caldo e incubados** (o que está na estufa) e o **Para fazer** com os cartões clicáveis; "Atrasados" é o que espera o caldo, contando só o que cada composta **pede**: recebimento, TAB em todas e Coliformes na primeira de cada load (na COL, em todas); navio, o que foi marcado
  - **Embarque FCOJ:** cartões **TAB / Coliformes / Howard** ao criar as compostas e ao lado de cada composta dos últimos 30 dias
  - **Comparar fábricas:** as pílulas de fábrica marcam **várias** de uma vez (Recebimento, Embarque, NFC e o gráfico)
  - **Coletas excluídas:** o Admin **apaga de vez**, com motivo (o rastro fica no histórico)
  - **Atividade fixa opcional:** a pessoa escolhe o dia em que faz e, se não fizer, não passa para o turno seguinte
- **Água de consumo** (27/10, migration 079 do app): página nova em Águas e superfícies com **Santos** e **TMG (Guarujá)**, cada um com **Mensal** (C.T 48 h, B.L 120 h, Coliformes totais e E.coli P/A) e **Semanal** (pH, cloro livre e observação, e Coliformes e E.coli), e o botão **Registrar água do navio** (TEC e COZ, com o navio e a viagem; histórico embaixo, uma folha por navio). Pontos editáveis pelo Admin (no repositório só "Ponto 1"...), **limites** de C.T, B.L, pH e cloro editáveis pelo Admin (no repositório só valores fictícios). O resultado é lançado na aba **Leituras** (bag em 24 h, C.T 48 h, B.L 120 h; pH e cloro na hora), com a prévia e o Confirmar, e o que passou do limite aparece em vermelho. Laudos: o **mensal** (o mesmo modelo para as duas unidades e para os navios), a **físico-química** (2 coletas por folha) e a **microbiológica** (1 por folha) de cada unidade
- **Aba Leituras** (27/10, migration 078): uma aba por análise para digitar o resultado (Recebimento concentrado, Embarque, Recebimento NFC, Tanques terra, Tanques navio, Drops, Água do processo, CIP linha de embarque, CIP baia, TAB, Coliformes e Água de consumo), com o relatório do dia na primeira. **Drops**: o drop é incubado no dia dele e **lido 5 dias depois**; "Todos negativos" de uma vez e o **positivo** pede um Confirmar, abre o desvio e leva para Desvios
- **Turno com Leituras pendentes e Análises pendentes** (27/10): no lugar de "Análises a fazer hoje" e do cartão "Próxima folha a fechar", dois blocos com contagens curtas por origem que abrem a tela de digitar
- **Tanques terra e Tanques navio** (27/10): dois apps, cada um com **Painel** (coletas por semana, mês ou pessoa, uma cor por mês; no navio, o histórico dos navios), Leituras, Coleta, Análise, Resultados (gráfico só com C.T, B.L e Wort da leitura final, com o limite) e Laudo. O endereço antigo `/analises/tanques` abre o Tanques terra
- **Páginas rastreáveis** (27/10): **página do load** do recebimento (lotes com C.T e B.L lado a lado e as compostas com TAB, Coliformes e Howard), e a página do navio com **todas as análises do concentrado** (cada amostra com C.T e B.L). No Embarque, **Últimos navios embarcados** (5, "Ver mais" até 10 e páginas para os mais antigos), tocando abre o navio
- **Laudos: Finalizar, editar, excluir e reimprimir** (27/10, migration 077): "Marcar como impressa" virou **Finalizar laudo** (com o traço); toda folha, mesmo finalizada, pode ser **reimpressa**, **editada** (volta a aberta e as correções entram) ou **excluída** (as linhas voltam para uma folha nova)

- **Visual Star Admin e Início novo** (26/10): o app inteiro no modelo Star Admin 2 (MIT): fonte **Manrope**, cores do modelo (também nas famílias de análise), cartões de canto 20 px, **abas sublinhadas**, tabelas de linha fina com etiquetas contornadas, botões de canto 6 px, títulos das telas sem a faixa colorida e o topo escuro com **"Bom dia, Nome"** e o dia (menu lateral e topo escuros, claro/escuro). O **Início** foi refeito: números do dia (para analisar, ler hoje, atrasados, turno anterior, desvios, feito no turno), tabela **Para analisar agora** e **Ler hoje** (grupo, o quê, quantos, situação e Abrir), cartão azul **Concluído na semana**, **Do turno anterior** (herdadas e recados para marcar) e **Média por turno** (relógios de análises e esterilizações por turno, últimos 30 dias; rota nova `GET /painel/turnos`). Abas Visão do dia, Para analisar, Ler hoje e Turno anterior. As **estufas e as atividades fixas** saíram do Início e ficam no **Turno**
- **Gráfico de resultado em todas as análises com número** (26/10, parte 2 da padronização): **Tanques** (maior placa de cada leitura, uma série por análise e etapa, com a linha do **limite** da `limites_nfc` em vigor, em vermelho), **Howard** (% por composta, escala comum, limite da `limites_howard`), **Coliformes positivos no ano** (como o TAB), e uma aba **Gráfico** em Água do processo, Baias e Linhas (C.T/B.L lançados, últimos 90 dias). O botão de gráfico só aparece onde há resultado (e em Coletas); Drops, Desvios, Navios e Tanques terra ficam com o "Por situação". Cada série com uma cor diferente
- **Gráficos de resultado nas páginas de dados** (26/10, Chart.js): no Recebimento FCOJ, Embarque FCOJ e Recebimento NFC, a **Tendência do resultado** substitui o Dashboard de contagem (e o G2 do Recebimento): valor com diluição em escala logarítmica, uma cor por análise, filtro e busca da tela, **alerta** tracejado laranja (C.T 200, B.L 50, só no FCOJ) com o ponto acima em laranja, **faixa normal** (média dos últimos 30 dias ± 2 desvios) com o ponto fora em amarelo, `<10` vazado, detalhe do ponto ao tocar e Linha / Colunas. No TAB, **TAB positivos no ano**: colunas por mês empilhadas por fábrica, filtro de ano e fábrica e a lista do mês. A impressão leva o gráfico como imagem em cima da tabela. O Chart.js só carrega nessas telas
- **Laudos que faltavam** (26/10, migration 076 do app): **TAB – Método II** (uma folha por dia de análise), **Coliformes em suco**, **Contagem de bolores (Howard)**, **Análises de NFC** (uma folha por tanque de terra ou por navio, as 3 placas de cada leitura no Normal e no Stress), **Análises do embarque** (uma folha por navio) e **contra-amostra** do embarque (uma folha por caixa, o navio grande na Observação) e do recebimento (folha corrida). Aba **Laudo** nos apps (TAB, Coliformes, Howard, Tanques, Embarque) e no Arquivo; geometria medida nos modelos do laboratório; Times 11. **Toda folha marcada como impressa sai com o traço** que fecha as linhas vazias (agora regra do motor de laudos, também no recebimento, fluxo laminar, meios, superfícies e incubação).
- **Página Arquivo** (25/10, PB21): as caixas de contra-amostras do navio, do recebimento (121 a 145) e dos tanques de terra, com o que tem em cada uma e quando vence; **Para descartar** abre primeiro, com o vencido em vermelho (ninguém é avisado). Arquivar o recebimento (caixa sugerida) e descartar com a prévia e um Confirmar, pelas funções do bot (105). Rotas `GET /arquivo`, `GET /arquivo/{tipo}/{numero}`, `POST /arquivo/arquivar` e `/arquivo/descartar`.
- **Laudo do Recebimento NFC** (25/10, migration 073 do app): aba **Laudo** no app Recebimento NFC, no mesmo papel e modelo do laudo do Recebimento FCOJ, em folhas próprias: uma linha por lote e tipo, C.T/B.L como lidos na placa e, na Observação, o tipo e a diluição (`past 10¹`, `fresh 10³`).

### Alterado
- **Tanquinhos e Bombas (03/12):** amarelo = alerta, vermelho = ação, no app e no Excel exportado
- **Acesso (03/12):** app sem níveis (tudo liberado para todos); LabFlow só em PC (2560, 1920 e 1366)
- **Coletas só em Colunas; Desvios sem IT e Vídeo** (28/11, #403)
- **Varredura de densidade para desktop na Lite** (28/11, #405): levas A a E; estufas em 2 colunas (1 4 / 2 5 / 3 6); Administração recolhível; logo, ícones e bolinhas do menu mantidos
- **Data inicial da caixa de navio** (PB24, 01/11, migration 109): o pote (1 ano) e o FCOJ (2 anos) contam da data inicial da caixa, que é a última amostra do navio e viagem mais 5 dias e anda junto enquanto chegam amostras; Admin e Analista fixam a data com `caixa 67 começa em 10/11/2026` e voltam com `caixa 67 começa automático`, com sim. A linha da carga inicial mantém a data da planilha. `quais potes posso descartar hoje` passou a seguir esse prazo e a mostrar também os vencidos antes de hoje
- **Arquivo de contra-amostras** (01/11): a busca acha **load ou navio** (`O.WAVE 223`, `owave 223` ou só a família) e **Abrir a caixa** leva à caixa; a aba **Navios** filtra por **família**, como as fábricas; na caixa, o botão **Laudo** abre a folha do laudo de contra-amostra onde ela está (navio e recebimento), no lugar do Imprimir (que imprimia a tela). Data inicial da caixa de navio (5 dias depois da última amostra, ou escolhida à mão; dela contam o 1 ano do pote e os 2 anos do FCOJ): pedido **PB24** à sessão do bot
- **Embarque FCOJ** (01/11): o campo **Load** aceita vários loads (`43783, 43784` vira `43783/43784`, como o bot; antes travava em 10 letras), e o Item também; a aba **Compostas** mostra as **amostras sem composta** por navio, linha e fase, com **Fazer compostas** que preenche o formulário; no **laudo** do embarque, o Load é o da amostra e a **Observação** leva o **item** e os outros loads da linha e fase. O laudo do **Howard** não ganha mais o traço ao finalizar
- **Lite: telefone opcional em Nova pessoa e `--redefinir-admin` com o LabFlow aberto** (01/11): na Lite (sem bot) o telefone pode ficar em branco; a pessoa ganha um marcador único (`55000000NNNNN`, como o Admin da Lite), sem migration; no servidor com bot o telefone continua obrigatório (a API confere; `GET /ambiente` diz `lite`). O `--redefinir-admin` com o LabFlow aberto em algum PC agora avisa "feche em todos os PCs e rode de novo" em vez de abrir a tela
- **Coleta só na página Coletas e o Coletor só nela** (01/11): a página **Coletas** ganhou a aba **Registrar coleta** (tanque terra ou navio, o mesmo formulário de antes), que saiu dos apps Tanques terra e Tanques navio. O **Coletor** vê só Coletas e o Turno (menu, barra do celular e busca do topo escondidos; outro endereço volta para Coletas): abre no registrar, vê as **próprias coletas sem o gráfico**, corrige só o **tanque e a data** e exclui **com motivo** (a API confere)
- **Laudos: "Excluir" a folha virou "Refazer folha"** (01/11): o botão parecia apagar as coletas, mas a folha só sai e os registros vão para uma folha nova; o Confirmar agora explica que, para apagar um registro, é na tela da análise
- **Gráfico do Recebimento FCOJ e do Embarque** (27/10): no lugar da "Tendência do resultado" (quase tudo "<10", pontos uns sobre os outros e uma linha juntando lotes diferentes), **Lotes lidos** por dia ou semana, em colunas **Ok / Não ok** ou **por fábrica**, tocando na coluna aparecem os lotes com o resultado de cada análise; e **Com crescimento**, só as leituras com número, sem linha, com o alerta. O Recebimento NFC continua com a tendência
- **Recebimento FCOJ e Embarque com uma linha por lote** (27/10): a tabela dos Resultados tinha uma linha por lote e por análise (o resultado ficava espalhado em três linhas); agora é uma linha por lote (no embarque, por amostra) com as colunas **C.T 48h, B.L 72h e B.L 120h** lado a lado, o Não ok em vermelho e "…" no que falta ler; a situação do lote é a pior das três. Filtro novo **Resultado** (ex.: `<10`, em qualquer coluna ou só na análise escolhida); análise com situação filtra a situação daquela análise. O gráfico continua um ponto por análise. O Excel sai igual à tela
- **Coliformes "para estriar"** (27/10, #341): o grupo do Coliformes dizia "para espalhar", como o TAB
- **27/10, depois do teste (PR #339):** a leitura saiu das páginas de análise e fica **só na página Leituras** (tanques, NFC, embarque, água do processo, baias e linhas); trocar de aba não volta mais para o TMG (vale para todas as páginas); o painel dos **tanques** empilha por tanque (terra) ou navio, em tons claros e menor, e o **Tanques navio** mostra só os **Últimos navios**; **meios** só com o nome, na cor de cada meio (OSA vermelho, PDA amarelo, Wort verde); o **Atrasados** do Início abre a lista; **Minha conta** sem a aparência (fica o sol e a lua do topo); **estufas** do Admin em cartões
- **Laudos preenchidos de novo** (27/10): o texto se encaixa nas linhas do modelo enviado (o app lê as linhas do PDF); **contra-amostra** com loads e tanques do navio na mesma folha em ordem crescente, tanque só "2P" com quantidade 1 e o FCOJ com o número de amostras da linha; **TAB** com a data no lugar e a amostra "43333 (1-5)", tanque de terra "Tanque 47, 26/10/2026" e de navio com o navio e a viagem; **Coliformes** com a data sem hora e a Observação "fábrica, item"; **Howard** como o papel ("-" nos campos lidos e "+" nos positivos, nº de campos positivos e %); **NFC** com o tanque no lugar e, no navio, o navio e a viagem, uma linha por tanque e a data só quando muda
- **Fábrica e gráficos** (27/10): um só filtro de fábrica (as pílulas; saiu do funil), coluna **Fábrica** colorida no Embarque e no NFC (a mesma cor dos gráficos), **Fresh** e **Pasteurizado** coloridos, e o gráfico de resultado com **Por análise | Por fábrica** para comparar as fábricas. O **Recebimento FCOJ** ganhou a aba Resultados completa (filtros e gráfico como o Embarque); o que é para ler foi para a aba Leituras. Ícone nos botões de imprimir
- **Baias e Linhas** viraram **CIP baia** e **CIP linha de embarque** (27/10)
- **Telas mais compactas e Resultados dentro do app** (26/10, pedido do Danyllo com os modelos InApp e kaiadmin): a aba **Resultados** de cada análise mostra a **tabela ali mesmo** (busca, filtros, gráfico, Excel e impressão; pílulas quando há mais de uma tabela), sem link para outra página; a **Visão geral saiu** (o Início já mostra o dia) e **Coletas** virou item próprio no menu; o **Início** ficou em duas colunas no computador, com os quatro números em **cartões coloridos com ícone**, os blocos de pendências lado a lado e cada grupo já mostrando os primeiros tanques/lotes sem precisar abrir; gráfico da semana em **colunas arredondadas** (Chart.js); "O que falta ler" das Leituras já aberto; listas de marcar (TAB, tanques, drops) **em colunas** no computador, com a barra de confirmar presa embaixo; títulos, cartões e faixas menores
- **Visual novo** (26/10, desenho aprovado no canvas, a partir dos modelos kaiadmin, Dash UI e Dasher, MIT): **barra do topo escura** com a busca de análise ("Procurar análise...", Enter abre), o turno, o **botão claro/escuro** (lua e sol) e a conta; **menu lateral escuro** com bolinha na cor de cada análise e o **número vermelho de atrasados** em cada uma (e no grupo fechado); **faixa na cor da família** atrás do título de cada tela, com as abas e os cartões subindo sobre ela; **abas em pílula**; **números com ícone** num quadrado colorido (no celular, os três lado a lado); cartões com sombra suave e tabelas com cabeçalho em maiúsculas pequenas. Cores definitivas na próxima leva
- **Menu lateral por análise** (26/10, inspirado nos modelos kaiadmin e Dash UI, MIT, enviados pelo Danyllo): em cima Início, Turno e Leituras; depois as **análises em grupos que abrem e fecham** (Geral, NFC, FCOJ, TAB/Coliformes/Howard, Águas e superfícies, Registros diários), cada análise com o seu ícone e cor, um clique abre; o grupo da tela aberta já vem aberto e o que a pessoa abriu fica lembrado no aparelho; "ver todas" leva à grade antiga; embaixo a Administração. **No celular**, o mesmo menu numa gaveta (botão de três linhas no topo ou "Análises" na barra de baixo); a barra de baixo fica com Início, Turno, Leituras e Esterilização. As cores definitivas ficam para a próxima leva
- **Telas padronizadas, parte 1** (26/10, revisão das 32 telas): o mesmo cabeçalho dos apps ("← Análises", ícone na cor da família, título, subtítulo e as ações à direita) também nos Registros diários, Esterilização, Leituras, Arquivo, Visão geral e páginas de dados; o laudo sempre numa aba **Laudo** (Esterilização, Material asséptico, Branco do dia, Incubação, Meios, Água, Baias, Linhas e Arquivo); Imprimir sempre como ícone; ações das listas como botão ("Abrir desvio" igual em Drops e Desvios; Subir/Descer/Editar/Desativar em Turnos e estufas; Gerenciar em Pessoas); abas do Arquivo sublinhadas; cor dos números com regra (zero neutro, verde ok); o **Embarque abre num Painel** como o Recebimento FCOJ (atrasados, para hoje, não ok na semana e Não ok por navio)
- **Cores do gráfico de resultado** (26/10): C.T 48h azul, B.L 72h rosa e B.L 120h verde (antes azul, roxo e verde-água, parecidos); linha e pontos mais grossos; com várias análises na tela a faixa normal fica só com as bordas pontilhadas (pintada só quando há uma análise), para não embaralhar
- **Caixas do recebimento de 121 a 153** (26/10, PB23, migration 108 do bot): as caixas 146 a 153 passam do arquivo de navios para o recebimento de FCOJ (a família de navios que começava na 146 começa na 154, onde os navios dela já estavam); o bot entende `caixa 150` como do recebimento e os textos de ajuda e de erro dizem 121 a 153. A migration para sem mudar nada se houver navio numa dessas caixas.
- **Registros diários só em Análises** (26/10): saiu do menu lateral; o grupo "Rotina do laboratório" de Análises virou **Registros diários** (os mesmos ícones). **Arquivo:** busca "em qual caixa está o load", o Arquivar sem o campo Item, e a caixa do recebimento só vai para **Para descartar** quando **todos** os loads dela venceram (a data da caixa é a do último). Pedido ao bot: caixas do recebimento de 121 a 153 (PB23).
- **Incubação: descrição das amostras num tamanho só** (26/10, migration 075 do app): **Times 10 sempre**, em todas as linhas e blocos, quebradas nessa medida; o dia ocupa os blocos de que precisar e, se não couber no resto da folha, **vai inteiro para a próxima folha** (a letra nunca diminui). Um dia que cresce depois de entrar na folha (amostra registrada atrasada) faz o app refazer os lugares das folhas ainda não impressas; folha impressa não muda (trava no banco).
- **Turno: equipe numa faixa fina** (25/10): as pessoas do turno lado a lado, em cima, e as estufas embaixo na largura toda (antes o cartão da equipe ficava do tamanho do das estufas).
- **Análises a fazer hoje com as etapas pendentes** (25/10, PB22): além das leituras e dos testes, o que a `vw_pendencias_do_dia` do bot (migration 106) traz: o **Stress de tanque** por fazer e a composta esperando o **Coliformes obrigatório** ou o **TAB**; o Coliformes no caldo aparece como **para estriar** (era "para espalhar"). O app e o bot leem a mesma lista; o atrasado vem primeiro.
- **Esterilização com ícone e cor por material** (25/10): Ponteira, Meio (frasco com líquido), Frasco (grande, vazio), Água de diluição (garrafinhas), Descarte (saco com placas) e Outro (reticências), cada um na cor do gráfico; no botão e na lista do turno.
- **Laudos com a letra do papel** (25/10): todos os laudos saem em **Times 11**, o tamanho medido no laudo preenchido original (26/10; diminui só se não couber na célula). **Fluxo laminar** igual ao modelo: data `dd.mm.aaaa`, capela **`<1|<1`** (as duas placas), cada placa só aparece **depois do dia da leitura** (OSA/PCA e C.T. da capela 48 h, PDA e B.L. da capela 120 h, Wort 240 h) e a folha **marcada como impressa** ganha o **traço** que fecha as linhas vazias.
- **Ok e Não ok em ícone redondo** (25/10): nas estufas, os botões viraram o círculo verde com visto e o vermelho com X (cheio quando escolhido, contorno cinza quando não); a temperatura do Não ok fica ao lado. Nas Leituras, as marcas de lido e de fora do limite usam os mesmos ícones.

### Corrigido
- **Planta do navio (03/12):** loop infinito corrigido
- **Lista de amostras (03/12):** erro 500 após sobrescrever a revisão corrigido
- **Lite: abertura travada por PostgreSQL esquecido** (28/11, #402): um PostgreSQL de abertura anterior travava a abertura; API órfã; religar a API até 3x em 10 min
- **Pendências herdadas da Lite** (28/11, #398): só entram as de turno anterior que tenham uso
- **Tema claro mais legível** (28/11, #394 e #397): fonte mais escura e item ativo do menu legível
- **Laudo do embarque** (01/11): na Observação, os outros loads da linha e fase vão só separados por ";" ("Item 444; 44445 (item 344)"), sem o "também" nem a palavra "load".
- **Encerramento dos laudos de incubação e de material asséptico** (01/11, modelos do Danyllo): no lugar de um traço só na folha, cada espaço vazio fecha sozinho. Na **incubação**, cada bloco vazio tem um traço na descrição das amostras e "-" nos lotes, na data da incubação e nas leituras. No **material asséptico**, cada dia vazio tem "-" na data, no C.T., no B.L., no nome e no visto, e um traço no ciclo de esterilização.
- **Branco do dia automático** (01/11): as linhas paravam de entrar desde que o cartão das folhas saiu do Início (só entravam abrindo a aba Branco do dia). Agora entram ao abrir o app, o branco ou o laudo, e alcançam até 30 dias para trás (antes 7). Toda análise cria a linha (recebimento, recebimento NFC, embarque, tanques, água do processo, baias, linhas e **água de consumo mensal**, que faltava); **Wort** só com tanque (pelo dia da análise); **PCA** só com baia, linha ou água de consumo mensal (a água do processo não usa PCA).
- **Leituras** (01/11): o número de cada aba contava só os atrasados; agora conta também o que vence hoje (o Coliformes "Vence hoje" ficava sem número). Na aba **Embarque FCOJ**, como no recebimento: de início **só atrasados, para hoje e não ok** (caixa para ver tudo) e a coluna **Situação**. Teste do `/ambiente` com o campo `lite`
- **Filtro por fábrica e gráfico no lugar certo** (26/10): pílulas de **Fábrica** à vista no Recebimento FCOJ, Recebimento NFC e Embarque FCOJ (tabela, gráfico e Excel; o Embarque e o NFC ganharam o filtro na API). No app **Recebimento FCOJ**, o gráfico do resultado foi para a aba **Resultados** (acompanha fábrica, período e busca), com o período de 1 ano e "Ver o último ano" quando não há lote; a aba Laudo ficou só com o laudo e a correção
- **Início alinhado, sem buraco no meio** (26/10): a tela agora é montada em linhas, cada uma com as duas colunas da mesma altura: o cartão **Agora** ao lado do gráfico **Concluído na semana** (título e legenda em cima, colunas com a largura toda, sem rótulo torto); os blocos de pendências em duas colunas que se enchem por igual (no celular, uma só, na ordem de sempre); **Para fazer agora** ao lado das **Estufas do turno**, com linhas mais baixas e as atividades em duas colunas. As estufas não são lidas duas vezes. **TAB/Coliformes positivos no ano**: gráfico mais baixo e a lista do mês com cada load uma vez só (com quantas vezes deu positivo), rolando por dentro. No celular, o topo não passa mais da tela, e o avatar mostra as iniciais certas ("Vis (teste)" → VT)
- **Leituras do dia: texto para o WhatsApp sem emoji** (25/10): o ✅ e o 🚨 chegavam como "�" ao compartilhar. O texto copiado e enviado leva só os números (as faixas juntas, `77001 (4-7)`) e o que fugiu do normal vai para **Atenção**, no fim da mensagem. Na tela as marcas continuam, e **cada bloco tem a cor da família** (Recebimento laranja, Embarque laranja-escuro, Tank farm verde-água, Navio azul).

### Adicionado
- **Pendências do dia** (bot e app, PB22, migration 106): `pendências do dia` / `o que falta fazer hoje` lista, além das leituras, TAB e Coliformes no caldo, para ler e em confirmação, compostas esperando o Coliformes obrigatório ou o TAB e o Stress de tanque, com os atrasados primeiro; o app lê a mesma lista (`vw_pendencias_do_dia`).
- **Apelidos de navio** (migration 106): `navio_apelidos` faz o bot e o banco usarem sempre o nome oficial do navio quando alguém escreve o apelido (dados reais fora do Git).
- **Arquivo de contra-amostras** (bot e app, PB21, migration 105): caixas do tanque terra (número do tanque, 34 a 49), do navio (uma por navio e viagem, reservada sozinha na família do navio; potes de NFC 1 ano e FCOJ do embarque 2 anos, a caixa inteira na maior data) e do recebimento (121 a 145, 7 dias). Comandos `o que posso descartar hoje?`, `o que tem na caixa 67`, `qual caixa do navio O.SKY 189`, `caixas disponiveis`, `arquivei load 43599 lotes 1-12 caixa 121` e `descartei caixa 121` (Admin e Analista, com sim; nada é apagado). Views e funções para a página Arquivo do app; carga inicial da planilha fora do Git.
- **Bags para descartar** passam a mostrar também os que venceram antes de hoje (antes, só os que venciam exatamente no dia).
- **Coliformes obrigatório nas compostas** (bot e app, migration 104, regra do Danyllo de 25/10): no recebimento, a primeira composta de cada load (toda composta na fábrica COL); no embarque, toda composta. A resposta das compostas avisa e lembra o comando; `vw_coliformes_pendentes` ganha `obrigatorio` e `motivo`. O que já estava no banco não vira obrigatório.
- **Estufas compactas no Turno e no Início** (25/10): uma linha por estufa, com Ok / Não ok do Supervisório e do Field chart (o Não ok pede a temperatura ali mesmo) e **Todas as pendentes Ok** com um Confirmar. A página Estufas saiu do menu e das Análises; o endereço `/estufas` leva ao Turno.
- **Leituras do dia no app** (25/10): o relatório do dia do bot (os quatro blocos, ✓ lido e ! fora do limite, alertas, `completo` com ok / não ok) numa página **Leituras**, na barra do celular e no menu, de hoje ou dos 7 dias anteriores; **Copiar o relatório**, **Enviar no WhatsApp** (o mesmo texto do bot) e Imprimir. Rota `GET /relatorio-do-dia?dia=&completo=`, que repete as consultas do bot. O Assistente (em breve) saiu da barra do celular.
- **Embarque de FCOJ com vários loads e itens na mesma linha e fase** (bot e app, PB19, migration 102): `load 43453/43462 item 2503/2503`; as amostras ficam no load principal (o primeiro) e os outros ficam na linha+fase (`embarque_loads`).
- **`criar_teste_da_composta`** (PB20, migration 101): TAB ou Coliformes no caldo hoje, ou Howard com o percentual, a partir da composta (botões do app).
- **Coliformes pendente nas compostas do embarque** (bot e app, PB20, migrations 101 e 103): abrir a composta não faz o Coliformes; ele fica pendente até o `coliformes feitos do navio ...` (a resposta do bot lembra o comando) e a view `vw_coliformes_pendentes` lista o que falta. A 101 chegou a pôr o Coliformes no caldo junto; a 103 desfez isso no mesmo dia.
- **C.T/B.L do recebimento de FCOJ pela foto** (bot, 25/10): a foto da folha de recebimento lê o resultado de cada lote; traço por cima = já digitado (o bot ignora sem comentar); só o que é novo aparece (lote, composta e resultado que falta ou mudou) e tudo grava com um só sim, inclusive quando os lotes ainda não estavam registrados (comando interno `Contagem da foto`). No embarque, o resultado igual ao do sistema deixa de aparecer.
- **Esterilização, água do processo, baias e linhas por frase** (bot, PB8 e PB9, migration 049): `esterilizei meio de cultura e frascos ciclo A1092/26`, `coleta agua do processo manifold, camara 5`, `agua do processo ct <1 bl <1`, `analisei baia 8,9`, `baia 8 ct48 <1 bl72 <1`. Mostra o resumo, pede o "sim" e grava pelas funções do app (067). A IA conhece os formatos; ajuda em `comandos esterilização`.

### Alterado
- **Dados e laudos** (25/10, APP-067): botão **Dashboard** nas páginas de dados (com o filtro da tela: colunas
  contando por uma coluna, ou tendência por dia), já aberto em **Coletas** com "quem coletou o quê"; o **branco do dia
  entra sozinho** nos dias que tiveram análise (capela e OSA/PDA <1; Wort e PCA conforme o dia), preenchido no dia
  seguinte quando alguém do laboratório abre o app; a **Incubação** não mostra mais a tabela de lotes (o laudo usa o
  lote em uso); **Meios e lotes** avisa "daqui para frente a incubação usa o lote X" ao trocar o lote em uso; TAB e
  Coliformes sem a coluna Howard.
- **Apps de análise reorganizados** (25/10, APP-066): **TAB, Coliformes e Howard viram três apps** (cada um com o seu
  ícone e cor); os botões das etapas em lote ficam **presos embaixo da lista** (não é preciso rolar); **Análise de tanques**
  com o **Wort numa linha por frasco** (profundidade e superfície juntas) e só dois botões, **"<1 em todas as leituras"**
  e **"Ler as placas"** (sai o "Feitas sem placas"); no **Recebimento FCOJ** as **compostas entram no Registrar** (a
  recomendada, ~5 lotes por composta, aparece no campo e na prévia e é criada no mesmo Confirmar; sai a aba Compostas) e
  as amostras puladas viram o **sininho "Em observação"** ao lado do título; Recebimento e Embarque de FCOJ com
  **"<10 em todos os vazios"** (a amostra é diluída); a **Leitura do dia sai de Desvios** e vai para a página nova
  **Relatório do dia** (o que sai hoje em cada análise e o Finalizar).
- **Visual novo do app** (25/10, APP-065, aprovado no canvas de design): menu lateral cinza-escuro com ícones; "Páginas"
  passa a se chamar **Análises**, com um **ícone por app** no lugar das siglas e **uma cor por família** (NFC verde-água,
  drops ciano, FCOJ laranja, TAB roxo, Coliformes rosa, Howard índigo, águas azul, rotina cinza), a mesma no Início e
  no cabeçalho de cada app; títulos maiores, números em fonte de largura fixa, botões menores, tabelas com cabeçalho
  marcado e linhas alternadas; **Excel e Imprimir só com ícone** (o papel A4 em pé ou deitado fica dentro do Imprimir);
  **Tanques terra e Navios num app só** ("Análise de tanques"; o app "Navios" abria o de Tanques); a aba Instrução vira
  **IT** ("Adicionar IT"); modo escuro com as mesmas cores.
- **Atividades do turno só com a caixa de Feito** (25/10, APP-065): sem o botão Não feito; o que ninguém marcar até o
  fim do turno passa como não feito para o turno seguinte, em "Pendências herdadas".
- **Leituras de tanque mais rápidas** (app, 25/10, APP-064): botão "<1 em todas as vazias" (preenche `<1, <1, <1`, mostra a
  prévia e grava no Confirmar), a caixa do grupo acompanha os itens marcados e cada linha diz se é pré-leitura ou leitura final.
- **Baias e linhas são análise, não coleta** (bot, 25/10, migration 100): a frase passa a ser `analisei baia 8,9` / `analisei linha 3` (a IA também entende "coletei" ou "passei swab na baia 8"); só Admin e Analista registram (o Coletor deixa de registrar baias e linhas pelo bot); a prévia fala "Baia 8, 9: análise de 25/10/2026 14:00". `coleta de baia` ainda é aceito.
- **Baias e linhas são análise no app** (25/10, APP-063, migration 072): só Admin e Analista registram (a API, a tela de
  Páginas e a função `app.bot_coletar_superficie` deixam de aceitar o Coletor, como o bot na 100). A 072 também dá ao
  app as funções da 048 (`tab_registrar_foto`, `coliformes_registrar_foto`, `tab_feito_nfc`), pedidas pela sessão do bot.
- **Drops e leituras de tanque vêm todos marcados** (app, 25/10, APP-063): como o TAB e os Coliformes, o analista
  desmarca o que não fez e confirma; os botões "Concluir drops" e "Lançar leituras" do Início caem nessa lista.
- **Fase E fechada no bot** (24/10, migration 048): a foto de TAB, a foto de Coliformes e o TAB de tanque (incluindo o "completo") gravam pelas funções do banco `tab_registrar_foto`, `coliformes_registrar_foto` e `tab_feito_nfc`, as mesmas que o app vai chamar (o GRANT ao `labflow_app_web` fica com o app). Mesmas regras de antes; agora conferem o cargo no banco e, se o banco recusar, o bot diz o motivo.

### Corrigido
- **Gráficos gigantes e links desalinhados** (app, 24/10): com a largura toda, os gráficos (Esterilização, páginas de
  dados e Início) cresciam junto com o cartão e o texto ficava enorme; agora têm altura máxima e ficam centrados. "Abrir
  PDF" e "Marcar como impressa" (e as outras ações em linha) ficam na mesma altura.
- **Cartão das folhas no menu** (app, 24/10): a folha de incubação mostra "faltam N dias", não "linhas".
- **Lote marcado por engano no meio do período** (app, APP-052, 24/10): "Corrigir a data de início" do lote em uso agora
  pode voltar para antes de outra marcação; a marcação errada que fica no meio é anulada (o período vira vazio, nada é
  apagado) e sai do laudo de incubação e do histórico de uso. Caso do OSA: 5217877 desde 02/03/2026.
- **Lotes dos meios em branco no laudo de incubação** (app, APP-051, 24/10): o período de uso de um lote começava no
  momento em que ele era marcado (na carga do histórico, por exemplo), e os dias anteriores saíam sem lote. Agora o laudo
  acha o lote de cada dia sozinho: o marcado em uso naquele dia ou, sem marcação, o último lote recebido até o dia.
  Trocar o lote em uso muda o laudo a partir daquele dia. Em Meios e lotes, "Já era usado antes? Corrigir a data de
  início" ajusta o começo do lote em uso quando preciso.

### Adicionado
- **Instrução e Vídeo em todos os apps de análise** (app, APP-062, E9, migration 071, 24/10): o Admin escreve a
  instrução de trabalho de cada app (Recebimento FCOJ, Tanques, TAB/Coliformes/Howard, Drops, Embarque, Recebimento NFC
  e Desvios) e cola o link do vídeo, no próprio app. O texto fica só no banco (`app.instrucoes`), cada gravação é uma
  versão nova (quem e quando) e nada se apaga.
- **Destaques do Início abrem os apps** (app, 24/10): "Espalhei todos", "Estriei todos", "Lançar leituras", "Concluir
  drops" e "Lançar resultados" levam ao app da análise na aba certa, com a lista toda marcada; só grava no Confirmar.
- **Seis apps de análise novos: o app grava tudo o que o bot grava** (app, APP-061, Fase E passos E3 a E8, 24/10): cada um
  com as abas, a pesquisa e a prévia do banco antes do Confirmar, chamando as **mesmas funções do bot** (042 a 047):
  **Tanques** (leituras do dia agrupadas por navio/terra e dia, "feitas sem placas" ou as 3 placas, coleta e análise normal
  e stress), **TAB, Coliformes e Howard** (cada etapa em lote, com a lista toda marcada e um Confirmar; caldo; Howard em
  campos de 50), **Drops** (concluir e o desvio de drop em 7, 13 e 25 °C), **Embarque FCOJ** (amostras, compostas e C.T/B.L
  por amostra), **Recebimento NFC** (fresh/past com a diluição; a prévia mostra o lido e o final) e **Desvios** (abrir o
  desvio da leitura não ok, a repetição e finalizar a leitura do dia). Na grade de Páginas, esses ícones abrem os apps.
- **Pesquisa e ícone de filtro em todas as páginas de dados** (app, APP-060, 24/10): Coletas, Recebimento, Drops, Navios,
  Tanques terra, Desvios, TAB, Coliformes, Howard e as outras ganham o campo "Pesquisar" (acha o texto em qualquer coluna,
  em **todos** os registros, não só na página da tela) e o botão redondo de filtro no lugar do "Filtros". A busca segue
  para o Excel, a impressão e o gráfico do Recebimento.
- **Aviso de amostra pulada no Recebimento FCOJ** (app, APP-059, 24/10): chegou lote depois e um anterior não veio
  (ex.: 1 a 10 sem o 3 e o 4)? A prévia do registro avisa, o Painel mostra o cartão "Amostras puladas" e o laudo leva
  `* 3, 4` na Observação, até o lote chegar. Não existe "finalizar load": o fim do load fica em aberto. O Admin ou o
  Analista pode **dispensar o aviso**, com o motivo se quiser (`app.pulos_dispensados`, na 070); o `*` do laudo continua.
- **Laudo do Recebimento FCOJ** (app, APP-059, 24/10; migration 070): na aba Laudo do app do Recebimento, o "Laudo de
  Análises Microbiológicas – Recebimento" como o papel: A4 deitado, **um lote por linha** (15 por folha), com load, fábrica e
  item só na primeira linha do load, a data da análise, C.T 48h, B.L 72h e 120h conforme são lançados e, na Observação, os
  lotes que faltam na sequência (`* 33, 34, 37, 38`, que saem quando chegam). Analista Responsável = quem registrou; o Visto
  é à mão. Pendente de imprimir, impressa e reimprimir como os outros laudos, e o Admin envia o **PDF do modelo** (e a
  revisão nova, quando entrar em vigor). Geometria medida no PDF do modelo (LAB/001, revisão 7) e conferida com ele preenchido.
- **Compostas no app do Recebimento FCOJ** (app, APP-058, 24/10): aba Compostas com os loads que ainda têm lote fora de
  composta e o **recomendado** (uns 5 por composta; 6 vale, 7 vira 3 + 4, 8 vira 4 + 4), ou os grupos escritos à mão
  (`(1-5)(6-10)`), com a prévia antes do Confirmar. Grava pela `criar_compostas` do bot (043). Depois de registrar um load,
  o botão "Criar as compostas do load" leva direto para ele.
- **O app pode chamar as funções da Fase E do bot** (app, migration 069, 24/10): tanques, compostas/TAB/Coliformes/
  Howard, drops, embarque, NFC recebido, desvio de tanque e leitura do dia (042 a 047). Só as que recebem a pessoa; as do
  bot pelo telefone continuam só com o bot. Prepara os próximos apps por análise (E3 em diante).
- **Desvio de tanque, repetição e leitura do dia por funções do banco** (PB17 da Fase E, migration `047`, 24/10):
  `abrir_desvio_tanque`, `registrar_repeticao` e `finalizar_leitura_do_dia`, as mesmas para o bot e o app; o bot já usa no "sim".
- **Recebimento de NFC por funções do banco** (PB16 da Fase E, migration `046`, 24/10): `registrar_recebimento_nfc` e
  `lancar_contagem_nfc`, as mesmas para o bot e o app; o bot já usa no comando, na foto do laudo e no "sim" do C.T/B.L do NFC.
- **Embarque por funções do banco** (PB12 da Fase E, migration `045`, 24/10): `registrar_embarque` e
  `criar_compostas_embarque`, as mesmas para o bot e o app; o bot já usa no comando e na foto do embarque.
- **Drops e desvio de drop por funções do banco** (PB15 da Fase E, migration `044`, 24/10): `concluir_drops`,
  `abrir_desvio_drop` e `fechar_desvio_drop`, as mesmas para o bot e o app; o bot já usa no "drops concluídos" e no "sim" do desvio.
- **Compostas, TAB, Coliformes e Howard por funções do banco** (PB13 da Fase E, migration `043`, 24/10): `criar_compostas`,
  `teste_feito` e `teste_acao` (espalhar, confirmar, negativos, resultado, abrir lote a lote e Howard), as mesmas para o bot e
  o app. O bot já usa nos comandos e no "sim"; se o banco recusar, diz por quê.
- **Tanques por funções do banco** (PB14 da Fase E, migration `042`, 24/10): `registrar_coleta`, `registrar_analise`,
  `concluir_leitura` e `lancar_placas`, as mesmas para o bot e o app. O bot já grava coleta, análise, leituras e placas por elas.
  Novo: a mesma análise (frasco e data) na mesma coleta é recusada, em vez de duplicar.
- **O bot grava o recebimento de FCOJ e o C.T/B.L pelas funções do banco** (migration `041`, 24/10): as mesmas do app
  (040), pelo comando, pelo áudio e pela foto. Mesmas regras e respostas; agora um resultado lançado de novo fica no histórico
  e, se o banco recusar, o bot diz por quê em vez de "Feito".
- **Páginas como tela de apps e o Recebimento FCOJ como app** (app, APP-057, Fase E passos E1 e E2, 24/10; migration
  068): cada análise vira um ícone com o estado do dia ("2 atrasados · 7 para hoje", "Em dia"), com busca pelo nome e
  um grupo novo "Rotina do laboratório". No celular, o Recebimento FCOJ abre um menu que sobe de baixo (Painel,
  Registrar, Resultados, Laudo, Instrução, Vídeo). A página dele tem o painel (atrasados, para hoje, não ok da semana,
  o que fazer agora por análise com os loads e lotes, e não ok por fábrica), registrar o recebimento e lançar C.T/B.L
  com "<1 em todos os vazios", sempre com a **prévia do banco** antes do Confirmar. As gravações usam as mesmas funções
  do bot (040, PB11), com as mesmas recusas e o mesmo alarme (C.T ≥ 200, B.L ≥ 50; "<" nunca é alarme).
- **Funções do banco para registrar recebimento de FCOJ e lançar C.T/B.L** (PB11 da Fase E, migration `040`, 24/10):
  `registrar_recebimento` e `lancar_contagem`, com prévia ("o que vai ser criado") e o mesmo alarme do bot, para o app e o
  bot chamarem a mesma regra.
- **Início e Turno no layout do canvas** (app, APP-056): no Início, o cartão "Agora" com o relógio do turno e quanto
  falta, o chip das estufas, o registro livre e os 3 destaques do dia em blocos coloridos (os botões abrem a página
  certa); no Turno, a equipe e as estufas lado a lado e o "Quem fez o quê" com etiqueta por tipo e filtro por pessoa.
- **Visual repaginado, parte 2** (app, APP-055): no Início, o gráfico do que foi concluído nos últimos 7 dias (TAB,
  Coliformes, NFC e C.T/B.L) com os totais; no pé do menu lateral, o cartão da folha de laudo mais perto de encher (ou das
  folhas cheias para imprimir) com o atalho para o laudo; o conteúdo na largura toda; e, no modo escuro, os blocos
  coloridos mais suaves.
- **Funções do banco para o bot gravar esterilização e águas por frase** (app, APP-054, migration `067`, para o PB8 e o
  PB9): `app.bot_registrar_esterilizacao`, `app.bot_coletar_agua`, `app.bot_lancar_agua`, `app.bot_coletar_superficie` e
  `app.bot_lancar_superficie`, com as regras e as páginas de laudo do app, cargo conferido no banco e erros em frase
  pronta. Detalhe no rumo-do-app.
- **Corrigir resultado de C.T/B.L com um comando curto** (bot, migration `039`, 24/10): `corrigir ct do load 43755 para <1
  motivo foto leu errado`. Pelo load acha se é NFC ou FCOJ, pede o lote quando há vários, mostra "era 21 → <1" e pede sim;
  grava com o histórico (antes, depois, motivo e quem). Só Admin e Analista; o motivo é obrigatório para o Analista.
- **Material asséptico: resultado pendente, "<1 em todos" e excluir dia** (app, APP-053, migration `066`): C.T. e B.L.
  em branco ficam pendentes (lançados depois), o botão "<1 em todos" preenche os dois, e "Excluir o dia" tira o dia do
  laudo, arquivado com quem, quando e o motivo (dia de página já impressa não se exclui).
- **Laudo de incubação no padrão de escrita do laboratório** (app, APP-050, 24/10): a descrição de cada dia é um texto
  só, na ordem REC → embarque → tanques de navio → `TQ:` → água do processo (MN, C4, C5, C6) → baias → linhas → NFC,
  com "; " entre os grupos, ponto no fim, lotes entre parênteses e o frasco `(N)`, `(ST)` ou `(N,ST)` no fim de cada
  sequência de tanques. O texto que não cabe continua no bloco de baixo, repetindo a data, os lotes e as leituras. Neste
  laudo, PCA só com baia ou linha (a água do processo não usa PCA) e Wort só com tanque.
- **Laudo de incubação e leitura** (app, APP-040, migration `065`): Registros diários → Incubação e leitura. Um dia de
  incubação por bloco no modelo oficial (LAB/001, 7 por folha): as amostras plaqueadas no dia (tanques com N/ST,
  recebimento, embarque, NFC, água do processo, baias e linhas, com faixas como "L 90008 (1-10)"), o lote de cada meio
  em uso naquele dia e as datas de leitura (OSA/PCA 48 h, PDA 72 h e 120 h, Wort 240 h); "-" no meio sem amostra. Lê a
  view `bi.incubacao` do bot (038). O dia entra na folha quando fecha; a tela mostra qualquer dia da semana e avisa o
  meio usado sem lote marcado.
- **Visual repaginado** (app, APP-049, 24/10): fonte Inter (instalada junto com o app, funciona sem internet), menu
  lateral claro com o item ativo em cartão branco, avatar com as iniciais no canto direito, botões em pílula, cartões com
  cantos mais redondos e sem a barra azul no título, números do Início em blocos coloridos (azul, laranja da marca e
  verde), barra de baixo do celular com o item ativo em pílula azul clara, tela de entrar clara e o tema escuro
  equivalente. Corrige também uma chave de CSS que ficou aberta na junção do #223 com o #224 e anulava os estilos
  seguintes (entre eles o destaque do botão marcado).
- **Dia da incubação para o laudo de incubação do app** (pedido PB10; migration `038`, só aditiva): a view `bi.incubacao` (uma linha por plaqueamento: tanque N/ST pela data da análise, recebimento e embarque no dia em que chegam, recebimento NFC na data do comando, TAB e Coliformes no dia do caldo, com o espalhar) e `bi.testes` com `espalhado_em` e `espalhado_por` no fim.
- **Início mais compacto: pendências por número** (app, 24/10): em cada bloco, o que se faz junto vira um grupo com o número e quantos estão atrasados ou são para hoje (ex.: "20 TAB · para espalhar", "10 B.L 120h"); tocar abre as compostas, lotes ou tanques. **No navio aparece só o nome com Normal, Stress ou Drops**, e os tanques ficam dentro. TAB e Coliformes mostram a próxima ação (para espalhar, para ler, para confirmar). Vale também para "Análises a fazer hoje" no Turno.
- **TAB, Coliformes e Howard em páginas separadas** (app, 24/10): na aba Páginas, um grupo novo com uma página por análise (a antiga "TAB e Coliformes" continua abrindo pelo endereço antigo).
- **Águas: editar e excluir** (app, 24/10): na água do processo, nas baias e nas linhas, cada coleta tem **Editar** (data, hora, pontos coletados, dia da análise, observação e os resultados; apagar o número tira o resultado) e **Excluir** (com motivo; sai da lista e do laudo, mas fica guardada). A água do processo virou tabela, com C.T. / B.L. de cada ponto. Os botões marcados (pontos, tipos da esterilização, dias) agora aparecem com fundo cheio e ✓, nos dois temas.
- **Laudos de rastreio que não dependem do bot** (app, APP-036 a APP-046; migrations `060` a `064`), num motor comum de laudos (`/laudos/{laudo}`: páginas pendentes de imprimir, impressas e arquivo; o modelo oficial enviado pelo Admin fica no banco):
  - **Meios e lotes** (Registros diários): recebimento de cada lote de OSA, PDA, PCA e Wort, o **lote em uso** de cada meio com o período (voltar a um lote antigo é permitido), carga do histórico por CSV (Admin) e o laudo LAB/090, uma folha por meio.
  - **Branco do dia** (Registros diários): capela do fluxo laminar e controle de cada meio, `<1` por padrão e "-" em Wort e PCA nos dias sem análise que os use; laudo de 39 dias por folha.
  - **Água do processo** (Páginas): coleta com os pontos (Manifold, Câmaras 4, 5 e 6), C.T. 48 h e B.L. 120 h, "-" no ponto não coletado; laudo escrito sobre a folha digitalizada do terminal.
  - **Baias e linhas** (Páginas): uma coleta por ponto, com o dia da análise, C.T. 48 h, B.L. 72 h e 120 h; laudo de limpeza de superfícies, uma folha para baias e outra para linhas. As leituras que faltam viram pendência no Início (bloco "Águas e superfícies").
  - **Corrigir e excluir recebimento de FCOJ** (Páginas), pelas funções do banco do bot (036): número, item e fábrica do load; número e data do lote; excluir arquiva.
  - **Tela de entrar** no visual novo (fundo azul, cartão branco).
- **Aba Registros diários** (app, APP-043): os laudos de rastreio num lugar só, em cartões como a aba Páginas; cada cartão abre o laudo para preencher. Já funciona o **Material asséptico**; os outros (meio de cultura e fluxo laminar, incubação e leitura, meios de cultura) aparecem como "Em breve". Água do processo e limpeza de superfícies (baias e linhas) são análises e vão para a aba Páginas. O laudo de ciclos continua na Esterilização. No celular, as telas fora da barra de baixo (Estufas, Registros diários e as do Admin) ficam no menu da conta.
- **Material asséptico** (app, APP-041; migration `059`): página nova com o que foi usado em cada dia de análise (ciclos de ponteira/pipeta, água de diluição e meio de cultura; lotes das placas P e G) e o C.T./B.L. do controle (`<1` por padrão). O app **sugere** os ciclos do dia anterior mais os esterilizados depois dele (só os eficientes) e repete os lotes de placa; o analista confirma, tira ou acrescenta livremente, e quem salva fica como responsável. Hoje ou até 7 dias antes. **Laudo** de 9 dias por página (pendente de imprimir, impressa, arquivo); o modelo oficial vem do Admin (o PDF exportado do Word; a folha extra vazia que o Word às vezes cria é descartada). A Esterilização ganha o tipo **"Água de diluição"**.
- **Estufa Não ok passa para o turno seguinte** (app, 24/10): o Turno, o Início e a página Estufas mostram "Estufas fora da faixa" com a leitura que ficou Não ok num turno anterior, **desde quando** (a primeira Não ok seguida) e a última temperatura, até alguém conferir Ok. A conferência Ok das estufas **não entra mais na linha do tempo** do turno (só a Não ok, com a temperatura).
- **Vários materiais no mesmo ciclo num toque** (app, 24/10): na Esterilização dá para escolher mais de um material (ex.: Ponteira e Meio) com o mesmo número de ciclo; o app grava um de cada e o laudo mostra uma linha só ("Ponteiras / Meio de cultura").
- **Laudo de esterilização preenchido pelo app** (APP-035; migration `058`): as esterilizações registradas preenchem sozinhas o laudo "Controle de Ciclos de Esterilização" da empresa (o próprio PDF, 35 linhas por página: data, material (no meio, só "Meio de cultura", sem o nome do meio), ciclo, Sim/Não e o nome de quem marcou; o Visto fica em branco para assinar à mão). **Vários materiais no mesmo ciclo viram uma linha** ("Meio de cultura / Frascos"). **Eficiente** começa em Sim; "Não eficiente" pede motivo e vale para o ciclo todo. O número do ciclo é sempre digitado (o app só avisa quando o ciclo já tem material). Página cheia fica **pendente de imprimir**; marcada como impressa vai para o arquivo, com reimpressão. O PDF oficial é enviado pelo Admin e fica no banco (nunca no Git); sem ele, uma tabela de demonstração.
- **Lista "Para fazer agora" alinhada** (app, APP-034): em todas as linhas o texto fica à esquerda e os botões Feito e Não feito, do mesmo tamanho, sempre à direita (no celular alguns botões caíam para baixo do texto e outros não).
- **Turno como central do turno** (app, APP-033; migration `057`): a tela Turno mostra a **equipe** (quem está no turno agora e quem já saiu, atualizada sozinha), as atividades fixas e pendências herdadas, a conferência das **estufas**, as **análises a fazer hoje** e a **linha do tempo** com quem fez cada coisa e a que horas (coletas, leituras, drops, esterilizações, estufas, atividades). **"Atividades realizadas"**: linhas livres como as do relatório em Excel (autor e hora; quem escreveu ou o Admin exclui, e fica guardado); elas entram no relatório do turno. Um **chip "Tarde · 2"** no topo de todas as telas mostra quantas pessoas estão no turno. Antes da entrada (check-in) a pessoa vê só a equipe. O Coletor não vê a linha do tempo.
- **Resultado do TAB pela foto** (23/10/2026): a foto da folha de TAB lê o "+" e o "—" de cada composta: "+" grava **positivo já confirmado** e "—" **negativo**, os dois concluindo o TAB; em branco vai para o caldo como antes; o que já tem resultado fica de fora. Composta que falta o Admin abre pela foto e o resultado entra no mesmo sim (comando interno `TAB da foto`, nós `BD · TAB da foto` e `Montar resposta TAB da foto`).
- **Corrigir e apagar recebimento pelo WhatsApp** (Admin e Analista; migration `037`): `corrigir load 43453 para 43413`, `corrigir item do load ...`, `corrigir fabrica do load ...`, `corrigir lote 4 do load 43670 para 40`, `corrigir data do lote ... para 20/10/2026` e `apagar lote 4 do load 43670`, pelas funções da `036`; a `recebimento_pelo_bot` acha o load e o lote pelo número e devolve o erro da regra como texto (dois loads com o mesmo número: o bot pede o item). Ajuda em `comandos recebimento`.
- **Corrigir, excluir e recuperar recebimento por funções do banco** (PB4, parte 2; migration `036`): `corrigir_recebimento` (número e data do lote), `corrigir_load` (número do load, item e fábrica, para todos os lotes dele), `excluir_recebimento` (**arquiva** o lote, um Admin recupera) e `recuperar_recebimento`, para o app e, depois, o bot. Decisões do Danyllo (23/10): só Admin e Analista; **sem motivo obrigatório** (como a coleta; o motivo opcional vai para o histórico); lote com C.T/B.L lido, numa composta ou com teste não pode ser excluído; a data só muda sem resultado nem teste; o item 129 (NFC) não troca com outro item.

## [1.4.0] - 2026-10-23

Segunda versão do piloto no laboratório. Em destaque: **fotos que mostram só o que é novo** (folha de Coliformes, recebimento NFC e TAB com tanques), **"todos" de uma vez** e **TAB de tanque "completo"** para o Admin, **resposta única** (a reentrega da Evolution não repete a resposta), **funções do banco** para cadastrar pessoa, trocar cargo e corrigir/excluir coleta (excluir **arquiva**, com histórico), a hora de cada leitura, o cargo **Operador renomeado para Analista**, o **Excel só de leitura com a cara do Power BI** e o **app (web e celular)**: login, todas as páginas do Power BI em leitura, Admin → Pessoas, entrar e sair do turno com check-in. Banco até a migration `035` do bot e a `053` do app; workflow de 251 nós; 578 testes do bot, 265 da API e 93 das telas.

### Adicionado
- **O cargo "Operador" passa a se chamar "Analista"** (pedido PB7, decidido em 23/10/2026; migration `035`): os dados (`UPDATE` de quem era Operador), a trava `usuarios_cargo_check`, as funções `cadastrar_usuario`, `trocar_cargo` e `coleta_exigir_permissao`, o bot (comando `adicionar cargo Analista ...`, ajuda, IA e mensagens) e o app (permissões e a API passam a gravar "Analista"). "Operador" continua aceito por um tempo como nome antigo: o gatilho `usuarios_cargo_apelido` grava "Analista". Desfazer: `035_cargo_analista_desfazer.sql`.
- **Excel só de leitura sobre o banco** (`scripts/gerar-excel-labflow.ps1` + `excel-labflow.config.json`): painel com cartões e uma aba por análise, com gráficos de tendência e a tabela com o registro mais recente primeiro, atualizando com Dados > Atualizar Tudo. A senha do `labflow_leitura` fica só no Windows. Detalhe em `docs/scripts.md`.
- **`excluir_coleta` recusa também coleta com desvio de drop** (migration `034`, pedido da sessão do app na revisão da `033`): o desvio de drop sai junto na exclusão em cascata e não entra no arquivamento; hoje só existe em drop concluído (já recusado), mas a checagem explícita evita depender disso.
- **Corrigir, excluir e recuperar coleta por funções do banco** (PB4, parte 1; migration `033`): `corrigir_coleta`, `excluir_coleta` e `recuperar_coleta`, para o app e, depois, para o bot. **Excluir arquiva** (o registro inteiro, com drops e arquivo, vai para `registros_excluidos`; nada muda nas views nem no bot) e é **recusado** se a coleta tem análise, drop concluído ou TAB; recuperar (Admin, com motivo) volta com os mesmos ids. Corrigir muda tanque, data, navio e quem coletou (a data recalcula os drops pendentes); Operador e Admin em qualquer coleta, Coletor só na própria sem análise. Tudo vai para `historico_alteracoes` (view `vw_historico_alteracoes`). O bot ainda não usa: o comando `corrigir coleta` do WhatsApp continua como estava.
- **Hora de cada leitura (pedido PB1 da sessão do app):** `analises` ganha `pre_leitura_em` e `leitura_final_em`, preenchidas por **gatilho no banco** (vale para o bot, o app e qualquer escrita futura; o workflow não muda). Leituras antigas ficam sem hora. `bi.leituras_nfc` ganha `lida_em` no fim da lista. Migration `030`.
- **Funções do banco para cadastrar pessoa e trocar cargo (pedido PB5 da sessão do app):** `cadastrar_usuario(nome, telefone, cargo, quem)`, `trocar_cargo(usuario_id, cargo, quem)` e `gravar_cargo_bot(...)` (migration `031`). Só Admin; telefone obrigatório (12 ou 13 dígitos); cargos Admin, Operador, Consultor e Coletor; o banco nunca fica sem Admin. O comando `adicionar cargo ...` do bot passa a usar essas funções (um nó novo, `Montar resposta cargo`, mostra a recusa no WhatsApp). Só o `labflow_app` executa. As funções que o app chama são `SECURITY DEFINER` com `search_path` fixo (o app conecta com um papel sem INSERT/UPDATE nas tabelas do bot).
- **Folha de Coliformes pela foto** (17/10): folha cumulativa com a data de cada grupo de linhas; só linhas a partir de 13/10/2026; só o que é novo; "—" grava lido negativo; "+" grava positivo e pergunta se abre a composta lote a lote; E.coli "+" só avisa; linhas de navio acham a composta de embarque. Comando interno `Coliformes da foto` (nodes `BD · Coliformes da foto` e `Montar resposta coliformes da foto`); o "abrir" lote a lote passa a aceitar a composta concluída positiva. Sem migration.
- **Foto do recebimento NFC só com o que é novo** (16/10): lote que ainda não existe registra e grava os resultados da linha no mesmo sim (sem mandar a foto de novo); lote registrado só entra com resultado que falta ou mudou; o que já está igual no sistema não aparece. O comando de recebimento NFC aceita `resultados ct 14 bl72 22` no fim da linha (`BD · Gravar recebimento NFC` grava em `contagens_nfc` o lido e o final). Sem migration.
- **"Todos" de uma vez** (seção 18 do `docs/comandos.md`): `bl72 load 44502 todos deu <10 exceto lote 3 deu 20` grava o resultado em todos os lotes (recebimento), amostras (embarque) ou lotes do NFC que saem hoje, ou na data dita, e ainda não têm resultado; o "exceto" dá outro valor a um lote ou o deixa de fora. Um só sim.
- **Todos os tanques sem crescimento:** `bl todos os tanques navio O.SKY 123 deu <1 exceto tanque 1C normal <1,1,0` grava <1 nas 3 placas de cada leitura que sai na data (terra ou navio, normal e stress); a exceção com placas grava o que deu e o não ok volta com o comando de desvio pronto (não abre desvio sozinho). Nodes `BD · Leituras do todos` e `Montar pergunta placas todos`, pelo mesmo caminho da foto de NFC (`placas_lote`). Sem migration.
- **Leitura antecipada nos tanques:** sem nada vencendo, o comando de placas pega a próxima leitura ainda sem placas e avisa "⏩ Leitura antecipada". No concentrado e no NFC o prazo já não travava.
- `recebimento` antes do load passa a valer nos comandos de C.T/B.L (`bl72 recebimento load ...`). Formatos 37 e 38 no prompt da IA. 29 testes novos em `tests/resultados-todos.test.js` e no catálogo da IA.
- **TAB de tanque de terra "completo" (só Admin):** `Tab feito dos tanques terra 44 coleta 06/10/2026 completo` registra a coleta (com drops e arquivo) e as análises normal e stress que faltarem, marca `<1,<1,<1` nas leituras e como feitos os drops já vencidos até a data do TAB (o que não chegou na data fica sem marcar ou pendente) e registra o TAB, num SQL só e sem duplicar. Se o Admin mandar o TAB de tanque sem coleta, o bot pergunta e o "sim" roda o completo.
- Atalhos de texto `tq 44 16/10` e `tab tanque terra 47 06/10/26` (não passam mais pela IA, que os confundia com "em confirmação").
- Foto de TAB com bloco só de tanques (`TQ 44 16/10`), sem número de load; para o Admin vira o comando `completo`.
- Foto: composta com lote repetido é recusada antes do "sim" (antes gravava o recebimento e falhava nas compostas).
- O recebimento aberto pelo TAB / Coliformes (Admin) já grava **C.T, B.L 72h e B.L 120h = `<10`** nos lotes novos; resultado existente não é sobrescrito. Sufixo `resultados <10` no comando de recebimento (só Admin).
- **Admin abre a composta pelo TAB / Coliformes** (comando e foto): quando a composta não existe, o bot pergunta e, com "sim", registra o recebimento dos lotes que faltam, cria as compostas e registra o teste. Outros cargos seguem barrados. `fabrica` aceita no comando; testes em `tests/tab-abrir-composta.test.js`.

### Corrigido
- **Respostas das fotos de laudo objetivas** (21/10, TAB, recebimento, embarque, NFC e recebimento NFC): só o que vai ser registrado (TAB: o que vai para o caldo, as compostas novas e os tanques com "coleta nova"; recebimento e embarque: load, lotes e compostas), sem a lista de comandos, sem as regras por escrito ("só o Admin abre", "valor riscado não foi lido", "não abro desvio sozinho", legenda de siglas) e sem citar o que já está no sistema; se não há nada novo, responde "nada novo para registrar" (o analista digita, manda a foto de novo ou um áudio). O que grava depois do sim não mudou.
- **Backup diario do banco voltou a funcionar** (21/10): desde a migration 050 do app (schema `app`) o `backup-db.sh` falhava com `permission denied for schema app` e deixava arquivo vazio (cron de 20 e 21/10). Agora o dump e feito pelo administrador do banco, confere a lista de tabelas e apaga o arquivo se falhar. Ultimo backup bom do cron antes disso: 19/10.
- **Coliformes pela foto, resultado em branco** (19/10): folha sem nada nas colunas de resultado vira "vai para o caldo" (antes o prompt ensinava `-` e o bot lia negativo); o grupo do papel que junta compostas (`1-6` = `(1-3)` + `(4-6)`) grava em cada uma, e item diferente do sistema usa a composta que já existe e avisa, em vez de abrir outra. A resposta ficou objetiva: o que vai para o caldo, o que recebe resultado (negativo/positivo) e o que o Admin abre antes; não fala mais de linhas antigas nem do que já está gravado.
- **Resposta repetida da foto (16/10):** a foto do laudo leva mais de 1 minuto na IA e a Evolution reentregava a mesma mensagem a cada ~65 s; cada reentrega rodava o fluxo e o bot respondia 3 vezes. Agora o id da mensagem é gravado (migration `032_mensagens_recebidas`, só o id e a hora) e a reentrega é descartada no `Interpretar comando`. Os reenvios internos do bot não têm id e seguem normais.
- **NFC recebido: o chat mostra o número do laudo** (decisão de 16/10): a foto, a confirmação do comando, o "era ..." da correção e as consultas mostram o valor lido (`CT 4368`), sem a conta da diluição. O banco continua gravando também o valor multiplicado (`contagens_nfc.valor`), que é o que o Power BI mostra.
- IA: "bl" sozinho vale bl120 também nas placas de tanque (a regressão de 16/10 achou bl72; 59 de 60 antes da correção).

### App (web e celular, em `app/`)
- **Acabamento visual:** mesma paleta aprovada (laranja claro e creme, azul nas ações), com mais cuidado nos detalhes: **ícones no menu** (lateral e barra de baixo, sem emoji), cartões com profundidade leve, títulos com mais hierarquia, **etiquetas** com fundo suave e texto escuro (não quebram em duas linhas; Ok e Não ok sempre com texto), botões com estados (passar o mouse, apertar, teclado) e largura natural no computador, campos com foco visível, tabelas com cabeçalho marcado, linhas alternadas e destaque ao passar o mouse, item ativo do menu com marcador, e a conferência das estufas com o rótulo e a situação lado a lado (APP-030).
- **Modo escuro e gráficos refinados (segunda rodada do acabamento visual):** o app acompanha o aparelho (claro ou escuro) e, em **Minha conta → Aparência**, dá para escolher **Automático, Claro ou Escuro** (vale só neste aparelho; a cor da barra do celular acompanha). Mesma família de cores (marrom quente e laranja), com contraste conferido. No **G2** a zona acima do limite ganha um fundo avermelhado suave e a linha do limite fica vermelha; no **G4** as barras têm cantos arredondados, eixo com valores e cores que funcionam no claro e no escuro (a legenda e a tabela com os números continuam) (APP-031).
- **Layout profissional e gráficos nas telas com dados** (a pedido do Danyllo, com referência nos LIMS de mercado): **menu lateral azul** com ícones; **barra branca no topo só com símbolos** (engrenagem para configurações e aparência; boneco abre o menu da conta com nome, cargo, trocar senha e sair); **painéis com barra de título**, tabelas compactas, fonte menor (13 px no computador), cantos de 4 px e sombras mínimas, com o laranja da marca só como destaque; modo escuro azul-acinzentado. **Visão geral** ganha dois gráficos (**análises registradas por dia**, em colunas, e **Não ok por dia**, em linha) e **todas as páginas com situação ou status** ganham as barras "**Por situação**" acima da tabela (com números e porcentagem; tocar numa barra filtra a tabela). A API devolve o resumo no mesmo pedido da lista e a série diária na Visão geral (APP-032).
- API em **FastAPI** com testes automáticos no GitHub Actions sobre um PostgreSQL de teste (todas as migrations e os dados fictícios de `db/seeds`); `/saude` e documentação em `/docs` (APP-001, APP-002).
- Migration **050** do app: schema `app` (credenciais, senhas provisórias, sessões) e papel `labflow_app_web`, que lê as tabelas do bot e grava só no schema `app` (APP-003). Aplicada no servidor de demonstração em 19/10/2026.
- Login com usuário curto e senha (argon2), sessão em cookie seguro por até 30 dias sem uso, bloqueio de 15 min após 5 senhas erradas, sair e "quem sou eu" com o cargo lido a cada chamada (APP-004).
- Permissões por cargo (Admin, Operador, Consultor, Coletor) num lugar só (APP-005).
- Senha provisória gerada pelo Admin (24 h, uso único), troca obrigatória no primeiro login, mínimo de 8 caracteres, senha igual ao usuário recusada (APP-006).
- Admin → Pessoas: lista com situação (sem telefone) e usuário curto (APP-007).
- Páginas **Coletas** e **Recebimento** só leitura, pelas views do Power BI, com filtros e paginação (APP-008).
- Exportar para **Excel** as páginas Coletas e Recebimento, com os filtros aplicados (APP-009).
- **Pendências de hoje** (vence hoje e atrasados) por bloco, lendo as views do Power BI (APP-010).
- **Container** da API (`app/api/Dockerfile`) e stack separada com acesso só pelo **Tailscale** (`app/api/deploy/`), sem porta pública; comando `primeiro_admin` para o primeiro login do Admin; a migration 050 passa a dar o `CONNECT` no banco ao `labflow_app_web` (o banco do servidor não deixa o `PUBLIC` conectar); CI no Postgres 15, igual ao servidor, e conferindo que a imagem sobe (APP-011).
- **API no ar** no servidor de demonstração em 19/10/2026, só pelo Tailscale, com o primeiro Admin logado (APP-011).
- **Telas do app (Fase C)** em React + TypeScript (`app/web/`), entregues pela própria API em `/app/`: menu lateral no computador e barra embaixo no celular, paleta aprovada, faixa "Dados de demonstração", app **instalável** que guarda só os arquivos das telas (nenhum dado no aparelho); imagem em dois estágios e CI testando e montando as telas (APP-012).
- **Entrar, criar a senha e sair** pelas telas do app: botão Entrar travado enquanto espera (dois cliques mandam um login só), mensagens de senha errada, login bloqueado e sem internet em português, troca obrigatória depois da senha provisória (confere tamanho, senha igual ao usuário e repetição antes de mandar), troca voluntária pedindo a senha atual, Sair no menu e volta automática para a tela de entrar quando a sessão acaba (APP-013).
- **Início com as pendências de hoje:** cartões **Para hoje**, **Atrasados** e **Desvios abertos** (tocar filtra a lista), pendências por bloco do relatório do dia com a situação em texto e a data, bloco grande recolhido em 8 com "Mostrar todos", atualização sozinha a cada minuto. A API passa a dar o total de desvios abertos e a referência de TAB e Coliformes com a composta e o lote ("Load 90009 · Composta #18, lote 8"), que antes saía repetida (APP-014).
- **Páginas Coletas e Recebimento na tela:** lista das páginas do laboratório, filtros guardados no endereço (recarregar ou mandar o link mantém o filtro) com etiquetas removíveis, tabela no computador e um cartão por linha no celular, situação em etiqueta de texto, paginação, **Exportar Excel** do filtrado e **Imprimir só o filtrado** (todas as linhas, não só a página da tela; A4 em pé ou deitado; título, filtros, data e "Página X de Y"); atualiza a cada minuto (APP-015).
- **Admin → Pessoas completo:** **Nova pessoa** (nome, telefone, cargo e usuário curto, sugerido pelo nome; cadastra pela mesma função do bot, então a pessoa já é reconhecida no WhatsApp, e gera a senha provisória, tudo ou nada), **trocar cargo** (função do bot; não deixa o sistema sem Admin), **desbloquear** quem errou a senha 5 vezes, **bloquear e liberar o acesso** ao app (o Admin não bloqueia a si mesmo) e gerar senha provisória, sempre com confirmação dizendo o que vai acontecer. No celular, por **Minha conta**. Migration **051** (o app pode chamar `cadastrar_usuario` e `trocar_cargo`), com desfazer; o CI desfaz e reaplica todas as migrations do app (APP-016).
- **API das páginas Tanques, Drops e Desvios** (leitura pelas views do Power BI `bi.leituras_nfc`, `bi.drops` e `bi.desvios`): filtros (período, origem, tanque, navio, análise, frasco, etapa, resultado, drop, abertos/concluídos, situação, quem), paginação e Excel com os mesmos filtros; desvios abertos primeiro; o Coletor não vê (APP-017).
- **API das páginas Embarque, TAB e Coliformes (com Howard), Recebimento NFC, Navios e Visão geral:** leitura pelas views do Power BI, filtros, paginação e Excel; **Navios** (nova) soma por navio e viagem as coletas, tanques, leituras lidas e pendentes, Não ok e desvios; **Visão geral** dá os números do período (padrão 30 dias), as pendências por bloco (iguais às do Início) e os 20 Não ok mais recentes; Recebimento NFC sem Ok/Não ok (o NFC recebido não usa os limites do concentrado); o Coletor não vê (APP-018).
- **Todas as páginas do Power BI no app:** Tanques, Drops, Desvios, Embarque, TAB e Coliformes, Recebimento NFC e Navios na mesma tela de Coletas (filtros, Excel, imprimir, cartões no celular), resultado Positivo/Confirmado como alerta e Negativo como ok; **Visão geral** com o período (padrão 30 dias), os números do período (em vermelho quando há Não ok), as pendências por bloco e os Não ok mais recentes com link para a página; datas estranhas não derrubam a tela (APP-019).
- **Gráfico G2 no Recebimento:** C.T 48h, B.L 72h e B.L 120h ao longo do tempo, um painel por análise com a **linha do limite**; Não ok em vermelho **e** quadrado, "menor que" vazado, detalhe ao passar o dedo; tocar num ponto filtra a tabela pelo load; responde aos filtros da página. A API dá os pontos e os limites, e um teste confere que os limites batem com o Não ok da view do bot (APP-020).
- **Tanques terra e Navios separados, cada um com status e a sua página:** Páginas agrupadas em Geral, NFC e FCOJ (concentrado); "Recebimento FCOJ" e "Embarque FCOJ" separados. **Tanques terra** tem uma linha por tanque e coleta e abre a página do tanque (leituras com o método, drops, desvios, TAB, Coliformes e Howard). **Navios** lista todos os navios (NFC e FCOJ) e abre a página do navio: os tanques NFC e o concentrado por linha e fase, que leva ao Embarque FCOJ já filtrado. Status: **Concluído** quando nada está pendente (leituras, drops, desvios, C.T/B.L do embarque, TAB, Coliformes e Howard), **Atrasado** quando algo venceu, senão **Em andamento**. Os alertas da Visão geral levam direto ao tanque, ao navio ou ao load (APP-019b).
- **Migration 052 do app (o turno):** `app.turnos` (Manhã 08–16, Tarde 16–00, Madrugada 00–08), `app.entradas_turno` (quem entrou, com entrada e saída editáveis; um turno aberto por pessoa), `app.relatorios_turno` (textos à mão, encerramento e reabertura com motivo), `app.atividades_fixas` (a lista de 16/10, com "só às sextas") e `app.atividades_feitas` (Feito / Não feito de atividade fixa ou pendência escrita), com desfazer. Não altera tabela do bot (APP-021).
- **Entrar e sair do turno:** tela **Turno** (na barra de baixo): escolher Manhã, Tarde ou Madrugada (o app sugere pelo horário), ajustar a própria entrada, **Sair do turno** com confirmação e a hora (dá para mudar) e corrigir o horário dos últimos turnos; uma entrada aberta por pessoa; a Madrugada conta no dia em que começa; quem esqueceu de sair sai sozinho no fim do turno; Consultor não entra. No Início, o cartão **Feito no turno** (coletas, leituras de NFC, drops concluídos e atividades do turno no horário do turno) e o aviso para entrar no turno (APP-022).
- **Correção:** entrar num turno escolhe sempre o turno em andamento ou o próximo, nunca um que já terminou (às 02:00, a Tarde com entrada 15:00 caía na Tarde da véspera e a entrada fechava na hora, sem o app avisar) (APP-022).
- **"Analista" no lugar de "Operador" nas telas:** menu, Minha conta e Admin → Pessoas mostram "Analista"; a API aceita "Analista" ao cadastrar e trocar cargo e grava "Operador" até a sessão do bot trocar o nome no banco e no WhatsApp (pedido PB7).
- **Atividades fixas do turno no Início:** "Para fazer agora" com a lista do turno (a da entrada da pessoa), cada atividade com **Feito** e **Não feito** (grava quem e quando; tocar de novo desmarca); a que só vale numa sexta aparece só nas sextas; o **Não feito** vira **pendência herdada** no turno seguinte, com a caixa de Feito, até alguém fazer ou passarem 3 dias; o cartão Feito no turno conta as atividades (APP-023).
- **Relatório do turno:** página por turno e dia, a mesma para todos (link na tela Turno): **analistas** com entrada e saída; **análises feitas** (coletas, leituras de NFC, drops concluídos e atividades do turno, por pessoa, pela hora em que foram gravadas); **Adiantado** em linha separada (registrado antes da data prevista; não conta como feito); **pendentes** neste momento por bloco; atividades do turno sem Feito; o que só tem data (C.T/B.L, TAB, Coliformes, Howard) em uma linha do dia; campos **escritos à mão** (pendências, esterilizações pendentes, ocorrências, outros analistas); turno anterior e próximo; **imprimir** (APP-024).
- **Encerrar o turno:** a última pessoa toca em **Encerrar turno** no relatório e vê o que passa adiante ("Ficam para a Tarde: ..."); o relatório vira só leitura e a saída dela é registrada; se ainda há gente no turno, o app diz quem (o Admin pode fazer sair os outros). Sem encerrar, o turno **se encerra sozinho** quando o próximo começa (e quem esqueceu de sair sai no fim do turno). O **Admin reabre com motivo** (fica guardado) e o turno reaberto não se fecha sozinho de novo. As **pendências escritas à mão** viram **recados** com a caixa de Feito no Início do turno seguinte (APP-025).
- **Esterilização:** tela com os botões **Ponteira, Meio, Frasco, Descarte e Outro**, número do ciclo (e o nome do meio, ou o que foi, quando pede), lista do turno com **corrigir e excluir pedindo motivo** (excluir não apaga; o que estava escrito antes fica guardado) e o **gráfico G4** de esterilizações por tipo e turno na semana, com a tabela dos números; aparece em "Esterilizações realizadas" do relatório do turno. Sem resultado da fita; o Word continua como rastreio. **Migration 054** (APP-026).
- **Temperatura das estufas:** aba **Estufas** (menu lateral; bloco no fim do Início e link) com as **11 estufas** (a 06 é auxiliar, sem faixa): uma conferência por estufa em cada turno, com **Supervisório** e **Field chart**, cada uma **Ok** (sem número) ou **Não ok** (pede a temperatura em °C e aceita observação); status Ok, Não ok ou Pendente; a diferença (field chart − supervisório) quando as duas temperaturas foram digitadas; a faixa de trabalho ao lado. Estufa Não ok entra nas ocorrências do relatório do turno, com a temperatura. **Migration 055**; as faixas reais ficam só no banco, e o repositório tem só as fictícias (`db/seeds/faixas_estufa_exemplo.sql`) (APP-027).
- **Admin → Turnos e estufas** (só o Admin, menu lateral): muda os **horários padrão** dos três turnos (precisam cobrir as 24 horas); **atividades fixas** de cada turno (adicionar, editar o texto e os dias da semana, subir e descer, desativar e reativar: nada se apaga); **estufas** (adicionar, desativar) e a **faixa de trabalho** de cada uma, com vigência (a nova encerra a anterior e o histórico fica). As faixas reais entram só por aqui e ficam só no banco (APP-028).
- **Corrigir e excluir coleta pelo app:** na página Coletas, o tanque abre a **coleta**; **Corrigir** (tanque, data, quem coletou e, na de navio, o navio) mostra o "antes → depois" e só grava depois de confirmar; **Excluir** não apaga: a coleta sai das páginas e fica guardada, e **coleta não pede motivo**. A regra e a permissão são as do banco (as mesmas funções do WhatsApp): Analista e Admin em qualquer coleta; o Coletor só na própria e sem análise, drop concluído nem TAB; quem tem análise, drop concluído ou TAB não exclui e a data não muda; tudo vai para o histórico. O **Admin** vê as **Coletas excluídas** (menu lateral) e **recupera com motivo**, e a coleta volta com o mesmo número. **Migration 056** (só libera ao app chamar as funções) (APP-029).
- **Entrar no turno só na hora:** dá para entrar no turno em andamento ou no próximo, se ele começa em até 2 horas (quem chega mais cedo); antes disso o app avisa ("A Tarde começa às 16:00. Entre quando chegar ou escolha a Madrugada.") (APP-022).
- **Check-in no turno:** Operador e Coletor só usam o resto do app (Início, páginas e, depois, o relatório do turno) depois de marcar a entrada; antes disso, qualquer tela mostra o Turno, e a API recusa ("Entre no turno antes de continuar."). Entrada e saída valem a **hora do toque**; corrigir o próprio horário pede **motivo**, e o horário marcado no app fica guardado (migration **053**). Admin e Consultor ficam livres (APP-022b).

## [1.3.0] - 2026-10-15

Primeira versão em **piloto de 1 mês no laboratório** (desde 13/10/2026: 5 operadores e 1 admin, dados reais autorizados pelo gestor). Em destaque: **comando por áudio**, **IA resiliente** (Gemini → Groq, com limite diário), **leitura de laudo por foto** (recebimento, TAB, Coliformes, NFC, embarque e Recebimento NFC), **Recebimento de NFC** com diluição e página própria no Power BI, **`coletado por`** e o cargo **Coletor**, fábricas travadas e consultas de resultado. Banco até a migration `029`; workflow de 244 nós; 474 testes.

### Adicionado
- **Comando por áudio** (Fase 5 adiantada): o Gemini transcreve o áudio do WhatsApp (até 1 minuto), o bot responde "🎤 Ouvi" e o texto vai direto para a IA, que sempre pede "sim" antes de gravar; "sim"/"não" falados confirmam. Seção 16 do `docs/comandos.md`; testes em `tests/voz.test.js`.
- Regressão do prompt da IA com frases de placas e de repetição (`scripts/gerar-teste-prompt-ia.js`, 52 frases).
- Painel: a página **Desvios** junta os desvios de drop e de tanque (migration `019`), com filtro por tipo e por análise, e a tabela com placas, prazo e resultado.
- **IA resiliente** (piloto de 13/10: o Gemini respondeu `503` em ~1 de cada 7 chamadas, com chamadas penduradas por mais de 5 minutos): texto livre e áudio agora usam chamadas HTTP com **tempo máximo de 20 a 30 s** e **reserva automática** (Gemini → Groq → Gemini 3.8 Flash no texto; Gemini → Whisper do Groq no áudio), com resposta padronizada para o resto do fluxo. Ver `docs/arquitetura.md`.
- **Limite diário de IA** por pessoa (100) e no total (500), com a migration `020_uso_ia.sql`: passou do limite, o bot avisa e não chama nenhum provedor.
- **Pré-tratamento da fala e do ditado** sem IA (`menor que 10` → `<10`, `lotes 11 a 16` → `11-16`, números por extenso, `Lod 43 699`, `ente 2655`, ordem item/fábrica, ditado de C.T/B.L) e **atalho de áudio**: fala que já é um comando completo de C.T/B.L, recebimento ou compostas não chama a IA (continua pedindo "sim"). 31 testes novos.
- **Fábricas travadas** (decisão de 14/10): só AQA, CON, COL, UCH, ITA e TMG. O nome da cidade (por extenso ou falado) vira a sigla, letra torta (AOQ, AKA) vira a sigla parecida só quando é única, e o bot avisa o que corrigiu; qualquer outra é recusada, sem cadastrar fábrica nova. Antes, qualquer sigla digitada criava uma fábrica.
- **Navios e tanques por extenso:** Orange Sky vira O.SKY; 1 center vira 1C, 2 port vira 2P, 3 starboard vira 3S, 2PS vira os dois lados (2P, 2S). O prompt da IA ganhou a lista das seis fábricas e esses nomes. 10 testes novos.
- **Leitura de foto de laudo (fase 1):** a foto do laudo de recebimento, TAB ou Coliformes vira uma lista de comandos oficiais com **um só sim**. Gemini com visão (3 Flash Preview, reserva 3.5 Flash-Lite, 3 tentativas cada) devolve só dados, o código valida (fábricas travadas, load/item, lotes, marcas de composta, ano da coleta dos tanques) e acha as compostas existentes para mostrar o #N. O `sim` agora executa **uma lista** (`Expandir comandos` + reenvio um por vez). Conta no limite diário (tipo `foto`). Seção 16.5 do `docs/comandos.md`; 23 testes em `tests/foto-laudo.test.js` (respostas simuladas, nenhuma foto no repositório).
- **Foto do laudo de NFC (resultados das placas):** a foto do laudo com as 3 placas de C.T, B.L e WORT de cada tanque (normal e stress) vira uma confirmação compacta com ok / não ok e **um só sim** que grava todas as leituras de uma vez (`BD · Executar placas da foto`). Número colado só vale com exatamente 3 valores; o que não separa fica de fora. **Não abre desvio sozinho**: lista os não ok com o comando de placa pronto. Sem migration (pendência `PLACAS` com `acao: placas_lote`). 17 testes em `tests/foto-nfc.test.js`.
- **Resultados de C.T/B.L do recebimento NFC:** `ct nfc load 44300 lote 10 past deu 14` (e `bl72`, `bl120`), com confirmação por sim; o número lido é **multiplicado pela diluição** do lote (14 com 10^1 = 140), **sem alarme** (o NFC recebido não usa os limites do concentrado e fica fora do relatório do dia), resultado repetido corrige e corrigir a diluição recalcula. Entra nas consultas `quais ct tenho para ler hoje?` e `quanto está o CT do load ...` e na leitura por foto (valor riscado não vale). Migration `027` ganhou `contagens_nfc`, `vw_contagens_nfc`, `vw_contagens_nfc_previstas` e `bi.recebimento_nfc` (base da página do Power BI). `tests/recebimento-nfc-resultados.test.js`.
- **Página Recebimento NFC, ajustes (15/10):** resultado final sem `Mi` no gráfico, os gráficos viraram **2 de tendência** (fresh e pasteurizado, cada um com C.T 48h e B.L 120h) e **1 de colunas com os NFCs analisados por fábrica**, filtro Tipo em lista e botão do menu `Receb. NFC` (antes dois botões ficavam `Recebime...`).
- **Recebimento NFC: uma mensagem só (15/10):** a foto grava todas as linhas de uma vez (comando com linhas separadas por `;`) e responde numa mensagem só, em vez de uma por linha.
- **Foto do NFC: 10 colado no expoente (15/10):** `101`, `102`, `103` e `104` na diluição valem 10^1 a 10^4 (antes eram lidos como o número 101, 103...).
- **Arrumação (15/10):** números do README atualizados (244 nós, 49 tipos de comando, 23 migrations, 26 tabelas, 17 views, 11 páginas no painel, 474 testes); branches locais já mescladas apagadas; backlog e roadmap do Obsidian revisados.
- **Cargo Coletor (15/10):** só registra a própria coleta e corrige/apaga a própria coleta quando erra o tanque (`corrigir coleta tanque terra 42 para 43`, `apagar coleta ...`); o resto é barrado no bot e na IA. Migration `029`.
- **Coleta com `coletado por <nome>` (15/10):** o registro de coleta (terra e navio) aceita o nome de quem coletou, quando não foi quem mandou a mensagem; as consultas e o painel mostram esse nome (migration `028`). Sem o nome, vale quem mandou, como antes.
- **Diluição falada (15/10):** o recebimento NFC aceita `10 elevado à terceira`, `10 diluído à terceira`, `10 à primeira`, `10 a 3`, `10^3`, `10 ao cubo` e números por extenso; a IA de texto escreve sempre `10 elevado a N`.
- **Túnel do Power BI automático (15/10):** `scripts/tunel-powerbi.ps1` mantém o `localhost:15432` de pé e reconecta sozinho; tarefa agendada do Windows inicia com o login (ver `docs/scripts.md`).
- **Página `Recebimento NFC` no Power BI (15/10):** tabela `bi recebimento_nfc` (view `bi.recebimento_nfc`, migration 027) e página com lotes por mês e tipo, resultado final médio por análise e tipo, lotes por fábrica e a tabela com **diluição, valor lido na placa e resultado final já multiplicado**. Gerada por `node scripts/gerar-painel-powerbi.js`; o painel só atualiza depois de aplicar a migration 027 e conferir no Power BI Desktop.
- **NFC identificado pelo item 129 (15/10):** o laudo de recebimento do NFC tem o título só `Recebimento`; a foto e o comando decidem pelo item 129 (concentrado com 129 é recusado, laudo misto lê só o NFC). Regras novas: `past` só na AQA e sempre 10^1; `fresh` de 10^2 a 10^4; cada linha da foto tem a própria data; o recebimento NFC é **um lote por comando** e a foto gera um comando por linha.
- **Recebimento de NFC (item 129):** comando `recebimento nfc load 44300 fab aqa item 129 lote 10 past 10 elevado a 1` (o início é opcional), com o tipo `fresh`/`past` e a diluição por lote; o mesmo lote vale nos dois tipos e repetir corrige. Migration `027` (`recebimento_nfc` + `vw_recebimento_nfc`), ajuda `comandos recebimento nfc`, formato 33 do prompt da IA e leitura do laudo por foto. Seção 17 do `docs/comandos.md`; `tests/recebimento-nfc.test.js`.
- **Foto de TAB e Coliformes numa mensagem só:** em vez de um comando (e uma resposta) por composta, a foto manda um único `Tab feito das compostas #18 a #34` (ou `Coliformes feitos ...`), com faixas, e a confirmação lista as compostas por load. A data do papel vale se for de hoje ou dos últimos 3 dias.
- **Resultados do embarque por foto:** a foto do laudo de embarque lê C.T, B.L 72h e B.L 120h por amostra (valor riscado não vale), mostra uma linha por amostra com 🚨 e correções, e grava tudo com um sim (`BD · Gravar contagens da foto`, pendência `TAB` com `acao: contagem_lote`). Embarque ainda não registrado: registra primeiro e pede a foto de novo. 12 testes em `tests/foto-embarque-resultados.test.js`.
- **Resultado do tanque:** a leitura prévia sem lançamento (B.L 72h, WORT 120h) conta como ok quando a leitura final da mesma análise (B.L 120h, WORT 240h) já saiu ok; se a final deu não ok ou ainda não saiu, a prévia continua aguardando.
- **Foto do laudo de embarque (FCOJ):** cada linha do papel (linha/fase, load, item da Observação, amostras A1..A3) vira `Embarque navio ... linha .. fase .. load .. item .. amostras ..`, com navio e viagem juntos (`O.Star` + `112` = `O.STAR 112`) e a data da primeira linha valendo para as seguintes. Não cria composta. Os resultados de C.T/B.L ainda não são lidos. `tests/foto-embarque.test.js`.
- **Placas coladas na foto de NFC:** como nenhuma placa passa de 99, 6 dígitos sem separador viram 2+2+2 (`121415` = 12, 14, 15), além dos 3 dígitos que viram 1+1+1.
- **Foto de recebimento (teste ao vivo de 14/10):** a confirmação ganhou o bloco "O que isso cria" com os lotes de cada load e cada composta em linguagem simples (`1ª composta = lote 27`), porque só o comando `(27)(28)(34)…` não deixava claro o que seria criado.
- **Foto de NFC (teste ao vivo de 14/10):** célula de 3 dígitos devolvida pela IA como lista de 1 item (`392`) agora vale (3,9,2); cada célula que fica de fora mostra o comando pronto para corrigir, com `V1,V2,V3` no lugar das 3 placas.
- **Consultas de quem coletou e de resultados** (pedido de 14/10): `quem coletou o tanque 41 do dia 14/10/2026`, `quem coletou os tanques do navio O.SKY 123` (agrupado por pessoa), `quanto está o CT do load 44444 até agora` (lotes lidos, lotes que faltam e alarme; também BL e embarque), `resultado do tanque 41` (placas e ok/não ok) e `desvios do tanque 41 do dia 14/10/2026` (filtro de data). Sem tabela nova; ajuda `comandos consultas`. Seção 16.4 do `docs/comandos.md`; testes em `tests/consultas-resultados.test.js`.
- **Fala com vírgulas e milhar** (áudios reais de 14/10): a transcrição às vezes põe vírgula depois de cada palavra (Recebimento, load, 46,699, fábrica AQA, item, 2655, lotes, 35 a 38.) e escreve o load com separador de milhar. O tratamento da fala agora entende isso, separa grupos de C.T sem vírgula (deu 0 lote 10) e aceita CT, load ...; assim o atalho de áudio (sem IA) funciona nesses casos. 4 testes com as transcrições reais.
- `scripts/sanitize-workflow.ps1` distingue credenciais do mesmo tipo pelo nome (`Groq API` → `GROQ_CREDENTIAL_ID`).
- **Ajuda completa:** o menu comandos agora lista **NFC, Concentrado e Geral** e cada assunto abre (comandos recebimento, comandos tab, comandos coliformes, comandos embarque, comandos howard, comandos ct bl, comandos placas...). Antes só tinha os temas de tanques, escritos como "consultar". 36 testes executam cada comando de exemplo da ajuda.
- scripts/sanitize-workflow.ps1 remove settings.errorWorkflow (ligação do alerta de erro, própria da instância) do arquivo público.

### Alterado
- **Placas de NFC com mais de uma coleta aberta:** quando o mesmo tanque (e frasco e análise) tem mais de uma coleta ainda sem placas e o comando não traz `coleta dd/mm/aaaa`, o bot **pergunta de qual coleta é** (lista cada uma com a data prevista) e não grava nada, em vez de escolher uma sozinho. Com a data, ou com uma só aberta, nada muda. Consulta `BD · Buscar leitura NFC` e node `Montar pergunta placas`; 3 testes novos.
- Painel: navegação com 10 páginas sem cortar o nome e faixa de cartões mais alta (sem barra de rolagem).

## [1.2.0] - 2026-10-09

### Adicionado
- **Resultados de NFC placa a placa** (`docs/specs/nfc-resultados-placas.md` v1.0, tarefas NFC-002 a NFC-008): comandos de placas em triplicata (`ct do tanque 47 normal 12,8,15`, `bl72`, `bl120`, `wort profundidade|superficie 120h|240h`), com ok / não ok pelo limite e "sim" antes de gravar; gravar as placas marca a leitura como feita. Leitura não ok em C.T, B.L ou WORT: o bot pergunta se abre o **desvio de tanque**, que cria a **repetição** (frasco de arquivo, triplicata, mesmos prazos) e fecha sozinho com a nova contagem. `repetição do tanque 47 stress bl120` registra a repetição feita ("reanálise" é o mesmo comando e nunca vira análise nova). Seção 15.3 do `docs/comandos.md`.
- `leitura do dia finalizada` preenche **<1** nas placas de NFC que ninguém digitou.
- Relatório do dia: tanque com leitura não ok aparece com 🚨 e a contagem (`47 🚨 (30, 12, 8)`), alerta por leitura, linha **Desvios de tanque**; no `completo`, `— ok` / `— não ok` também nas linhas de NFC, drops e Howard (limite com vigência na tabela `limites_howard`).
- Consulta de desvios (`quais desvios estão abertos?`, `quais desvios do tanque 47?`) mostra desvios de drop e de tanque.
- IA: catálogo com os comandos de placas e de repetição (texto e frases de áudio), e testes do catálogo.
- Migration `017` (situação no relatório, fechamento automático do desvio de tanque, `limites_howard`) e `018` (placas, resultado e desvio em `bi.leituras_nfc`).
- Painel: a página Tanques virou **Análise TT** (tanques de terra) e **Análise T.N** (tanques de navio): resultado das placas, tendência do C.T por coleta e desvios de tanque (10 páginas).
- Dados de demonstração das placas e de desvios de tanque (`db/seeds/demo_placas.sql`).
- Testes do NFC placa a placa (`tests/nfc-placas.test.js`): 229 testes no total.
- **Painel do Power BI** (`powerbi/labflow.pbip`, formato PBIP versionado): 8 páginas (Visão geral, Coletas, Tanques, Drops, Recebimento, Embarque, TAB e Coliformes), modo escuro, cabeçalho e cartões em HTML (visual HTML Content Secure), filtros por navio/terra, tanque, load, fábrica, item e período. Lê as views `bi.*` (migration 013) pelo usuário somente leitura, por túnel SSH. Gerado por `scripts/gerar-painel-powerbi.js` (com o modo `--so-relatorio`); tabelas de apoio (Loads, Embarques, Calendário) e ligações criadas pelo Power BI Modeling MCP. Números conferidos contra o banco. Backup da versão colorida em `scripts/gerar-painel-powerbi-colorido.js`.
- Migration `014`: a view `bi.testes` ganha as datas de cada etapa (`espalhar_prevista`, `leitura_prevista` e `confirmacao_prevista`), e as páginas TAB e Coliformes mostram **Leitura prevista** e **Confirmação** separadas (o TAB incubado é lido todo dia e pode ir para confirmação antes da leitura prevista).
- Migration `015`: na view `bi.testes`, cada lote da composta de Coliformes aberta aparece com o seu número e o código do bot (`#12.3`), a composta que deu positivo e foi aberta aparece como "Positivo, em confirmação" e a sua próxima data vem dos próprios lotes. A tabela de Coliformes mostra a composta seguida dos lotes, cada um com etapa e resultado próprios (a composta é positiva se algum lote der positivo).
- Painel: Calendário do início do mês de 2 meses atrás até hoje + 15 dias (drop D15); tabelas com uma linha por registro.
- Painel: página **Desvios** (9ª página), com os desvios de drop: em qual temperatura confirmou (7, 13 e 25 °C), por quem abriu e por resultado, filtros por navio/terra, tanque, drop e data da coleta. Fica pronta para receber depois os desvios de tanque e as amostras repetidas. A página Drops fica mais limpa (cartões de drops concluídos e com desvio; gráfico por navio/terra). Demo com 12 desvios.
- **Painel em modo claro**: fundo azul-gelo, cartões e gráficos brancos com borda suave, texto marinho e as mesmas cores de significado; cabeçalho e cartões sem barra de rolagem. O modo escuro continua no gerador com `--escuro`.
- README: próximos passos com a plataforma própria (login, tela do dia, pendências do turno, assistente de IA), RAG das instruções de trabalho e laudos automáticos; o WhatsApp continua como canal opcional.
- Migration `016` (resultados de NFC placa a placa, `docs/specs/nfc-resultados-placas.md` v1.0): tabelas `leituras_placas` (triplicata, "<1" automático), `limites_nfc` (com vigência; os limites reais ficam fora do Git, o repositório traz só `db/seeds/limites_nfc_exemplo.sql` com valores fictícios) e `desvios_tanque` (C.T, B.L e WORT, com a repetição pelo frasco de arquivo em `analises.repeticao_de`), e as views `vw_situacao_nfc` (ok / não ok / pendente com a contagem) e `vw_desvios_tanque`. Ainda sem uso pelo bot (próximas tarefas NFC-002 a NFC-008).
- Dados de demonstração para o painel (`db/seeds/demo.sql` e `limpar_demo.sql`): 3 fábricas, 2 itens, 9 loads de recebimento, 3 embarques em 2 navios e testes em todas as etapas.
- **IA cobre todos os comandos novos** (concentrado, TAB, Coliformes, Howard, C.T/B.L, relatório, leitura do dia finalizada e desvio de drop): o Gemini reescreve a frase livre num formato oficial de um catálogo (intenção `comando`) e o código confere o formato, decide se pede "sim" e reenvia para a regex, que valida de novo. Dado faltando vira pergunta (`incompleto`). Pensado também para o áudio (números por extenso). Testado com 44 frases no Gemini real (44 de 44) e 107 testes automáticos do node `Validar resposta da IA` (`tests/validar-ia.test.js`, catálogo em `tests/catalogo-ia.js`).
- `scripts/gerar-teste-prompt-ia.js`: gera o workflow de regressão do prompt (placar no n8n).
- **`leitura do dia finalizada`**: quem lê o dia fecha tudo o que sai hoje de uma vez (leituras de NFC e drops como lidos; TAB e Coliformes sem crescimento como Negativo), com "sim" antes. O que está em confirmação não muda e C.T/B.L do concentrado ficam pendentes até digitar o valor. O relatório do dia termina com "finalizada por X às HH:MM". Migration `011`. Ver `docs/comandos.md` 15.1.
- **Desvio de drop**: `drop d5 do tanque 45 data 30/09/2026 não ok` abre desvio (com "sim"): repetição do drop de arquivo em 7, 13 e 25 °C por até 5 dias; resultado por temperatura (`confirmou em 13 e 25 graus` ou `não confirmou`); consultas `quais desvios de drops do tanque 45?` e `quais desvios estão abertos?`. No relatório, drop não ok = 🚨 e linha "Desvios". Migration `012`. Ver `docs/comandos.md` 15.2.
- Testes automatizados do node `Interpretar comando` (`tests/`, 80 casos): reconhecimento dos comandos, campos extraídos, prazos de negócio, recusas e permissões. Rodam com `npm test` e na GitHub Action `testes.yml`. Ver `docs/scripts.md`.

### Corrigido
- Resposta do "sim" só depois de gravar (Bug 29): as gravações rodam em fila e só então o bot responde; se o banco recusar, não sai "✅ Feito".
- "Reanálise" virava registro de análise nova, pela regex e pela IA (PR #32).

### Alterado
- A auditoria só cobra "Respond to Webhook" de workflow que tem Webhook.
- `bl` sozinho (e `bls`) passa a valer `bl120`, no registro e nas consultas de C.T/B.L. `bl72` continua valendo 72. Antes, `quais bl tenho para ler hoje?` ia para a IA.
- `CLAUDE.md` com as regras de trabalho do projeto.
- **Alerta de erro no WhatsApp:** segundo workflow (`LabFlow_Alerta_Erro.json`), ligado ao bot em *Settings → Error workflow*, que avisa todos os Admin quando um ramo falha. Não leva o texto das mensagens dos usuários, mascara números longos e não repete o mesmo erro em 10 minutos. Validado de ponta a ponta em 05/10/2026 (falha proposital → um alerta só). Ver `docs/arquitetura.md`.
- 9 testes do alerta de erro (`tests/alerta-erro.test.js`); a Action de auditoria também audita o `LabFlow_Alerta_Erro.json`.

## [1.1.0] - 2026-10-04

### Added
- **Módulo de suco concentrado (FCOJ)**, tudo pelo WhatsApp e sobre o PostgreSQL. Desenho em
  `docs/concentrado.md`, comandos em `docs/comandos.md` (seções 12.1 a 15):
  - **Recebimento** de lotes por load, item e fábrica, e **compostas** (de 1 a N lotes, em
    qualquer combinação) com número curto `#N`
  - **TAB de composta**: caldo → espalhar (+5 dias) → incubar → confirmação (PCA 24h) → resultado,
    com consultas ("quais tabs tenho para espalhar/ler hoje?"), comandos em lote e atrasados com a
    data prevista
  - **TAB de NFC (tank farm)**, por tanque, sempre citando a data da coleta
  - **Coliformes de composta**: caldo → estria (+1 dia) → leitura (+1 dia); a confirmação abre a
    composta lote a lote (no embarque, amostra a amostra)
  - **Embarque** por navio + viagem, linha e fase, com amostras A1, A2... de um load por comando;
    load antigo que nunca passou pelo recebimento é cadastrado na hora (a fábrica é opcional)
  - **Howard** (embarque): porcentagem em 50 campos, sempre par, com confirmação
  - **C.T 48h e B.L 72h/120h por lote e por amostra**, com vários grupos por mensagem
    (`ct load 77001 lote 4 deu 10, lotes 5-10 deu <10`) e valores `=`, `<` e `>`
  - **Alarme**: B.L a partir de 50 e C.T a partir de 200; TAB e Coliformes positivos também
- **Relatório do dia com os quatro blocos** (FCOJ recebimento, FCOJ embarque, NFC tank farm e NFC
  navio) numa mensagem só, com ✅ no lido e 🚨 no que passou do limite. `relatório do dia completo`
  traz só o que já foi lido, com a Situação (`ok` / `não ok`) nas linhas do concentrado. Filtros por
  bloco (`recebimento`, `embarque`, `tanques terra`...)
- Migrations `003` a `010` (`db/migrations/`): relatório de NFC, view das compostas, confirmação do
  TAB, testes por lote e por amostra, busca de composta, embarque, contagens e testes de embarque
- `scripts/sanitize-workflow.ps1`: gera o `LabFlow.json` público a partir do export com IDs reais
- Comandos de embarque, Howard, TAB de NFC e C.T/B.L documentados em `docs/comandos.md`; desenho
  completo do módulo em `docs/concentrado.md`

### Changed
- O workflow passou de 97 para 159 nodes (41 nodes Postgres, todos parametrizados), dentro do mesmo
  bloco "Concentrado" do canvas
- `relatório do dia` deixou de ser só NFC: sozinho, traz os quatro blocos. A linha TAB do tank farm,
  que mostrava `-`, passa a listar os TABs de NFC
- TAB e Coliformes aparecem no **masculino** nos textos de status ("O TAB do tanque 92 está
  Incubado", "Os Coliformes estão Estriados"); no banco os valores continuam como antes
- As telas do TAB e dos Coliformes passaram a mostrar compostas de embarque
  (`O.SKY 133 linha 2 fase 2 (A1-A5)`) e tanques de NFC, além das compostas de load
- `vw_compostas` reúne as compostas de recebimento e de embarque; `loads.fabrica_id` deixou de ser
  obrigatório
- Os arquivos `LabFlow_importar_n8n*.json` (com IDs reais) ficam todos fora do Git

### Security
- Regras também no banco: composta de load **ou** de embarque, teste de exatamente um alvo
  (composta, tanque, lote ou amostra), Howard sempre par (`percentual = campos_positivos × 2`),
  resultado repetido de C.T/B.L corrige o anterior em vez de duplicar
- Gravações novas pedem "sim" (Howard, C.T/B.L, TAB e Coliformes); Consultor só consulta
- `scripts/sanitize-workflow.ps1` confere que nenhum ID real de credencial nem `instanceId` sobra no
  arquivo público

### Notes
- Tudo foi testado pelo WhatsApp em 04/10/2026, com dados fictícios
- O fallback de IA (Gemini) ainda **não conhece** os comandos do concentrado: mensagem livre sobre
  eles cai em "comando inválido". Os comandos precisam ser escritos no formato padrão
- Limites e Situação do Howard e do NFC, `leitura de hoje finalizada`, e-mail e Excel ficam para
  as próximas versões


## [1.0.0] - 2026-10-01

### Changed
- **Breaking (dados):** os dados saíram do Google Sheets e foram para o
  PostgreSQL (banco `labflow` no container `labflow-postgres` da stack). O
  workflow não tem mais nenhum node do Google Sheets: são 22 nodes Postgres,
  todos com parâmetros (`$1`, `$2`...), nunca com texto concatenado
- Os comandos e as respostas do bot continuam os mesmos. A coleta grava
  coleta + drops D5/D10/D15 + bag ou pote numa instrução só, e a conclusão
  de leitura grava o usuário que leu
- **Análise de tanque exige coleta:** o registro liga cada tanque à coleta
  mais recente até a data da análise. Se algum tanque não tiver coleta,
  nada é gravado e o bot responde "Análise não registrada: não há coleta
  ... Registre a coleta primeiro"
- Navio separado em nome e viagem (`O.SKY 123` = nome `O.SKY`, viagem `123`)
- Quem registrou, concluiu ou leu passa a ser guardado como usuário (chave
  estrangeira), e não como texto livre
- "Hoje" é `CURRENT_DATE` do banco (fuso `America/Sao_Paulo`), e a expiração
  de 10 minutos da confirmação é calculada pelo banco
- Workflow reorganizado em 8 blocos coloridos, com nomes padronizados:
  `BD ·` (banco), `Zap ·` (envia no WhatsApp), `Fim ·` (responde ao
  webhook) e `Montar resposta ...` (formata o texto)
- Texto do bot e prompt do Gemini: D5, D10 e D15 são "análises de drop",
  não "reanálises"

### Added
- `db/migrations/001_tanques.sql` (usuarios, navios, coletas, drops,
  arquivo_amostras, analises, confirmacoes) e `db/migrations/002_concentrado.sql`
  (recebimento, embarque, compostas, TAB, Coliformes e Howard; rascunho,
  ainda não aplicada)
- Usuário somente leitura `labflow_leitura`, para o DBeaver e para o Power BI
- Backup diário do banco (`scripts/backup-db.sh`: `pg_dump`, `cron` às 3h,
  14 dias de retenção), documentado em `docs/scripts.md`
- `docs/postgres-migracao.md` (plano e decisões) e `docs/handoff.md`
  (retomar o projeto em outro computador)
- `.gitignore`

### Fixed
- Dois `If` da IA comparavam texto fixo e davam sempre verdadeiro — ver Bug 25
- Duplicar o workflow trocou o caminho do webhook — ver Bug 26
- Referência a node com maiúscula diferente: a coleta gravava e a resposta
  falhava — ver Bug 27
- Telefone cadastrado com zero na frente aparecia como não cadastrado —
  ver Bug 28

### Security
- O banco confere as regras de novo, como segunda barreira: cargo válido
  (`CHECK`), coleta duplicada (`UNIQUE`), vínculo entre coleta, drop, arquivo
  e análise (chave estrangeira) e CT sem pré-leitura
- Consultas sempre parametrizadas, sem montar SQL com texto da mensagem
- Usuário da aplicação e usuário somente leitura separados, e o banco do
  LabFlow isolado do banco da Evolution API
- Senhas só no `.env` do servidor e em Credenciais do n8n; backups com
  permissão restrita (pasta `700`, arquivos `600`)

### Notes
- O servidor é de demonstração, com dados fictícios. O workflow antigo, do
  Google Sheets, continua no n8n **desativado**, como plano B: para voltar
  atrás, desative o novo e ative o antigo (os dois usam o caminho
  `labflow-registro` e não podem ficar ativos juntos)


## [0.9.0] - 2026-09-29

### Added
- A IA passa a cobrir todos os comandos, não só a coleta. Novas intenções
  no Gemini e no `Validar IA`:
  - consultas (`consulta_drops`, `consulta_analises_terra`,
    `consulta_analises_navio`, `consulta_bags`, `consulta_potes`): rodam
    direto, sem pedir "sim", porque só leem a planilha
  - `registro_analise` (frasco normal ou stress, terra ou navio)
  - `concluir_drops` (dia D5/D10/D15, terra ou navio)
  - `concluir_leitura` (pré ou final, CT/BL/WORT, normal ou stress): vai
    direto para o fluxo de leitura, que já lista as leituras e pede o
    "sim". A IA não pede uma segunda confirmação
  - `gerenciar_cargo` (troca de cargo por frase livre)
- Ajuda por tópico, sem IA: `comandos`, `comandos para drops`, `consultar
  análises`, `consultar leituras`, `consultar descarte`, `consultar cargos`
  e `consultar tanques` mostram só os comandos do assunto. Trecho novo
  no Code node, antes do `Gerenciar usuário`
- Mais jeitos de perguntar bags e potes ("bags de terra hoje", "descartar
  potes hoje", "quais potes posso descartar hoje")
- Permissão checada duas vezes: o `Validar IA` recusa na hora o Consultor
  que tenta gravar e quem não é Admin tentando trocar cargo (sem gastar
  um "sim"), e a regex do Code node continua sendo a barreira final. Para
  isso o Code node passa `nivelAtual` ao `Validar IA`
- Exemplos no prompt do Gemini (10 mensagens com a resposta esperada) e
  data de hoje preenchida automaticamente nos exemplos

### Changed
- Resposta de coleta: `Registro de tanque terra/navio efetuado com
  sucesso por <nome de quem enviou>`, seguida de tanques, data e total
- Mensagem de "não entendi" da IA ficou curta: `Comando inválido. Se
  desejar consultar a lista de comandos, escreva o que procura. Por
  exemplo: consultar drops`, com a lista de assuntos. Antes listava todos
  os formatos e poluía o chat
- `Validar IA` devolve `reenviarComando` (consulta e leitura) ou
  `comando_ia` (gravação com confirmação), e o resultado passa pelos Ifs
  `If Reenviar Consulta` e `If Tem Resposta IA`
- Regra do prompt: mensagem de coleta só com números e sem navio é coleta
  de terra, mesmo sem a palavra "terra"

### Removed
- Nodes do ramo `amostra` (sem entrada desde a 0.8.0)

### Fixed
- Troca de cargo por frase livre promovia "gerente" a Admin: a IA trocava
  a palavra pelo cargo válido mais parecido — ver Bug 23
- Apagar a linha de cabeçalho de uma aba ao limpar dados de teste fazia o
  próximo `Append` falhar — ver Bug 22
- Gemini leve respondia `desconhecido` para "coletei os tanques 60 e 61
  hoje" depois que o prompt ganhou mais intenções — ver Bug 24

### Security
- O cargo e o telefone da troca de cargo precisam estar escritos na
  mensagem original: o código confere o texto do usuário e ignora o que
  a IA "corrigiu". Sem isso, um erro de interpretação viraria promoção
- Toda gravação vinda da IA continua pedindo "sim" e passando pelas regras
  da regex na execução (cargo, limites, duplicata)


## [0.8.0] - 2026-09-29

### Added
- IA como fallback da regex (Gemini): mensagem que nenhuma regex reconhece
  vai para o node `Message a model Interpretar IA`, que devolve um JSON
  (`intencao`, `tanques`, `navio`, `data`). Hoje entende coleta de terra e
  de navio, inclusive frases livres ("coletei os tanques 42 e 43 hoje") e
  nome de navio sem a palavra "navio"
- Node `Validar IA`: confere o JSON com as mesmas regras da regex (tanques
  válidos, limites de 8 e 16, data `dd/mm/aaaa`, navio obrigatório) e monta
  o comando no formato padrão
- Confirmação antes de executar: o bot mostra o comando entendido e pede
  "sim" ou "não". A pendência usa a aba `CONFIRMACOES_PENDENTES` (`IDs =
  IA`, `Resumo` = comando), com a mesma expiração de 10 minutos
- Reenvio do comando confirmado ao próprio webhook (`labflowReenvio:
  true`), para executar pela regex normal. Se ainda não for reconhecido,
  responde erro em vez de voltar à IA (sem loop)
- Aviso "A IA está indisponível" quando o Gemini falha; `Retry On Fail`
  com 5 tentativas e 3 s de espera
- Node `If Tem Resposta`: pula o envio de WhatsApp quando não há texto de
  resposta (caso da confirmação da IA), mas continua respondendo ao
  webhook
- Documentação: `docs/arquitetura.md` (seção da IA), `docs/comandos.md`
  (seção 11) e Bugs 20 e 21 em `docs/troubleshooting.md`

### Changed
- `Processar Confirmacao` reconhece pendência da IA (`IDs = IA`) e devolve
  `reenviarComando`
- `scripts/audit-workflow.py`: um HTTP Request que reenvia para o próprio
  webhook do workflow não exige `Respond to Webhook` depois, porque a
  resposta ao webhook original sai por outro ramo e a chamada abre uma
  execução própria
- Nodes `Update Row ANALISES` renomeados para `... Pre` e `... Final`
- Modelo do Gemini trocado para uma variante Flash-Lite depois de falhas
  de disponibilidade

### Removed
- **Breaking:** comando de registro de amostra avulsa (`amostra <número>
  ...`). As amostras do laboratório serão o recebimento e o embarque, em
  planilha própria. Uma mensagem sem comando reconhecido agora vai para a
  IA em vez de virar amostra. O ramo `amostra` ainda existe no canvas do
  n8n, sem entrada, e a aba `AMOSTRAS` está sem uso; ambos serão apagados

### Fixed
- Mensagem "fantasma" no WhatsApp depois de confirmar um comando da IA:
  texto vazio no `HTTP Request Confirmar Resposta` gerava erro 400 e a
  Evolution API reenviava o "sim" — ver Bug 20
- Falha do Gemini (503) aparecia como "Não entendi a mensagem" — ver Bug 21

### Security
- A IA não grava dados: só sugere um comando, que precisa de confirmação e
  passa pelas regras de sempre (cargo, limites, duplicata) na execução do
  comando reenviado
- O `LabFlow.json` continua sem segredos: a credencial do Gemini fica no
  n8n, e o arquivo público traz só o placeholder `GEMINI_CREDENTIAL_ID`


## [0.7.0] - 2026-09-25

### Added
- Conclusão de leituras de análise via WhatsApp (`Concluir [pre|final]
  leitura [CT|BL|WORT] [normal|stress] terra|navio [nome]`), com
  confirmação em duas etapas: o bot lista as leituras que vencem hoje e
  só altera a aba `ANALISES` depois de uma resposta "sim"; "não" cancela
  e a pendência expira em 10 minutos
- Colunas `Pre-Leitura Feita Por` e `Leitura Final Feita Por` na aba
  `ANALISES`, preenchidas com o nome de quem confirmou a leitura; a
  resposta de confirmação mostra "Leitura feita por: <nome>"
- Nova aba `CONFIRMACOES_PENDENTES` (`Numero, IDs, NovosStatus, Resumo,
  Criado Em`) para guardar a pendência entre as duas mensagens
- Script `scripts/audit-workflow.py`, que audita o `LabFlow.json`:
  conexões para nodes inexistentes, nodes órfãos, HTTP Request sem
  `Respond to Webhook`, placeholder `PRECISA_RESELECIONAR` e espaço antes
  de `{{`; com `--public`, também dados sensíveis (ID de planilha e de
  credencial, `instanceId`, `pinData`, telefone, e-mail, chave de API).
  Documentado em `docs/scripts.md`
- GitHub Action (`.github/workflows/audit-workflow.yml`) que roda a
  auditoria a cada alteração do `LabFlow.json`
- Consulta de análises do dia marca com ✅ as leituras já feitas e mostra
  o total no fim (ex: "✅ = lido (2 de 5)"); para o WORT, o tanque só
  ganha ✅ quando Profundidade e Superfície estão lidas
- Confirmação do registro de análise mostra a data da leitura final do
  CT (`Data final CT`)

### Fixed
- Pendências de confirmação nunca expiravam: `toLocaleString('pt-BR')`
  grava `"25/09/2026, 21:08:28"` (com vírgula depois do ano), e a leitura
  por `split(' ')` transformava o ano em `NaN`, fazendo `NaN > 10` ser
  sempre falso. Agora a data é lida por regex (com ou sem vírgula) e
  convertida para UTC; se não der para ler, a pendência é tratada como
  expirada
- Caminho de cargo negado sem `Respond to Webhook`
- Nodes criados depois do export apontavam para `PRECISA_RESELECIONAR`
  no campo Sheet, e a gravação na aba `CONFIRMACOES_PENDENTES` falhava —
  ver Bug 16
- Espaço no começo de algumas respostas do WhatsApp, vindo de espaços
  entre `=` e `{{` no campo `text` dos HTTP Request — ver Bug 17
- Comando de análise com "tanque terra 40" gravava o tanque como
  `TERRA 40`; a palavra "terra" agora é opcional na regex e fica fora da
  captura
- Consulta de análises repetia o tanque no WORT ("Tanques 99 e 99"),
  porque Profundidade e Superfície eram somadas na mesma lista
- "Leitura feita por" gravado na coluna errada por um campo que não foi
  trocado ao duplicar o node de Update Row — ver Bug 19

### Security
- Conclusão de leitura bloqueada para o cargo Consultor, como os demais
  comandos de registro


## [0.6.0] - 2026-09-23

### Added
- Coleta de terra com vários tanques numa única mensagem (até 8), no
  mesmo padrão de lista + `Split Out` do `coleta_navio`; mensagem com um
  tanque só continua funcionando (compatível com o formato antigo)
- Registro de análises de tanque via WhatsApp (`Analise do normal/stress
  do(s) tanque(s) <lista> [navio <nome>], data <dd/mm/aaaa>`), aceitando
  lista de tanques (até 8 terra / 16 navio). Cada tanque gera 4 linhas
  na nova aba `ANALISES`: CT Profundidade, BL Profundidade, WORT
  Profundidade e WORT Superfície, com datas de pré-leitura e leitura
  final calculadas automaticamente
- Consulta de análises do dia (`Quais analises de tanques terra/navio
  saem hoje?`), agrupando por sub-análise + prazo em horas + tipo de
  frasco (Normal/Stress), com WORT Profundidade e Superfície juntos numa
  linha só (exibido como "Psicrotroficos")
- Cargo **Consultor**: acesso só de consulta, bloqueado de registrar
  coleta/análise
- Conclusão de drops em lote via WhatsApp (`Concluir drops [D5|D10|D15]
  terra|navio [nome do navio]`): muda para `Concluído` todas as linhas de
  `DROPS` pendentes com data prevista hoje que batem no filtro, e
  responde com a lista de tanques concluídos

### Changed
- Nomes de navio aceitam o número da viagem junto (ex: `O.SKY 123`), sem
  mudança de código: o nome já era capturado como texto livre

### Fixed
- Cálculo de "hoje" usando o relógio UTC do container: à noite (depois das
  21h em Brasília) as consultas do dia já olhavam o dia seguinte.
  Corrigido com `toLocaleDateString('pt-BR', { timeZone:
  'America/Sao_Paulo' })` em todos os Code nodes de consulta — ver Bug 12
- `Get rows` de aba vazia não repassava nenhum item e a execução parava
  em silêncio (visto em `COLETAS_NAVIO`); corrigido ativando "Always
  Output Data" — ver Bug 14
- Conexões erradas introduzidas ao religar o fluxo manualmente para o
  bloqueio de duplicata (drops de terra sem gravar, ramos de erro ligados
  a nodes de gravação, `HTTP Request` sem `Respond to Webhook`) — ver
  Bug 15

### Security
- Número não cadastrado na aba `USUARIOS` é bloqueado por completo:
  recebe mensagem pedindo cadastro e nenhum comando é executado (antes
  só o comando de cargo checava permissão)
- Bloqueio de coleta duplicada: mesmo tanque + mesma data de coleta (e
  mesmo navio, no caso de navio) é recusado, informando quem já
  registrou; se algum tanque da lista já existir, a mensagem inteira é
  recusada sem gravar nada

## [0.5.0] - 2026-09-21

### Added
- Deploy migrado de Docker local (PC) para stack própria e isolada num
  VPS Linux compartilhado, cedido por um administrador externo — ver
  `docs/deploy-vps.md` para a arquitetura completa
- Rede Docker isolada (`labflow-net`), sem nenhum serviço compartilhado
  com os outros containers do servidor
- Imagens fixadas por versão: `postgres:15-alpine`, `n8nio/n8n:2.38.6`,
  `evoapicloud/evolution-api` fixada por digest (não por tag `latest`)
- `docs/comandos.md`: referência de todos os comandos reconhecidos pelo
  bot, com formato e exemplo de cada um

### Changed
- Credencial da Evolution API migrada de chave fixa em cada node HTTP
  Request para uma Credencial Header Auth do n8n, eliminando o segredo
  em texto puro nos exports do workflow
- Credencial do Google Sheets migrada de OAuth2 (expira a cada 7 dias em
  modo de teste) para conta de serviço (não expira, sem dependência de
  login por navegador)
- Instância do WhatsApp recriada no Evolution API do servidor
  (`labflow2`, mesmo nome), com o número reparado via QR code

### Fixed
- Webhook configurado pela tela do Manager do Evolution API não estava
  sendo persistido (retornava `null` ao consultar via API); corrigido
  configurando via chamada direta à API (`POST /webhook/set/<instancia>`)
  — ver Bug 11 em `docs/troubleshooting.md`

### Security
- Todos os segredos da stack do VPS (senha do Postgres, chave da API,
  chave de criptografia do n8n) gerados diretamente no servidor via
  `openssl rand`, nunca transmitidos por fora do terminal SSH
- Nenhum serviço da stack exposto publicamente: acesso administrativo
  (n8n, Manager do Evolution) restrito a túnel SSH, portas publicadas
  apenas em `127.0.0.1`

## [0.4.0] - 2026-09-18

### Added
- Gerenciamento de usuários/cargos via WhatsApp (comando `adicionar/trocar
  cargo <nivel> para o numero <numero> [nome <nome>]`, restrito a Admin),
  com aba `USUARIOS` no Google Sheets como fonte única de permissões
- Gravação via upsert (Append or Update Row): cria linha nova ou atualiza
  a existente sem duplicar
- Nome do usuário capturado automaticamente do WhatsApp ao alterar o
  próprio cadastro, ou informado manualmente ao cadastrar outra pessoa
  que ainda não mandou mensagem nenhuma
- Sincronização automática do campo `Nome`: qualquer usuário já
  cadastrado que manda qualquer mensagem (não só o comando de cargo) tem
  o nome atualizado sozinho na `USUARIOS`

### Fixed
- `HTTP Request` do caminho de sucesso lendo `$json.textoResposta` do
  node errado (o node de gravação no Sheets, em vez do Code node) depois
  de inserir a etapa de escrita nesse branch — causava erro 400 na
  Evolution API e execução duplicada por retry automático do webhook

### Changed
- Code node principal migrado de "Run Once for Each Item" para "Run Once
  for All Items", pra conseguir carregar a lista de usuários como entrada
  adicional junto com o payload do webhook

## [0.3.0] - 2026-09-17

### Added
- Rastreio de arquivo/descarte: novas abas `BAGS_TERRA` e `POTES_NAVIO`,
  calculando data de descarte previsto (data da coleta + 365 dias)
- Comandos de consulta `quais bags posso descartar hoje` e `quais potes
  navio posso descartar hoje`
- Validação de formato nos branches `coleta_terra` e `coleta_navio`
  (antes só o branch `amostra` tinha esse tratamento)

### Fixed
- Consulta de drops sempre retornando "nenhum drop previsto": comparação
  de campos da planilha `DROPS` era case-sensitive e não batia com o
  cabeçalho real (colunas em maiúsculas)
- IDs de drop duplicados entre tanques diferentes do mesmo navio:
  `Date.now()` trocado por composição a partir do `idColeta` (já único
  por tanque)

## [0.2.0] - 2026-09-16

### Added
- Suporte a `coleta_navio`: registro de 1 a 16 tanques de uma vez numa
  única mensagem, gerando uma linha por tanque em `COLETAS_NAVIO`
- Cálculo automático de datas de drop (D5/D10/D15), reaproveitado entre
  os branches `coleta_terra` e `coleta_navio`
- ID único por registro (`idRegistro`, formato `AM-<timestamp>`) e nome
  do responsável (via `pushName` da Evolution API) gravados na planilha

## [0.1.0] - MVP inicial - 2026-09-14

### Added
- Fluxo inicial: webhook da Evolution API → parsing de `amostra` via
  regex num Code node → validação → gravação no Google Sheets →
  confirmação de volta no WhatsApp

### Fixed
- Loop de mensagens / instância travando por resync de histórico do
  WhatsApp Multi-Device
- Filter nativo do n8n descartando mensagens reais por causa do campo
  `status`
- Resposta de confirmação indo pro número errado (campo `sender` da
  Evolution API é o número da própria instância, não de quem enviou)

<!--
  Nota: as versões 0.1.0 a 0.3.0 acima foram reconstruídas a partir das
  datas registradas em docs/troubleshooting.md — ajusta se lembrar de
  algo com data diferente. A entrada 0.1.0 provavelmente cobre mais coisa
  do que só os 3 bugs listados (o que estava no seu arquitetura.md antes
  de virar troubleshooting.md) — vale completar com o que fez sentido pra
  você marcar como "MVP".
-->
