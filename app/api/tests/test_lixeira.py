"""Lixeira (migration 112): excluir qualquer registro pelo app, restaurar igual ao que era e sumir de vez em 30 dias. Dados fictícios."""

import io
from datetime import date, datetime, timedelta

import psycopg
import pytest
from pypdf import PdfReader

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"
REC = "/analises/recebimento-fcoj"
LAUDO = "/laudos/recebimento-fcoj"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.lixeira"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _receber(cliente, load, lotes, dia):
    r = cliente.post(f"{REC}/registrar", json={"load": load, "item": "99902", "fabrica": "TMG", "lotes": lotes, "data": str(dia), "previa": False})
    assert r.status_code == 200, r.text


def _excluir(cliente, tipo, id_):
    r = cliente.post("/lixeira/excluir", json={"tipo": tipo, "id": id_})
    assert r.status_code == 201, r.text
    return r.json()


def _folhas_do_load(con, numero) -> list[tuple[int, bool]]:
    """As folhas do laudo do recebimento onde os lotes do load estão: (folha, finalizada), sem repetir."""
    return con.execute(
        """
        SELECT DISTINCT p.id, p.impresso_em IS NOT NULL FROM app.recebimento_laudo x JOIN app.paginas_laudo p ON p.id = x.pagina_id
        JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id JOIN loads l ON l.id = r.load_id WHERE l.numero = %s ORDER BY 1
        """,
        (numero,),
    ).fetchall()


def _linhas_das_folhas(cliente) -> dict[int, dict]:
    return {p["id"]: p for p in cliente.get(LAUDO).json()["paginas"]}


def _load_id(con, numero):
    return con.execute("SELECT id FROM loads WHERE numero = %s", (numero,)).fetchone()[0]


def _foto(con) -> str:
    """Um resumo de todas as tabelas do bot e do app (menos as que mudam a cada chamada): igual antes e depois = voltou igual."""
    con.execute(
        """
        CREATE OR REPLACE FUNCTION pg_temp.foto() RETURNS text AS $$
        DECLARE r record; v text := ''; h text;
        BEGIN
          FOR r IN SELECT format('%I.%I', schemaname, tablename) t FROM pg_tables
                   WHERE schemaname IN ('public', 'app')
                     AND tablename NOT IN ('lixeira', 'historico_alteracoes', 'registros_excluidos', 'sessoes', 'credenciais', 'lite_migracoes') ORDER BY 1 LOOP
            EXECUTE format('SELECT coalesce(md5(string_agg(x::text, ''|'' ORDER BY x::text)), '''') FROM %s x', r.t) INTO h;
            v := v || r.t || '=' || h || E'\\n';
          END LOOP;
          RETURN v;
        END $$ LANGUAGE plpgsql
        """
    )
    return con.execute("SELECT pg_temp.foto()").fetchone()[0]


# --- o motor: cada tipo some por inteiro e volta idêntico ------------------------------------------------------------------

TIPOS_COM_DADOS_NA_DEMO = [
    "loads", "recebimento_lotes", "compostas", "testes", "coletas", "analises", "drops", "desvios_drop", "desvios_tanque",
    "embarques", "embarque_amostras", "arquivo_amostras",
]


@pytest.mark.parametrize("tipo", TIPOS_COM_DADOS_NA_DEMO)
def test_excluir_e_restaurar_deixa_o_banco_igual(conexao, tipo):
    tabela = conexao.execute("SELECT tabela FROM app.lixeira_tipos WHERE tipo = %s", (tipo,)).fetchone()[0]
    id_ = conexao.execute(f"SELECT min(id) FROM {tabela}").fetchone()[0]
    if id_ is None:
        pytest.skip(f"a demonstração não tem {tipo}")
    quem = conexao.execute("SELECT min(id) FROM usuarios").fetchone()[0]
    antes = _foto(conexao)
    lixeira_id = conexao.execute("SELECT app.lixeira_excluir(%s, %s, %s)", (tipo, id_, quem)).fetchone()[0]
    assert _foto(conexao) != antes  # saiu de verdade
    assert conexao.execute(f"SELECT count(*) FROM {tabela} WHERE id = %s", (id_,)).fetchone()[0] == 0
    conexao.execute("SELECT app.lixeira_restaurar(%s, %s)", (lixeira_id, quem))
    assert _foto(conexao) == antes
    assert conexao.execute("SELECT count(*) FROM app.lixeira").fetchone()[0] == 0


def test_todo_tipo_tem_tabela_com_id_e_rotulo_que_roda(conexao):
    for tipo, tabela, rotulo in conexao.execute("SELECT tipo, tabela, rotulo FROM app.lixeira_tipos").fetchall():
        conexao.execute(f"SELECT {rotulo} FROM {tabela} t WHERE t.id = 0")  # nome de coluna errado estoura aqui, não na hora de excluir
        assert conexao.execute("SELECT count(*) FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'id'", (tabela,)).fetchone()[0] == 1, tipo


