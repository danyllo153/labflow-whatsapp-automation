import { useCallback, useEffect, useState, type ChangeEvent } from "react";

import { enviarArquivo, enviarJson, lerJson } from "../api";
import EditarLinhasDoLaudo from "../componentes/EditarLinhasDoLaudo";
import NomesNoLaudo from "../componentes/NomesNoLaudo";
import { useSessao } from "../sessao";
import { formatarData } from "../datas";

/**
 * Laudo "Controle de Ciclos de Esterilização" (07 §7; APP-035) e, com `config`, todos os outros laudos: as páginas se
 * preenchem sozinhas com o que foi registrado. "Finalizar laudo" (27/10, antes "marcar como impressa") fecha a folha, que
 * sai com o traço nas linhas vazias e vai para o arquivo. Toda folha, mesmo finalizada, pode ser impressa de novo, editada
 * (volta a "em preenchimento" para corrigir os registros) ou excluída (os registros vão para uma folha nova); editar e
 * refazer pedem um Confirmar. A assinatura (Visto) é à mão. O modelo oficial é enviado pelo Admin e fica no banco.
 */

export interface PaginaDoLaudo {
  id: number;
  numero: number;
  linhas: number;
  capacidade: number;
  cheia: boolean;
  impresso: boolean;
  impresso_por: string | null;
  impresso_em: string | null;
  de: string | null;
  ate: string | null;
  parcial?: boolean;
}

export interface DadosLaudos {
  pode_enviar_modelo: boolean;
  modelo_enviado: boolean;
  modelo_enviado_em: string | null;
  paginas: PaginaDoLaudo[];
  guarda?: string | null; // o prazo de guarda do rodapé do modelo (01/11), ex.: "1 mês"
  vencidas?: number; // finalizadas que passaram do prazo: saem da lista
  editar_linhas?: boolean; // o laudo tem "Editar linhas" (11/12): mudar a data e excluir cada linha da folha em preenchimento
}

function dm(data: string | null): string {
  return formatarData(data);
}

const POR_PAGINA_DO_ARQUIVO = 10;
const POR_PAGINA_DAS_ABERTAS = 10; // folhas em preenchimento por página (15/12): todas aparecem, mais nova primeiro

/** Números das páginas: sempre a 1ª, a última e as vizinhas da atual; o resto vira reticências. */
function numerosDaPaginacao(atual: number, total: number): (number | null)[] {
  const ver = new Set([1, total, atual - 1, atual, atual + 1].filter((n) => n >= 1 && n <= total));
  const ordem = [...ver].sort((a, b) => a - b);
  const saida: (number | null)[] = [];
  ordem.forEach((n, i) => {
    if (i > 0 && n - ordem[i - 1] > 1) saida.push(null);
    saida.push(n);
  });
  return saida;
}

function Paginacao({ rotulo, atual, total, aoMudar }: { rotulo: string; atual: number; total: number; aoMudar: (n: number) => void }) {
  if (total <= 1) return null;
  return (
    <nav className="paginacao-arquivo" aria-label={rotulo}>
      <button type="button" className="botao botao-simples" aria-label="Anterior" disabled={atual <= 1} onClick={() => aoMudar(atual - 1)}>
        ‹
      </button>
      {numerosDaPaginacao(atual, total).map((n, i) =>
        n === null ? (
          <span key={`p${i}`} aria-hidden="true">
            …
          </span>
        ) : (
          <button
            key={n}
            type="button"
            className={n === atual ? "botao" : "botao botao-simples"}
            aria-current={n === atual ? "page" : undefined}
            aria-label={`Ir para a página ${n} da lista`}
            onClick={() => aoMudar(n)}
          >
            {n}
          </button>
        ),
      )}
      <button type="button" className="botao botao-simples" aria-label="Próxima" disabled={atual >= total} onClick={() => aoMudar(atual + 1)}>
        ›
      </button>
      <span>
        Página {atual} de {total}
      </span>
    </nav>
  );
}

