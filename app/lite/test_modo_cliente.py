"""LabFlow aberto em OUTRO PC: o aviso é claro e este PC não tenta conectar em nada (a Lite só escuta em 127.0.0.1)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lite  # noqa: E402


def preparar(tmp_path, monkeypatch, pc: str):
    dados = lite.Dados(tmp_path)
    dados.servidor.write_text(f'{{"pc": "{pc}", "porta": 8000, "inicio": "2026-11-27T10:00:00"}}', encoding="utf-8")
    chamadas, linhas, janelas = [], [], []
    monkeypatch.setattr(lite, "conecta", lambda *a, **k: chamadas.append(a) or True)
    monkeypatch.setattr(lite, "log", lambda msg, segredo=False: linhas.append(msg))
    monkeypatch.setattr(lite, "avisar", lambda *a, **k: janelas.append(a))
    monkeypatch.setattr(lite, "abrir_janela", lambda endereco: janelas.append(endereco))
    return dados, chamadas, linhas, janelas


def test_aberto_em_outro_pc_avisa_e_nao_conecta(tmp_path, monkeypatch):
    dados, chamadas, linhas, janelas = preparar(tmp_path, monkeypatch, "OUTRO-PC-DO-LAB")
    assert lite.modo_cliente(dados, argparse.Namespace(sem_navegador=False)) == 2
    assert chamadas == [], "não pode tentar conectar em outro PC"
    texto = "\n".join(linhas)
    assert "OUTRO-PC-DO-LAB" in texto and "Encerrar" in texto and "um PC por vez" in texto
    assert any("OUTRO-PC-DO-LAB" in str(j) for j in janelas)  # a janelinha de aviso
    assert not any(str(j).startswith("http") for j in janelas), "não pode abrir o navegador em endereço de outro PC"


def test_aberto_neste_pc_so_traz_a_janela(tmp_path, monkeypatch):
    dados, chamadas, linhas, janelas = preparar(tmp_path, monkeypatch, lite.socket.gethostname())
    monkeypatch.setattr(lite, "instancia_na_porta", lambda porta, dono: chamadas.append((porta, dono)) or "viva")
    assert lite.modo_cliente(dados, argparse.Namespace(sem_navegador=False)) == 0
    assert chamadas == [(8000, None)]
    assert janelas == ["http://127.0.0.1:8000/app/"]


def _servidor_falso(instancia: str | None, demora: float = 0.0):
    """Uma 'API' de teste em 127.0.0.1 que responde /saude (com ou sem o resumo da instância, com ou sem demora)."""
    import http.server
    import json
    import threading
    import time

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(demora)
            corpo = json.dumps({"status": "ok", **({"instancia": instancia} if instancia else {})}).encode()
            try:
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.end_headers()
                self.wfile.write(corpo)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def test_so_e_morto_se_a_porta_nao_abre_ou_a_instancia_for_outra():
    """Derrubar um servidor VIVO perde dados: /saude antigo (sem o campo), lento ou estranho conta como vivo."""
    token_a, token_b = "aaaa1111", "bbbb2222"
    minha, porta = _servidor_falso(lite.identidade_da_instancia(token_a))
    try:
        assert lite.instancia_na_porta(porta, token_a) == "viva"
        assert lite.instancia_na_porta(porta, token_b) == "outra"  # resumo diferente: é outra instalação neste PC
        assert lite.instancia_na_porta(porta, None) == "viva"  # sem dono no aviso não dá para provar nada: viva
    finally:
        minha.shutdown()
    antigo, porta2 = _servidor_falso(None)  # versão antiga: /saude sem "instancia"
    try:
        assert lite.instancia_na_porta(porta2, token_a) == "viva"
    finally:
        antigo.shutdown()
    lento, porta3 = _servidor_falso(lite.identidade_da_instancia(token_b), demora=4.5)  # passa dos 3 s: não prova que é outra
    try:
        assert lite.instancia_na_porta(porta3, token_a) == "viva"
    finally:
        lento.shutdown()
    assert lite.instancia_na_porta(1, token_a) == "livre"  # a porta não abre: aí sim, morto


def test_servidor_antigo_vivo_nao_e_tratado_como_morto_no_rodar(tmp_path, monkeypatch):
    """O `meu_e_morto` do rodar usa a mesma regra: porta aberta sem resposta clara = vivo (o batimento recente vale)."""
    antigo, porta = _servidor_falso(None)
    try:
        assert lite.instancia_na_porta(porta, "dono-qualquer") not in ("livre", "outra")
    finally:
        antigo.shutdown()


def test_aberto_neste_pc_mas_a_porta_e_de_outra_instalacao_nao_reaproveita(tmp_path, monkeypatch):
    dados, chamadas, linhas, janelas = preparar(tmp_path, monkeypatch, lite.socket.gethostname())
    outra, porta = _servidor_falso(lite.identidade_da_instancia("outro-token"))
    try:
        dados.servidor.write_text(f'{{"dono": "meu-token", "pc": "{lite.socket.gethostname()}", "porta": {porta}}}', encoding="utf-8")
        assert lite.modo_cliente(dados, argparse.Namespace(sem_navegador=False)) == 2  # não é a nossa: não abre a janela dela
        assert not any(str(j).startswith("http") for j in janelas)
    finally:
        outra.shutdown()
