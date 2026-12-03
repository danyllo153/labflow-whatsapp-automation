"""Apelidos de fábrica (migration 140), parte que NÃO precisa de banco: a regra de resolver. Só nomes FICTÍCIOS."""

from datetime import date

from labflow_api import importar_planilhas_lab as lab

CADASTRO = {"FTX": "FTX", "FTY": "FTY", "CON": "CON"}


def _lido(*fabricas):
    linhas = [lab.LinhaNfc(numero=i, data_coleta=date(2026, 1, 1), load=f"9{i}", fabrica=f, lote=1, amostra="Fresh",
                           ct_sinal=None, ct=None, bl_sinal=None, bl=None) for i, f in enumerate(fabricas)]
    return lab.LidoLab(validas=linhas)


def test_apelido_aprendido_resolve_e_conta_como_ajuste_automatico():
    lido = _lido("Cidade Teste", "cidade  teste", "FTX")
    lab.resolver_fabricas(lido, CADASTRO, None, {"CIDADE TESTE": "FTX"})
    assert [l.fabrica for l in lido.validas] == ["FTX", "FTX", "FTX"]
    assert all(l.fabrica_veio is None for l in lido.validas)
    assert lido.ajustadas == {"Cidade Teste": ("FTX", 1), "cidade  teste": ("FTX", 1)}


def test_sem_apelido_continua_pedindo_a_escolha():
    lido = _lido("Cidade Teste")
    lab.resolver_fabricas(lido, CADASTRO, None, {})
    assert lido.validas[0].fabrica is None and lido.validas[0].fabrica_veio == "Cidade Teste"


def test_escolha_da_pessoa_vale_mais_que_o_apelido():
    lido = _lido("Cidade Teste")
    lab.resolver_fabricas(lido, CADASTRO, {"Cidade Teste": "FTY"}, {"CIDADE TESTE": "FTX"})
    assert lido.validas[0].fabrica == "FTY" and lido.ajustadas == {}


def test_apelido_de_fabrica_que_saiu_do_cadastro_e_ignorado():
    lido = _lido("Cidade Teste")
    lab.resolver_fabricas(lido, CADASTRO, None, {"CIDADE TESTE": "FTZ"})
    assert lido.validas[0].fabrica_veio == "Cidade Teste"


def test_apelido_vale_antes_do_alias_fixo_e_da_mais_parecida():
    assert lab.sugerir_fabrica("Cidade Teste", CADASTRO, {"CIDADE TESTE": "FTY"}) == "FTY"
    assert lab.sugerir_fabrica("Cidade Teste", CADASTRO, {}) is None
    assert lab.sugerir_fabrica("Com", CADASTRO) == "CON"  # o alias fixo continua valendo


def test_o_codigo_nao_traz_nome_real_de_fabrica():
    """O repositório é público: o único dicionário fixo é o do alias de digitação (COM -> CON)."""
    assert lab.ALIAS_FABRICA == {"COM": "CON"}




def test_apelido_com_caractere_de_controle_ou_fora_do_limite_e_descartado():
    from labflow_api.rotas_fabrica_apelidos import apelido_valido

    cad = {"FTX"}
    assert apelido_valido("CIDADE TESTE", cad)
    assert not apelido_valido("CIDADE\x00TESTE", cad)
    assert not apelido_valido("CIDADE\nTESTE", cad)
    assert not apelido_valido("", cad) and not apelido_valido("X" * 41, cad) and not apelido_valido("FTX", cad)


def test_desvios_tambem_usam_o_apelido_aprendido():
    from types import SimpleNamespace

    from labflow_api import importar_desvios as des

    lido = des.LidoDesvios(validas=[SimpleNamespace(origem_veio="Cidade Teste", fabrica=None, fabrica_veio=None)])
    des.resolver_fabricas(lido, {"FTX": "FTX"}, None, {"CIDADE TESTE": "FTX"})
    assert lido.validas[0].fabrica == "FTX" and lido.validas[0].fabrica_veio is None
    outro = des.LidoDesvios(validas=[SimpleNamespace(origem_veio="Cidade Teste", fabrica=None, fabrica_veio=None)])
    des.resolver_fabricas(outro, {"FTX": "FTX"})
    assert outro.validas[0].fabrica is None and outro.validas[0].fabrica_veio == "Cidade Teste"


def test_sugestao_por_inicio_da_sigla_nunca_escolhe_outra():
    cad = {n: n for n in ("AQA", "CON", "COL", "UCH", "ITA", "TMG")}
    assert lab.sugerir_fabrica("Colina Teste", cad) == "COL"
    assert lab.sugerir_fabrica("Uchoa Teste", cad) == "UCH"
    assert lab.sugerir_fabrica("Itapolis Teste", cad) == "ITA"
    assert lab.sugerir_fabrica("CO Qualquer", cad) is None  # "CO" não é sigla: sem sugestão, a pessoa escolhe
    sem_col = {n: n for n in ("AQA", "CON")}
    assert lab.sugerir_fabrica("Colina Teste", sem_col) is None  # nunca CON por parecer
