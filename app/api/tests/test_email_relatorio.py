"""E-mail do Relatório do dia (tarefa C40, migration 129): destinatários só do Admin e o .eml de rascunho.

Só endereços @exemplo.com (o repositório é público): nenhum e-mail real aqui.
"""

import io
import zipfile
from email import message_from_bytes, policy

import pytest

SENHA = "Senha-de-teste-1"
DIA = "2026-12-01"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Admin"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


def _incluir(cliente, email="ana@exemplo.com", nome=None):
    return cliente.post("/admin/email-destinatarios", json={"email": email, "nome": nome})


def _eml(cliente, dia=DIA):
    r = cliente.get(f"/relatorio-diario/email?dia={dia}")
    assert r.status_code == 200, r.text
    return r, message_from_bytes(r.content, policy=policy.default)


def test_so_o_admin_cadastra_e_le(cliente, logado):
    for cargo in ("Analista", "Consultor", "Coletor"):
        logado(cargo)
        assert cliente.get("/admin/email-destinatarios").status_code == 403
        assert _incluir(cliente).status_code == 403
        assert cliente.put("/admin/email-destinatarios/1", json={"ativo": False}).status_code == 403
    cliente.cookies.clear()
    assert cliente.get("/admin/email-destinatarios").status_code == 401
    assert _incluir(cliente).status_code == 401
    logado("Admin")
    assert cliente.get("/admin/email-destinatarios").json() == []  # nada gravado pelos recusados


def test_incluir_listar_desativar_e_reativar(cliente, logado):
    logado()
    r = _incluir(cliente, "Ana@Exemplo.com", "Ana Teste")
    assert r.status_code == 201
    [d] = r.json()
    assert (d["email"], d["nome"], d["ativo"]) == ("Ana@Exemplo.com", "Ana Teste", True) and d["criado_por"]
    assert cliente.put(f"/admin/email-destinatarios/{d['id']}", json={"ativo": False}).json()[0]["ativo"] is False
    assert cliente.put(f"/admin/email-destinatarios/{d['id']}", json={"ativo": True}).json()[0]["ativo"] is True
    assert cliente.put("/admin/email-destinatarios/999999", json={"ativo": False}).status_code == 404


def test_nao_duplica_nem_pela_caixa_das_letras(cliente, logado):
    logado()
    assert _incluir(cliente, "ana@exemplo.com").status_code == 201
    assert _incluir(cliente, "ANA@exemplo.com").status_code == 409
    assert len(cliente.get("/admin/email-destinatarios").json()) == 1


@pytest.mark.parametrize(
    "ruim",
    [
        "ana@exemplo.com\nBcc: x@exemplo.com",
        "ana@exemplo.com\r\nBcc: x@exemplo.com",
        "ana@exemplo.com;bia@exemplo.com",
        "ana@exemplo.com,bia@exemplo.com",
        "ana@exemplo.com ",
        " ana@exemplo.com",
        "ana bia@exemplo.com",
        "<ana@exemplo.com>",
        "ana@@exemplo.com",
        "ana@exemplo",
        "sem-arroba",
        "ana@exemplo.com",
        "aná@exemplo.com",
        "",
        "a" * 250 + "@exemplo.com",
    ],
)
def test_recusa_email_com_quebra_de_linha_ponto_e_virgula_ou_virgula(cliente, logado, ruim):
    logado()
    assert _incluir(cliente, ruim).status_code == 422
    assert cliente.get("/admin/email-destinatarios").json() == []


def test_recusa_nome_com_quebra_de_linha(cliente, logado):
    logado()
    assert _incluir(cliente, "ana@exemplo.com", "Ana\nBcc: x@exemplo.com").status_code == 422
    assert _incluir(cliente, "ana@exemplo.com", "N" * 121).status_code == 422


def test_o_banco_tambem_recusa_email_com_quebra_de_linha(conexao, criar_pessoa):
    import psycopg

    uid = criar_pessoa()
    with pytest.raises(psycopg.errors.CheckViolation):
        conexao.execute(
            "INSERT INTO app.email_destinatarios (email, criado_por) VALUES (%s, %s)", ("a@exemplo.com\nBcc: b@exemplo.com", uid)
        )