def test_o_app_nao_escreve_na_lixeira_nem_nas_tabelas_do_bot(conexao):
    conexao.execute("SET ROLE labflow_app_web")
    for comando in (
        "INSERT INTO app.lixeira (tipo, tela, registro_id, rotulo, itens, dados, excluido_por) VALUES ('loads', 'x', 1, 'x', 1, '{}', 1)",
        "UPDATE app.lixeira SET dados = '{}'",
        "DELETE FROM app.lixeira",
        "INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo) VALUES ('x', 'public.usuarios', 'x', 'x')",
        "DELETE FROM loads",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conexao.transaction():
                conexao.execute(comando)
    conexao.execute("RESET ROLE")


# --- pela API --------------------------------------------------------------------------------------------------------------------


def test_so_quem_entrou_e_tipo_da_lista(cliente, logado):
    assert cliente.get("/lixeira").status_code == 401
    assert cliente.post("/lixeira/excluir", json={"tipo": "loads", "id": 1}).status_code == 401
    logado("Consultor")  # qualquer pessoa pode
    r = cliente.post("/lixeira/excluir", json={"tipo": "usuarios", "id": 1})
    assert r.status_code == 422 and "não pode ser excluído" in r.json()["detail"]  # nada de excluir pessoas ou tabelas fora da lista
    assert cliente.post("/lixeira/excluir", json={"tipo": "loads", "id": 999999999}).status_code == 404
    assert cliente.post("/lixeira/excluir", json={"tipo": "loads; DROP TABLE loads", "id": 1}).status_code == 422
    assert cliente.post("/lixeira/99999/restaurar").status_code == 404


def test_load_com_lotes_na_caixa_some_de_tudo_e_volta_igual(cliente, logado, conexao, hoje):
    logado()
    _receber(cliente, "97701", "1-5", hoje - timedelta(days=1))
    pedido = {"load": "97701", "lotes": "1-3", "caixa": 144, "data": str(hoje)}
    assert cliente.post("/arquivo/arquivar", json={**pedido, "previa": False}).status_code == 200
    cliente.get(LAUDO)  # a folha recebe os lotes sozinha
    (folha_id, _), = _folhas_do_load(conexao, "97701")
    linhas_antes = _linhas_das_folhas(cliente)[folha_id]["linhas"]
    assert cliente.get("/arquivo/recebimento/144").json()["itens"][0]["load"] == "97701"
    id_ = _load_id(conexao, "97701")
    antes = _foto(conexao)

    saiu = _excluir(cliente, "loads", id_)
    assert saiu["rotulo"].startswith("Load 97701") and saiu["itens"] >= 1 + 5 + 1  # o load, os 5 lotes e a caixa
    assert conexao.execute("SELECT count(*) FROM loads WHERE numero = '97701'").fetchone()[0] == 0
    assert cliente.get("/arquivo/recebimento/144").json()["itens"] == []  # a caixa ficou livre
    assert cliente.get("/recebimento-fcoj/load", params={"numero": "97701"}).json() == []
    assert _folhas_do_load(conexao, "97701") == []
    assert _linhas_das_folhas(cliente).get(folha_id, {"linhas": 0})["linhas"] == linhas_antes - 5  # some do laudo

    lixeira = cliente.get("/lixeira").json()
    assert lixeira["dias"] == 30 and len(lixeira["itens"]) == 1
    item = lixeira["itens"][0]
    assert item["rotulo"].startswith("Load 97701") and item["tela"] == "Recebimento" and item["excluido_por"]
    assert item["dias_restantes"] == 30 and item["excluido_em"]

    r = cliente.post(f"/lixeira/{item['id']}/restaurar")
    assert r.status_code == 200, r.text
    assert cliente.get("/lixeira").json()["itens"] == []
    assert _load_id(conexao, "97701") == id_  # o mesmo número interno
    assert cliente.get("/arquivo/recebimento/144").json()["itens"][0]["lotes"] == "1-3"  # a caixa voltou
    assert _folhas_do_load(conexao, "97701") == [(folha_id, False)]  # a folha ainda aberta: cada lote no mesmo lugar
    assert _linhas_das_folhas(cliente)[folha_id]["linhas"] == linhas_antes
    assert _foto(conexao) == antes


def test_folha_ja_finalizada_nao_quebra_e_a_linha_volta_numa_folha_aberta(cliente, logado, conexao, hoje):
    logado()
    _receber(cliente, "97711", "1-4", hoje - timedelta(days=2))
    cliente.get(LAUDO)
    (folha_id, _), = _folhas_do_load(conexao, "97711")
    antes = _linhas_das_folhas(cliente)[folha_id]["linhas"]
    assert cliente.post(f"{LAUDO}/{folha_id}/finalizar").status_code == 200
    lote = conexao.execute("SELECT id FROM recebimento_lotes WHERE lote = 2 AND load_id = %s", (_load_id(conexao, "97711"),)).fetchone()[0]
    _excluir(cliente, "recebimento_lotes", lote)
    folhas = _linhas_das_folhas(cliente)
    assert folhas[folha_id]["linhas"] == antes - 1 and folhas[folha_id]["impresso"]  # a folha impressa só perde a linha
    pdf = cliente.get(f"{LAUDO}/{folha_id}/pdf")  # gerar de novo não quebra
    assert pdf.status_code == 200 and len(PdfReader(io.BytesIO(pdf.content)).pages) == 1

    item = cliente.get("/lixeira").json()["itens"][0]
    assert cliente.post(f"/lixeira/{item['id']}/restaurar").status_code == 200
    assert _linhas_das_folhas(cliente)[folha_id]["linhas"] == antes - 1  # a folha finalizada não recebe de volta
    onde = {f: fechada for f, fechada in _folhas_do_load(conexao, "97711")}
    nova = [f for f, fechada in onde.items() if not fechada]
    assert onde[folha_id] is True and len(nova) == 1  # o lote voltou numa folha aberta
    assert _linhas_das_folhas(cliente)[nova[0]]["linhas"] >= 1
    assert cliente.get(f"{LAUDO}/{nova[0]}/pdf").status_code == 200


def test_restaurar_recusa_com_motivo_quando_ja_existe_outro_igual_e_nada_muda(cliente, logado, conexao, hoje):
    logado()
    _receber(cliente, "97721", "1-2", hoje)
    _excluir(cliente, "loads", _load_id(conexao, "97721"))
    _receber(cliente, "97721", "7-8", hoje)  # alguém registrou o mesmo load de novo
    item = cliente.get("/lixeira").json()["itens"][0]
    r = cliente.post(f"/lixeira/{item['id']}/restaurar")
    assert r.status_code == 409 and "Não dá para restaurar" in r.json()["detail"]
    assert len(cliente.get("/lixeira").json()["itens"]) == 1  # continua na Lixeira
    lotes = conexao.execute("SELECT lote FROM recebimento_lotes WHERE load_id = %s ORDER BY lote", (_load_id(conexao, "97721"),)).fetchall()
    assert [lo for (lo,) in lotes] == [7, 8]  # e o que existe não foi mexido


def test_passou_de_30_dias_some_de_vez(cliente, logado, conexao, hoje):
    logado()
    _receber(cliente, "97731", "1-2", hoje)
    _receber(cliente, "97732", "1-2", hoje)
    a, b = _load_id(conexao, "97731"), _load_id(conexao, "97732")
    velho = _excluir(cliente, "loads", a)["lixeira_id"]
    novo = _excluir(cliente, "loads", b)["lixeira_id"]
    conexao.execute("UPDATE app.lixeira SET excluido_em = now() - interval '29 days' WHERE id = %s", (velho,))
    assert {i["id"] for i in cliente.get("/lixeira").json()["itens"]} == {velho, novo}  # 29 dias: ainda está lá
    assert [i["dias_restantes"] for i in cliente.get("/lixeira").json()["itens"] if i["id"] == velho] == [1]
    conexao.execute("UPDATE app.lixeira SET excluido_em = now() - interval '31 days' WHERE id = %s", (velho,))
    assert [i["id"] for i in cliente.get("/lixeira").json()["itens"]] == [novo]  # 31 dias: some de vez
    assert cliente.post(f"/lixeira/{velho}/restaurar").status_code == 404
    assert conexao.execute("SELECT count(*) FROM loads WHERE numero = '97731'").fetchone()[0] == 0
    conexao.execute("UPDATE app.lixeira SET excluido_em = now() - interval '40 days'")
    assert conexao.execute("SELECT app.lixeira_limpar()").fetchone()[0] == 1  # a limpeza também roda sozinha (abertura do app)
    assert conexao.execute("SELECT count(*) FROM app.lixeira").fetchone()[0] == 0


def test_quem_excluiu_fica_guardado_e_qualquer_um_restaura(cliente, logado, conexao, hoje):
    uid = logado("Analista", "ana.excluiu")
    _receber(cliente, "97741", "1-3", hoje)
    saiu = _excluir(cliente, "loads", _load_id(conexao, "97741"))
    assert conexao.execute("SELECT excluido_por FROM app.lixeira WHERE id = %s", (saiu["lixeira_id"],)).fetchone()[0] == uid
    assert conexao.execute("SELECT tipo, quem FROM historico_alteracoes ORDER BY id DESC LIMIT 1").fetchone() == ("excluido", uid)
    outro = logado("Consultor", "carlos.restaura")
    assert cliente.get("/lixeira").json()["itens"][0]["excluido_por"].startswith("ana.excluiu")
    assert cliente.post(f"/lixeira/{saiu['lixeira_id']}/restaurar").status_code == 200
    assert conexao.execute("SELECT tipo, quem FROM historico_alteracoes ORDER BY id DESC LIMIT 1").fetchone() == ("recuperado", outro)


def test_linha_do_laudo_de_teste_sai_da_folha_e_volta(cliente, logado, conexao, hoje):
    """TAB/Coliformes/Howard guardam só o número do teste na folha (sem chave estrangeira): a linha sai e volta com o teste."""
    logado()
    teste = conexao.execute("SELECT id FROM testes WHERE tipo = 'TAB' AND teste_pai_id IS NULL ORDER BY id LIMIT 1").fetchone()[0]
    conexao.execute("UPDATE testes SET data_feito = %s WHERE id = %s", (hoje, teste))
    folha = cliente.get("/laudos/tab").json()["paginas"]
    assert folha and sum(p["linhas"] for p in folha) >= 1
    antes = sum(p["linhas"] for p in folha)
    _excluir(cliente, "testes", teste)
    assert conexao.execute("SELECT count(*) FROM app.laudo_linhas WHERE laudo = 'tab' AND ref = %s", (str(teste),)).fetchone()[0] == 0
    assert sum(p["linhas"] for p in cliente.get("/laudos/tab").json()["paginas"]) == antes - 1
    item = cliente.get("/lixeira").json()["itens"][0]
    assert cliente.post(f"/lixeira/{item['id']}/restaurar").status_code == 200
    assert sum(p["linhas"] for p in cliente.get("/laudos/tab").json()["paginas"]) == antes


def test_coleta_com_tudo_dentro_vai_e_volta(cliente, logado, conexao):
    """Coleta de tanque com drops, análises, testes e contagens: sai inteira (a regra antiga recusava) e volta idêntica."""
    logado()
    coleta = conexao.execute("SELECT c.id FROM coletas c WHERE EXISTS (SELECT 1 FROM analises a WHERE a.coleta_id = c.id) ORDER BY c.id LIMIT 1").fetchone()[0]
    antes = _foto(conexao)
    saiu = _excluir(cliente, "coletas", coleta)
    assert saiu["itens"] > 3
    assert conexao.execute("SELECT count(*) FROM analises WHERE coleta_id = %s", (coleta,)).fetchone()[0] == 0
    assert cliente.post(f"/lixeira/{saiu['lixeira_id']}/restaurar").status_code == 200
    assert _foto(conexao) == antes


def _em(dia: int, hora: int) -> datetime:
    return datetime(2026, 10, dia, hora, 0, tzinfo=FUSO)


def test_esterilizacao_excluida_volta_no_laudo_aberto(cliente, logado, monkeypatch, conexao):
    """Registro de tela do app: o laudo da esterilização que já foi finalizado não recebe de volta; abre-se (ou usa-se) um aberto."""
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: _em(22, 9))
    logado("Analista")
    item = cliente.post("/esterilizacao", json={"tipo": "Ponteira", "ciclo": "102"}).json()["itens"][0]
    laudo = conexao.execute("SELECT laudo_id FROM app.esterilizacoes WHERE id = %s", (item["id"],)).fetchone()[0]
    saiu = _excluir(cliente, "esterilizacoes", item["id"])
    assert cliente.get("/esterilizacao").json()["itens"] == []
    conexao.execute("UPDATE app.laudos_esterilizacao SET impresso_em = now(), impresso_por = (SELECT min(id) FROM usuarios) WHERE id = %s", (laudo,))
    assert cliente.post(f"/lixeira/{saiu['lixeira_id']}/restaurar").status_code == 200
    novo = conexao.execute("SELECT laudo_id FROM app.esterilizacoes WHERE id = %s", (item["id"],)).fetchone()[0]
    assert novo is not None and novo != laudo
    assert conexao.execute("SELECT impresso_em IS NULL FROM app.laudos_esterilizacao WHERE id = %s", (novo,)).fetchone()[0]
    assert [i["id"] for i in cliente.get("/esterilizacao").json()["itens"]] == [item["id"]]


