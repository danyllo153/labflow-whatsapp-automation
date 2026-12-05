import "../turno-telas.css";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../api";
import IconeOk from "../componentes/IconeOk";
import { formatarData } from "../datas";

/**
 * Temperatura das estufas (07 §7.1; APP-027; C06 de 02/12): uma conferência por estufa no início de cada turno, com duas
 * temperaturas digitadas e obrigatórias: Painel (antes "Sup.", gravado como Supervisório) e Field (app de temperatura em tempo
 * real, gravado como Field chart). Cada valor fica verde dentro da faixa cadastrada da estufa (a mesma para os dois) e vermelho
 * fora; diferença maior que 1 °C entre os dois destaca "Chamar técnico". Leituras antigas (OK / Não ok) continuam aparecendo.
 * A faixa de trabalho vem do banco (cadastrada pelo Admin); a estufa 06 é auxiliar e não tem faixa.
 */

export interface LeituraDaEstufa {
  ok: boolean;
  temperatura: string | null;
  observacao: string | null;
  quem: string;
  quando: string;
}

export interface EstufaDoTurno {
  id: number;
  auxiliar: boolean;
  faixa: { minimo: string; maximo: string } | null;
  supervisorio: LeituraDaEstufa | null;
  field_chart: LeituraDaEstufa | null;
  status: "Ok" | "Não ok" | "Pendente";
  diferenca: string | null; // Painel − Field
  chamar_tecnico?: boolean; // |diferença| maior que 1 °C
}

export interface DadosEstufas {
  turno_id: number;
  turno: string;
  dia: string;
  pode_registrar: boolean;
  resumo: { total: number; conferidas: number; nao_ok: number; pendentes: number };
  estufas: EstufaDoTurno[];
  alertas?: AlertaEstufa[]; // Não ok que veio de um turno anterior e ninguém conferiu Ok depois
}

export interface AlertaEstufa {
  estufa: number;
  leitura: string;
  desde: string; // dd/mm HH:MM
  temperatura: string | null;
  observacao: string | null;
}

/** Aviso para o turno seguinte (24/10): estufa fora da faixa desde tal horário, até alguém conferir Ok. */
export function AlertasEstufas({ alertas }: { alertas: AlertaEstufa[] | undefined }) {
  if (!alertas || alertas.length === 0) return null;
  return (
    <div className="cartao alerta-estufas aviso-turno" role="alert" aria-label="Estufas fora da faixa">
      <h2>Estufas fora da faixa</h2>
      <ul className="lista-simples">
        {alertas.map((a) => (
          <li key={`${a.estufa}-${a.leitura}`}>
            <strong>{nomeDaEstufa(a.estufa)}</strong> · {a.leitura === "Field chart" ? "field" : "painel"} fora da faixa desde {a.desde}
            {a.temperatura !== null && ` (última: ${graus(a.temperatura)})`}
            {a.observacao && ` · ${a.observacao}`}
          </li>
        ))}
      </ul>
      <p className="texto-secundario">Confira de novo neste turno: o aviso some quando a leitura ficar Ok.</p>
    </div>
  );
}

function dm(data: string): string {
  return formatarData(data);
}

function graus(valor: string | null): string {
  return valor === null ? "" : `${Number(valor).toFixed(1).replace(".", ",")} °C`;
}

function nomeDaEstufa(id: number): string {
  return `Estufa ${String(id).padStart(2, "0")}`;
}

/**
 * A conferência das estufas do turno, compacta (25/10): uma linha por estufa, com os campos Painel e Field (°C) e um Salvar
 * que aparece ao digitar (os dois são obrigatórios). Fica no Início e no Turno; `embutida` não mostra erro nem os alertas
 * (a tela já mostra), só some se a lista não carregar. Com `dados` (o Início já leu as estufas), não lê de novo.
 */
