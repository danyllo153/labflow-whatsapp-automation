import { CampoData, CampoHora } from "../../componentes/CampoData";
import { Suspense, lazy, useCallback, useEffect, useState, type FormEvent } from "react";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../../componentes/CabecalhoDaPagina";

import { enviarJson, lerJson } from "../../api";
import { ConfirmarExclusao } from "../../componentes/BotaoExcluir";
import LaudoEsterilizacao from "../LaudoEsterilizacao";
import { enterProximaLinha } from "../../atalhos";
import { agoraSP, classeDaSituacao, dm, hojeSP, mensagem } from "./comum";

// o Chart.js só é baixado quando a aba Gráfico abre (26/10)
const GraficoResultado = lazy(() => import("../dados/GraficoResultado"));

/**
 * Limpeza de superfícies (07 §5.1; APP-037): baias (CIP dos mangotes do recebimento) e linhas (CIP das linhas de
 * embarque). Uma coleta por ponto, com o dia da análise (plaqueamento), C.T. 48 h, B.L. 72 h e 120 h. Uma folha do
 * laudo para baias e outra para linhas.
 */

type Tipo = "Baia" | "Linha";

interface Coleta {
  id: number;
  tipo: Tipo;
  ponto: string;
  dia: string;
  hora: string;
  analisada_em: string;
  ct_48: string | null;
  bl_72: string | null;
  bl_120: string | null;
  observacao: string | null;
  quem: string;
  resultado_por: string | null;
  situacao: string;
}

export interface Superficies {
  tipo: Tipo;
  pode_coletar: boolean;
  pode_lancar: boolean;
  coletas: Coleta[];
}

const TEXTOS: Record<Tipo, { titulo: string; descricao: string; plural: string }> = {
  Baia: { titulo: "CIP baia", descricao: "CIP dos mangotes do recebimento.", plural: "baias" },
  Linha: { titulo: "CIP linha de embarque", descricao: "CIP das linhas de embarque.", plural: "linhas" },
};

const ROTULO = { ct_48: "C.T. 48h", bl_72: "B.L. 72h", bl_120: "B.L. 120h" } as const;

// para ler hoje: a situação da coleta diz "Atrasado: ..." ou "Vence hoje: ..." (rotas_aguas._situacao)
const PARA_LER = (situacao: string) => situacao.startsWith("Atrasado") || situacao.startsWith("Vence hoje");