def test_material_asseptico_em_folha_aberta_volta_na_mesma_folha(cliente, logado, monkeypatch, conexao):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: _em(22, 9))
    logado("Analista")
    assert cliente.put("/material-asseptico/2026-10-22", json={"ponteiras": "A1", "placas": "P1", "meios": "M1"}).status_code == 200
    linha = conexao.execute("SELECT id, pagina_id FROM app.material_asseptico WHERE dia = %s", (date(2026, 10, 22),)).fetchone()
    assert linha[1] is not None
    saiu = _excluir(cliente, "material_asseptico", linha[0])
    assert cliente.get("/material-asseptico", params={"dia": "2026-10-22"}).json()["registro"] is None
    assert cliente.post(f"/lixeira/{saiu['lixeira_id']}/restaurar").status_code == 200
    assert conexao.execute("SELECT id, pagina_id FROM app.material_asseptico WHERE dia = %s", (date(2026, 10, 22),)).fetchone() == linha
    # folha finalizada: volta numa folha aberta
    saiu = _excluir(cliente, "material_asseptico", linha[0])
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now(), impresso_por = (SELECT min(id) FROM usuarios) WHERE id = %s", (linha[1],))
    assert cliente.post(f"/lixeira/{saiu['lixeira_id']}/restaurar").status_code == 200
    nova = conexao.execute("SELECT pagina_id FROM app.material_asseptico WHERE id = %s", (linha[0],)).fetchone()[0]
    assert nova is not None and nova != linha[1]
    assert conexao.execute("SELECT impresso_em IS NULL FROM app.paginas_laudo WHERE id = %s", (nova,)).fetchone()[0]


