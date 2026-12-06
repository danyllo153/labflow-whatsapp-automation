import { CampoData } from "../componentes/CampoData";
import { AVISO_FOLHA_FINALIZADA, FormularioDeCorrecao } from "../componentes/BotaoCorrigir";
import BotaoExcluir from "../componentes/BotaoExcluir";
import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../componentes/CabecalhoDaPagina";

import { enviarArquivo, enviarJson, lerJson } from "../api";
import LaudoEsterilizacao from "./LaudoEsterilizacao";
import { formatarData } from "../datas";

/**
 * Meios de cultura e lotes (07 §7.4; APP-036): o recebimento e a aceitação de cada lote de OSA, PDA, PCA e Wort, e o
 * lote EM USO de cada meio. O lote em uso não é sempre o mais novo e um antigo pode voltar a ser usado: basta tocar em
 * "Usar este". O laudo LAB/090 tem uma folha por meio. O Admin carrega o histórico em papel uma vez, por um CSV.
 */

interface Periodo {
  desde: string;
  ate: string | null;
}

interface Lote {
  id: number;
  lote: string;
  recebido_em: string;
  conservacao: string;
  ph: string;
  observacao: string | null;
  quem: string;
  em_uso: boolean;
  usos: Periodo[];
}

interface DoMeio {
  meio: string;
  em_uso: { lote_id: number; lote: string; desde: string; quem: string } | null;
  lotes: Lote[];
}

export interface MeiosELotes {
  pode_registrar: boolean;
  pode_importar: boolean;
  meios: DoMeio[];
}

const USO_DO_MEIO: Record<string, string> = {
  OSA: "C.T. de concentrado e NFC",
  PDA: "B.L. de concentrado, NFC e águas",
  PCA: "C.T. das águas (processo, baias, linhas)",
  Wort: "fungos psicrotróficos dos tanques de NFC",
};

function dma(data: string): string {
  return formatarData(data);
}

function mensagem(e: unknown, padrao: string): string {
  return e instanceof Error ? e.message : padrao;
}

export default function MeiosLotes() {
  const [dados, setDados] = useState<MeiosELotes | null>(null);
  const [meio, setMeio] = useState("OSA");
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<MeiosELotes>("/meios"));
      setErro("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar os meios."));
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  function mudou(novo: MeiosELotes) {
    // trocou o lote em uso: avisa que a incubação e leitura passa a usar o lote novo daqui para frente (pedido de 25/10)
    const trocados = novo.meios.filter((m) => {
      const antes = dados?.meios.find((a) => a.meio === m.meio)?.em_uso?.lote;
      return m.em_uso && m.em_uso.lote !== antes;
    });
    setAviso(
      trocados.length > 0
        ? trocados.map((m) => `Daqui para frente, a incubação e leitura usa o lote ${m.em_uso?.lote} de ${m.meio}.`).join(" ")
        : "",
    );
    setDados(novo);
    setVersao((v) => v + 1);
  }

  const atual = dados?.meios.find((m) => m.meio === meio);
  const abas = [{ aba: "principal", rotulo: "Lotes" }, ...(dados?.pode_registrar ? [{ aba: "laudo", rotulo: "Laudo" }] : [])];
  const [aba, irPara] = useAba(abas);
  return (
    <section>
      <CabecalhoDaPagina icone="meios" cor="rotina" titulo="Meios de cultura (lotes)" descricao="O lote em uso de cada meio, os lotes recebidos e o laudo de cada meio." />
      <AbasDaPagina titulo="Meios de cultura" abas={abas} aba={aba} irPara={irPara} />
      {erro && (
        <div className="cartao" role="alert">
          <p className="mensagem-erro">{erro}</p>
        </div>
      )}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {aviso && (
        <p className="aviso-lote" role="status">
          {aviso}
        </p>
      )}
      {dados && (
        <>
          <div className="cartoes-numeros" role="group" aria-label="Meio">
            {dados.meios.map((m) => (
              <button
                key={m.meio}
                type="button"
                className={`cartao-numero cartao-meio meio-${m.meio.toLowerCase()}${m.meio === meio ? " ativo" : ""}`}
                aria-pressed={m.meio === meio}
                onClick={() => setMeio(m.meio)}
              >
                {/* só o nome do meio, na cor dele (27/10); o lote em uso aparece embaixo, ao tocar */}
                <span className="nome-do-meio">{m.meio}</span>
              </button>
            ))}
          </div>
          {atual && aba === "principal" && (
            <>
              <section className="cartao" aria-label={`Lote em uso de ${atual.meio}`}>
                <h2>{atual.meio} · lote em uso</h2>
                <p className="texto-secundario">{USO_DO_MEIO[atual.meio]}</p>
                {atual.em_uso ? (
                  <>
                    <p>
                      <strong>{atual.em_uso.lote}</strong> desde {atual.em_uso.desde} (marcado por {atual.em_uso.quem})
                    </p>
                    {dados.pode_registrar && <CorrigirDesde key={`${atual.meio}-${atual.em_uso.desde}`} meio={atual.meio} aoMudar={mudou} />}
                  </>
                ) : (
                  <p>Nenhum lote marcado em uso. Clique em "Usar este" num lote abaixo.</p>
                )}
              </section>
              {dados.pode_registrar && <NovoLote meio={atual.meio} aoGravar={mudou} />}
              <ListaDeLotes doMeio={atual} pode={dados.pode_registrar} aoMudar={mudou} aoExcluir={() => void carregar()} />
            </>
          )}
          {atual && aba === "laudo" && (
            <>
              {dados.pode_registrar && (
                <LaudoEsterilizacao
                  versao={versao}
                  config={{
                    base: `/laudos/meios-${atual.meio}`,
                    titulo: `Laudo de meios de cultura · ${atual.meio}`,
                    rotulo: `Laudo de meios de cultura ${atual.meio}`,
                    explicacao: "Uma folha por meio, 33 lotes por folha. Em \"Quem vai no laudo\" você escolhe o Analista / Responsável; a assinatura é à mão.",
                    unidade: "lotes",
                    nomes: `meios-${atual.meio}`,
                  }}
                />
              )}
            </>
          )}
          {aba === "principal" && dados.pode_importar && <Importar aoImportar={() => void carregar()} />}
        </>
      )}
    </section>
  );
}

