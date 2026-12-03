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