export function ConferenciaEstufas({
  embutida = false,
  aoMudar,
  dados: lidos,
}: {
  embutida?: boolean;
  aoMudar?: (d: DadosEstufas) => void;
  dados?: DadosEstufas;
}) {
  const [dados, setDados] = useState<DadosEstufas | null>(lidos ?? null);
  const [erro, setErro] = useState("");

  const mudar = useCallback(
    (d: DadosEstufas) => {
      setDados(d);
      aoMudar?.(d);
    },
    [aoMudar],
  );

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<DadosEstufas>("/estufas"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as estufas.");
    }
  }, []);

  useEffect(() => {
    if (lidos) setDados(lidos);
    else void carregar();
  }, [carregar, lidos]);

  if (embutida && erro) return null;

  return (
    <>
      {erro && (
        <div className="cartao" role="alert">
          <p className="mensagem-erro">{erro}</p>
          <button type="button" className="botao botao-simples" onClick={() => void carregar()}>
            Tentar de novo
          </button>
        </div>
      )}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {dados && !embutida && <AlertasEstufas alertas={dados.alertas} />}
      {dados && (
        <div className="conferencia-estufas">
          <p className="texto-secundario">
            Turno {dados.turno} de {dm(dados.dia)}: <strong>{dados.resumo.conferidas}</strong> de {dados.resumo.total} conferidas
            {dados.resumo.nao_ok > 0 && (
              <>
                {" "}
                · <strong>{dados.resumo.nao_ok}</strong> Não ok
              </>
            )}
            .
          </p>
          {!dados.pode_registrar && <p className="texto-secundario">O seu cargo vê as estufas, mas não confere.</p>}
          <div className="lista-estufas">
            {/* duas colunas, de cima para baixo (1 2 3 | 4 5 6): a ordem de leitura e do teclado segue a da tela */}
            {[dados.estufas.slice(0, Math.ceil(dados.estufas.length / 2)), dados.estufas.slice(Math.ceil(dados.estufas.length / 2))]
              .filter((coluna) => coluna.length > 0)
              .map((coluna) => (
                <div className="coluna-estufas" key={coluna[0].id}>
                  <div className="estufa-linha estufa-cabecalho" aria-hidden="true">
                    <span className="estufa-nome">Estufa</span>
                    <span>Painel</span>
                    <span>Field</span>
                  </div>
                  {coluna.map((e) => (
                    <LinhaDaEstufa key={e.id} estufa={e} pode={dados.pode_registrar} aoMudar={mudar} />
                  ))}
                </div>
              ))}
          </div>
        </div>
      )}
    </>
  );
}

/** "36,5" ou "36.5" em décimos de grau (365), ou null se não for um número com no máximo uma casa. Décimos inteiros evitam 36,1 − 35,0 dar 1,0000000000000014. */
export function emDecimos(texto: string): number | null {
  const t = texto.trim().replace(",", ".");
  if (!/^-?\d{1,3}(\.\d)?$/.test(t)) return null;
  return Math.round(Number(t) * 10);
}

const LIMITE_DIFERENCA_DECIMOS = 10; // diferença maior que 1 °C entre Painel e Field = chamar o técnico

/** Dentro da faixa cadastrada da estufa = verde; fora = vermelho; sem número ou sem faixa (estufa auxiliar) = neutro. */
function corDaTemperatura(decimos: number | null, faixa: EstufaDoTurno["faixa"]): "dentro" | "fora" | "" {
  if (decimos === null || faixa === null) return "";
  const dentro = decimos >= Math.round(Number(faixa.minimo) * 10) && decimos <= Math.round(Number(faixa.maximo) * 10);
  return dentro ? "dentro" : "fora";
}

function comoDigitado(leitura: LeituraDaEstufa | null): string {
  return leitura?.temperatura != null ? Number(leitura.temperatura).toFixed(1).replace(".", ",") : "";
}