function NovoLote({ meio, aoGravar }: { meio: string; aoGravar: (d: MeiosELotes) => void }) {
  const hoje = new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
  const [lote, setLote] = useState("");
  const [recebido, setRecebido] = useState(hoje);
  const [conservacao, setConservacao] = useState("OK");
  const [ph, setPh] = useState("OK");
  const [observacao, setObservacao] = useState("");
  const [usar, setUsar] = useState(false);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function gravar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    try {
      aoGravar(await enviarJson<MeiosELotes>("/meios", { meio, lote, recebido_em: recebido, conservacao, ph, observacao, usar }));
      setLote("");
      setObservacao("");
      setUsar(false);
    } catch (e) {
      setErro(mensagem(e, "Não foi possível cadastrar."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao" onSubmit={gravar} aria-label={`Novo lote de ${meio}`}>
      <h2>Lote recebido · {meio}</h2>
      <div className="linha-formulario">
        <label className="campo">
          Número do lote
          <input maxLength={30} value={lote} onChange={(e) => setLote(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Recebido em
          <CampoData max={hoje} value={recebido} onChange={(e) => setRecebido(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Estado de conservação
          <select value={conservacao} onChange={(e) => setConservacao(e.target.value)}>
            <option>OK</option>
            <option>Não ok</option>
          </select>
        </label>
        <label className="campo campo-hora">
          pH
          <select value={ph} onChange={(e) => setPh(e.target.value)}>
            <option>OK</option>
            <option>Não ok</option>
          </select>
        </label>
      </div>
      <label className="campo">
        Observação (opcional)
        <input maxLength={200} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
      </label>
      <label className="marcar-feito lote-em-uso">
        <input type="checkbox" checked={usar} onChange={(e) => setUsar(e.target.checked)} /> Já passa a ser o lote em uso
      </label>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <button type="submit" className="botao botao-principal" disabled={enviando || !lote.trim()}>
        Cadastrar lote
      </button>
    </form>
  );
}

function ListaDeLotes({ doMeio, pode, aoMudar, aoExcluir }: { doMeio: DoMeio; pode: boolean; aoMudar: (d: MeiosELotes) => void; aoExcluir: () => void }) {
  const [erro, setErro] = useState("");
  const [corrigindo, setCorrigindo] = useState<number | null>(null);
  const [aviso, setAviso] = useState<{ id: number; texto: string } | null>(null);

  async function usar(id: number) {
    setErro("");
    try {
      aoMudar(await enviarJson<MeiosELotes>(`/meios/${id}/usar`, undefined));
    } catch (e) {
      setErro(mensagem(e, "Não foi possível trocar o lote em uso."));
    }
  }

  return (
    <div className="cartao" aria-label={`Lotes de ${doMeio.meio}`}>
      <h2>
        Lotes de {doMeio.meio} <span className="contador">{doMeio.lotes.length}</span>
      </h2>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {doMeio.lotes.length === 0 ? (
        <p className="texto-secundario">Nenhum lote cadastrado.</p>
      ) : (
        <ul className="lista-simples">
          {doMeio.lotes.map((l) => (
            <li key={l.id}>
              <div className="linha-turno">
                <span>
                  <strong>{l.lote}</strong> · recebido em {dma(l.recebido_em)} · conservação {l.conservacao} · pH {l.ph}
                  {l.observacao && ` · ${l.observacao}`}
                  {l.em_uso && (
                    <>
                      {" "}
                      <span className="etiqueta etiqueta-ok">Em uso</span>
                    </>
                  )}
                </span>
                {pode && (
                  <span className="acoes-linha">
                    {!l.em_uso && (
                      <button type="button" className="link-botao" aria-label={`Usar o lote ${l.lote}`} onClick={() => void usar(l.id)}>
                        Usar este
                      </button>
                    )}
                    <button type="button" className="link-botao link-excluir" aria-label={`Corrigir o lote ${l.lote}`} onClick={() => (setAviso(null), setCorrigindo(l.id))}>
                      Corrigir
                    </button>
                    <BotaoExcluir tipo="lotes_meio" id={l.id} oQue={`o lote ${l.lote}`} aoExcluir={aoExcluir} />
                  </span>
                )}
              </div>
              {aviso?.id === l.id && corrigindo !== l.id && (
                <p className="texto-secundario aviso-folha-finalizada" role="status">
                  {aviso.texto}
                </p>
              )}
              {corrigindo === l.id && (
                <FormularioDeCorrecao
                  tipo="lotes_meio"
                  id={l.id}
                  oQue={`o lote ${l.lote}`}
                  campos={[
                    { chave: "lote", rotulo: "Lote", valor: l.lote, maxLength: 30 },
                    { chave: "recebido_em", rotulo: "Recebido em", valor: l.recebido_em, tipo: "date" },
                    { chave: "conservacao", rotulo: "Conservação", valor: l.conservacao, maxLength: 20 },
                    { chave: "ph", rotulo: "pH", valor: l.ph, maxLength: 20 },
                    { chave: "observacao", rotulo: "Observação", valor: l.observacao ?? "", maxLength: 200 },
                  ]}
                  aoCorrigir={(r) => {
                    setCorrigindo(null);
                    setAviso(r.folha_finalizada ? { id: l.id, texto: AVISO_FOLHA_FINALIZADA } : null);
                    aoExcluir();
                  }}
                  aoCancelar={() => setCorrigindo(null)}
                />
              )}
              {l.usos.length > 0 && (
                <span className="texto-secundario">
                  Usado: {l.usos.map((u) => (u.ate ? `${u.desde} a ${u.ate}` : `desde ${u.desde}`)).join("; ")}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

interface PreviaImportacao {
  total: number;
  entram: number;
  ja_existiam: number;
  com_erro: number;
  erros: { linha: number; motivo: string }[];
}

function Importar({ aoImportar }: { aoImportar: () => void }) {
  const [resultado, setResultado] = useState("");
  const [erro, setErro] = useState("");
  const [previa, setPrevia] = useState<{ texto: string; dados: PreviaImportacao } | null>(null);
  const [gravando, setGravando] = useState(false);

  // 1º passo: só lê o arquivo e pede a prévia ao servidor; nada é gravado aqui.
  async function escolher(evento: ChangeEvent<HTMLInputElement>) {
    const arquivo = evento.target.files?.[0];
    if (!arquivo) return;
    setErro("");
    setResultado("");
    setPrevia(null);
    try {
      const texto = await arquivo.text();
      const dados = await enviarArquivo<PreviaImportacao>("/meios/importar/previa", new Blob([texto], { type: "text/csv" }));
      setPrevia({ texto, dados });
    } catch (e) {
      setErro(mensagem(e, "Não foi possível ler a planilha."));
    } finally {
      evento.target.value = "";
    }
  }

  // 2º passo: só depois do Confirmar o servidor grava.
  async function confirmar() {
    if (!previa) return;
    setGravando(true);
    setErro("");
    try {
      const r = await enviarArquivo<{ importados: number; ja_existiam: number; erros: string[] }>(
        "/meios/importar",
        new Blob([previa.texto], { type: "text/csv" }),
      );
      if (r.erros.length) setErro(`Nada foi gravado: ${r.erros.join("; ")}`);
      else setResultado(`${r.importados} lote(s) importado(s), ${r.ja_existiam} já estavam cadastrados.`);
      setPrevia(null);
      aoImportar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível importar."));
    } finally {
      setGravando(false);
    }
  }

  return (
    <div className="cartao modelo-laudo" aria-label="Importar histórico">
      <h2>Importar histórico de lotes (planilha CSV)</h2>
      <p className="texto-secundario">Uma vez só: escolha a planilha do histórico em papel. Antes de gravar, você vê quantas linhas entram e quais têm erro. Lotes já cadastrados não se repetem.</p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {resultado && <p role="status">{resultado}</p>}
      {previa && (
        <div role="region" aria-label="Prévia da importação">
          <p role="status">
            Vão entrar {previa.dados.entram} linha(s), {previa.dados.com_erro} com erro
            {previa.dados.ja_existiam > 0 ? `; ${previa.dados.ja_existiam} já cadastrada(s) serão puladas` : ""}.
          </p>
          {previa.dados.erros.length > 0 && (
            <>
              <ul>
                {previa.dados.erros.map((x) => (
                  <li key={`${x.linha}-${x.motivo}`}>
                    Linha {x.linha}: {x.motivo}
                  </li>
                ))}
              </ul>
              <p className="texto-secundario">Corrija a planilha e escolha de novo: com erro, nada é gravado.</p>
            </>
          )}
        </div>
      )}
      <div className="botoes-lado" role="group" aria-label="Ações da importação">
        <label className="botao-secundario botao-arquivo">
          Escolher a planilha
          <input type="file" accept=".csv,text/csv" className="so-leitor" aria-label="Arquivo CSV do histórico de lotes" onChange={escolher} />
        </label>
        <button type="button" className="botao botao-principal" disabled={!previa || gravando || previa.dados.com_erro > 0 || previa.dados.entram === 0} onClick={() => void confirmar()}>
          Confirmar importação
        </button>
        {previa && (
          <button type="button" className="botao-secundario" disabled={gravando} onClick={() => setPrevia(null)}>
            Cancelar
          </button>
        )}
      </div>
    </div>
  );
}

/** O lote já era usado antes de ser marcado no app: a data de início volta para o dia certo (laudo de incubação). */
function CorrigirDesde({ meio, aoMudar }: { meio: string; aoMudar: (d: MeiosELotes) => void }) {
  const [aberto, setAberto] = useState(false);
  const [desde, setDesde] = useState("");
  const [erro, setErro] = useState("");

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setErro("");
    try {
      aoMudar(await enviarJson<MeiosELotes>(`/meios/${meio}/em-uso-desde`, { desde }, "PUT"));
      setAberto(false);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível corrigir a data.");
    }
  }

  if (!aberto) {
    return (
      <button type="button" className="link-botao" onClick={() => setAberto(true)}>
        Já era usado antes? Corrigir a data de início
      </button>
    );
  }
  return (
    <form className="corrigir-horario" onSubmit={salvar} aria-label={`Corrigir desde quando o lote de ${meio} está em uso`}>
      <p className="texto-secundario">
        Os dias a partir desta data passam a mostrar este lote no laudo de incubação. Outro lote marcado em uso depois desta data
        (por engano) deixa de valer; antes dela, vale o que estava marcado ou o último lote recebido.
      </p>
      <label className="campo campo-hora">
        Em uso desde
        <CampoData required value={desde} onChange={(e) => setDesde(e.target.value)} />
      </label>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <div className="botoes-lado">
        <button type="submit" className="botao botao-principal" disabled={!desde}>
          Salvar a data
        </button>
        <button type="button" className="botao botao-simples" onClick={() => setAberto(false)}>
          Cancelar
        </button>
      </div>
    </form>
  );
}
