import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { enviarJson, lerJson } from "../../api";
import { useSessao } from "../../sessao";
import Anexos from "./Anexos";
import { DestinoColorido } from "./CoresDeDestino";
import { BotaoExcluirRevisao } from "./ExcluirRevisao";
import NovoNavio from "./NovoNavio";
import Planta from "./Planta";
import PrevisaoAnalise from "./PrevisaoAnalise";
import { corSegura, formatarData, formatarQuando, type QuadroTT } from "./tipos";

/**
 * Página do navio (N07), o rastreio navio + viagem: abas Amostras, Revisões, Histórico, Planta (N15) e Anexos (N14).
 * Ler: todos; escrever (nova revisão, encerrar e reabrir): quem registra coleta. Textos só pelo React (nunca innerHTML).
 */
interface Cabecalho {
  id: number;
  navio: string;
  viagem: string;
  destino: string | null;
  situacao: "em andamento" | "encerrada";
  amostras: number;
  coletadas: number;
  analisadas: number;
  revisao_atual: { id: number; numero: number; data_revisao: string; cadastrada_em: string; nome_arquivo: string | null; cadastrada_por: string | null } | null;
}

interface Amostra {
  id: number;
  tanque: string;
  analise: string;
  numero: number;
  total: number;
  produto: string | null;
  ton: number | null;
  item: string | null;
  loads: string[];
  tt: string | null;
  destino: string | null;
  destino_cor: string | null;
  data_coleta: string | null;
  situacao: string;
  fora_da_revisao_atual: boolean;
  extras: string[];
}

interface Revisao {
  id: number;
  numero: number;
  data_revisao: string;
  atual: boolean;
  cadastrada_em: string;
  cadastrada_por: string | null;
  nome_arquivo: string | null;
  coletas?: number;
  pode_excluir?: boolean;
  tanques: { codigo: string; produto: string | null; ton: number | null; loads: string[]; item: string | null; tt: string | null; destino: string | null; destino_cor: string | null }[];
}

interface Evento {
  quando: string;
  tipo: string;
  texto: string;
  quem: string | null;
}

type Aba = "amostras" | "revisoes" | "historico" | "planta" | "anexos" | "previsao";
const ABAS: { id: Aba; rotulo: string }[] = [
  { id: "amostras", rotulo: "Amostras" },
  { id: "revisoes", rotulo: "Revisões" },
  { id: "historico", rotulo: "Histórico" },
  { id: "planta", rotulo: "Planta" },
  { id: "anexos", rotulo: "Anexos" },
  { id: "previsao", rotulo: "Previsão de análise" },
];