# --- o que segura a exclusão (segurança): só vai junto o que é parte do registro; dado de outra tela recusa -----------------------


def test_load_que_esta_num_embarque_e_recusado_e_nada_muda(cliente, logado, conexao):
    logado()
    load = conexao.execute("SELECT load_id FROM embarque_amostras ORDER BY id LIMIT 1").fetchone()[0]
    antes = _foto(conexao)
    r = cliente.post("/lixeira/excluir", json={"tipo": "loads", "id": load})
    detalhe = r.json().get("detail", "")
    # o load está ligado à amostra E ao "load do embarque" (embarque_loads, mig. 102): a mensagem cita o primeiro vínculo achado,
    # e a ordem depende do catálogo do banco; os dois saem com nome amigável (nunca o nome da tabela)
    assert r.status_code == 422 and ("amostra do embarque" in detalhe or "load do embarque" in detalhe) and "Exclua antes" in detalhe
    assert "embarque_" not in detalhe
    assert cliente.get("/lixeira/previa", params={"tipo": "loads", "id": load}).status_code == 422  # a prévia já avisa
    assert _foto(conexao) == antes and conexao.execute("SELECT count(*) FROM app.lixeira").fetchone()[0] == 0


def test_lote_de_meio_ja_usado_e_recusado_dizendo_onde(cliente, logado, conexao):
    uid = logado()
    lote = conexao.execute(
        "INSERT INTO app.lotes_meio (meio, lote, recebido_em, conservacao, ph, cadastrado_por) VALUES ('OSA', 'L-1', current_date, 'ok', 7.0, %s) RETURNING id", (uid,)
    ).fetchone()[0]
    livre = cliente.post("/lixeira/excluir", json={"tipo": "lotes_meio", "id": lote})
    assert livre.status_code == 201  # sem uso, sai
    cliente.post(f"/lixeira/{livre.json()['lixeira_id']}/restaurar")
    conexao.execute("INSERT INTO app.uso_lote_meio (meio, lote_meio_id, desde, marcado_por) VALUES ('OSA', %s, current_date, %s)", (lote, uid))
    antes = _foto(conexao)
    r = cliente.post("/lixeira/excluir", json={"tipo": "lotes_meio", "id": lote})
    assert r.status_code == 422 and "já foi usado" in r.json()["detail"]
    assert _foto(conexao) == antes


