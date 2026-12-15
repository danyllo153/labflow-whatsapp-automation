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
  tipo?: string | null; // linha de outro tipo no mesmo laudo (a Repetição FQ): a Lixeira, a data e os campos usam este tipo
  campos?: string[] | null; // só estes campos abrem no "Editar" desta linha (null = todos)
}

interface Campo {
  chave: string;
  rotulo: string;
  coluna: number;
  tipo: "texto" | "resultado";
}

interface Lista {
  editavel: boolean;
  motivo: string | null;
  tipo: string;
  colunas: string[];
  exclusao: string;
  campos?: Campo[];
  vazio?: string;
  linhas: Linha[];
}

export default function EditarLinhasDoLaudo({ base, paginaId, aoMudar }: { base: string; paginaId: number; aoMudar: () => void }) {
  const [lista, setLista] = useState<Lista | null>(null);
  const [erro, setErro] = useState("");
  const [editando, setEditando] = useState<string | null>(null); // chave da linha: tipo + id
  const [data, setData] = useState("");
  const [gravando, setGravando] = useState(false);
  const [abertaLinha, setAbertaLinha] = useState<string | null>(null); // a linha com os campos abertos ("Editar")
  const [valores, setValores] = useState<Record<string, string>>({});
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

  // o id é do registro; lote e repetição podem ter o mesmo número: a chave junta o tipo
  const tipoDa = (l: Linha) => l.tipo ?? lista?.tipo ?? "";
  const chaveDa = (l: Linha) => `${tipoDa(l)}:${l.id}`;
  const consulta = (l: Linha) => (l.tipo ? `?tipo=${encodeURIComponent(l.tipo)}` : "");

  async function salvar(linha: Linha) {
    setErro("");
    setGravando(true);
    try {
      setLista(await enviarJson<Lista>(`${url}/${linha.id}/data${consulta(linha)}`, { data }, "PUT"));
      setEditando(null);
      aoMudar(); // a folha pode ter mudado de lugar (ordem por data): recarrega a lista de folhas
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível mudar a data.");
    } finally {
      setGravando(false);
    }
  }

  async function salvarCampos(linha: Linha, todos: Campo[]) {
    const campos = todos.filter((c) => !linha.campos || linha.campos.includes(c.chave));
    setErro("");
    // só o que mudou: o servidor ignora o igual, mas assim o histórico e a mensagem de "nada mudou" ficam certas
    const mudados = Object.fromEntries(campos.filter((c) => (valores[c.chave] ?? "") !== linha.textos[c.coluna]).map((c) => [c.chave, valores[c.chave] ?? ""]));
    if (Object.keys(mudados).length === 0) {
      setErro("Nada mudou: altere algum campo antes de salvar.");
      return;
    }
    setGravando(true);
    try {
      setLista(await enviarJson<Lista>(`${url}/${linha.id}${consulta(linha)}`, { campos: mudados }, "PUT"));
      setAbertaLinha(null);
      aoMudar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar a linha.");
    } finally {
      setGravando(false);
    }
  }

  if (!lista) return erro ? <p className="mensagem-erro" role="alert">{erro}</p> : <p className="texto-secundario">Abrindo as linhas…</p>;
  if (!lista.editavel) return <p className="texto-secundario" role="status">{lista.motivo}</p>;
  const campos = lista.campos ?? [];
  const colunaDaData = lista.colunas.findIndex((c) => /^data/i.test(c));

  return (
    <div className="editar-linhas" role="region" aria-label="Linhas da folha">
      <p className="texto-secundario">
        As linhas saem na ordem da data da análise. Mudar a data{campos.length > 0 ? " ou editar os campos" : ""} muda o registro (o app e o laudo ficam iguais).{campos.length > 0 && " Load, item e fábrica valem para o load inteiro."} Excluir {lista.exclusao}.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {lista.linhas.length === 0 ? (
        <p className="texto-secundario">{lista.vazio ?? "Esta folha não tem linhas."}</p>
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
                <Fragment key={chaveDa(l)}>
                  <tr>
                    {l.textos.map((t, i) => (
                      <td key={i}>{i === colunaDaData && editando === chaveDa(l) ? (
                        <CampoData value={data} required aria-label={`Nova data da análise: ${l.rotulo}`} onChange={(e) => setData(e.target.value)} />
                      ) : t}</td>
                    ))}
                    <td>
                      {editando === chaveDa(l) ? (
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
                          {campos.some((c) => !l.campos || l.campos.includes(c.chave)) && (
                            <button
                              type="button"
                              className="link-botao"
                              aria-label={`Editar os campos de ${l.rotulo}`}
                              onClick={() => {
                                exclusao.fechar();
                                setEditando(null);
                                setValores(Object.fromEntries(campos.map((c) => [c.chave, l.textos[c.coluna] ?? ""])));
                                setAbertaLinha(chaveDa(l));
                              }}
                            >
                              Editar
                            </button>
                          )}
                          <button
                            type="button"
                            className="link-botao"
                            aria-label={`Mudar a data da análise de ${l.rotulo}`}
                            onClick={() => {
                              exclusao.fechar();
                              setData(l.data ?? "");
                              setEditando(chaveDa(l));
                            }}
                          >
                            Mudar data
                          </button>
                          <BotaoDaLinha oQue={l.rotulo} aoClicar={() => { setEditando(null); exclusao.abrir(chaveDa(l)); }} />
                        </span>
                      )}
                    </td>
                  </tr>
                  {abertaLinha === chaveDa(l) && (
                    <tr>
                      <td colSpan={lista.colunas.length + 1}>
                        <form
                          className="campos-da-linha"
                          aria-label={`Editar os campos de ${l.rotulo}`}
                          onSubmit={(e) => {
                            e.preventDefault();
                            void salvarCampos(l, campos);
                          }}
                        >
                          {campos.filter((c) => !l.campos || l.campos.includes(c.chave)).map((c) => (
                            <label className="campo" key={c.chave}>
                              {c.rotulo}
                              <input
                                value={valores[c.chave] ?? ""}
                                maxLength={c.tipo === "resultado" ? 12 : 10}
                                placeholder={c.tipo === "resultado" ? "vazio, <10, 210 ou >300" : undefined}
                                onChange={(e) => setValores((v) => ({ ...v, [c.chave]: e.target.value }))}
                              />
                            </label>
                          ))}
                          <span className="acoes-linha">
                            <button type="submit" className="acao-laudo acao-principal" disabled={gravando}>
                              Salvar linha
                            </button>
                            <button type="button" className="acao-laudo" disabled={gravando} onClick={() => setAbertaLinha(null)}>
                              Cancelar
                            </button>
                          </span>
                        </form>
                      </td>
                    </tr>
                  )}
                  {exclusao.aberta(chaveDa(l)) && (
                    <LinhaDeConfirmacao
                      colunas={lista.colunas.length + 1}
                      tipo={tipoDa(l)}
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