/** A leitura das baias ou das linhas (CIP): só as coletas com resultado por lançar; aqui e na aba Leituras (27/10). */
export function LeituraDasSuperficies({ tipo }: { tipo: Tipo }) {
  const [dados, setDados] = useState<Superficies | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  const recarregar = useCallback(() => {
    lerJson<Superficies>(`/aguas/superficies?tipo=${tipo}`).then(setDados, (e) => setErro(mensagem(e, "Não foi possível carregar as coletas.")));
  }, [tipo]);
  useEffect(recarregar, [recarregar]);
  const pendentes = (dados?.coletas ?? []).filter((c) => PARA_LER(c.situacao));
  const t = TEXTOS[tipo];
  if (erro) return <p className="mensagem-erro">{erro}</p>;
  if (!dados) return <p className="carregando">Carregando...</p>;
  return (
    <div className="cartao" aria-label={`Leituras de ${t.plural}`}>
      <h2>
        {t.titulo}: resultados por lançar <span className="contador">{pendentes.length}</span>
      </h2>
      {pendentes.length === 0 ? (
        <p className="texto-secundario">Nenhuma leitura pendente.</p>
      ) : (
        <div className="tabela-rolagem">
          <table className="tabela">
            <thead>
              <tr>
                <th scope="col">Coleta</th>
                <th scope="col">Ponto</th>
                <th scope="col">Análise</th>
                <th scope="col">C.T. 48h</th>
                <th scope="col">B.L. 72h</th>
                <th scope="col">B.L. 120h</th>
                <th scope="col">Situação</th>
                {dados.pode_lancar && <th scope="col">Ações</th>}
              </tr>
            </thead>
            <tbody>
              {pendentes.map((c) => (
                <LinhaDaColeta key={`${c.id}-${versao}`} coleta={c} pode={dados.pode_lancar} lancar aoMudar={(d) => (setDados(d), setVersao((v) => v + 1))} aoExcluir={recarregar} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function SuperficiesPagina({ tipo }: { tipo: Tipo }) {
  const [dados, setDados] = useState<Superficies | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<Superficies>(`/aguas/superficies?tipo=${tipo}`));
      setErro("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar as coletas."));
    }
  }, [tipo]);

  useEffect(() => {
    setDados(null);
    void carregar();
  }, [carregar]);

  function mudou(novo: Superficies) {
    setDados(novo);
    setVersao((v) => v + 1);
  }

  const t = TEXTOS[tipo];
  const abas = [{ aba: "principal", rotulo: "Coletas" }, { aba: "grafico", rotulo: "Gráfico" }, ...(dados?.pode_lancar ? [{ aba: "laudo", rotulo: "Laudo" }] : [])];
  const [aba, irPara] = useAba(abas);
  return (
    <section>
      <CabecalhoDaPagina
        icone={tipo === "Baia" ? "baias" : "linhas"}
        cor={tipo === "Baia" ? "baias" : "linhas"}
        titulo={t.titulo}
        descricao={
          <>
            {t.descricao} C.T. em 48 h, B.L. em 72 h e 120 h, contadas do dia da análise.
          </>
        }
      />
      <AbasDaPagina titulo={t.titulo} abas={abas} aba={aba} irPara={irPara} />
      {aba === "principal" && (
        <>
          {erro && (
            <div className="cartao" role="alert">
              <p className="mensagem-erro">{erro}</p>
            </div>
          )}
          {!dados && !erro && <p className="carregando">Carregando...</p>}
          {dados?.pode_coletar && <NovaColeta tipo={tipo} aoGravar={mudou} />}
          {dados && (
            <div className="cartao" aria-label={`Coletas de ${t.plural}`}>
              <h2>
                Coletas dos últimos 30 dias <span className="contador">{dados.coletas.length}</span>
              </h2>
              {dados.coletas.length === 0 ? (
                <p className="texto-secundario">Nenhuma coleta registrada.</p>
              ) : (
                <div className="tabela-rolagem">
                  <table className="tabela">
                    <thead>
                      <tr>
                        <th scope="col">Coleta</th>
                        <th scope="col">Ponto</th>
                        <th scope="col">Análise</th>
                        <th scope="col">C.T. 48h</th>
                        <th scope="col">B.L. 72h</th>
                        <th scope="col">B.L. 120h</th>
                        <th scope="col">Situação</th>
                        {dados.pode_lancar && <th scope="col">Ações</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {dados.coletas.map((c) => (
                        <LinhaDaColeta key={`${c.id}-${versao}`} coleta={c} pode={dados.pode_lancar} aoMudar={mudou} aoExcluir={() => void carregar()} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </>
      )}
      {aba === "grafico" && (
        <Suspense fallback={<p className="carregando">Montando o gráfico...</p>}>
          <GraficoResultado api={tipo === "Baia" ? "/paginas/baias" : "/paginas/linhas"} consulta="" rotuloData="coleta" />
        </Suspense>
      )}
      {aba === "laudo" && dados?.pode_lancar && (
        <LaudoEsterilizacao
          versao={versao}
          config={{
            base: `/laudos/superficies-${tipo}`,
            titulo: `Laudo de limpeza de superfícies · ${t.plural}`,
            rotulo: `Laudo de limpeza de superfícies ${t.plural}`,
            explicacao: "Uma coleta por linha, 31 por folha. O responsável assina à mão, na folha impressa.",
            unidade: "coletas",
          }}
        />
      )}
    </section>
  );
}

/** Pontos que existem (P26): linhas de embarque 1 a 9, baias do recebimento 6 a 14. */
const PONTOS: Record<Tipo, number[]> = {
  Baia: Array.from({ length: 9 }, (_, i) => i + 6),
  Linha: Array.from({ length: 9 }, (_, i) => i + 1),
};

function NovaColeta({ tipo, aoGravar }: { tipo: Tipo; aoGravar: (d: Superficies) => void }) {
  const [pontos, setPontos] = useState<number[]>([]);
  const [dia, setDia] = useState(hojeSP());
  const [hora, setHora] = useState(agoraSP());
  const [analise, setAnalise] = useState(hojeSP());
  const [observacao, setObservacao] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function gravar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    try {
      const lista = pontos.map(String);
      aoGravar(await enviarJson<Superficies>("/aguas/superficies", { tipo, pontos: lista, dia, hora, analisada_em: analise, observacao }));
      setPontos([]);
      setObservacao("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível registrar."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao" onSubmit={gravar} aria-label={`Nova coleta de ${TEXTOS[tipo].plural}`}>
      <h2>Nova coleta</h2>
      <div className="campo" role="group" aria-label={tipo === "Baia" ? "Baias (uma ou mais)" : "Linhas (uma ou mais)"}>
        {tipo === "Baia" ? "Baias (uma ou mais)" : "Linhas (uma ou mais)"}
        <div className="botoes-pontos">
          {PONTOS[tipo].map((n) => (
            <button
              key={n}
              type="button"
              className="botao botao-secundario botao-tipo"
              aria-pressed={pontos.includes(n)}
              aria-label={`${tipo} ${n}`}
              onClick={() => setPontos((atual) => (atual.includes(n) ? atual.filter((x) => x !== n) : [...atual, n].sort((a, b) => a - b)))}
            >
              {n}
            </button>
          ))}
        </div>
      </div>
      <div className="linha-formulario">
        <label className="campo campo-hora">
          Data da coleta
          <CampoData
            max={hojeSP()}
            value={dia}
            onChange={(e) => {
              setDia(e.target.value);
              setAnalise(e.target.value);
            }}
          />
        </label>
        <label className="campo campo-hora">
          Hora
          <CampoHora value={hora} onChange={(e) => setHora(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Dia da análise
          <CampoData min={dia} value={analise} onChange={(e) => setAnalise(e.target.value)} />
        </label>
      </div>
      <label className="campo">
        Observação (opcional)
        <input maxLength={60} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
      </label>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <button type="submit" className="botao botao-principal" disabled={enviando || pontos.length === 0}>
        Salvar
      </button>
    </form>
  );
}

/** `lancar`: digitar o resultado na linha, só na página Leituras (27/10); na página das baias e linhas, só a coleta. */
function LinhaDaColeta({ coleta: c, pode, lancar = false, aoMudar, aoExcluir }: { coleta: Coleta; pode: boolean; lancar?: boolean; aoMudar: (d: Superficies) => void; aoExcluir: () => void }) {
  const [valores, setValores] = useState({ ct_48: c.ct_48 ?? "", bl_72: c.bl_72 ?? "", bl_120: c.bl_120 ?? "" });
  const [modo, setModo] = useState<"editar" | "excluir" | null>(null);
  const [ponto, setPonto] = useState(c.ponto);
  const [dia, setDia] = useState(c.dia);
  const [hora, setHora] = useState(c.hora);
  const [analise, setAnalise] = useState(c.analisada_em);
  const [observacao, setObservacao] = useState(c.observacao ?? "");
  const [erro, setErro] = useState("");
  const mudou = valores.ct_48 !== (c.ct_48 ?? "") || valores.bl_72 !== (c.bl_72 ?? "") || valores.bl_120 !== (c.bl_120 ?? "");

  async function salvarResultados() {
    setErro("");
    try {
      aoMudar(await enviarJson<Superficies>(`/aguas/superficies/${c.id}/resultados`, valores, "PUT"));
    } catch (e) {
      setErro(mensagem(e, "Não foi possível salvar."));
    }
  }

  async function salvarColeta() {
    setErro("");
    try {
      aoMudar(await enviarJson<Superficies>(`/aguas/superficies/${c.id}`, { ponto, dia, hora, analisada_em: analise, observacao }, "PUT"));
      setModo(null);
    } catch (e) {
      setErro(mensagem(e, "Não foi possível corrigir."));
    }
  }

  const nome = `${c.tipo} ${c.ponto}`;
  return (
    <>
      <tr>
        <td>
          {dm(c.dia)} {c.hora}
        </td>
        <td>{nome}</td>
        <td>{dm(c.analisada_em)}</td>
        {(["ct_48", "bl_72", "bl_120"] as const).map((campo) => (
          <td key={campo}>
            {pode && lancar ? (
              <input
                className="entrada-celula"
                data-col={campo}
                onKeyDown={(e) => enterProximaLinha(e)}
                maxLength={10}
                aria-label={`${ROTULO[campo]} da ${nome} de ${dm(c.dia)}`}
                value={valores[campo]}
                onChange={(e) => setValores({ ...valores, [campo]: e.target.value })}
              />
            ) : (
              (c[campo] ?? "…")
            )}
          </td>
        ))}
        <td>
          <span className={classeDaSituacao(c.situacao)}>{c.situacao}</span>
          {pode && lancar && mudou && (
            <button type="button" className="link-botao" aria-label={`Salvar ${nome} de ${dm(c.dia)}`} onClick={() => void salvarResultados()}>
              Salvar
            </button>
          )}
          {erro && !modo && (
            <span className="mensagem-erro" role="alert">
              {erro}
            </span>
          )}
        </td>
        {pode && (
          <td className="acoes-celula">
            <button type="button" className="link-botao" aria-label={`Editar a coleta da ${nome} de ${dm(c.dia)}`} onClick={() => setModo("editar")}>
              Editar
            </button>
            <button type="button" className="link-botao" aria-label={`Excluir a coleta da ${nome} de ${dm(c.dia)}`} onClick={() => setModo("excluir")}>
              Excluir
            </button>
          </td>
        )}
      </tr>
      {modo && (
        <tr>
          <td colSpan={pode ? 8 : 7}>
            <div className="corrigir-horario" role="group" aria-label={modo === "editar" ? `Editar a coleta da ${nome}` : `Excluir a coleta da ${nome}`}>
              {modo === "editar" ? (
                <div className="linha-formulario">
                  <label className="campo campo-hora">
                    {c.tipo}
                    <select value={String(Number(ponto))} onChange={(e) => setPonto(e.target.value)}>
                      {PONTOS[c.tipo as Tipo].map((n) => (
                        <option key={n} value={n}>
                          {n}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="campo campo-hora">
                    Data da coleta
                    <CampoData max={hojeSP()} value={dia} onChange={(e) => setDia(e.target.value)} />
                  </label>
                  <label className="campo campo-hora">
                    Hora
                    <CampoHora value={hora} onChange={(e) => setHora(e.target.value)} />
                  </label>
                  <label className="campo campo-hora">
                    Dia da análise
                    <CampoData min={dia} value={analise} onChange={(e) => setAnalise(e.target.value)} />
                  </label>
                  <label className="campo">
                    Observação
                    <input maxLength={60} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
                  </label>
                </div>
              ) : (
                <ConfirmarExclusao tipo="coletas_superficie" id={c.id} oQue={`a coleta da ${nome}`} aoExcluir={aoExcluir} aoCancelar={() => setModo(null)} />
              )}
              {erro && (
                <p className="mensagem-erro" role="alert">
                  {erro}
                </p>
              )}
              {modo === "editar" && (
                <div className="botoes-lado">
                  <button type="button" className="botao botao-principal" onClick={() => void salvarColeta()}>
                    Salvar
                  </button>
                  <button type="button" className="botao botao-simples" onClick={() => setModo(null)}>
                    Cancelar
                  </button>
                </div>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
