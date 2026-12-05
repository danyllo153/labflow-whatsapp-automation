import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { loadDoEndereco } from "../../atalhos";
import { enviarJson } from "../../api";
import { CampoData } from "../../componentes/CampoData";
import { usePessoasAtivas } from "../../componentes/QuemFez";
import { useSessao } from "../../sessao";
import { CaixaDeConfirmar, mensagem, Recados, useLista } from "./comum";
import FiltrosDeDesvio, { consultaDosFiltros, haFiltro, SEM_FILTROS, type Filtros } from "./FiltrosDeDesvio";
import { ModeloDoLaudo } from "./HistoricoDeDesvios";
import { formatarData } from "../../datas";

/**
 * Aba "Desvio em análise" de Desvios (migration 139): o analista digita o desvio que antes era escrito à mão numa folha, guarda como
 * rascunho ("em análise"), volta a editar e finaliza (pede a confirmação; exige Conclusão e Fim). Finalizado, o desvio vai para a aba
 * Laudo (PDF no layout da folha) e para o Histórico. Todo texto entra pelo React (nunca innerHTML).
 */
export interface DesvioDaFolha {
  id: number;
  local_ocorrencia: string;
  load_batch: string;
  lote: string;
  fabrica: string;
  tq_tmg: string;
  tq_navio: string;
  analista_id: number;
  analista: string;
  analises: string;
  inicio: string | null;
  fim: string | null;
  ocorrencia: string;
  planejamento: string;
  conclusao: string;
  situacao: string;
  criado_em: string;
  atualizado_em: string;
  finalizado_em: string | null;
}
export interface ListaDeDesvios {
  em_analise: DesvioDaFolha[];
  finalizados: DesvioDaFolha[];
  total_finalizados: number;
}

export const BASE_ANALISE = "/paginas/desvios-analise";

interface Folha {
  local_ocorrencia: string;
  load_batch: string;
  lote: string;
  fabrica: string;
  tq_tmg: string;
  tq_navio: string;
  analista_id: number | null;
  analises: string;
  inicio: string;
  fim: string;
  ocorrencia: string;
  planejamento: string;
  conclusao: string;
}

const VAZIA: Folha = {
  local_ocorrencia: "", load_batch: "", lote: "", fabrica: "", tq_tmg: "", tq_navio: "", analista_id: null, analises: "",
  inicio: "", fim: "", ocorrencia: "", planejamento: "", conclusao: "",
};

export const diaBr = (iso: string | null) => formatarData(iso);

const daLista = (d: DesvioDaFolha): Folha => ({
  local_ocorrencia: d.local_ocorrencia, load_batch: d.load_batch, lote: d.lote, fabrica: d.fabrica, tq_tmg: d.tq_tmg, tq_navio: d.tq_navio,
  analista_id: d.analista_id, analises: d.analises, inicio: d.inicio ?? "", fim: d.fim ?? "", ocorrencia: d.ocorrencia,
  planejamento: d.planejamento, conclusao: d.conclusao,
});

const paraEnviar = (f: Folha) => ({ ...f, inicio: f.inicio || null, fim: f.fim || null });
const resumo = (d: DesvioDaFolha) => [d.local_ocorrencia, d.load_batch && `Load ${d.load_batch}`, d.lote && `Lote ${d.lote}`].filter(Boolean).join(" · ") || "Sem local informado";

