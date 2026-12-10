import { Fragment, useEffect, useState, type ChangeEvent } from "react";

import { BotaoDaLinha, LinhaDeConfirmacao, useExclusaoEmLinha } from "../../componentes/BotaoExcluir";
import { enviarArquivo, lerJson } from "../../api";
import { useSessao } from "../../sessao";
import { Busca, useLista } from "./comum";
import FiltrosDeDesvio, { consultaDosFiltros, haFiltro, SEM_FILTROS, type Filtros } from "./FiltrosDeDesvio";
import ImportarDesvios from "./ImportarDesvios";
import { formatarData } from "../../datas";

/**
 * Histórico de desvios importado da planilha do laboratório (migration 126, P22) e o modelo do laudo "Desvio em análise" (P21).
 * Todo texto vem da API e entra pelo React (nunca innerHTML). O laudo de cada linha abre o PDF numa aba nova.
 */
interface Item {
  id: number;
  fonte: string;
  data_ocorrencia: string;
  navio: string | null;
  viagem: string | null;
  load: string | null;
  tanque_terra: string | null;
  produto: string | null;
  fabrica: string | null;
  tanque_navio: string | null;
  tanque_armazenado: string | null;
  destino: string | null;
  item: string | null;
  informado: boolean | null;
  ocorrencia: string;
  acao_corretiva: string | null;
  situacao: string | null;
  origem_tipo?: "drop" | "tanque" | null; // desvio concluído no app: dá para excluir (vai para a Lixeira)
  origem_id?: number | null;
}
interface Dados {
  total: number;
  mostrando: number;
  itens: Item[];
}
interface Modelo {
  modelo_enviado: boolean;
  modelo_enviado_em: string | null;
  pode_enviar_modelo: boolean;
}

const BASE = "/paginas/desvios-historico";
const dia = (iso: string) => formatarData(iso);
const juntar = (...partes: (string | null)[]) => partes.filter(Boolean).join(" · ");

/** O PDF do laudo de um desvio (tanque ou histórico): abre numa aba nova, no modelo da empresa. */
export function LinkDoLaudo({ tipo, id, nome }: { tipo: "tanque" | "historico"; id: number; nome: string }) {
  return (
    <a className="botao botao-simples botao-largura" title="Abre o laudo em PDF numa aba nova" href={`${BASE}/laudo/${tipo}/${id}`} target="_blank" rel="noreferrer" aria-label={`Laudo do desvio ${nome}`}>
      Laudo
    </a>
  );
}

