# LinkedIn — textos prontos (copiar e colar)

> Rascunho para o perfil `linkedin.com/in/dg013`. O perfil e o README do GitHub (`danyllo153/danyllo153`) já foram atualizados em 03/11/2026 pela sessão do bot; **os textos publicados valem mais que os rascunhos abaixo** (o título escolhido não é nenhuma das 3 opções). Nada aqui cita cliente ou dado real do laboratório.

## Decisões do Danyllo em 03/11/2026

- **Empresa:** pode citar o setor ("uma indústria de sucos"), sem o nome da empresa, no **LinkedIn** e no **README de perfil do GitHub**. No **repositório do LabFlow** nada identifica o cliente.
- **Frase sobre o app:** no perfil, o Danyllo diz que o app **já roda localmente no laboratório** e melhora a produtividade (fim dos laudos repetitivos). No repositório (README, CHANGELOG, specs) continua **"piloto de 1 mês com dados de teste"**. Se alguém perguntar, a resposta é essa: piloto, dados de teste, Lite ainda em teste nos PCs.
- **Certificados:** nenhum cadastrado no perfil.

## Dados do perfil (para não divergir entre os textos)

- Analista Pleno desde nov/2023; Analista Júnior de mai/2019 a nov/2023.
- Ciência da Computação, São Judas (2026–2030).
- Biomedicina, Santa Cecília (2021–2024).
- Pós em Microbiologia dos Alimentos, FATESA (ago/2025–jan/2026).
- Técnico em Química (2018–2020).


## Título (headline) — escolha um

1. Biomédico + Ciência da Computação | Automação de processos, SQL e Python | Microbiologia e Controle de Qualidade
2. Automação e Dados para laboratórios | PostgreSQL · n8n · FastAPI · Power BI | Biomédico em formação em Ciência da Computação
3. Analista de Dados / Automação (estágio) | Do laboratório de microbiologia ao código

## Sobre (About)

Sou biomédico, trabalho com microbiologia e controle de qualidade e estudo Ciência da Computação. Junto as duas áreas: pego problemas reais de rotina de laboratório e transformo em sistemas que funcionam.

Construí o LabFlow, um projeto completo que nasceu de uma dor concreta: dezenas de prazos de leitura por dia, registrados em planilha, e um relatório diário montado à mão.

O que ele faz hoje:
• Bot de WhatsApp (n8n + PostgreSQL) que entende comando e frase livre, inclusive áudio e foto de laudo, com IA (Gemini) e confirmação antes de gravar
• App web e de celular do laboratório (FastAPI + React/TypeScript) com login por cargo, turno, leituras, laudos, arquivo de contra-amostras e gráficos
• Regras de negócio dentro do PostgreSQL (funções, constraints, histórico de alterações), usadas pelo bot e pelo app
• Painel de 11 páginas em Power BI gerado por código
• Versão Lite: o mesmo app rodando 100% na rede local da empresa, sem nuvem, sem Docker e sem servidor dedicado, pensada para quem precisa manter os dados dentro de casa
• Piloto de 1 mês no laboratório (analistas e administrador), com dados de teste, para validar o fluxo antes de qualquer uso real
• Mais de 1.600 testes automáticos rodando em GitHub Actions, 88 migrations versionadas e 33 bugs reais documentados com causa raiz

Tudo com dados fictícios e código aberto. Uso IA (Claude Code) como par de programação; as regras de domínio e a validação são minhas.

Procuro estágio ou primeira vaga em dados, automação ou desenvolvimento, e também faço projetos sob medida para laboratórios e pequenas empresas: automação de processos, bots de WhatsApp, painéis e sistemas internos.

Código: github.com/danyllo153/labflow-whatsapp-automation

## Projeto em destaque (seção "Projetos")

**LabFlow — automação de laboratório de microbiologia**
Bot de WhatsApp + app web + painel Power BI sobre PostgreSQL.
Duas versões: completa (bot + app) e Lite (só rede local).
Tecnologias: PostgreSQL, SQL, n8n, Python, FastAPI, React, TypeScript, Docker, GitHub Actions, Power BI, Gemini API.
Link: https://github.com/danyllo153/labflow-whatsapp-automation

## Competências (ordem sugerida, até 50)

PostgreSQL · SQL · Python · n8n · Automação de processos · FastAPI · React · TypeScript · Power BI · Docker · GitHub Actions · Git · APIs REST · Integração de sistemas · Inteligência artificial aplicada · Engenharia de prompts · Testes automatizados · Linux · Modelagem de dados · Microbiologia · Controle de qualidade · ISO/IEC 17025 · LGPD

## Experiência — modelo de bullets para o seu cargo atual

(Ajuste cargo e empresa como já estão no perfil; não cite dados confidenciais.)
• Rotina de microbiologia e controle de qualidade de bebidas: leitura de placas, rastreabilidade e relatórios diários
• Idealizei e desenvolvi o LabFlow para eliminar a redigitação e o controle manual de prazos (piloto de 1 mês com a equipe)
• Entreguei também uma versão Lite, que roda na rede interna da empresa, a pedido da gestão da qualidade
• Reduzi o registro a uma mensagem por tarefa, com cálculo automático de prazos e relatório diário gerado

## Mensagem de oferta de serviço (para o "Destaques" ou post fixado)

Automatizo a rotina do seu laboratório ou pequena empresa: registro por WhatsApp, painéis em Power BI e sistemas web com banco de dados. Posso entregar na nuvem ou 100% na sua rede local, com os dados dentro da sua empresa. Começo por um diagnóstico gratuito da rotina. Fale comigo por mensagem.

## Post de lançamento (sugestão)

Passei meses transformando a rotina de um laboratório de microbiologia em software. O resultado é o LabFlow: um bot de WhatsApp com IA, um app web e um painel Power BI sobre PostgreSQL, com mais de 1.600 testes automáticos. Tudo com dados fictícios e código aberto. O que mais aprendi: a IA sugere, o código decide, e regra importante mora no banco. Link nos comentários. #automação #python #postgresql #n8n #dados

## O que não dizer (cuidado)

- Não escrever "sem riscos". Dizer: "roda na rede local, sem nuvem". Na rede interna a conexão é HTTP, a TI libera uma porta e o PC servidor precisa ficar ligado.
- Não citar o nome de pessoas da empresa, caminhos de pastas da rede, clientes, limites ou resultados reais. O cliente aparece só como "uma indústria de sucos" / "o cliente", sem nome, em qualquer lugar.
- No repositório, dizer que o piloto é com dados de teste e que o uso real depende da TI e da LGPD. No perfil, a frase "já roda localmente no laboratório" é decisão do Danyllo.
