"""Testes da leva 1 de desempenho (abertura e salvamento) da Lite, com dados FICTICIOS.
Uso: python -m pytest app/lite/test_leva1_abertura.py   (o teste do contador usa LABFLOW_DB_URL, se houver; senao e pulado)"""
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lite  # noqa: E402


# ---------------------------------------------------------------- rotacao dos logs
def test_girar_log_mantem_so_o_atual_e_dois_antigos(tmp_path):
    log = tmp_path / "lite.log"
    for rodada in range(1, 5):
        log.write_text(f"rodada {rodada} " + "x" * 100, encoding="utf-8")
        assert lite.girar_log(log, limite=50, manter=3)
    assert not log.exists()  # girou: o proximo log() cria um novo
    assert (tmp_path / "lite.log.1").read_text(encoding="utf-8").startswith("rodada 4")
    assert (tmp_path / "lite.log.2").read_text(encoding="utf-8").startswith("rodada 3")
    assert not (tmp_path / "lite.log.3").exists()


def test_girar_log_pequeno_ou_ausente_nao_faz_nada(tmp_path):
    assert not lite.girar_log(tmp_path / "nao-existe.log")
    pequeno = tmp_path / "api.log"
    pequeno.write_text("curto", encoding="utf-8")
    assert not lite.girar_log(pequeno)
    assert pequeno.read_text(encoding="utf-8") == "curto"


# ---------------------------------------------------------------- icones: so regera se a logo mudou
def _logo(pasta: Path, cor=(240, 160, 30, 255)) -> None:
    im = Image.new("RGBA", (300, 424), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((20, 10, 280, 280), fill=cor)
    d.rectangle((10, 330, 290, 414), fill=(30, 40, 80, 255))
    im.save(pasta / "logo.png")


def _mtimes(pasta: Path) -> dict:
    return {n: (pasta / n).stat().st_mtime_ns for n in lite.ICONES_DA_LOGO}


def test_icones_nao_sao_regravados_com_a_mesma_logo(tmp_path):
    _logo(tmp_path)
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / lite.CARIMBO_ICONE).is_file()
    antes = _mtimes(tmp_path)
    selo = (tmp_path / lite.SELO_ICONE_GERADO).stat().st_mtime_ns
    os.utime(tmp_path / "logo.png", ns=(1, 1))  # a data mudar na rede nao importa: vale o conteudo
    assert lite.gerar_icone_da_logo(tmp_path)
    assert _mtimes(tmp_path) == antes
    assert (tmp_path / lite.SELO_ICONE_GERADO).stat().st_mtime_ns == selo
    assert not lite.icone_do_usuario(tmp_path)  # continua sendo o icone gerado, nao "da empresa"


def test_icones_regeram_quando_a_logo_muda_ou_falta_saida(tmp_path):
    _logo(tmp_path)
    lite.gerar_icone_da_logo(tmp_path)
    antes = (tmp_path / "icone.png").read_bytes()
    _logo(tmp_path, cor=(10, 200, 90, 255))
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.png").read_bytes() != antes
    (tmp_path / "icone-192.png").unlink()  # alguem apagou uma saida: refaz
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone-192.png").is_file()


def test_sem_logo_apaga_icones_e_carimbo(tmp_path):
    _logo(tmp_path)
    lite.gerar_icone_da_logo(tmp_path)
    (tmp_path / "logo.png").unlink()
    assert not lite.gerar_icone_da_logo(tmp_path)
    assert not (tmp_path / lite.CARIMBO_ICONE).exists()
    assert not (tmp_path / "icone.ico").exists()


# ---------------------------------------------------------------- abertura: cópia inicial dispensada so se nada mudou
def _srv(contador_atual, **estado):
    srv = lite.Servidor.__new__(lite.Servidor)
    srv.estado = estado
    srv.reaproveitou_limpo = estado.pop("_limpo", True)
    srv.pg = SimpleNamespace(contador_de_escritas=lambda: contador_atual)
    return srv


def test_copia_de_abertura_dispensada_so_com_banco_limpo_e_contador_igual():
    assert _srv(42, contador_salvo=42).ja_salvo_ao_abrir()
    assert not _srv(43, contador_salvo=42).ja_salvo_ao_abrir()  # migration/escrita desde a ultima copia
    assert not _srv(42).ja_salvo_ao_abrir()  # sem numero guardado
    assert not _srv(42, contador_salvo=42, _limpo=False).ja_salvo_ao_abrir()  # fechou mal / banco recriado