interface ConfigDoLaudo {
  base: string; // ex.: "/esterilizacao/laudos"
  titulo: string;
  rotulo: string; // nome da região (leitor de tela) e do campo do modelo
  explicacao: string;
  unidade: string; // "linhas" ou "dias"
  nomes?: string; // laudo com o NOME escolhido por folha ou data (086): o nome em /laudos-nomes
  semFolha?: boolean; // Recebimento FCOJ e NFC (15/12): conta os lotes anteriores ao corte de data e deixa distribuir em folhas
}

export const LAUDO_ESTERILIZACAO: ConfigDoLaudo = {
  base: "/esterilizacao/laudos",
  titulo: "Laudo de ciclos de esterilização",
  rotulo: "Laudo de esterilização",
  explicacao:
    "As linhas se preenchem sozinhas com o que foi registrado (data, material, ciclo, eficiente e o nome de quem registrou o ciclo). A assinatura (Visto) é à mão, na folha impressa.",
  unidade: "linhas", // sem "Quem vai no laudo": cada linha leva quem registrou o ciclo
};

export default function LaudoEsterilizacao({ versao, config = LAUDO_ESTERILIZACAO }: { versao: number; config?: ConfigDoLaudo }) {
  const [dados, setDados] = useState<DadosLaudos | null>(null);
  const [erro, setErro] = useState("");
  const [nomesAbertos, setNomesAbertos] = useState<number | null>(null); // a folha com "Quem vai no laudo" aberto
  const [linhasAbertas, setLinhasAbertas] = useState<number | null>(null); // a folha com "Editar linhas" aberto
  const { pessoa } = useSessao();
  const podeApagar = !!pessoa?.pode.includes("gerenciar_pessoas"); // 01/11: só o Admin apaga a folha de vez

  const [semFolha, setSemFolha] = useState(0);
  const [confirmandoSemFolha, setConfirmandoSemFolha] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<DadosLaudos>(config.base));
      if (config.semFolha) setSemFolha(await lerJson<{ quantidade: number }>(`${config.base}/sem-folha`).then((r) => r.quantidade, () => 0));
    } catch {
      setDados(null); // sem permissão ou sem rede: o laudo é um extra da tela
    }
  }, [config.base, config.semFolha]);

  useEffect(() => {
    void carregar();
  }, [carregar, versao]);

  // o que espera o Confirmar: editar (reabrir) ou refazer uma folha (a rota é a de excluir: a folha sai e os registros vão
  // para uma folha nova; 01/11: "Excluir" confundia, parecia apagar as coletas)
  const [confirmar, setConfirmar] = useState<{ acao: Acao; pagina: PaginaDoLaudo } | null>(null);

  async function acao(id: number, qual: "finalizar" | Acao, comAnalises = false) {
    setErro("");
    try {
      setDados(
        qual === "excluir"
          ? await enviarJson<DadosLaudos>(`${config.base}/${id}`, undefined, "DELETE")
          : await enviarJson<DadosLaudos>(`${config.base}/${id}/${qual}${qual === "apagar" && comAnalises ? "?com_analises=true" : ""}`, undefined),
      );
      setConfirmar(null);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    }
  }

  async function distribuirSemFolha() {
    setErro("");
    try {
      await enviarJson<{ distribuidos: number }>(`${config.base}/distribuir-sem-folha`, undefined);
      setConfirmandoSemFolha(false);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível distribuir.");
    }
  }

  const [apagandoVencidas, setApagandoVencidas] = useState(false);
  const [paginaDoArquivo, setPaginaDoArquivo] = useState(1);
  const [paginaDasAbertas, setPaginaDasAbertas] = useState(1);

  async function apagarVencidas() {
    setErro("");
    try {
      setDados(await enviarJson<DadosLaudos>(`${config.base}/apagar-vencidas`, undefined));
      setApagandoVencidas(false);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível apagar.");
    }
  }

  async function enviarModelo(evento: ChangeEvent<HTMLInputElement>) {
    const arquivo = evento.target.files?.[0];
    if (!arquivo) return;
    setErro("");
    try {
      setDados(await enviarArquivo<DadosLaudos>(`${config.base}/modelo`, arquivo));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível enviar o modelo.");
    } finally {
      evento.target.value = "";
    }
  }

  if (!dados) return null;
  const pendentes = dados.paginas.filter((p) => !p.impresso);
  const arquivo = dados.paginas.filter((p) => p.impresso);
  // Arquivo (29/11): a API só manda as finalizadas dos últimos 30 dias; aqui, 10 por página
  const totalPaginas = Math.max(1, Math.ceil(arquivo.length / POR_PAGINA_DO_ARQUIVO));
  const paginaAtual = Math.min(paginaDoArquivo, totalPaginas);
  const totalDasAbertas = Math.max(1, Math.ceil(pendentes.length / POR_PAGINA_DAS_ABERTAS));
  const atualDasAbertas = Math.min(paginaDasAbertas, totalDasAbertas);
  const abertasDaPagina = pendentes.slice((atualDasAbertas - 1) * POR_PAGINA_DAS_ABERTAS, atualDasAbertas * POR_PAGINA_DAS_ABERTAS);
  const doArquivo = arquivo.slice((paginaAtual - 1) * POR_PAGINA_DO_ARQUIVO, paginaAtual * POR_PAGINA_DO_ARQUIVO);

  return (
    <section className="cartao laudo-esterilizacao" aria-label={config.rotulo}>
      <h2>
        {config.titulo} <span className="contador">{pendentes.length}</span>
      </h2>
      <p className="texto-secundario">{config.explicacao}</p>
      {!dados.modelo_enviado && (
        <p className="aviso-modelo" role="status">
          Sem o modelo oficial: {dados.pode_enviar_modelo ? "envie o PDF do laudo" : "peça ao administrador para enviar o PDF do laudo"}. O PDF sai numa tabela de demonstração.
        </p>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {config.semFolha && semFolha > 0 && (
        <>
          <p className="aviso-modelo" role="status">
            {semFolha === 1 ? "1 lote registrado está sem folha" : `${semFolha} lotes registrados estão sem folha`}: a data {semFolha === 1 ? "dele é anterior" : "deles é anterior"} ao início automático do laudo.
          </p>
          {!confirmandoSemFolha ? (
            <p>
              <button type="button" className="botao botao-simples" onClick={() => setConfirmandoSemFolha(true)}>
                Distribuir lotes sem folha
              </button>
            </p>
          ) : (
            <div className="previa-app" role="group" aria-label="Confirmar: distribuir lotes sem folha">
              <p>
                Distribuir {semFolha === 1 ? "1 lote" : `${semFolha} lotes`} em folhas, do mais antigo para o mais novo? Eles entram nas folhas em preenchimento ou em folhas novas. Folha finalizada não muda.
              </p>
              <div className="acoes-linha">
                <button type="button" className="botao" onClick={() => void distribuirSemFolha()}>
                  Distribuir {semFolha === 1 ? "1 lote" : `${semFolha} lotes`}
                </button>
                <button type="button" className="botao botao-simples" onClick={() => setConfirmandoSemFolha(false)}>
                  Voltar
                </button>
              </div>
            </div>
          )}
        </>
      )}
      {pendentes.length === 0 ? (
        <p className="texto-secundario">Nenhuma página pendente de impressão.</p>
      ) : (
        <ul className="lista-simples">
          {abertasDaPagina.map((p) => (
            <li key={p.id}>
              <div className="linha-turno">
                <span>
                  <strong>Página {p.numero}</strong> · {p.linhas} de {p.capacidade} {config.unidade}
                  {p.de && ` · ${dm(p.de)}${p.ate && p.ate !== p.de ? ` a ${dm(p.ate)}` : ""}`}{" "}
                  <span className={p.cheia ? "etiqueta etiqueta-nao-ok" : "etiqueta etiqueta-pendente"}>
                    {p.cheia ? "Cheia: imprimir" : "Em preenchimento"}
                  </span>
                  {p.parcial && (
                    <>
                      {" "}
                      <span className="etiqueta etiqueta-neutra" title="Falta ler alguma amostra: o PDF sai com as leituras por vir em branco">
                        Em andamento
                      </span>
                    </>
                  )}
                </span>
                <span className="acoes-linha">
                  <a className="acao-laudo" href={`${config.base}/${p.id}/pdf`} target="_blank" rel="noreferrer" aria-label={`Abrir o PDF da página ${p.numero}`}>
                    <IconeAcao nome="pdf" />
                    Abrir PDF
                  </a>
                  <button type="button" className="acao-laudo acao-principal" aria-label={`Finalizar o laudo da página ${p.numero}`} onClick={() => void acao(p.id, "finalizar")}>
                    <IconeAcao nome="finalizar" />
                    Finalizar laudo
                  </button>
                  <button type="button" className="acao-laudo" aria-label={`Refazer a página ${p.numero}`} onClick={() => setConfirmar({ acao: "excluir", pagina: p })}>
                    <IconeAcao nome="refazer" />
                    Refazer folha
                  </button>
                  {dados.editar_linhas && (
                    <button
                      type="button"
                      className="acao-laudo"
                      aria-expanded={linhasAbertas === p.id}
                      aria-label={`Editar linhas da página ${p.numero}`}
                      onClick={() => setLinhasAbertas(linhasAbertas === p.id ? null : p.id)}
                    >
                      Editar linhas
                    </button>
                  )}
                  {config.nomes && (
                    <button
                      type="button"
                      className="acao-laudo"
                      aria-expanded={nomesAbertos === p.id}
                      aria-label={`Quem vai no laudo da página ${p.numero}`}
                      onClick={() => setNomesAbertos(nomesAbertos === p.id ? null : p.id)}
                    >
                      Quem vai no laudo
                    </button>
                  )}
                  {podeApagar && <BotaoApagar pagina={p} aoClicar={() => setConfirmar({ acao: "apagar", pagina: p })} />}
                </span>
              </div>
              {config.nomes && nomesAbertos === p.id && <NomesNoLaudo laudo={config.nomes} paginaId={p.id} />}
              {dados.editar_linhas && linhasAbertas === p.id && <EditarLinhasDoLaudo base={config.base} paginaId={p.id} aoMudar={() => void carregar()} />}
              {confirmar?.pagina.id === p.id && <Confirmar pedido={confirmar} base={config.base} aoConfirmar={(comAnalises) => void acao(p.id, confirmar.acao, comAnalises)} aoVoltar={() => setConfirmar(null)} />}
            </li>
          ))}
        </ul>
      )}
      {pendentes.length > 0 && <Paginacao rotulo="Páginas das folhas em preenchimento" atual={atualDasAbertas} total={totalDasAbertas} aoMudar={setPaginaDasAbertas} />}
      {arquivo.length > 0 && (
        <details className="recolhivel">
          <summary>
            Arquivo ({arquivo.length} {arquivo.length === 1 ? "página finalizada" : "páginas finalizadas"} nos últimos 30 dias){dados.guarda && ` · guardar por no mínimo ${dados.guarda}`}
          </summary>
          <ul className="lista-simples">
            {doArquivo.map((p) => (
              <li key={p.id}>
                <div className="linha-turno">
                  <span>
                    Página {p.numero} · {p.linhas} {config.unidade} · finalizada {p.impresso_em} por {p.impresso_por}
                  </span>
                  <span className="acoes-linha">
                    <a className="acao-laudo" href={`${config.base}/${p.id}/pdf`} target="_blank" rel="noreferrer" aria-label={`Reimprimir a página ${p.numero}`}>
                      <IconeAcao nome="imprimir" />
                      Reimprimir
                    </a>
                    <button type="button" className="acao-laudo" aria-label={`Editar a página ${p.numero}`} onClick={() => setConfirmar({ acao: "reabrir", pagina: p })}>
                      <IconeAcao nome="editar" />
                      Editar
                    </button>
                    <button type="button" className="acao-laudo" aria-label={`Refazer a página ${p.numero}`} onClick={() => setConfirmar({ acao: "excluir", pagina: p })}>
                      <IconeAcao nome="refazer" />
                      Refazer folha
                    </button>
                    {podeApagar && <BotaoApagar pagina={p} aoClicar={() => setConfirmar({ acao: "apagar", pagina: p })} />}
                  </span>
                </div>
                {confirmar?.pagina.id === p.id && <Confirmar pedido={confirmar} base={config.base} aoConfirmar={(comAnalises) => void acao(p.id, confirmar.acao, comAnalises)} aoVoltar={() => setConfirmar(null)} />}
              </li>
            ))}
          </ul>
          <Paginacao rotulo="Páginas do Arquivo" atual={paginaAtual} total={totalPaginas} aoMudar={setPaginaDoArquivo} />
        </details>
      )}
      {(dados.vencidas ?? 0) > 0 && (
        <div className="guarda-laudo">
          <p className="texto-secundario">
            {dados.vencidas === 1 ? "1 folha finalizada passou" : `${dados.vencidas} folhas finalizadas passaram`} do prazo de guarda
            ({dados.guarda ? `mínimo de ${dados.guarda}, ` : ""}conforme o rodapé do modelo) e saiu da lista.
          </p>
          {podeApagar && !apagandoVencidas && (
            <button type="button" className="acao-laudo" onClick={() => setApagandoVencidas(true)}>
              <IconeAcao nome="apagar" />
              Apagar as vencidas
            </button>
          )}
          {apagandoVencidas && (
            <div className="previa-app" role="group" aria-label="Confirmar: apagar as folhas vencidas">
              <p>As folhas vencidas saem do banco de vez. Os registros delas continuam nas telas de análise, fora do laudo.</p>
              <div className="botoes-lado">
                <button type="button" className="botao botao-principal" onClick={() => void apagarVencidas()}>
                  Confirmar
                </button>
                <button type="button" className="botao botao-simples" onClick={() => setApagandoVencidas(false)}>
                  Voltar
                </button>
              </div>
            </div>
          )}
        </div>
      )}
      {dados.pode_enviar_modelo && (
        <div className="modelo-laudo">
          <p className="texto-secundario">
            {dados.modelo_enviado
              ? `Modelo da empresa enviado em ${dados.modelo_enviado_em}.`
              : "Ainda sem o modelo da empresa: o PDF usa uma tabela de demonstração."}
          </p>
          <label className="botao-secundario botao-arquivo">
            {dados.modelo_enviado ? "Trocar o modelo (PDF)" : "Enviar o modelo (PDF)"}
            <input type="file" accept="application/pdf" className="so-leitor" aria-label={config === LAUDO_ESTERILIZACAO ? "Arquivo PDF do modelo do laudo" : `Arquivo PDF do modelo: ${config.rotulo}`} onChange={enviarModelo} />
          </label>
        </div>
      )}
    </section>
  );
}

const ICONES = {
  pdf: "M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9zM14 3v6h6M9 13h6M9 17h4",
  imprimir: "M6 9V3h12v6M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v7H6z",
  finalizar: "M20 6 9 17l-5-5",
  editar: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z",
  refazer: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5",
  apagar: "M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v6M14 11v6",
};

type Acao = "reabrir" | "excluir" | "apagar";

function BotaoApagar({ pagina, aoClicar }: { pagina: PaginaDoLaudo; aoClicar: () => void }) {
  return (
    <button type="button" className="acao-laudo" aria-label={`Apagar a página ${pagina.numero}`} onClick={aoClicar}>
      <IconeAcao nome="apagar" />
      Apagar
    </button>
  );
}

/** Os ícones dos botões do laudo (27/10: "ícones desses botões, por favor"). */
export function IconeAcao({ nome }: { nome: keyof typeof ICONES }) {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICONES[nome]} />
    </svg>
  );
}