export default function DesvioEmAnalise() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("ver_paginas");
  const lista = useLista<ListaDeDesvios>(BASE_ANALISE);
  const { pessoas, eu } = usePessoasAtivas();
  // S1: "?load=" preenche o Load / Batch de um desvio novo (só preenche: nada é salvo sozinho)
  const [params] = useSearchParams();
  const loadDaUrl = loadDoEndereco(params, 30);
  const [folha, setFolha] = useState<Folha>(() => (loadDaUrl ? { ...VAZIA, load_batch: loadDaUrl } : VAZIA));
  const [editando, setEditando] = useState<number | null>(null);
  const [confirmando, setConfirmando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState("");

  // o analista já vem com quem está logado (dá para trocar)
  useEffect(() => {
    if (eu !== undefined) setFolha((f) => (f.analista_id === null ? { ...f, analista_id: eu } : f));
  }, [eu]);

  const campo = <K extends keyof Folha>(k: K, v: Folha[K]) => {
    setFolha((f) => ({ ...f, [k]: v }));
    setFeito("");
  };
  const novo = () => {
    setFolha({ ...VAZIA, analista_id: eu ?? null });
    setEditando(null);
    setConfirmando(false);
    setErro("");
  };

  async function guardar(): Promise<number> {
    const d =
      editando === null
        ? await enviarJson<DesvioDaFolha>(BASE_ANALISE, paraEnviar(folha))
        : await enviarJson<DesvioDaFolha>(`${BASE_ANALISE}/${editando}`, paraEnviar(folha), "PUT");
    return d.id;
  }

  async function salvarRascunho() {
    setEnviando(true);
    setErro("");
    try {
      const id = await guardar();
      setEditando(id);
      setFeito("Rascunho salvo. O desvio continua em análise.");
      lista.recarregar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível salvar."));
    } finally {
      setEnviando(false);
    }
  }

  function pedirFinalizar() {
    setFeito("");
    if (!folha.conclusao.trim() || !folha.fim) {
      setErro("Para finalizar, preencha a Conclusão e o Fim (prazo final da análise).");
      return;
    }
    setErro("");
    setConfirmando(true);
  }

  async function finalizar() {
    setEnviando(true);
    setErro("");
    try {
      let id = editando;
      if (id === null) {
        id = await guardar();
        setEditando(id);
      }
      await enviarJson<DesvioDaFolha>(`${BASE_ANALISE}/${id}/finalizar`, paraEnviar(folha));
      setFeito("Desvio finalizado: o laudo está na aba Laudo e o desvio entrou no Histórico.");
      setFolha({ ...VAZIA, analista_id: eu ?? null });
      setEditando(null);
      setConfirmando(false);
      lista.recarregar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível finalizar."));
      setConfirmando(false);
    } finally {
      setEnviando(false);
    }
  }

  const d = lista.dados;
  return (
    <>
      {pode ? (
        <form className="cartao form-desvio" aria-label="Desvio em análise"
          onSubmit={(e) => {
            // S12: Enter num campo guarda o rascunho (uma vez só: o botão fica desligado enquanto envia)
            e.preventDefault();
            if (!enviando) void salvarRascunho();
          }}
        >
          <h2>{editando === null ? "Novo desvio em análise" : `Editando o desvio nº ${editando}`}</h2>
          <p className="texto-secundario">Os campos na ordem da folha. Salve como rascunho e volte quando quiser; finalize quando tiver a Conclusão.</p>
          <div className="grade-desvio">
            <div className="campo">
              <label htmlFor="desvio-local">Local da ocorrência</label>
              <input id="desvio-local" type="text" maxLength={60} value={folha.local_ocorrencia} onChange={(e) => campo("local_ocorrencia", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-load">Load / Batch</label>
              <input id="desvio-load" type="text" maxLength={30} value={folha.load_batch} onChange={(e) => campo("load_batch", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-lote">Lote</label>
              <input id="desvio-lote" type="text" maxLength={20} value={folha.lote} onChange={(e) => campo("lote", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-fabrica">Fábrica</label>
              <input id="desvio-fabrica" type="text" maxLength={40} value={folha.fabrica} onChange={(e) => campo("fabrica", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-tmg">TQ TMG</label>
              <input id="desvio-tmg" type="text" maxLength={40} value={folha.tq_tmg} onChange={(e) => campo("tq_tmg", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-navio">TQ Navio</label>
              <input id="desvio-navio" type="text" maxLength={60} value={folha.tq_navio} onChange={(e) => campo("tq_navio", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-analista">Analista</label>
              <select id="desvio-analista" value={folha.analista_id ?? eu ?? ""} onChange={(e) => campo("analista_id", Number(e.target.value))}>
                {pessoas.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.nome}
                  </option>
                ))}
              </select>
            </div>
            <div className="campo">
              <label htmlFor="desvio-analises">Análises</label>
              <input id="desvio-analises" type="text" maxLength={200} value={folha.analises} onChange={(e) => campo("analises", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-inicio">Início (início da análise)</label>
              <CampoData id="desvio-inicio" value={folha.inicio} onChange={(e) => campo("inicio", e.target.value)} />
            </div>
            <div className="campo">
              <label htmlFor="desvio-fim">Fim (prazo final da análise)</label>
              <CampoData id="desvio-fim" value={folha.fim} min={folha.inicio || undefined} onChange={(e) => campo("fim", e.target.value)} />
            </div>
            <div className="campo campo-cheio">
              <label htmlFor="desvio-ocorrencia">Ocorrência (resumo)</label>
              <textarea id="desvio-ocorrencia" rows={5} maxLength={4000} value={folha.ocorrencia} onChange={(e) => campo("ocorrencia", e.target.value)} />
            </div>
            <div className="campo campo-cheio">
              <label htmlFor="desvio-planejamento">Planejamento (o que será feito)</label>
              <textarea id="desvio-planejamento" rows={7} maxLength={4000} value={folha.planejamento} onChange={(e) => campo("planejamento", e.target.value)} />
            </div>
            <div className="campo campo-cheio">
              <label htmlFor="desvio-conclusao">Conclusão</label>
              <textarea id="desvio-conclusao" rows={5} maxLength={4000} value={folha.conclusao} onChange={(e) => campo("conclusao", e.target.value)} />
            </div>
          </div>
          <div className="botoes-lado">
            <button type="submit" className="botao botao-simples" disabled={enviando}>
              Salvar rascunho
            </button>
            <button type="button" className="botao botao-principal" disabled={enviando} onClick={pedirFinalizar}>
              Finalizar
            </button>
            {(editando !== null || folha !== VAZIA) && (
              <button type="button" className="botao botao-simples" disabled={enviando} onClick={novo}>
                {editando === null ? "Limpar" : "Novo desvio"}
              </button>
            )}
          </div>
          {confirmando && (
            <CaixaDeConfirmar
              titulo="Finalizar o desvio"
              texto="Finalizar o desvio em análise: ele vira laudo (aba Laudo) e entra no Histórico de desvios. Depois de finalizado, não se edita mais."
              rotulo="Finalizar"
              enviando={enviando}
              aoConfirmar={() => void finalizar()}
              aoVoltar={() => setConfirmando(false)}
            />
          )}
          <Recados erro={erro} feito={feito} />
        </form>
      ) : (
        <p className="texto-secundario">Entre no app para criar ou editar um desvio em análise.</p>
      )}
      {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
      {!d && !lista.erro && <p className="carregando">Carregando...</p>}
      {d && (
        <div className="cartao">
          <h2>Desvios em análise</h2>
          {d.em_analise.length === 0 ? (
            <p className="texto-secundario">Nenhum desvio em análise.</p>
          ) : (
            <ul className="lista-marcavel lista-desvios">
              {d.em_analise.map((x) => (
                <li key={x.id}>
                  <span>
                    <strong>{resumo(x)}</strong>
                    <span className="texto-secundario">
                      {" "}
                      · {x.analista || "sem analista"}
                      {x.inicio ? ` · início ${diaBr(x.inicio)}` : ""}
                      {x.fim ? ` · prazo ${diaBr(x.fim)}` : ""} · salvo {x.atualizado_em}
                    </span>
                  </span>
                  {pode && (
                    <button
                      type="button"
                      className="botao botao-simples"
                      aria-label={`Editar o desvio ${resumo(x)}`}
                      onClick={() => {
                        setFolha(daLista(x));
                        setEditando(x.id);
                        setConfirmando(false);
                        setErro("");
                        setFeito("");
                      }}
                    >
                      Editar
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </>
  );
}

/** Aba Laudo de Desvios: os desvios em análise já finalizados, cada um com o PDF no layout da folha (sobre o modelo enviado pelo laboratório). */
export function LaudosDeDesvioEmAnalise() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("ver_paginas");
  const [filtros, setFiltros] = useState<Filtros>(SEM_FILTROS);
  const lista = useLista<ListaDeDesvios>(`${BASE_ANALISE}${consultaDosFiltros(filtros, ["navio", "analise", "recebimento", "de", "ate"])}`);
  const d = lista.dados;
  return (
    <>
      <div className="cartao">
        <h2>Laudo do Desvio em análise</h2>
        <p className="texto-secundario">
          Um laudo por desvio finalizado, no layout da folha: título DESVIO EM ANÁLISE, os campos na ordem da folha e as caixas de Ocorrência, Planejamento e
          Conclusão. O cabeçalho vem do modelo em PDF enviado pelo laboratório.
        </p>
        <FiltrosDeDesvio prefixo="laudo" valores={filtros} aoMudar={setFiltros} />
        {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
        {!d && !lista.erro && <p className="carregando">Carregando...</p>}
        {d && d.finalizados.length === 0 && (
          <p className="texto-secundario">{haFiltro(filtros) ? "Nenhum laudo com esses filtros." : "Nenhum desvio finalizado ainda."}</p>
        )}
        {d && d.finalizados.length > 0 && (
          <div className="tabela-rolagem">
            <table className="tabela-dados tabela-desvios">
              <thead>
                <tr>
                  <th>Finalizado em</th>
                  <th>Local</th>
                  <th className="celula-data">Load / Lote</th>
                  <th>Analista</th>
                  <th className="celula-data">Início</th>
                  <th className="celula-data">Fim</th>
                  <th>Conclusão</th>
                  {pode && <th className="celula-laudo">PDF</th>}
                </tr>
              </thead>
              <tbody>
                {d.finalizados.map((x) => (
                  <tr key={x.id}>
                    <td className="celula-data">{x.finalizado_em ?? "—"}</td>
                    <td>{x.local_ocorrencia || "—"}</td>
                    <td className="celula-data">{[x.load_batch, x.lote].filter(Boolean).join(" / ") || "—"}</td>
                    <td>{x.analista || "—"}</td>
                    <td className="celula-data">{diaBr(x.inicio)}</td>
                    <td className="celula-data">{diaBr(x.fim)}</td>
                    <td>{x.conclusao}</td>
                    {pode && (
                      <td className="celula-laudo">
                        <a className="botao botao-simples" href={`${BASE_ANALISE}/${x.id}/pdf`} target="_blank" rel="noreferrer" aria-label={`Laudo do desvio ${resumo(x)}`}>
                          Laudo
                        </a>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <ModeloDoLaudo />
    </>
  );
}