def test_copia_de_abertura_na_duvida_salva():
    srv = _srv(0, contador_salvo=1)

    def quebra():
        raise RuntimeError("psql caiu")

    srv.pg = SimpleNamespace(contador_de_escritas=quebra)
    assert not srv.ja_salvo_ao_abrir()


# ---------------------------------------------------------------- restauracao rapida
class _PgFalso:
    def __init__(self, falha_primeira=False):
        self.chamadas, self.sqls, self.falha_primeira = [], [], falha_primeira

    def run(self, nome, *args, **kw):
        self.chamadas.append((nome, args))
        if self.falha_primeira and len(self.chamadas) == 1:
            raise RuntimeError("pg_restore falhou")

    def sql(self, texto, **kw):
        self.sqls.append(texto)
        return ""


def _servidor_restore(tmp_path, pg):
    srv = lite.Servidor.__new__(lite.Servidor)
    srv.local, srv.pg = tmp_path / "local", pg
    srv.local.mkdir()
    return srv


def test_restaurar_copia_local_usa_j4_e_roda_analyze(tmp_path):
    dump = tmp_path / "g.dump"
    dump.write_bytes(b"PGDMP" + b"0" * 20)
    pg = _PgFalso()
    _servidor_restore(tmp_path, pg).restaurar_dump(dump)
    nome, args = pg.chamadas[0]
    assert nome == "pg_restore" and "-j" in args and args[args.index("-j") + 1] == "4"
    assert str(dump) not in args and args[-1].endswith("restaurar.dump")  # restaura da copia local, nao do G:
    assert pg.sqls == ["ANALYZE"]
    assert not (tmp_path / "local" / "restaurar.dump").exists()  # a copia temporaria sai


def test_restaurar_formato_nao_custom_nao_usa_j(tmp_path):
    dump = tmp_path / "g.dump"
    dump.write_bytes(b"outro formato")
    pg = _PgFalso()
    _servidor_restore(tmp_path, pg).restaurar_dump(dump)
    assert "-j" not in pg.chamadas[0][1]


def test_restaurar_erro_no_caminho_rapido_volta_ao_antigo(tmp_path):
    dump = tmp_path / "g.dump"
    dump.write_bytes(b"PGDMP" + b"0" * 20)
    pg = _PgFalso(falha_primeira=True)
    _servidor_restore(tmp_path, pg).restaurar_dump(dump)
    assert len(pg.chamadas) == 2 and pg.chamadas[1][1][-1] == str(dump) and "-j" not in pg.chamadas[1][1]


# ---------------------------------------------------------------- contador de escritas (precisa de PostgreSQL 15+)
def test_contador_ignora_app_sessoes():
    url = os.environ.get("LABFLOW_DB_URL")
    if not url:
        pytest.skip("Sem LABFLOW_DB_URL (banco de teste).")
    import psycopg
    from psycopg import sql

    nome = "zz_contador_leva1"
    with psycopg.connect(url, autocommit=True) as adm:
        adm.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(nome)))
        adm.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
    try:
        info = psycopg.conninfo.conninfo_to_dict(url)
        info["dbname"] = nome
        with psycopg.connect(**info, autocommit=True) as con, psycopg.connect(**info, autocommit=True) as leitor:
            con.execute("CREATE SCHEMA app")
            con.execute("CREATE TABLE app.sessoes (id int, uso int)")
            con.execute("CREATE TABLE public.amostras (id int)")
            con.execute("INSERT INTO app.sessoes VALUES (1, 0)")

            def contador() -> int:
                con.execute("SELECT pg_stat_force_next_flush()")  # PG 15+: grava as contagens agora
                leitor.execute("SELECT pg_stat_clear_snapshot()")
                return leitor.execute(lite.Postgres.SQL_CONTADOR).fetchone()[0]

            base = contador()
            for _ in range(5):
                con.execute("UPDATE app.sessoes SET uso = uso + 1")
            assert contador() == base  # renovar a sessao nao e "mudanca nos dados"
            con.execute("INSERT INTO public.amostras VALUES (1)")
            assert contador() == base + 1
    finally:
        with psycopg.connect(url, autocommit=True) as adm:
            adm.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))
