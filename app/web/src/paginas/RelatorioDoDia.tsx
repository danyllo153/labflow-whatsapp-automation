import { useCallback, useEffect, useState, type ReactNode } from "react";

import { BotaoImprimir, CabecalhoDaPagina } from "../componentes/CabecalhoDaPagina";
import { lerJson } from "../api";
import GerarEmailDoRelatorio from "../componentes/GerarEmailDoRelatorio";
import IconeOk from "../componentes/IconeOk";
import BlocosDePendencias, { type Pendencia } from "../componentes/BlocosDePendencias";
import SeletorDeDias, { dm } from "../componentes/SeletorDeDias";
import { tipoDa } from "../componentes/TabelaDePendencias";
import { useSessao } from "../sessao";
import { hojeEmSaoPaulo, Numeros, PreviaDaGravacao, SoQuemGrava, useGravacao } from "./analises/comum";

/**
 * Leituras do dia (relatório do dia): o mesmo "relatório do dia" do bot (docs/comandos.md, seção 15), nos quatro blocos
 * (FCOJ Recebimento e Embarque, NFC Tank farm e Navio), de hoje ou de um dos 7 dias anteriores. "Só o lido" é o
 * "relatório do dia completo", com ok / não ok em cada linha. O texto sai igual ao do WhatsApp (Copiar e WhatsApp).
 * Embaixo, o que falta ler (atrasados e hoje) e o Finalizar o dia.
 */

interface Entrada {
  texto: string;
  alarme: boolean;
}

interface Linha {
  rotulo: string;
  entradas: Entrada[];
  lidos: number;
  total: number;
  situacao: string | null;
  lido_por?: string[]; // P06: quem leu, à direita da linha
}

interface Bloco {
  titulo: string;
  secoes: { titulo: string; linhas: Linha[] }[];
  alertas: string[];
  lidos: number;
  total: number;
}

export interface Relatorio {
  dia: string;
  hoje: string;
  completo: boolean;
  blocos: Bloco[];
  lidos: number;
  total: number;
  alertas: number;
  finalizado_por: string | null;
  finalizado_as: string | null;
  texto: string;
}

interface Pendencias {
  itens: Pendencia[];
  vence_hoje: number;
  atrasados: number;
}

interface Desvios {
  dia_finalizado: boolean;
}

/** "42 ✅, 43 🚨 (30, 12, 8)" na tela sem emoji: ✅ vira a marca de lido e 🚨 a de fora do limite. */
function ComMarcas({ texto }: { texto: string }) {
  const partes: ReactNode[] = [];
  texto.split(/(✅|🚨)/u).forEach((p, i) => {
    if (p === "✅")
      partes.push(
        <span key={i} className="marca-icone" title="lido" aria-label="lido" role="img">
          <IconeOk ok tamanho={16} />
        </span>,
      );
    else if (p === "🚨")
      partes.push(
        <span key={i} className="marca-icone" title="fora do limite" aria-label="fora do limite" role="img">
          <IconeOk ok={false} tamanho={16} />
        </span>,
      );
    else if (p) partes.push(p);
  });
  return <>{partes}</>;
}

/** A cor de cada bloco, a mesma da família nas Análises (visual-novo.css, --fam-*). */
const COR_DO_BLOCO: Record<string, string> = {
  "FCOJ — Recebimento": "fcoj",
  "FCOJ — Embarque": "embarque",
  "NFC — Tank farm": "nfc",
  "NFC — Navio": "agua",
};

const semEmoji = (t: string) => t.replace(/^(🚨|⚠️)\s*/u, "");

/** O que falta LER no dia (30/11): só a placa já plaqueada cuja leitura sai hoje (hoje do servidor, em São Paulo) ou que já
 * devia ter saído. Fica de fora o que é para ANALISAR (por fazer) e o que sai depois de hoje. */
export function faltaLer(itens: Pendencia[], hoje: string): Pendencia[] {
  return itens.filter((i) => tipoDa(i) === "ler" && !!i.prevista && i.prevista <= hoje);
}

