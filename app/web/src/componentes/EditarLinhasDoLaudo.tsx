import { Fragment, useCallback, useEffect, useState } from "react";

import { enviarJson, lerJson } from "../api";
import { formatarData } from "../datas";
import { BotaoDaLinha, LinhaDeConfirmacao, useExclusaoEmLinha } from "./BotaoExcluir";
import { CampoData } from "./CampoData";

/**
 * "Editar linhas" (11/12/2026): abaixo do cartão da folha em preenchimento, as linhas registradas nela, na ordem do PDF (pela data
 * da análise). Em cada linha: mudar a data da análise (muda o REGISTRO, então o app e o laudo ficam iguais) e excluir (vai para
 * a Lixeira, como em toda tela, e a linha sai do laudo). Vale para todo laudo que o servidor marca com `editar_linhas`.
 * Todo texto vem do servidor e entra pelo React (texto, nunca HTML).
 */

interface Linha {
  id: number;
  data: string | null;
  textos: string[];
  rotulo: string;
}

interface Lista {
  editavel: boolean;
  motivo: string | null;
  tipo: string;
  colunas: string[];
  exclusao: string;
  linhas: Linha[];
}

export default function EditarLinhasDoLaudo({ base, paginaId, aoMudar }: { base: string; paginaId: number; aoMudar: () => void }) {
  const [lista, setLista] = useState<Lista | null>(null);
  const [erro, setErro] = useState("");
  const [editando, setEditando] = useState<number | null>(null);
  const [data, setData] = useState("");
  const [gravando, setGravando] = useState(false);
  const exclusao = useExclusaoEmLinha();
  const url = `${base}/${paginaId}/linhas`;

  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<Lista>(url));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível abrir as linhas.");
    }
  }, [url]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function salvar(linha: Linha) {
    setErro("");
    setGravando(true);
    try {
      setLista(await enviarJson<Lista>(`${url}/${linha.id}/data`, { data }, "PUT"));
      setEditando(null);
      aoMudar(); // a folha pode ter mudado de lugar (ordem por data): recarrega a lista de folhas
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível mudar a data.");
    } finally {
      setGravando(false);
    }
  }

  if (!lista) return erro ? <p className="mensagem-erro" role="alert">{erro}</p> : <p className="texto-secundario">Abrindo as linhas…</p>;
  if (!lista.editavel) return <p className="texto-secundario" role="status">{lista.motivo}</p>;
  const colunaDaData = lista.colunas.findIndex((c) => /^data/i.test(c));

  return (
    <div className="editar-linhas" role="region" aria-label="Linhas da folha">
      <p className="texto-secundario">
        As linhas saem na ordem da data da análise. Mudar a data muda o registro (o app e o laudo ficam iguais). Excluir {lista.exclusao}.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {lista.linhas.length === 0 ? (
        <p className="texto-secundario">Esta folha não tem linhas.</p>
      ) : (
        <div className="tabela-rolavel">
          <table className="tabela-editar-linhas">
            <thead>
              <tr>
                {lista.colunas.map((c) => (
                  <th key={c}>{c}</th>
                ))}
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {lista.linhas.map((l) => (
                <Fragment key={l.id}>
                  <tr>
                    {l.textos.map((t, i) => (
                      <td key={i}>{i === colunaDaData && editando === l.id ? (
                        <CampoData value={data} required aria-label={`Nova data da análise: ${l.rotulo}`} onChange={(e) => setData(e.target.value)} />
                      ) : t}</td>
                    ))}
                    <td>
                      {editando === l.id ? (
                        <span className="acoes-linha">
                          <button type="button" className="acao-laudo acao-principal" disabled={gravando || !data} onClick={() => void salvar(l)}>
                            Salvar data
                          </button>
                          <button type="button" className="acao-laudo" disabled={gravando} onClick={() => setEditando(null)}>
                            Cancelar
                          </button>
                        </span>
                      ) : (
                        <span className="acoes-linha">
                          <button
                            type="button"
                            className="link-botao"
                            aria-label={`Mudar a data da análise de ${l.rotulo}`}
                            onClick={() => {
                              exclusao.fechar();
                              setData(l.data ?? "");
                              setEditando(l.id);
                            }}
                          >
                            Mudar data
                          </button>
                          <BotaoDaLinha oQue={l.rotulo} aoClicar={() => { setEditando(null); exclusao.abrir(l.id); }} />
                        </span>
                      )}
                    </td>
                  </tr>
                  {exclusao.aberta(l.id) && (
                    <LinhaDeConfirmacao
                      colunas={lista.colunas.length + 1}
                      tipo={lista.tipo}
                      id={l.id}
                      oQue={`${l.rotulo} (${l.data ? formatarData(l.data) : "sem data"}) do laudo`}
                      aoCancelar={exclusao.fechar}
                      aoExcluir={() => {
                        exclusao.fechar();
                        void carregar();
                        aoMudar();
                      }}
                    />
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
