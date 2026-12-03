import { useCallback, useEffect, useState } from "react";

import { enviarJson, lerJson } from "../../api";

/**
 * Apelidos de fábrica (migration 140): o nome que a planilha traz -> o código de fábrica do cadastro.
 * Nascem sozinhos quando a pessoa escolhe a fábrica no quadro "Fábricas fora do padrão do sistema" ao importar; aqui dá para
 * trocar a fábrica ou remover. Nenhum apelido vem pronto: o que aparece é só o que o laboratório ensinou.
 */

interface Apelido {
  id: number;
  apelido: string;
  fabrica: string;
  criado_por: string | null;
  criado_em: string;
}

interface Dados {
  apelidos: Apelido[];
  fabricas: string[];
}

const CAMINHO = "/admin/fabrica-apelidos";

export default function FabricaApelidos() {
  const [dados, setDados] = useState<Dados | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<Dados>(CAMINHO));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function trocar(a: Apelido, fabrica: string) {
    setAviso("");
    try {
      setDados(await enviarJson<Dados>(`${CAMINHO}/${a.id}`, { fabrica }, "PUT"));
      setErro("");
      setAviso(`"${a.apelido}" agora entra como ${fabrica}.`);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  async function remover(a: Apelido) {
    setAviso("");
    try {
      setDados(await enviarJson<Dados>(`${CAMINHO}/${a.id}`, undefined, "DELETE"));
      setErro("");
      setAviso(`Apelido "${a.apelido}" removido. Na próxima importação ele volta a ser perguntado.`);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível remover.");
    }
  }

  return (
    <section>
      <h1>Apelidos de fábrica</h1>
      <p className="texto-secundario">
        Quando uma planilha traz a fábrica por outro nome (por exemplo, o nome por extenso) e você escolhe o código certo ao importar, o app
        guarda a escolha aqui e já preenche nas próximas importações. Troque a fábrica se algum estiver errado, ou remova para voltar a
        perguntar. Os resultados já importados não mudam.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}
      <section className="cartao" aria-label="Apelidos cadastrados">
        <h2>Apelidos</h2>
        {dados && dados.apelidos.length === 0 && (
          <p className="texto-secundario">Nenhum apelido ainda. Eles aparecem quando você confirma uma importação com nomes de fábrica fora do padrão.</p>
        )}
        {dados && dados.apelidos.length > 0 && (
          <div className="tabela-rolagem">
            <table className="tabela-dados">
              <thead>
                <tr>
                  <th>Veio na planilha</th>
                  <th>Fábrica do sistema</th>
                  <th>Ensinado por</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {dados.apelidos.map((a) => (
                  <tr key={a.id}>
                    <td>{a.apelido}</td>
                    <td>
                      <select aria-label={`Fábrica para ${a.apelido}`} value={a.fabrica} onChange={(e) => void trocar(a, e.target.value)}>
                        {dados.fabricas.map((f) => (
                          <option key={f} value={f}>
                            {f}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      {a.criado_por ? `${a.criado_por} · ` : ""}
                      {a.criado_em}
                    </td>
                    <td>
                      <button type="button" className="botao-secundario" onClick={() => void remover(a)} aria-label={`Remover o apelido ${a.apelido}`}>
                        Remover
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </section>
  );
}
