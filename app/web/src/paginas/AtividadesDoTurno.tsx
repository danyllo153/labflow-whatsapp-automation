import { useCallback, useEffect, useState } from "react";

import { enviarJson, lerJson } from "../api";
import { formatarData } from "../datas";

/**
 * "Para fazer agora" (07 §3; APP-023): as atividades fixas do turno, cada uma com a caixa de Feito (grava quem e quando;
 * desde 25/10, APP-065, sem o botão Não feito). O que ninguém marcar até o fim do turno passa como não feito para o
 * turno seguinte, em "Não feitas do turno anterior".
 */

export interface AtividadeDoTurno {
  id: number;
  texto: string;
  opcional?: boolean; // a pessoa escolhe o dia; não passa para o turno seguinte (081)
  estado: "feito" | "nao_feito" | null;
  quem: string | null;
  quando: string | null;
}

export interface Herdada {
  atividade_id: number;
  texto: string;
  turno: string;
  dia: string; // AAAA-MM-DD
  quem: string | null;
}

export interface Recado {
  texto: string;
  turno: string;
  dia: string;
  por: string | null;
}

/** Pendência passada por um turno de antes e ainda não resolvida (migration 143): fica herdada até alguém marcar. */
export interface PendenciaHerdada {
  id: number;
  texto: string;
  turno: string; // o turno em que foi passada
  dia: string;
  quem: string | null;
}

export interface DadosAtividades {
  turno_id: number;
  turno: string;
  dia: string;
  pode_marcar: boolean;
  total: number;
  feitas: number;
  atividades: AtividadeDoTurno[];
  herdadas: Herdada[];
  recados: Recado[];
  pendencias?: PendenciaHerdada[];
}

const SEGUNDOS_RISCADA = 2.5;

function diaMes(data: string): string {
  return formatarData(data);
}