export default function PaginaNavio() {
  const { id } = useParams();
  const viagemId = Number(id);
  const { pessoa } = useSessao();
  const podeEscrever = !!pessoa?.pode.includes("registrar_coleta");
  const [aba, setAba] = useState<Aba>("amostras");
  const [cab, setCab] = useState<Cabecalho | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setCab(await lerJson<Cabecalho>(`/navios/viagens/${viagemId}`));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, [viagemId]);

  useEffect(() => {
    if (!Number.isInteger(viagemId)) return;
    // liga à revisão atual os TT coletados depois dela (se der erro ou faltar permissão, a página abre do mesmo jeito)
    const ligar = podeEscrever ? enviarJson(`/navios/viagens/${viagemId}/ligar-tt`).catch(() => undefined) : Promise.resolve();
    void ligar.then(() => carregar());
  }, [viagemId, podeEscrever, carregar, versao]);

  async function mudarSituacao(situacao: "em andamento" | "encerrada") {
    try {
      await enviarJson(`/navios/viagens/${viagemId}`, { situacao }, "PATCH");
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível mudar a situação.");
    }
  }

  /** P36: refaz pela revisão atual as linhas da contra amostra do navio na caixa (repetir não duplica). */
  async function gerarContraAmostra() {
    setAviso("");
    try {
      const r = await enviarJson<{ criadas: number; ajustadas: number; fora: number; linhas: number; caixa: number | null; sem_caixa: boolean }>(
        `/navios/viagens/${viagemId}/contra-amostra`,
      );
      const partes = [`${r.criadas} ${r.criadas === 1 ? "linha criada" : "linhas criadas"}`, `${r.ajustadas} ${r.ajustadas === 1 ? "ajustada" : "ajustadas"}`];
      if (r.fora > 0) partes.push(`${r.fora} fora da revisão atual`);
      setAviso(`Contra amostra: ${partes.join(", ")}. ${r.sem_caixa ? "Ainda sem caixa livre para este navio." : `Caixa ${r.caixa}.`}`);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gerar a contra amostra.");
    }
  }

  if (!Number.isInteger(viagemId)) return <p className="mensagem-erro">Viagem inválida.</p>;
  if (erro && !cab)
    return (
      <section>
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
        <Link to="/navios">Voltar para Navios</Link>
      </section>
    );
  if (!cab) return <p className="texto-secundario">Carregando...</p>;

  return (
    <section className="pagina-navio">
      <p>
        <Link to="/navios">Navios</Link>
      </p>
      <h1>
        {cab.navio} · viagem {cab.viagem}
      </h1>
      <div className="navio-resumo">
        <span className={cab.situacao === "em andamento" ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-neutra"}>{cab.situacao === "em andamento" ? "Em andamento" : "Encerrada"}</span>
        <span className="texto-secundario navio-resumo-contagem">
          {cab.revisao_atual ? `Revisão ${cab.revisao_atual.numero} de ${formatarData(cab.revisao_atual.data_revisao)}` : "Sem revisão"} · {cab.amostras} amostras, {cab.coletadas} coletadas, {cab.analisadas} analisadas
        </span>
        {podeEscrever && (
          <button type="button" className="botao-secundario" onClick={() => void mudarSituacao(cab.situacao === "em andamento" ? "encerrada" : "em andamento")}>
            {cab.situacao === "em andamento" ? "Encerrar a viagem" : "Reabrir a viagem"}
          </button>
        )}
      </div>
      <p>
        <button type="button" className="botao-secundario" onClick={() => void gerarContraAmostra()}>
          Gerar contra amostra
        </button>
        {aviso && (
          <span className="texto-secundario" role="status">
            {" "}
            {aviso}
          </span>
        )}
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <div role="tablist" aria-label="Seções do navio" className="abas-navio">
        {ABAS.map((a) => (
          <button key={a.id} type="button" role="tab" id={`aba-${a.id}`} aria-selected={aba === a.id} aria-controls={`painel-${a.id}`} className={aba === a.id ? "botao botao-principal" : "botao-secundario"} onClick={() => setAba(a.id)}>
            {a.rotulo}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`painel-${aba}`} aria-labelledby={`aba-${aba}`}>
        {aba === "amostras" && <AbaAmostras viagemId={viagemId} versao={versao} />}
        {aba === "revisoes" && (
          <AbaRevisoes
            viagemId={viagemId}
            podeEscrever={podeEscrever}
            versao={versao}
            onNova={() => {
              setVersao((v) => v + 1);
              void carregar();
            }}
          />
        )}
        {aba === "historico" && <AbaHistorico viagemId={viagemId} versao={versao} />}
        {aba === "planta" && <Planta key={versao} viagemId={viagemId} />}
        {aba === "anexos" && <Anexos viagemId={viagemId} podeEscrever={podeEscrever} />}
        {aba === "previsao" && <PrevisaoAnalise key={versao} viagemId={viagemId} />}
      </div>
    </section>
  );
}

function AbaAmostras({ viagemId, versao }: { viagemId: number; versao: number }) {
  const [dados, setDados] = useState<{ amostras: Amostra[]; tt: QuadroTT } | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    lerJson<{ amostras: Amostra[]; tt: QuadroTT }>(`/navios/viagens/${viagemId}/amostras`)
      .then(setDados)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [viagemId, versao]);
  if (erro)
    return (
      <p className="mensagem-erro" role="alert">
        {erro}
      </p>
    );
  if (!dados) return <p className="texto-secundario">Carregando...</p>;
  return (
    <>
      <section className="cartao" aria-label="TT da revisão">
        <h2>TT da revisão: coletados × faltando</h2>
        <p>
          <strong>Coletados:</strong>{" "}
          {dados.tt.coletados.map((c) => `TT ${c.tt} (${c.tipo === "previa" ? "prévia" : "definitivo"}${c.data ? `, ${formatarData(c.data)}` : ""}) enche ${c.tanques.join(", ")}`).join("; ") || "nenhum"}
        </p>
        <p>
          <strong>Faltando:</strong> {dados.tt.faltando.map((f) => `TT ${f.tt} (${f.tanques.join(", ")})`).join("; ") || "nenhum"}
        </p>
      </section>
      <div className="rolagem-horizontal">
        <table className="tabela-dados" aria-label="Amostras da viagem">
          <thead>
            <tr>
              <th>Tanque</th>
              <th>Amostra</th>
              <th>Análise</th>
              <th>Produto</th>
              <th>Item</th>
              <th>Enchido pelo TT</th>
              <th>Destino</th>
              <th>Load</th>
              <th>Extras do destino</th>
              <th>Situação</th>
            </tr>
          </thead>
          <tbody>
            {dados.amostras.length === 0 && (
              <tr>
                <td colSpan={10} className="texto-secundario">
                  Nenhuma amostra montada.
                </td>
              </tr>
            )}
            {dados.amostras.map((a) => (
              <tr key={a.id} className={a.fora_da_revisao_atual ? "linha-fora" : undefined}>
                <td>{a.tanque}</td>
                <td>{a.total > 1 ? `${a.numero} de ${a.total}` : "1"}</td>
                <td>{a.analise}</td>
                <td>{a.produto ?? "-"}</td>
                <td>{a.item ?? "-"}</td>
                <td>{a.tt ?? "-"}</td>
                <td>
                  {a.destino ? (
                    <>
                      <span className="amostra-cor" aria-hidden="true" style={{ background: corSegura(a.destino_cor) }} /> {a.destino}
                    </>
                  ) : (
                    "-"
                  )}
                </td>
                <td>{a.loads.join(" / ") || "-"}</td>
                <td>
                  {a.extras.map((x) => (
                    <span key={x} className="etiqueta etiqueta-neutra">
                      {x}
                    </span>
                  ))}
                </td>
                <td>
                  <span className={a.situacao === "Analisada" || a.situacao === "Analisado" ? "etiqueta etiqueta-ok" : a.situacao === "Coletada" ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-neutra"}>{a.situacao}</span>
                  {a.data_coleta && <span className="texto-secundario"> {formatarData(a.data_coleta)}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function AbaRevisoes({ viagemId, podeEscrever, versao, onNova }: { viagemId: number; podeEscrever: boolean; versao: number; onNova: () => void }) {
  const [lista, setLista] = useState<Revisao[] | null>(null);
  const [nova, setNova] = useState(false);
  const [erro, setErro] = useState("");
  useEffect(() => {
    lerJson<Revisao[]>(`/navios/viagens/${viagemId}/revisoes`)
      .then(setLista)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [viagemId, versao]);
  return (
    <>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {podeEscrever && (
        <p>
          <button type="button" className="botao botao-principal" onClick={() => setNova(true)}>
            Nova revisão
          </button>
        </p>
      )}
      {lista?.map((r) => (
        <section key={r.id} className="cartao" aria-label={`Revisão ${r.numero}`}>
          <h2>
            Revisão {r.numero} {r.atual ? <span className="etiqueta etiqueta-ok">Atual</span> : <span className="etiqueta etiqueta-neutra">Antiga</span>}
          </h2>
          <p className="texto-secundario">
            Data {formatarData(r.data_revisao)} · cadastrada por {r.cadastrada_por ?? "?"} em {formatarQuando(r.cadastrada_em)}
            {r.nome_arquivo ? ` · ${r.nome_arquivo}` : ""}
          </p>
          {podeEscrever && <BotaoExcluirRevisao viagemId={viagemId} revisao={r} onExcluida={onNova} />}
          <details>
            <summary>{r.tanques.length} tanques</summary>
            <div className="rolagem-horizontal">
              <table className="tabela-dados">
                <thead>
                  <tr>
                    <th>Tanque</th>
                    <th>Produto</th>
                    <th>Toneladas</th>
                    <th>Item</th>
                    <th>TT</th>
                    <th>Destino</th>
                    <th>Load</th>
                  </tr>
                </thead>
                <tbody>
                  {r.tanques.map((t) => (
                    <tr key={t.codigo}>
                      <td>{t.codigo}</td>
                      <td>{t.produto ?? "-"}</td>
                      <td>{t.ton ?? "-"}</td>
                      <td>{t.item ?? "-"}</td>
                      <td>{t.tt ?? "-"}</td>
                      <td>{t.destino ? <DestinoColorido nome={t.destino} cor={corSegura(t.destino_cor)} /> : "-"}</td>
                      <td>{t.loads.join(" / ") || "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </section>
      ))}
      {nova && (
        <NovoNavio
          viagemId={viagemId}
          titulo="Nova revisão"
          onFechar={() => setNova(false)}
          onGravado={() => {
            setNova(false);
            onNova();
          }}
        />
      )}
    </>
  );
}

function AbaHistorico({ viagemId, versao }: { viagemId: number; versao: number }) {
  const [eventos, setEventos] = useState<Evento[] | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    lerJson<Evento[]>(`/navios/viagens/${viagemId}/historico`)
      .then(setEventos)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [viagemId, versao]);
  if (erro)
    return (
      <p className="mensagem-erro" role="alert">
        {erro}
      </p>
    );
  if (!eventos) return <p className="texto-secundario">Carregando...</p>;
  return (
    <ul className="historico-navio" aria-label="Histórico da viagem">
      {eventos.map((e, i) => (
        <li key={i}>
          <span className="texto-secundario">{formatarQuando(e.quando)}</span> <span className="etiqueta etiqueta-neutra">{e.tipo}</span> {e.texto}
          {e.quem && <span className="texto-secundario"> ({e.quem})</span>}
        </li>
      ))}
    </ul>
  );
}