def test_sem_destinatario_da_400_com_aviso(cliente, logado):
    logado()
    r = cliente.get(f"/relatorio-diario/email?dia={DIA}")
    assert r.status_code == 400
    assert "Cadastre em Admin" in r.json()["detail"]
    # só desativado também conta como nenhum
    d = _incluir(cliente).json()[0]
    cliente.put(f"/admin/email-destinatarios/{d['id']}", json={"ativo": False})
    assert cliente.get(f"/relatorio-diario/email?dia={DIA}").status_code == 400


def test_eml_e_rascunho_com_os_ativos_e_o_excel_igual_byte_a_byte(cliente, logado):
    logado()
    _incluir(cliente, "ana@exemplo.com", "Ana Teste")
    _incluir(cliente, "bia@exemplo.com")
    fora = _incluir(cliente, "fora@exemplo.com").json()
    id_fora = next(d["id"] for d in fora if d["email"] == "fora@exemplo.com")
    cliente.put(f"/admin/email-destinatarios/{id_fora}", json={"ativo": False})

    r, msg = _eml(cliente)
    assert r.headers["content-type"].startswith("message/rfc822")
    assert "relatorio-diario-2026-12-01.eml" in r.headers["content-disposition"]
    assert msg["X-Unsent"] == "1"
    assert {a.addr_spec for a in msg["To"].addresses} == {"ana@exemplo.com", "bia@exemplo.com"}  # o desativado fica de fora
    assert "fora@exemplo.com" not in r.text
    assert "01/12/2026" in msg["Subject"]
    assert msg["From"] is None and msg["Bcc"] is None and msg["Cc"] is None

    anexos = list(msg.iter_attachments())
    assert len(anexos) == 1
    anexo = anexos[0]
    assert anexo.get_filename().endswith(".xlsx") and "01-12-2026" in anexo.get_filename()
    excel = cliente.get(f"/relatorio-diario/excel?dia={DIA}")
    assert excel.status_code == 200
    # o MESMO Excel que a página exporta: todos os arquivos de dentro iguais (só docProps/core.xml guarda a hora em que foi gerado)
    de_dentro = lambda b: {n: z.read(n) for z in [zipfile.ZipFile(io.BytesIO(b))] for n in z.namelist() if n != "docProps/core.xml"}  # noqa: E731
    assert de_dentro(anexo.get_content()) == de_dentro(excel.content)


def test_o_anexo_e_exatamente_o_que_o_gerador_do_excel_devolve(cliente, logado, monkeypatch):
    """Byte a byte: o e-mail anexa o que `montar_livro` devolveu, sem reabrir, reconverter nem codificar de outro jeito."""
    from labflow_api import relatorio_diario

    bytes_do_excel = b"PK" + bytes(range(256)) * 40  # fictício: precisa sobreviver ao base64 sem mudar um byte
    monkeypatch.setattr(relatorio_diario, "montar_livro", lambda *a, **k: bytes_do_excel)
    logado()
    _incluir(cliente)
    _, msg = _eml(cliente)
    assert next(msg.iter_attachments()).get_content() == bytes_do_excel
    assert cliente.get(f"/relatorio-diario/excel?dia={DIA}").content == bytes_do_excel


def test_eml_nome_do_destinatario_nao_injeta_cabecalho(cliente, logado, conexao):
    logado()
    _incluir(cliente, "ana@exemplo.com", 'Ana "Teste" <x@exemplo.com>')
    r, msg = _eml(cliente)
    assert len(msg["To"].addresses) == 1
    assert msg["To"].addresses[0].addr_spec == "ana@exemplo.com"
    assert "Bcc" not in r.text.split("\r\n\r\n", 1)[0]


def test_coletor_nao_gera_o_email_e_sem_login_da_401(cliente, logado):
    logado("Admin")
    _incluir(cliente)
    logado("Coletor")
    assert cliente.get(f"/relatorio-diario/email?dia={DIA}").status_code == 403
    cliente.cookies.clear()
    assert cliente.get(f"/relatorio-diario/email?dia={DIA}").status_code == 401


def test_analista_gera_o_email(cliente, logado):
    logado("Admin")
    _incluir(cliente)
    logado("Analista")
    assert cliente.get(f"/relatorio-diario/email?dia={DIA}").status_code == 200


def test_dia_invalido_da_422(cliente, logado):
    logado()
    _incluir(cliente)
    assert cliente.get("/relatorio-diario/email?dia=ontem").status_code == 422
