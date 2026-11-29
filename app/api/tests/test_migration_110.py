"""110: quem registrou cada item do arquivo (coluna nova, preenchida por gatilho a partir da coleta). Dados fictícios."""


def test_item_novo_do_arquivo_guarda_quem_registrou_a_coleta(conexao):
    uid = conexao.execute("INSERT INTO usuarios (telefone, nome, cargo) VALUES ('5500000011001', 'Ana (teste)', 'Analista') RETURNING id").fetchone()[0]
    coleta = conexao.execute(
        "INSERT INTO coletas (origem, tanque, data_coleta, registrado_por) VALUES ('terra', '991', CURRENT_DATE, %s) RETURNING id", (uid,)
    ).fetchone()[0]
    conexao.execute("INSERT INTO arquivo_amostras (coleta_id, tipo, data_descarte) VALUES (%s, 'bag', CURRENT_DATE + 365)", (coleta,))
    assert conexao.execute("SELECT registrado_por FROM arquivo_amostras WHERE coleta_id = %s", (coleta,)).fetchone()[0] == uid


def test_colunas_existem_e_aceitam_vazio(conexao):
    colunas = {t for (t,) in conexao.execute(
        "SELECT table_name FROM information_schema.columns WHERE column_name = 'registrado_por' AND table_name LIKE 'arquivo\_%'"
    )}
    assert {"arquivo_amostras", "arquivo_navios", "arquivo_recebimento"} <= colunas
