import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../../api";
import Dica from "../../componentes/Dica";
import { CampoData } from "../../componentes/CampoData";
import { formatar } from "../dados/formatos";
import "../cadastros.css";
import { IcSalvar } from "../cadastrosIcones";

/**
 * Admin → Limites (tarefa C20): o Admin digita o alerta e a ação (no Swab SRK, o limite) de Tanquinhos de FCOJ e Swab SRK,
 * com a data de vigência. O valor novo vale dessa data em diante e o antigo fica no histórico. Nenhum número vem pronto:
 * sem limite cadastrado, as telas de resultado não pintam a linha de verde nem de vermelho.
 */

interface Valor {
  valor: number;
  vigencia: string;
  criado_por: string | null;
  criado_em: string;
}
interface Nivel {
  nivel: "alerta" | "acao";
  rotulo: string;
  vigente: Valor | null;
  historico: Valor[];
}
interface DoParametro {
  parametro: "ct" | "bl";
  rotulo: string;
  niveis: Nivel[];
}
interface DaAnalise {
  analise: "tanquinho" | "swab_srk";
  titulo: string;
  parametros: DoParametro[];
}
interface Limites {
  analises: DaAnalise[];
}

function hojeEmSaoPaulo(): string {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" })
      .formatToParts(new Date())
      .map((x) => [x.type, x.value]),
  );
  return `${p.year}-${p.month}-${p.day}`;
}

/** "12,5" ou "12.5" -> 12.5; vazio -> null; texto ou negativo -> undefined (inválido). */
function numero(texto: string): number | null | undefined {
  const t = texto.trim().replace(",", ".");
  if (t === "") return null;
  if (!/^\d+(\.\d+)?$/.test(t)) return undefined;
  const n = Number(t);
  return Number.isFinite(n) ? n : undefined;
}

const mostrar = (n: number) => String(n).replace(".", ",");

export default function LimitesDoAdmin() {
  const [limites, setLimites] = useState<Limites | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setLimites(await lerJson<Limites>("/admin/limites"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  return (
    <section>
      <h1>Limites</h1>
      <p className="texto-secundario">
        Digite o alerta e a ação de cada resultado e a data em que passam a valer. O valor antigo fica no histórico, e cada amostra é
        avaliada pelo limite que valia no dia da coleta. Enquanto não houver limite cadastrado, o resultado não fica verde nem vermelho.
      </p>
      <p className="texto-secundario" aria-label="O que é cada campo">
        <strong>Alerta</strong>: o resultado passa a pedir atenção. <strong>Ação</strong>: o resultado pede providência do analista.{" "}
        <strong>Vale a partir de</strong>: a data em que o valor novo começa a valer; antes dela, continua o valor antigo.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}
      {limites?.analises.map((a) => (
        <section key={a.analise} className="cartao" aria-label={a.titulo}>
          <h2>{a.titulo}</h2>
          {a.parametros.map((p) => (
            <Parametro key={p.parametro} analise={a} parametro={p} aoGravar={(l) => { setLimites(l); setAviso(`${a.titulo} · ${p.rotulo}: limite salvo.`); setErro(""); }} aoErro={(m) => { setErro(m); setAviso(""); }} />
          ))}
        </section>
      ))}
    </section>
  );
}

function Parametro({
  analise, parametro, aoGravar, aoErro,
}: {
  analise: DaAnalise; parametro: DoParametro; aoGravar: (l: Limites) => void; aoErro: (m: string) => void;
}) {
  const nome = `${analise.titulo} · ${parametro.rotulo}`;
  const [alerta, acao] = parametro.niveis;
  const [vAlerta, setVAlerta] = useState("");
  const [vAcao, setVAcao] = useState("");
  const [vigencia, setVigencia] = useState(hojeEmSaoPaulo);

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    const a = numero(vAlerta);
    const c = numero(vAcao);
    if (a === undefined || c === undefined) return aoErro("Use só números, sem sinal de menos (ex.: 12 ou 12,5).");
    if (a === null && c === null) return aoErro(`${nome}: digite o alerta ou ${acao.rotulo === "Ação" ? "a ação" : "o limite"}.`);
    try {
      const novo = await enviarJson<Limites>("/admin/limites", { analise: analise.analise, parametro: parametro.parametro, vigencia, alerta: a, acao: c }, "PUT");
      setVAlerta("");
      setVAcao("");
      aoGravar(novo);
    } catch (e) {
      aoErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  return (
    <form onSubmit={salvar} aria-label={nome} className="corrigir-horario cad-form">
      <h3>{parametro.rotulo}</h3>
      {[alerta, acao].map((n) => (
        <p key={n.nivel} className="texto-secundario">
          {n.rotulo}:{" "}
          {n.vigente ? `${mostrar(n.vigente.valor)} (desde ${formatar(n.vigente.vigencia, "data")})` : "sem limite cadastrado"}
        </p>
      ))}
      <label className="campo">
        {alerta.rotulo} (novo valor)
        <input inputMode="decimal" value={vAlerta} onChange={(e) => setVAlerta(e.target.value)} />
      </label>
      <label className="campo">
        {acao.rotulo} (novo valor)
        <input inputMode="decimal" value={vAcao} onChange={(e) => setVAcao(e.target.value)} />
      </label>
      <div className="campo">
        <label htmlFor={`vig-${analise.analise}-${parametro.parametro}`}>Vale a partir de</label>
        <CampoData id={`vig-${analise.analise}-${parametro.parametro}`} value={vigencia} required onChange={(e) => setVigencia(e.target.value)} />
      </div>
      <Dica texto="Grava o limite novo a partir da data escolhida. O valor antigo fica no histórico.">
        <button type="submit" className="botao botao-principal">
          <IcSalvar />
          Salvar limite
        </button>
      </Dica>
      {(alerta.historico.length > 0 || acao.historico.length > 0) && (
        <details>
          <summary>Histórico</summary>
          <ul>
            {[alerta, acao].flatMap((n) =>
              n.historico.map((h) => (
                <li key={`${n.nivel}-${h.vigencia}`}>
                  {n.rotulo} {mostrar(h.valor)} desde {formatar(h.vigencia, "data")}
                  {h.criado_por && ` · ${h.criado_por}`}
                </li>
              )),
            )}
          </ul>
        </details>
      )}
    </form>
  );
}