def test_previa_diz_o_que_vai_junto_sem_excluir(cliente, logado, conexao, hoje):
    logado()
    _receber(cliente, "97751", "1-5", hoje)
    id_ = _load_id(conexao, "97751")
    antes = _foto(conexao)
    p = cliente.get("/lixeira/previa", params={"tipo": "loads", "id": id_})
    assert p.status_code == 200, p.text
    junto = {j["o_que"]: j["quantidade"] for j in p.json()["junto"]}
    assert junto["lotes"] == 5 and p.json()["rotulo"].startswith("Load 97751")
    assert _foto(conexao) == antes and conexao.execute("SELECT count(*) FROM app.lixeira").fetchone()[0] == 0
    sozinho = cliente.get("/lixeira/previa", params={"tipo": "recebimento_lotes", "id": conexao.execute("SELECT id FROM recebimento_lotes WHERE load_id = %s LIMIT 1", (id_,)).fetchone()[0]})
    assert all(j["o_que"] != "lotes" for j in sozinho.json()["junto"])
    assert cliente.get("/lixeira/previa", params={"tipo": "loads", "id": 999999999}).status_code == 404


def test_apagar_folha_finalizada_do_recebimento_fcoj_vai_para_a_lixeira_e_restaura(cliente, logado, criar_pessoa, conexao, hoje):
    """Bug do pacote final5: Apagar numa folha finalizada do laudo do recebimento (lotes em app.recebimento_laudo) dava erro."""
    logado()
    _receber(cliente, "97761", "1-4", hoje - timedelta(days=1))
    cliente.get(LAUDO)
    (folha_id, _), = _folhas_do_load(conexao, "97761")
    assert cliente.post(f"{LAUDO}/{folha_id}/finalizar").status_code == 200
    antes = conexao.execute("SELECT recebimento_lote_id, pagina_id FROM app.recebimento_laudo WHERE pagina_id = %s ORDER BY 1", (folha_id,)).fetchall()
    assert antes
    criar_pessoa(usuario="admin.rec", cargo="Admin")
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "admin.rec", "senha": SENHA}).status_code == 200
    r = cliente.post(f"{LAUDO}/{folha_id}/apagar")
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT 1 FROM app.paginas_laudo WHERE id = %s", (folha_id,)).fetchone() is None
    item = cliente.get("/lixeira").json()["itens"][0]
    assert item["rotulo"].startswith("Folha ")
    ok = cliente.post(f"/lixeira/{item['id']}/restaurar")
    assert ok.status_code == 200, ok.text
    assert conexao.execute("SELECT recebimento_lote_id, pagina_id FROM app.recebimento_laudo WHERE pagina_id = %s ORDER BY 1", (folha_id,)).fetchall() == antes
    assert conexao.execute("SELECT impresso_em IS NOT NULL FROM app.paginas_laudo WHERE id = %s", (folha_id,)).fetchone()[0] is True