export default function RelatorioDoDia({ embutido = false }: { embutido?: boolean }) {
  const { pessoa, lite } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [dia, setDia] = useState<string | null>(null);
  const [completo, setCompleto] = useState(false);
  const [rel, setRel] = useState<Relatorio | null>(null);
  const [pend, setPend] = useState<Pendencias | null>(null);
  const [finalizado, setFinalizado] = useState(false);
  const [copiado, setCopiado] = useState(false);
  const [erro, setErro] = useState("");

  const carregar = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (dia) params.set("dia", dia);
      if (completo) params.set("completo", "true");
      const q = params.toString();
      const [r, p, d] = await Promise.all([
        lerJson<Relatorio>(`/relatorio-do-dia${q ? `?${q}` : ""}`),
        lerJson<Pendencias>("/pendencias-hoje"),
        lerJson<Desvios>("/analises/desvios"),
      ]);
      setRel(r);
      setPend(p);
      setFinalizado(d.dia_finalizado);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as leituras do dia.");
    }
  }, [dia, completo]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  const copiar = () => {
    if (!rel) return;
    void navigator.clipboard?.writeText(rel.texto).then(() => {
      setCopiado(true);
      setTimeout(() => setCopiado(false), 2500);
    });
  };

  const ehHoje = !rel || rel.dia === rel.hoje;
  const aLer = pend ? faltaLer(pend.itens, rel?.hoje ?? hojeEmSaoPaulo()) : [];
  const atrasadosAler = aLer.filter((i) => i.situacao === "Atrasado").length;

  return (
    <section className="relatorio-do-dia">
      {!embutido && (
        <CabecalhoDaPagina
          icone="leituras"
          cor="geral"
          voltar={false}
          titulo="Leituras do dia"
          descricao={`O relatório do dia${lite ? "" : ", igual ao do bot"}: o que sai em cada análise, com lido e fora do limite. "Só o lido" é o relatório completo, com ok e não ok.`}
          acoes={<BotaoImprimir aoClicar={() => window.print()} />}
        />
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {rel && <SeletorDeDias hoje={rel.hoje} escolhido={rel.dia} preenchidos={[]} aoEscolher={setDia} />}
      <div className="seletor-segmentado nao-imprime" role="group" aria-label="O que mostrar">
        <button type="button" aria-pressed={!completo} onClick={() => setCompleto(false)}>
          Tudo o que sai
        </button>
        <button type="button" aria-pressed={completo} onClick={() => setCompleto(true)}>
          Só o lido (completo)
        </button>
      </div>
      {!rel && !erro && <p className="carregando">Carregando...</p>}
      {rel && (
        <>
          <Numeros
            itens={[
              { rotulo: "Lidas", valor: rel.lidos, tom: "ok" },
              { rotulo: "Faltam", valor: rel.total - rel.lidos, tom: rel.total > rel.lidos ? "atrasado" : "hoje" },
              { rotulo: "Alertas", valor: rel.alertas, tom: rel.alertas ? "nao-ok" : "hoje" },
            ]}
          />
          <div className="acoes-relatorio nao-imprime">
            <button type="button" className="botao botao-principal" onClick={copiar} disabled={!rel.total}>
              {copiado ? "Copiado" : "Copiar o relatório"}
            </button>
            {/* 01/11: as leituras do dia em Excel, uma aba por bloco e uma linha por leitura. Na Lite (30/11) o Excel do dia é o do
                modelo da empresa (dados\modelos\relatorio-diario.xlsx): a mesma rota do Turno, não a planilha genérica. */}
            <a className="botao-secundario" href={lite ? `/relatorio-diario/excel?dia=${rel.dia}` : `/relatorio-do-dia/excel?dia=${rel.dia}`} download aria-label="Exportar as leituras do dia para o Excel">
              Exportar Excel
            </a>
            {lite && !!pessoa?.pode.includes("imprimir_exportar") && pessoa.cargo !== "Coletor" && <GerarEmailDoRelatorio dia={rel.dia} />}
            {!lite && (
            <a
              className="botao-secundario"
              href={`https://wa.me/?text=${encodeURIComponent(rel.texto)}`}
              target="_blank"
              rel="noreferrer"
              aria-disabled={!rel.total}
            >
              Enviar no WhatsApp
            </a>
            )}
          </div>
          {rel.blocos.length === 0 && <p className="texto-secundario">Nenhuma leitura prevista em {dm(rel.dia)}.</p>}
          {rel.blocos.map((b) => (
            <article key={b.titulo} className={`cartao bloco-relatorio bloco-${COR_DO_BLOCO[b.titulo] ?? "geral"}`} aria-label={b.titulo}>
              <h2>
                {b.titulo}{" "}
                <span className={b.lidos === b.total ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-neutra"}>
                  {b.lidos} de {b.total} lidas
                </span>
              </h2>
              {b.secoes.map((s) => (
                <div key={s.titulo || "linhas"} className="secao-relatorio">
                  {s.titulo && <h3>{s.titulo.charAt(0) + s.titulo.slice(1).toLowerCase()}</h3>}
                  <dl className="linhas-relatorio">
                    {s.linhas.map((l) => (
                      <div key={l.rotulo} className={l.entradas.some((e) => e.alarme) ? "linha-relatorio com-alarme" : "linha-relatorio"}>
                        <dt>{l.rotulo}</dt>
                        <dd>
                          {l.entradas.length === 0
                            ? "-"
                            : l.entradas.map((e, i) => (
                                <span key={i} className={e.alarme ? "entrada-relatorio entrada-alarme" : "entrada-relatorio"}>
                                  <ComMarcas texto={e.texto} />
                                </span>
                              ))}
                          {l.situacao && (
                            <span className={l.situacao === "ok" ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-nao-ok"}>{l.situacao}</span>
                          )}
                          {!!l.lido_por?.length && (
                            <span className="lido-por texto-secundario" title="Quem leu">
                              Lido por {l.lido_por.join(", ")}
                            </span>
                          )}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
              {b.alertas.length > 0 && (
                <ul className="alertas-relatorio" aria-label={`Alertas de ${b.titulo}`}>
                  {b.alertas.map((a) => (
                    <li key={a}>{semEmoji(a)}</li>
                  ))}
                </ul>
              )}
            </article>
          ))}
          {rel.finalizado_por && (
            <p className="etiqueta etiqueta-ok">
              Leitura do dia finalizada por {rel.finalizado_por} às {rel.finalizado_as}.
            </p>
          )}
        </>
      )}
      {ehHoje && pend && (
        <details className="cartao nao-imprime" open>
          <summary>
            O que falta ler: {aLer.filter((i) => i.situacao === "Vence hoje").length} para hoje, {atrasadosAler} atrasado
            {atrasadosAler === 1 ? "" : "s"}
          </summary>
          <BlocosDePendencias itens={aLer} vazio={<p className="texto-secundario">Nada para ler hoje.</p>} />
        </details>
      )}
      {ehHoje && (
        <SoQuemGrava pode={pode}>
          <FinalizarODia finalizado={finalizado} aoGravar={() => void carregar()} />
        </SoQuemGrava>
      )}
    </section>
  );
}

function FinalizarODia({ finalizado, aoGravar }: { finalizado: boolean; aoGravar: () => void }) {
  const g = useGravacao("/analises/leitura-do-dia/finalizar", () => aoGravar());
  return (
    <div className="cartao nao-imprime" aria-label="Finalizar o dia">
      <h2>Finalizar o dia</h2>
      <p>
        Finalizar marca como lido tudo o que sai hoje: as placas que ninguém digitou nas leituras de tanque viram <code>&lt;1</code>, os
        drops de hoje são concluídos e o TAB e os Coliformes com leitura hoje ficam negativos. C.T/B.L do concentrado e o que está em
        confirmação não mudam.
      </p>
      {finalizado && <p className="etiqueta etiqueta-ok">O dia de hoje já foi finalizado.</p>}
      {!g.previa && (
        <button type="button" className="botao botao-principal" disabled={g.enviando} onClick={() => void g.ver({})}>
          Revisar
        </button>
      )}
      <PreviaDaGravacao g={g} titulo="O que vai ser finalizado" />
    </div>
  );
}
