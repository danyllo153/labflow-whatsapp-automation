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
    monkeypatch.setattr(lite, "e_a_instancia", lambda porta, dono: chamadas.append((porta, dono)) or True)
    assert lite.modo_cliente(dados, argparse.Namespace(sem_navegador=False)) == 0
    assert chamadas == [(8000, None)]
    assert janelas == ["http://127.0.0.1:8000/app/"]


def _servidor_falso(instancia: str | None):
    """Uma 'API' de teste em 127.0.0.1 que responde /saude (com ou sem o resumo da instância). Devolve (servidor, porta)."""
    import http.server
    import json
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            corpo = json.dumps({"status": "ok", **({"instancia": instancia} if instancia else {})}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def test_so_reaproveita_a_instancia_da_propria_instalacao():
    """Duas instalações no mesmo PC (pastas LOCAL diferentes, cada uma com o seu token): a porta de uma não vale para a outra."""
    token_a, token_b = "aaaa1111", "bbbb2222"
    minha, porta = _servidor_falso(lite.identidade_da_instancia(token_a))
    try:
        assert lite.e_a_instancia(porta, token_a) is True
        assert lite.e_a_instancia(porta, token_b) is False  # a outra instalação (token diferente) não pode usar esta porta
        assert lite.e_a_instancia(porta, None) is False
    finally:
        minha.shutdown()
    sem_resumo, porta2 = _servidor_falso(None)  # instância antiga ou outro programa: não prova nada
    try:
        assert lite.e_a_instancia(porta2, token_a) is False
    finally:
        sem_resumo.shutdown()
    assert lite.e_a_instancia(1, token_a) is False  # nada na porta


def test_aberto_neste_pc_mas_a_porta_e_de_outra_instalacao_nao_reaproveita(tmp_path, monkeypatch):
    dados, chamadas, linhas, janelas = preparar(tmp_path, monkeypatch, lite.socket.gethostname())
    outra, porta = _servidor_falso(lite.identidade_da_instancia("outro-token"))
    try:
        dados.servidor.write_text(f'{{"dono": "meu-token", "pc": "{lite.socket.gethostname()}", "porta": {porta}}}', encoding="utf-8")
        assert lite.modo_cliente(dados, argparse.Namespace(sem_navegador=False)) == 2  # não é a nossa: não abre a janela dela
        assert not any(str(j).startswith("http") for j in janelas)
    finally:
        outra.shutdown()