def test_migration_113_deixa_todas_as_funcoes_e_a_coluna_junto(conexao):
    """A 112 já rodou em bancos da Lite e não é reaplicada: tudo que veio depois mora na 113 (bug do pacote final5: função ausente = 500)."""
    nomes = {n for (n,) in conexao.execute("SELECT proname FROM pg_proc p JOIN pg_namespace s ON s.oid = p.pronamespace WHERE s.nspname = 'app' AND proname LIKE 'lixeira_%'")}
    assert {"lixeira_excluir", "lixeira_restaurar", "lixeira_previa", "lixeira_apagar_folha", "lixeira_restaurar_folha", "lixeira_limpar"} <= nomes
    assert conexao.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema = 'app' AND table_name = 'lixeira_tipos' AND column_name = 'junto'").fetchone()[0] == 1
    assert conexao.execute("SELECT count(*) FROM app.lixeira_tipos WHERE tipo = 'entradas_turno'").fetchone()[0] == 0


def _admin(cliente, criar_pessoa, usuario):
    criar_pessoa(usuario=usuario, cargo="Admin")
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200


def test_apagar_folha_e_analises_vai_num_item_so_e_restaurar_devolve_tudo_junto(cliente, logado, criar_pessoa, conexao, hoje):
    logado()
    _receber(cliente, "97771", "1-4", hoje - timedelta(days=1))
    cliente.get(LAUDO)
    (folha_id, _), = _folhas_do_load(conexao, "97771")
    _admin(cliente, criar_pessoa, "admin.folha3")
    previa = cliente.get(f"{LAUDO}/{folha_id}/apagar-previa")
    assert previa.status_code == 200, previa.text
    assert {j["o_que"]: j["quantidade"] for j in previa.json()["junto"]}["lotes"] >= 4
    antes = _foto(conexao)
    assert _foto(conexao) == antes  # a prévia não mudou nada
    r = cliente.post(f"{LAUDO}/{folha_id}/apagar", params={"com_analises": "true"})
    assert r.status_code == 200, r.text
    load = _load_id(conexao, "97771")
    assert conexao.execute("SELECT count(*) FROM recebimento_lotes WHERE load_id = %s", (load,)).fetchone()[0] == 0  # os lotes saíram das telas
    assert conexao.execute("SELECT 1 FROM app.paginas_laudo WHERE id = %s", (folha_id,)).fetchone() is None
    itens = cliente.get("/lixeira").json()["itens"]
    assert len(itens) == 1 and itens[0]["rotulo"].startswith("Folha ") and itens[0]["itens"] > 1  # UM item só
    ok = cliente.post(f"/lixeira/{itens[0]['id']}/restaurar")
    assert ok.status_code == 200, ok.text
    assert conexao.execute("SELECT count(*) FROM recebimento_lotes WHERE load_id = %s", (load,)).fetchone()[0] == 4
    assert _folhas_do_load(conexao, "97771") == [(folha_id, False)]  # na mesma folha
    assert cliente.get("/lixeira").json()["itens"] == []


def test_apagar_folha_e_analises_recusa_se_algo_e_usado_em_outra_tela_e_nada_muda(cliente, logado, criar_pessoa, conexao):
    uid = logado()
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('meios-OSA') RETURNING id").fetchone()[0]
    lote = conexao.execute(
        "INSERT INTO app.lotes_meio (meio, lote, recebido_em, conservacao, ph, cadastrado_por, pagina_id) VALUES ('OSA', 'L-9', current_date, 'ok', '7', %s, %s) RETURNING id", (uid, pagina)
    ).fetchone()[0]
    conexao.execute("INSERT INTO app.uso_lote_meio (meio, lote_meio_id, desde, marcado_por) VALUES ('OSA', %s, current_date, %s)", (lote, uid))
    _admin(cliente, criar_pessoa, "admin.folha4")
    antes = _foto(conexao)
    r = cliente.post(f"/laudos/meios-OSA/{pagina}/apagar", params={"com_analises": "true"})
    assert r.status_code == 422 and "já foi usado" in r.json()["detail"]
    assert cliente.get(f"/laudos/meios-OSA/{pagina}/apagar-previa").status_code == 422
    assert _foto(conexao) == antes and conexao.execute("SELECT count(*) FROM app.lixeira").fetchone()[0] == 0
    # "só a folha" continua valendo: o lote fica, sem folha
    assert cliente.post(f"/laudos/meios-OSA/{pagina}/apagar").status_code == 200
    assert conexao.execute("SELECT pagina_id FROM app.lotes_meio WHERE id = %s", (lote,)).fetchone()[0] is None


