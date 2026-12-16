"""Ponto de entrada da API do LabFlow.

Spec: docs/specs/lims/06-api-e-auth.md (v1.0), seção "Arquitetura".
Tarefas: APP-001 (esqueleto), APP-004 (login e sessão), APP-005 (permissões), APP-006 (senha provisória), APP-007 (pessoas), APP-008 (páginas Coletas e Recebimento), APP-009 (Excel), APP-010 (pendências de hoje), APP-012 (telas em /app/), APP-017 (Tanques, Drops e Desvios), APP-018 (Embarque, TAB e Coliformes, Recebimento NFC, Visão geral), APP-019b (Tanques terra e Navios com status).
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from labflow_api.rotas_admin import e_lite, roteador as roteador_admin
from labflow_api.rotas_admin_turnos import roteador as roteador_admin_turnos
from labflow_api.rotas_analise_recebimento import roteador as roteador_analise_recebimento
from labflow_api.rotas_apps_analise import roteador as roteador_apps_analise
from labflow_api.rotas_desvios_analise import roteador as roteador_desvios_analise
from labflow_api.rotas_desvios_historico import roteador as roteador_desvios_historico
from labflow_api.rotas_instrucoes import roteador as roteador_instrucoes
from labflow_api.rotas_arquivo import roteador as roteador_arquivo
from labflow_api.rotas_arquivo_caixas import roteador as roteador_arquivo_caixas
from labflow_api.rotas_atividades import roteador as roteador_atividades
from labflow_api.rotas_atividades_extras import roteador as roteador_atividades_extras
from labflow_api.rotas_estufas import roteador as roteador_estufas
from labflow_api.rotas_busca import roteador as roteador_busca
from labflow_api.rotas_coletas import roteador as roteador_coletas
from labflow_api.rotas_equipe import roteador as roteador_equipe
from labflow_api.rotas_esterilizacao import roteador as roteador_esterilizacao
from labflow_api.rotas_laudo import roteador as roteador_laudo
from labflow_api import rotas_corrigir, rotas_lixeira, rotas_relatorio_diario
from labflow_api.rotas_login import roteador as roteador_login
from labflow_api.rotas_entrar_por_nome import roteador as roteador_entrar_por_nome
from labflow_api.nomes_laudo import roteador as roteador_nomes_laudo
from labflow_api.rotas_paginas import roteador as roteador_paginas
from labflow_api import laudos_analises  # noqa: F401 (registra os laudos de TAB, Coliformes, Howard, NFC, Embarque e contra-amostra)
from labflow_api.laudo_linhas import roteador as roteador_laudo_linhas
from labflow_api.laudos import roteador as roteador_laudos
from labflow_api.rotas_laudo_sem_folha import roteador as roteador_laudo_sem_folha
from labflow_api.rotas_agua_consumo import roteador as roteador_agua_consumo
from labflow_api.rotas_importar_agua_fq import roteador as roteador_importar_agua_fq
from labflow_api.rotas_aguas import roteador as roteador_aguas
from labflow_api.rotas_fcoj_micro import roteador as roteador_fcoj_micro
from labflow_api.rotas_destinos import roteador as roteador_destinos
from labflow_api.rotas_email_relatorio import roteador as roteador_email_relatorio
from labflow_api.rotas_concluir_lote import roteador as roteador_concluir_lote
from labflow_api.rotas_fabrica_apelidos import roteador as roteador_fabrica_apelidos
from labflow_api.rotas_importar_bombas import roteador as roteador_importar_bombas
from labflow_api.rotas_limites import roteador as roteador_limites
from labflow_api.rotas_limites_vigentes import roteador as roteador_limites_vigentes
from labflow_api.rotas_navios import roteador as roteador_navios
from labflow_api.rotas_navios_revisao import roteador as roteador_navios_revisao
from labflow_api.rotas_previsao_analise import roteador as roteador_previsao_analise
from labflow_api.rotas_tanques_navio import roteador as roteador_tanques_navio
from labflow_api.rotas_navio_anexos import roteador as roteador_navio_anexos
from labflow_api.rotas_fluxo_laminar import roteador as roteador_fluxo_laminar
from labflow_api.rotas_incubacao import roteador as roteador_incubacao
from labflow_api.rotas_painel import roteador as roteador_painel
from labflow_api.rotas_leituras import roteador as roteador_leituras
from labflow_api.rotas_meios import roteador as roteador_meios
from labflow_api.rotas_material_asseptico import roteador as roteador_material_asseptico
from labflow_api.rotas_recebimento import roteador as roteador_recebimento
from labflow_api.rotas_navios_tanques import roteador as roteador_navios_tanques
from labflow_api.rotas_paginas_mais import roteador as roteador_paginas_mais
from labflow_api.rotas_paginas_nfc import roteador as roteador_paginas_nfc
from labflow_api.rotas_graficos import roteador as roteador_graficos
from labflow_api.rotas_pendencias import roteador as roteador_pendencias
from labflow_api.rotas_pendencias_turno import roteador as roteador_pendencias_turno
from labflow_api.rotas_relatorio_dia import roteador as roteador_relatorio_dia
from labflow_api.rotas_relatorio_turno import roteador as roteador_relatorio_turno
from labflow_api.rotas_turno import roteador as roteador_turno
from labflow_api import banco, modelos_do_pacote, seguranca_http
from labflow_api.marca import roteador as roteador_marca
from labflow_api.telas import roteador as roteador_telas

seguranca_http.exigir_loopback_no_modo_lite()  # Lite: recusa subir fora do 127.0.0.1


@asynccontextmanager
async def _vida_do_app(_: FastAPI):
    rotas_lixeira.ao_iniciar()  # o que passou de 30 dias na Lixeira some de vez (nunca impede abrir)
    modelos_do_pacote.ao_iniciar()  # Lite: os PDFs de dados\modelos entram no banco (só os que faltam); nunca impede abrir
    yield
    banco.fechar_pool()  # fecha as conexões ao desligar (o atexit continua como rede de segurança)


app = FastAPI(
    lifespan=_vida_do_app,
    title=(os.environ.get("LABFLOW_NOME_PRODUTO") or "LabFlow") + " API" if os.environ.get("LABFLOW_LITE") == "1" else "LabFlow API",
    description="API do app (LIMS do laboratório)." if os.environ.get("LABFLOW_LITE") == "1" else "API do app LabFlow (LIMS do laboratório).",
    version="0.1.0",
)


@app.exception_handler(PoolTimeout)
async def _pool_ocupado(_: Request, __: PoolTimeout) -> JSONResponse:
    """Todas as conexões do banco ocupadas por mais de banco._ESPERA_S: 503 genérico, sem detalhe interno."""
    return JSONResponse({"detail": "Sistema ocupado. Tente de novo em instantes."}, status_code=503)


seguranca_http.ligar(app)  # Lite: Host e Origin só localhost/127.0.0.1 (Completa não muda)


@app.get("/saude", tags=["sistema"])
def saude() -> dict[str, str]:
    """Responde se a API está no ar. Não toca no banco. Na Lite mostra também o resumo da instância (LABFLOW_INSTANCIA), para o
    programa conferir que a porta é desta instalação e não de outra no mesmo PC."""
    instancia = os.environ.get("LABFLOW_INSTANCIA", "")
    return {"status": "ok", **({"instancia": instancia} if instancia else {})}


@app.get("/ambiente", tags=["sistema"])
def ambiente() -> dict[str, bool]:
    """Diz às telas se o servidor é de demonstração (mostra a faixa "Dados de demonstração") e se é a Lite (sem bot:
    o telefone em Nova pessoa é opcional, 01/11).

    A demonstração liga por padrão; só desliga com LABFLOW_DEMONSTRACAO=0 (servidor do laboratório, no futuro).
    """
    return {"demonstracao": os.environ.get("LABFLOW_DEMONSTRACAO", "1") != "0", "lite": e_lite()}


app.include_router(roteador_marca)  # nome, logo e cores da instalação (Lite); sem login
app.include_router(roteador_login)
app.include_router(roteador_entrar_por_nome)  # Lite: entrar pelo nome, sem senha (404 fora da Lite)
app.include_router(roteador_admin)
app.include_router(roteador_admin_turnos)
app.include_router(roteador_coletas)
app.include_router(roteador_busca)  # rastreio do topo: load, tanque, navio e arquivo
app.include_router(roteador_desvios_analise)  # Desvio em análise digitado (139): /paginas/desvios-analise
app.include_router(roteador_desvios_historico)  # antes das páginas: /paginas/desvios-historico
app.include_router(roteador_paginas)
app.include_router(roteador_paginas_nfc)
app.include_router(roteador_paginas_mais)
app.include_router(roteador_graficos)
app.include_router(roteador_navios_tanques)
app.include_router(roteador_pendencias)
app.include_router(roteador_pendencias_turno)
app.include_router(roteador_arquivo_caixas)  # antes do arquivo: /arquivo/faixas, /arquivo/bags (o /{tipo}/{numero} não os pega)
app.include_router(roteador_arquivo)
app.include_router(roteador_relatorio_dia)
app.include_router(rotas_relatorio_diario.roteador)
app.include_router(roteador_estufas)
app.include_router(roteador_laudo_linhas)  # antes: /laudos/{nome}/{pagina}/linhas
app.include_router(roteador_laudo_sem_folha)  # /laudos/{nome}/sem-folha e /distribuir-sem-folha (15/12)
app.include_router(roteador_laudos)
app.include_router(roteador_nomes_laudo)  # quem vai em cada laudo e data (086)
app.include_router(roteador_meios)
app.include_router(roteador_agua_consumo)  # antes de /aguas
app.include_router(roteador_importar_agua_fq)  # importar pH e CRL da água de consumo semanal (128)
app.include_router(roteador_aguas)
app.include_router(roteador_fluxo_laminar)
app.include_router(roteador_incubacao)
app.include_router(roteador_painel)
app.include_router(roteador_leituras)
app.include_router(roteador_recebimento)
app.include_router(roteador_analise_recebimento)
app.include_router(roteador_instrucoes)  # antes dos apps: /analises/instrucoes
app.include_router(roteador_tanques_navio)  # coleta de tanque do navio pela revisão, recomendado, terra prévia/definitivo (N08/N13); antes dos apps
app.include_router(roteador_apps_analise)
app.include_router(roteador_material_asseptico)
app.include_router(rotas_lixeira.roteador)
app.include_router(rotas_corrigir.roteador)
app.include_router(roteador_laudo)  # antes da esterilização: /esterilizacao/laudos
app.include_router(roteador_esterilizacao)
app.include_router(roteador_relatorio_turno)  # antes do turno: /turno/relatorio
app.include_router(roteador_atividades)  # antes do turno: /turno/atividades
app.include_router(roteador_atividades_extras)  # Atividade extra dada a uma pessoa (154)
app.include_router(roteador_equipe)  # antes do turno: /turno/equipe e /turno/registros
app.include_router(roteador_turno)
app.include_router(roteador_fcoj_micro)  # Tanquinhos de FCOJ e Swab SRK (124)
app.include_router(roteador_importar_bombas)  # importar o histórico das bombas (127)
app.include_router(roteador_limites)  # Admin › Limites (124)
app.include_router(roteador_limites_vigentes)  # limite vigente de um dia, só leitura (CT-C6)
app.include_router(roteador_destinos)  # cadastro de Destinos dos navios (133); antes do roteador de navios
app.include_router(roteador_navios)  # Navios › Nossos navios (130)
app.include_router(roteador_navio_anexos)  # Navios: aba Anexos da viagem (N14, 132)
app.include_router(roteador_navios_revisao)  # Navios: viagens, revisoes, montagem, pagina do navio e planta (N06/N07/N15)
app.include_router(roteador_previsao_analise)  # Navios: aba Previsão de análise (só leitura)
app.include_router(roteador_fabrica_apelidos)  # apelidos de fábrica aprendidos na importação (140)
app.include_router(roteador_email_relatorio)  # Destinatários e .eml do Relatório do dia (129)
app.include_router(roteador_concluir_lote)  # concluir drops e leituras em lote (CT-C1)
app.include_router(roteador_telas)  # por último: /app/... e o redirecionamento da raiz