export default function HistoricoDeDesvios() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useState("");
  const [filtros, setFiltros] = useState<Filtros>(SEM_FILTROS);
  const lista = useLista<Dados>(`${BASE}${consultaDosFiltros(filtros, ["navio", "de", "ate"])}`, busca);
  const exclusao = useExclusaoEmLinha(); // a pergunta abre numa linha inteira, sem espremer as colunas
  const d = lista.dados;
  return (
    <>
      {pode && <ImportarDesvios aoMudar={lista.recarregar} />}
      <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar no histórico de desvios" dica="Navio, produto, load ou ocorrência" />
      <FiltrosDeDesvio prefixo="hist" valores={filtros} aoMudar={setFiltros} campos={["navio", "de", "ate"]} />
      {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
      {!d && !lista.erro && <p className="carregando">Carregando...</p>}
      {d && d.total === 0 && (
        <p className="texto-secundario">{busca.trim() || haFiltro(filtros) ? "Nenhum desvio com essa busca ou esses filtros." : "Nenhum desvio importado ainda. Use Importar planilha para trazer o histórico."}</p>
      )}
      {d && d.total > 0 && (
        <div className="cartao">
          <h2>Histórico de desvios</h2>
          <p className="texto-secundario">
            {d.mostrando < d.total ? `Mostrando os ${d.mostrando} mais novos de ${d.total}. Use a busca para achar os outros.` : `${d.total} ${d.total === 1 ? "desvio" : "desvios"}.`}
          </p>
          <div className="tabela-rolagem">
            <table className="tabela-dados tabela-desvios">
              <thead>
                <tr>
                  <th className="celula-data">Data</th>
                  <th>Navio / local</th>
                  <th className="celula-data">Load</th>
                  <th className="celula-data">Tanque</th>
                  <th>Produto</th>
                  <th className="celula-data">Fábrica</th>
                  <th>Ocorrência</th>
                  <th>Ação corretiva</th>
                  <th className="celula-data">Situação</th>
                  {pode && <th className="celula-laudo">Laudo</th>}
                </tr>
              </thead>
              <tbody>
                {d.itens.map((i) => {
                  const podeExcluir = !!i.origem_tipo && i.origem_id != null;
                  const oQue = `o desvio de ${dia(i.data_ocorrencia)} (${i.navio ?? "sem local"})`;
                  return (
                    <Fragment key={i.id}>
                      <tr>
                        <td className="celula-data">{dia(i.data_ocorrencia)}</td>
                        <td>{juntar(i.navio, i.viagem) || "—"}</td>
                        <td className="celula-data">{i.load ?? "—"}</td>
                        <td className="celula-data">{juntar(i.tanque_terra, i.tanque_navio) || "—"}</td>
                        <td>{i.produto ?? "—"}</td>
                        <td className="celula-data">{i.fabrica ?? "—"}</td>
                        <td>{i.ocorrencia}</td>
                        <td>{i.acao_corretiva ?? "—"}</td>
                        <td className="celula-data">{i.situacao ?? "—"}</td>
                        {pode && (
                          <td className="celula-laudo">
                            <LinkDoLaudo tipo="historico" id={i.id} nome={`de ${dia(i.data_ocorrencia)}`} />
                            {podeExcluir && <BotaoDaLinha oQue={oQue} aoClicar={() => exclusao.abrir(i.id)} />}
                          </td>
                        )}
                      </tr>
                      {podeExcluir && exclusao.aberta(i.id) && (
                        <LinhaDeConfirmacao
                          colunas={pode ? 10 : 9}
                          tipo={i.origem_tipo === "drop" ? "desvios_drop" : "desvios_tanque"}
                          id={i.origem_id as number}
                          oQue={oQue}
                          aoExcluir={() => {
                            exclusao.fechar();
                            lista.recarregar();
                          }}
                          aoCancelar={exclusao.fechar}
                        />
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <ModeloDoLaudo />
    </>
  );
}

/** O modelo do laudo (o Word do laboratório salvo como PDF): só o Admin envia; sem ele o laudo sai numa folha de demonstração. */
export function ModeloDoLaudo() {
  const [modelo, setModelo] = useState<Modelo | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    lerJson<Modelo>(`${BASE}/laudo/modelo`).then(setModelo, () => setModelo(null));
  }, []);
  async function enviar(e: ChangeEvent<HTMLInputElement>) {
    const arquivo = e.target.files?.[0];
    e.target.value = "";
    if (!arquivo) return;
    setErro("");
    try {
      setModelo(await enviarArquivo<Modelo>(`${BASE}/laudo/modelo`, arquivo));
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível enviar o modelo.");
    }
  }
  if (!modelo) return null;
  return (
    <div className="modelo-laudo">
      <p className="texto-secundario">
        {modelo.modelo_enviado
          ? `Modelo do laudo de desvio enviado em ${modelo.modelo_enviado_em}.`
          : `Sem o modelo do laudo de desvio: ${modelo.pode_enviar_modelo ? "envie o PDF" : "peça ao administrador para enviar o PDF"}. O laudo sai numa folha de demonstração.`}
      </p>
      {modelo.pode_enviar_modelo && (
        <label className="botao botao-simples">
          {modelo.modelo_enviado ? "Trocar o modelo (PDF)" : "Enviar o modelo (PDF)"}
          <input type="file" accept="application/pdf" className="so-leitor" aria-label="Arquivo PDF do modelo do laudo de desvio" onChange={enviar} />
        </label>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
    </div>
  );
}