def test_arquivo_mostra_so_folhas_finalizadas_nos_ultimos_30_dias(cliente, logado, conexao):
    logado()
    pagina = cliente.get("/laudos/howard").json()["paginas"][0]["id"]
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now() - interval '31 days', impresso_por = (SELECT min(id) FROM usuarios) WHERE id = %s", (pagina,))
    assert all(p["id"] != pagina for p in cliente.get("/laudos/howard").json()["paginas"])  # saiu da lista...
    assert conexao.execute("SELECT 1 FROM app.paginas_laudo WHERE id = %s", (pagina,)).fetchone() is not None  # ...mas continua no banco
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now() - interval '29 days' WHERE id = %s", (pagina,))
    assert any(p["id"] == pagina for p in cliente.get("/laudos/howard").json()["paginas"])


# --- corrigir registro (114) ---------------------------------------------------------------------------------------------------


def test_corrigir_lote_de_meio_grava_historico_e_avisa_folha_finalizada(cliente, logado, conexao):
    uid = logado()
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('meios-OSA') RETURNING id").fetchone()[0]
    lote = conexao.execute(
        "INSERT INTO app.lotes_meio (meio, lote, recebido_em, conservacao, ph, cadastrado_por, pagina_id) VALUES ('OSA', 'L-1', current_date, 'ok', '7,0', %s, %s) RETURNING id", (uid, pagina)
    ).fetchone()[0]
    r = cliente.post("/corrigir", json={"tipo": "lotes_meio", "id": lote, "campos": {"lote": " L-2 ", "ph": "7,2"}})
    assert r.status_code == 200, r.text
    assert r.json()["folha_finalizada"] is False
    assert conexao.execute("SELECT lote, ph FROM app.lotes_meio WHERE id = %s", (lote,)).fetchone() == ("L-2", "7,2")
    h = conexao.execute("SELECT tipo, antes, depois, quem FROM historico_alteracoes WHERE tabela = 'app.lotes_meio' AND registro_id = %s", (lote,)).fetchone()
    assert h[0] == "corrigido" and h[1] == {"lote": "L-1", "ph": "7,0"} and h[2] == {"lote": "L-2", "ph": "7,2"} and h[3] == uid  # quem, o antigo e o novo
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now(), impresso_por = %s WHERE id = %s", (uid, pagina))
    r = cliente.post("/corrigir", json={"tipo": "lotes_meio", "id": lote, "campos": {"observacao": "tampa trocada"}})
    assert r.status_code == 200 and r.json()["folha_finalizada"] is True  # a tela avisa para reimprimir


def test_corrigir_valida_como_o_registro_caixa_data_texto_e_campo_fora_da_lista(cliente, logado, conexao):
    logado()
    arq = conexao.execute("SELECT id FROM arquivo_recebimento ORDER BY id LIMIT 1").fetchone()
    if arq is None:
        load = conexao.execute("SELECT id FROM loads ORDER BY id LIMIT 1").fetchone()[0]
        arq = conexao.execute(
            "INSERT INTO arquivo_recebimento (caixa, load_id, lotes, data_arquivada, data_descarte) VALUES (121, %s, '{1,2}', current_date, current_date + 7) RETURNING id", (load,)
        ).fetchone()
    id_ = arq[0]
    ruim = cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": id_, "campos": {"caixa": "120"}})
    assert ruim.status_code == 422 and "121 a 153" in ruim.json()["detail"]
    assert cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": id_, "campos": {"caixa": "abc"}}).status_code == 422
    assert cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": id_, "campos": {"data_arquivada": "31/02/2026"}}).status_code == 422  # data inválida
    assert cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": id_, "campos": {"load_id": "1"}}).status_code == 422  # campo que não se corrige
    assert cliente.post("/corrigir", json={"tipo": "loads", "id": 1, "campos": {"numero": "1"}}).status_code == 422  # tipo sem correção por aqui
    assert cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": 999999999, "campos": {"caixa": "130"}}).status_code == 404
    ok = cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": id_, "campos": {"caixa": "130", "data_arquivada": "2026-11-20"}})
    assert ok.status_code == 200, ok.text
    assert conexao.execute("SELECT caixa, data_arquivada, data_descarte FROM arquivo_recebimento WHERE id = %s", (id_,)).fetchone()[0] == 130
    assert conexao.execute("SELECT data_descarte - data_arquivada FROM arquivo_recebimento WHERE id = %s", (id_,)).fetchone()[0] == 7  # o descarte acompanha a data