/** Lê as atividades do turno e marca Feito (a atividade, a herdada ou o recado); usado aqui e no Início (26/10). */
export function useAtividades() {
  const [dados, setDados] = useState<DadosAtividades | null>(null);
  const [erro, setErro] = useState("");
  const [gravando, setGravando] = useState<number | null>(null);
  const [recentes, setRecentes] = useState<PendenciaHerdada[]>([]); // resolvidas agora: ficam riscadas por 2,5 s antes de sumir

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<DadosAtividades>("/turno/atividades"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar as atividades.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function marcarRecado(texto: string) {
    setGravando(-1);
    setErro("");
    try {
      setDados(await enviarJson<DadosAtividades>("/turno/atividades/recados/feito", { texto }, "PUT"));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setGravando(null);
    }
  }

  async function resolverPendencia(id: number) {
    const item = dados?.pendencias?.find((p) => p.id === id);
    setGravando(-1000 - id);
    setErro("");
    try {
      setDados(await enviarJson<DadosAtividades>(`/turno/pendencias/${id}/resolver`, {}, "PUT"));
      if (item) {
        setRecentes((r) => [...r, item]);
        window.setTimeout(() => setRecentes((r) => r.filter((x) => x.id !== id)), SEGUNDOS_RISCADA * 1000);
      }
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setGravando(null);
    }
  }

  async function marcar(id: number, feito: boolean | null) {
    setGravando(id);
    setErro("");
    try {
      setDados(await enviarJson<DadosAtividades>(`/turno/atividades/${id}`, { feito }, "PUT"));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setGravando(null);
    }
  }

  return { dados, erro, gravando, marcar, marcarRecado, resolverPendencia, recentes };
}

export default function AtividadesDoTurno() {
  const { dados, erro, gravando, marcar, marcarRecado, resolverPendencia, recentes } = useAtividades();

  if (!dados) return erro ? <p className="mensagem-erro">{erro}</p> : null;
  const pendencias = dados.pendencias ?? [];

  return (
    <section className="cartao atividades-turno" aria-label="Atividades do turno">
      <h2>
        Para fazer agora · {dados.turno}{" "}
        <span className="contador">
          {dados.feitas} de {dados.total}
        </span>
      </h2>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}

      {(pendencias.length > 0 || recentes.length > 0) && (
        <div className="herdadas" role="group" aria-label="Pendências passadas ao turno">
          <h3>Pendências herdadas ({pendencias.length})</h3>
          <ul className="lista-atividades">
            {pendencias.map((p) => (
              <li key={`p-${p.id}`}>
                <label className="marcar-feito">
                  <input
                    type="checkbox"
                    checked={false}
                    disabled={!dados.pode_marcar || gravando === -1000 - p.id}
                    onChange={() => void resolverPendencia(p.id)}
                  />
                  <span>
                    {p.texto}{" "}
                    <span className="etiqueta etiqueta-neutra">
                      herdada do turno {p.turno} de {diaMes(p.dia)}
                    </span>
                    {p.quem && <span className="texto-secundario"> ({p.quem})</span>}
                  </span>
                </label>
              </li>
            ))}
            {recentes.map((p) => (
              <li key={`r-${p.id}`} className="pendencia-resolvida">
                <label className="marcar-feito">
                  <input type="checkbox" checked disabled readOnly />
                  <span>
                    <s>{p.texto}</s> <span className="etiqueta etiqueta-no-prazo">Resolvida ✓</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}

      {(dados.herdadas.length > 0 || dados.recados.length > 0) && (
        <div className="herdadas" role="group" aria-label="Não feitas do turno anterior">
          <h3>Não feitas do turno anterior ({dados.herdadas.length + dados.recados.length})</h3>
          <ul className="lista-atividades">
            {dados.recados.map((r) => (
              <li key={r.texto}>
                <label className="marcar-feito">
                  <input
                    type="checkbox"
                    checked={false}
                    disabled={!dados.pode_marcar || gravando === -1}
                    onChange={() => void marcarRecado(r.texto)}
                  />
                  <span>
                    {r.texto}
                    <span className="texto-secundario">
                      {" "}
                      · recado do turno {r.turno} de {diaMes(r.dia)}
                      {r.por && ` (${r.por})`}
                    </span>
                  </span>
                </label>
              </li>
            ))}
            {dados.herdadas.map((h) => (
              <li key={h.atividade_id}>
                <label className="marcar-feito">
                  <input
                    type="checkbox"
                    checked={false}
                    disabled={!dados.pode_marcar || gravando === h.atividade_id}
                    onChange={() => void marcar(h.atividade_id, true)}
                  />
                  <span>
                    {h.texto}
                    <span className="texto-secundario">
                      {" "}
                      · não feito no turno {h.turno} de {diaMes(h.dia)}
                      {h.quem && ` (${h.quem})`}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}

      <ul className="lista-atividades">
        {dados.atividades.map((a) => (
          <li key={a.id} className={a.estado ? `atividade ${a.estado}` : "atividade"}>
            <label className="atividade-caixa">
              <input
                type="checkbox"
                checked={a.estado === "feito"}
                disabled={!dados.pode_marcar || gravando === a.id}
                onChange={() => void marcar(a.id, a.estado === "feito" ? null : true)}
              />
              <span className="atividade-texto">
                <span>
                  {a.texto}
                  {a.opcional && <span className="etiqueta etiqueta-neutra"> opcional</span>}
                </span>
                {a.estado && (
                  <span className="texto-secundario">
                    {a.estado === "feito" ? "Feito" : "Não feito"}
                    {a.quem && ` por ${a.quem}`}
                    {a.quando && ` às ${a.quando}`}
                  </span>
                )}
              </span>
            </label>
          </li>
        ))}
      </ul>
      {dados.pode_marcar && dados.total > 0 && (
        <p className="texto-secundario atividades-dica">O que ficar sem marcar até o fim do turno passa como não feito para o turno seguinte.</p>
      )}
      {dados.total === 0 && <p className="texto-secundario">Nenhuma atividade fixa para este turno hoje.</p>}
    </section>
  );
}