function Confirmar({
  pedido,
  base,
  aoConfirmar,
  aoVoltar,
}: {
  pedido: { acao: Acao; pagina: PaginaDoLaudo };
  base: string;
  aoConfirmar: (comAnalises: boolean) => void;
  aoVoltar: () => void;
}) {
  const [junto, setJunto] = useState<{ o_que: string; quantidade: number }[] | null>(null); // "folha e análises": o que sai junto
  const [analises, setAnalises] = useState(false);
  const [recusa, setRecusa] = useState("");
  const [andamento, setAndamento] = useState<number | null>(null); // TAB e Coliformes: amostras da folha ainda em caldo/incubadas (null = o laudo não tem isso)
  const n = pedido.pagina.linhas;

  useEffect(() => {
    if (pedido.acao !== "apagar") return;
    let vivo = true;
    lerJson<{ aplica: boolean; em_andamento: number }>(`${base}/${pedido.pagina.id}/em-andamento`)
      .then((r) => vivo && setAndamento(r.aplica ? r.em_andamento : null))
      .catch(() => vivo && setAndamento(null));
    return () => {
      vivo = false;
    };
  }, [base, pedido.acao, pedido.pagina.id]);

  async function escolherAnalises() {
    setAnalises(true);
    setRecusa("");
    setJunto(null);
    try {
      setJunto((await lerJson<{ junto: { o_que: string; quantidade: number }[] }>(`${base}/${pedido.pagina.id}/apagar-previa`)).junto);
    } catch (e) {
      setRecusa(e instanceof Error ? e.message : "Não foi possível conferir o que sai junto.");
    }
  }

  const apagar = pedido.acao === "apagar";
  return (
    <div className="previa-app" role="group" aria-label={`Confirmar: ${{ excluir: "refazer", reabrir: "editar", apagar: "apagar" }[pedido.acao]} a página ${pedido.pagina.numero}`}>
      <p>
        {apagar
          ? analises
            ? recusa
              ? ""
              : `Apagar a folha ${pedido.pagina.numero} e as análises dela${junto === null ? "…" : junto.length > 0 ? `: saem junto ${junto.map((j) => `${j.quantidade} ${j.o_que}`).join(", ")}` : ""}? Os registros saem das telas de análise e dos painéis. Vai tudo para a Lixeira, e dá para restaurar por 30 dias.`
            : `Apagar a folha ${pedido.pagina.numero} (${n} ${n === 1 ? "linha volta" : "linhas voltam"} a ficar sem folha)? Vai para a Lixeira e dá para restaurar por 30 dias. Os registros continuam nas telas de análise, só ficam fora do laudo.`
          : pedido.acao === "excluir"
          ? `A página ${pedido.pagina.numero} sai da lista e os ${pedido.pagina.linhas} registros dela vão para uma folha nova, para imprimir de novo. Nenhum registro se apaga: para apagar um, exclua-o na tela da análise (o registro ou a coleta).`
          : `A página ${pedido.pagina.numero} volta a "em preenchimento", sem o traço. Corrija os registros na tela da análise e finalize de novo.`}
      </p>
      {apagar && !analises && andamento !== null && (
        <p className="aviso-pulo-texto">
          {andamento > 0
            ? `Esta folha tem ${andamento} amostra${andamento === 1 ? "" : "s"} ainda em caldo/incubadas. "Só a folha" deixa essas amostras nas listas de trabalho; "Folha e análises" tira da lista tudo desta folha (testes, leituras, pendências e "Para fazer"), e volta tudo se restaurar pela Lixeira.`
            : `Esta folha não tem amostras em andamento. "Só a folha" tira só a folha do laudo; "Folha e análises" tira também os registros dela das telas de análise, e volta tudo se restaurar pela Lixeira.`}
        </p>
      )}
      {recusa && (
        <p className="mensagem-erro" role="alert">
          {recusa}
        </p>
      )}
      <div className="botoes-lado">
        {!apagar && (
          <button type="button" className="botao botao-principal" onClick={() => aoConfirmar(false)}>
            Confirmar
          </button>
        )}
        {apagar && !analises && (
          <>
            <button type="button" className="botao botao-principal" onClick={() => aoConfirmar(false)}>
              Só a folha
            </button>
            <button type="button" className="botao botao-perigo" onClick={() => void escolherAnalises()}>
              Folha e análises
            </button>
          </>
        )}
        {apagar && analises && (
          <button type="button" className="botao botao-perigo" disabled={junto === null || !!recusa} onClick={() => aoConfirmar(true)}>
            Apagar a folha e as análises
          </button>
        )}
        <button type="button" className="botao botao-simples" onClick={aoVoltar}>
          Voltar
        </button>
      </div>
    </div>
  );
}