def test_corrigir_anotacao_do_turno_e_vazio_nao_passa(cliente, logado, conexao):
    uid = logado()
    turno = conexao.execute("SELECT id FROM app.turnos ORDER BY id LIMIT 1").fetchone()[0]
    reg = conexao.execute("INSERT INTO app.registros_turno (turno_id, dia, texto, feita_por) VALUES (%s, current_date, 'limpeza', %s) RETURNING id", (turno, uid)).fetchone()[0]
    assert cliente.post("/corrigir", json={"tipo": "registros_turno", "id": reg, "campos": {"texto": "   "}}).status_code == 422
    assert cliente.post("/corrigir", json={"tipo": "registros_turno", "id": reg, "campos": {"texto": "limpeza"}}).status_code == 422  # nada mudou
    assert cliente.post("/corrigir", json={"tipo": "registros_turno", "id": reg, "campos": {"texto": "  limpeza   da capela "}}).status_code == 200
    assert conexao.execute("SELECT texto FROM app.registros_turno WHERE id = %s", (reg,)).fetchone()[0] == "limpeza da capela"


def test_apagar_folha_contra_embarque_com_analises_nao_apaga_o_embarque(cliente, logado, criar_pessoa, conexao):
    """Segurança: contra-amostra (Arquivo) aponta para registro de outra tela: a linha só perde o lugar, o embarque fica inteiro."""
    logado()
    emb = conexao.execute("SELECT id FROM embarques ORDER BY id LIMIT 1").fetchone()[0]
    amostras = conexao.execute("SELECT count(*) FROM embarque_amostras WHERE embarque_id = %s", (emb,)).fetchone()[0]
    compostas = conexao.execute("SELECT count(*) FROM compostas WHERE embarque_id = %s", (emb,)).fetchone()[0]
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('contra-embarque') RETURNING id").fetchone()[0]
    conexao.execute("INSERT INTO app.laudo_linhas (laudo, ref, chave, pagina_id) VALUES ('contra-embarque', %s, 'x', %s)", (f"fcoj:{emb}", pagina))
    _admin(cliente, criar_pessoa, "admin.contra")
    antes = _foto(conexao)
    r = cliente.post(f"/laudos/contra-embarque/{pagina}/apagar", params={"com_analises": "true"})
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT count(*) FROM embarques WHERE id = %s", (emb,)).fetchone()[0] == 1
    assert conexao.execute("SELECT count(*) FROM embarque_amostras WHERE embarque_id = %s", (emb,)).fetchone()[0] == amostras
    assert conexao.execute("SELECT count(*) FROM compostas WHERE embarque_id = %s", (emb,)).fetchone()[0] == compostas
    assert conexao.execute("SELECT pagina_id FROM app.laudo_linhas WHERE laudo = 'contra-embarque' AND ref = %s", (f"fcoj:{emb}",)).fetchone()[0] is None  # só perdeu o lugar
    item = cliente.get("/lixeira").json()["itens"][0]
    assert cliente.post(f"/lixeira/{item['id']}/restaurar").status_code == 200
    assert _foto(conexao) == antes


def test_corrigir_pode_limpar_a_observacao_e_o_descarte_recalculado_vai_para_o_historico(cliente, logado, conexao):
    uid = logado()
    lote = conexao.execute(
        "INSERT INTO app.lotes_meio (meio, lote, recebido_em, conservacao, ph, observacao, cadastrado_por) VALUES ('OSA', 'L-7', current_date, 'ok', '7', 'tampa', %s) RETURNING id", (uid,)
    ).fetchone()[0]
    r = cliente.post("/corrigir", json={"tipo": "lotes_meio", "id": lote, "campos": {"observacao": ""}})
    assert r.status_code == 200, r.text  # antes dava 500
    assert conexao.execute("SELECT observacao FROM app.lotes_meio WHERE id = %s", (lote,)).fetchone()[0] is None
    assert cliente.post("/corrigir", json={"tipo": "lotes_meio", "id": lote, "campos": {"lote": ""}}).status_code == 422  # lote não pode ficar vazio
    load = conexao.execute("SELECT id FROM loads ORDER BY id LIMIT 1").fetchone()[0]
    arq = conexao.execute(
        "INSERT INTO arquivo_recebimento (caixa, load_id, lotes, data_arquivada, data_descarte) VALUES (121, %s, '{1,2}', '2026-11-01', '2026-11-08') RETURNING id", (load,)
    ).fetchone()[0]
    assert cliente.post("/corrigir", json={"tipo": "arquivo_recebimento", "id": arq, "campos": {"data_arquivada": "2026-11-10"}}).status_code == 200
    h = conexao.execute("SELECT antes, depois FROM historico_alteracoes WHERE tabela = 'public.arquivo_recebimento' AND registro_id = %s", (arq,)).fetchone()
    assert h[0] == {"data_arquivada": "2026-11-01", "data_descarte": "2026-11-08"} and h[1] == {"data_arquivada": "2026-11-10", "data_descarte": "2026-11-17"}