function LinhaDaEstufa({ estufa: e, pode, aoMudar }: { estufa: EstufaDoTurno; pode: boolean; aoMudar: (d: DadosEstufas) => void }) {
  const salvoPainel = comoDigitado(e.supervisorio);
  const salvoField = comoDigitado(e.field_chart);
  const [painel, setPainel] = useState(salvoPainel);
  const [field, setField] = useState(salvoField);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");

  // depois de gravar (ou de outra pessoa gravar), os campos mostram o que está salvo
  useEffect(() => setPainel(salvoPainel), [salvoPainel]);
  useEffect(() => setField(salvoField), [salvoField]);

  const faixa = e.auxiliar ? "auxiliar" : e.faixa ? `${graus(e.faixa.minimo)} a ${graus(e.faixa.maximo)}` : "sem faixa";
  const p = emDecimos(painel);
  const f = emDecimos(field);
  const mudou = painel !== salvoPainel || field !== salvoField;
  const dif = p !== null && f !== null ? p - f : null;
  const chamar = dif !== null && Math.abs(dif) > LIMITE_DIFERENCA_DECIMOS;

  async function gravar(evento?: FormEvent) {
    evento?.preventDefault();
    if (!painel.trim() || !field.trim()) {
      setErro("Digite o Painel e o Field: os dois são obrigatórios.");
      return;
    }
    if (p === null || f === null) {
      setErro("Digite só números, com no máximo uma casa decimal (ex.: 36,5).");
      return;
    }
    setEnviando(true);
    setErro("");
    try {
      aoMudar(await enviarJson<DadosEstufas>(`/estufas/${e.id}`, { painel: p / 10, field: f / 10 }, "PUT"));
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível gravar.");
    } finally {
      setEnviando(false);
    }
  }

  const campo = (nome: "Painel" | "Field", valor: string, mudar: (v: string) => void, leitura: LeituraDaEstufa | null, decimos: number | null) => (
    <CampoDeTemperatura
      key={nome}
      estufa={e.id}
      nome={nome}
      valor={valor}
      aoMudar={mudar}
      aoEnter={() => void gravar()}
      leitura={leitura}
      cor={chamar ? "fora" : corDaTemperatura(decimos, e.faixa)}
      pode={pode}
      desabilitado={enviando}
    />
  );

  return (
    <section
      className={`estufa-linha estufa-${chamar || e.status === "Não ok" ? "nao-ok" : e.status === "Ok" ? "ok" : "pendente"}${chamar ? " estufa-chamar" : ""}`}
      aria-label={nomeDaEstufa(e.id)}
    >
      <div className="estufa-nome">
        <strong>{nomeDaEstufa(e.id)}</strong>
        <span className="texto-secundario">{faixa}</span>
      </div>
      {campo("Painel", painel, setPainel, e.supervisorio, p)}
      {campo("Field", field, setField, e.field_chart, f)}
      {([["Painel", e.supervisorio], ["Field", e.field_chart]] as const).map(
        ([rotulo, l]) =>
          l && !l.ok && l.observacao && (
            <p key={rotulo} className="texto-secundario estufa-observacao" title={l.observacao}>
              {rotulo}: {l.observacao}
            </p>
          ),
      )}
      {pode && mudou && (
        <form className="nao-ok-estufa estufa-salvar" onSubmit={(x) => void gravar(x)} aria-label={`Salvar temperaturas da ${nomeDaEstufa(e.id)}`}>
          <span className="nao-ok-quem">Painel e Field, os dois</span>
          <div className="botoes-lado">
            <button type="submit" className="botao botao-principal" disabled={enviando}>
              Salvar
            </button>
            <button
              type="button"
              className="botao botao-simples"
              onClick={() => {
                setPainel(salvoPainel);
                setField(salvoField);
                setErro("");
              }}
            >
              Cancelar
            </button>
          </div>
        </form>
      )}
      {dif !== null && (
        <p className="texto-secundario estufa-diferenca">
          Diferença (Painel − Field): {(dif / 10).toFixed(1).replace(".", ",")} °C
          {chamar && (
            <strong className="chamar-tecnico" role="status">
              {" "}
              Chamar técnico
            </strong>
          )}
        </p>
      )}
      {erro && (
        <p className="mensagem-erro nao-ok-erro" role="alert">
          {erro}
        </p>
      )}
    </section>
  );
}

function CampoDeTemperatura(props: {
  estufa: number;
  nome: "Painel" | "Field";
  valor: string;
  aoMudar: (v: string) => void;
  aoEnter: () => void;
  leitura: LeituraDaEstufa | null;
  cor: "dentro" | "fora" | "";
  pode: boolean;
  desabilitado: boolean;
}) {
  const { nome, leitura } = props;
  const quem = leitura ? `${leitura.quem} às ${leitura.quando}${leitura.observacao ? ` · ${leitura.observacao}` : ""}` : "";
  const antiga = leitura !== null && leitura.temperatura === null; // leitura de antes da 123: só OK / Não ok, sem número
  return (
    <div className="leitura-estufa" role="group" aria-label={`${nome} da ${nomeDaEstufa(props.estufa)}`} title={quem || undefined}>
      <span className="leitura-nome" aria-hidden="true">{nome}</span>
      {props.pode ? (
        <input
          className={`temp-estufa${props.cor ? ` temp-${props.cor}` : ""}`}
          inputMode="decimal"
          autoComplete="off"
          maxLength={6}
          placeholder={antiga ? "OK" : "°C"}
          aria-label={`Temperatura do ${nome}, ${nomeDaEstufa(props.estufa)} (°C)`}
          aria-required="true"
          aria-invalid={props.cor === "fora" || undefined}
          value={props.valor}
          disabled={props.desabilitado}
          onChange={(x) => props.aoMudar(x.target.value)}
          onKeyDown={(x) => {
            if (x.key === "Enter") {
              x.preventDefault();
              props.aoEnter();
            }
          }}
        />
      ) : leitura && !antiga ? (
        <span className={`temp-estufa temp-estufa-texto${props.cor ? ` temp-${props.cor}` : ""}`}>{graus(leitura.temperatura)}</span>
      ) : antiga ? (
        <span className="botoes-estufa" aria-label={leitura.ok ? "Ok" : "Não ok"}>
          <IconeOk ok={leitura.ok} />
        </span>
      ) : (
        <span className="etiqueta etiqueta-pendente">Pendente</span>
      )}
      {props.pode && antiga && (
        <span className="botoes-estufa" aria-label={`Leitura antiga: ${leitura.ok ? "Ok" : "Não ok"}`}>
          <IconeOk ok={leitura.ok} />
        </span>
      )}
    </div>
  );
}
