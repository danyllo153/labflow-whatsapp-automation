import Dica from "../../componentes/Dica";
import { Fragment, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { lerJson } from "../../api";
import { useAtualizacaoAutomatica } from "../../atualizacaoAutomatica";
import { nomeDoApp, useMarca } from "../../marca";
import { useImportarResultados } from "./ImportarResultados";
import { useSessao } from "../../sessao";
import { alternarFabrica, fabricasDe } from "./fabricas";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { BotaoDaLinha, LinhaDeConfirmacao, useExclusaoEmLinha } from "../../componentes/BotaoExcluir";
import { varDaFabrica, VISUAL_DAS_PAGINAS, type Coluna, type DefinicaoDePagina, type Filtro } from "./definicoes";
import { CabecalhoDaPagina } from "../../componentes/CabecalhoDaPagina";
import { classeDaSituacao, formatar, rotuloDaSituacao } from "./formatos";
import { CampoData } from "../../componentes/CampoData";
import Dashboard, { type Linha } from "./Dashboard";
import { BarrasPorSituacao, type ItemDeSituacao } from "../../componentes/Graficos";
import { ROTULO_DO_ESTADO, ROTULO_DO_ESTADO_DROP, agruparLinhas, resumoDasLinhas, type Agrupada, type CelulaDeAnalise, type TipoDeAgrupamento } from "./ladoALado";

/**
 * Página do laboratório em leitura (07 §5; APP-015): filtros com etiquetas removíveis, tabela (cartões no celular),
 * paginação, Exportar Excel e Imprimir só o que está filtrado. Os filtros moram no endereço da página.
 */

interface Pagina {
  total: number;
  pagina: number;
  por_pagina: number;
  linhas: Record<string, unknown>[];
  resumo?: ItemDeSituacao[] | null;
  resumo_coluna?: string | null;
}

// o Chart.js só é baixado nas páginas com gráfico de resultado (26/10)
const GraficoResultado = lazy(() => import("./GraficoResultado"));
const GraficoLotes = lazy(() => import("./GraficoLotes"));
const TabPositivos = lazy(() => import("./TabPositivos"));

const POR_PAGINA = 50;
export const LIMITE_IMPRESSAO = 2000; // mais que isso: o Excel é o caminho
const ATUALIZAR_A_CADA_MS = 60_000;

function filtrosDoEndereco(busca: URLSearchParams, filtros: Filtro[]): Record<string, string> {
  const valores: Record<string, string> = {};
  for (const f of filtros) {
    for (const chave of [f.chave, ...(f.junto ?? [])]) {
      const v = busca.get(chave);
      if (v) valores[chave] = v;
    }
  }
  return valores;
}

function consulta(valores: Record<string, string>, extra: Record<string, string | number> = {}): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(valores)) p.set(k, v);
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v));
  return p.toString();
}

function valorDoFiltro(filtro: Filtro, valor: string, aplicados: Record<string, string> = {}): string {
  if (filtro.tipo === "data") return formatar(valor, "data");
  // navio e viagem (N12): o endereço guarda o número para a API e o nome para a etiqueta
  if (filtro.rotuloDe && aplicados[filtro.rotuloDe]) return aplicados[filtro.rotuloDe];
  return filtro.rotulos?.[valor] ?? valor;
}

export function Celula({ coluna, linha }: { coluna: Coluna; linha: Record<string, unknown> }) {
  const texto = formatar(linha[coluna.chave], coluna.formato);
  if (coluna.formato === "situacao" && texto) return <span className={classeDaSituacao(texto)}>{rotuloDaSituacao(texto)}</span>;
  // fábrica com a cor dos gráficos; fresh e pasteurizado com cor própria (27/10), sempre com o texto
  if (coluna.formato === "fabrica" && texto)
    return (
      <span className="chip-fabrica">
        <i className="quadrado" style={{ background: varDaFabrica(texto) }} aria-hidden="true" />
        {texto}
      </span>
    );
  // o resultado de cada análise na linha do lote: vermelho se Não ok; "…" enquanto não foi lido (27/10)
  if (coluna.formato === "contagem") {
    const situacao = String(linha[`situacao_${coluna.chave}`] ?? "");
    if (!texto) return <span className="texto-secundario" title={situacao || undefined}>…</span>;
    return <span className={situacao === "Não ok" ? "contagem-nao-ok" : undefined}>{texto}</span>;
  }
  // tabelas lado a lado (Tanques e Drops, 27/11): o resultado da análise, ou "Pendente · dd/mm"; etiqueta quando há situação
  if (coluna.formato === "analise") {
    const c = linha[coluna.chave] as CelulaDeAnalise | undefined;
    if (!c) return <span className="texto-secundario">—</span>;
    // Drops: "Concluído" com etiqueta; senão "Para analisar" / "Em análise" com a data prevista
    if (c.situacao && c.estado === "resultado")
      return (
        <>
          <span className={classeDaSituacao(c.situacao)}>{c.situacao}</span> <span className="texto-secundario">{c.texto}</span>
        </>
      );
    if (c.situacao && c.estado)
      return (
        <>
          <span className={`estado-celula estado-${c.estado}`}>{ROTULO_DO_ESTADO_DROP[c.estado]}</span> <span className="texto-secundario">{c.texto}</span>
        </>
      );
    if (c.partes && c.compacta)
      return (
        <span className="celula-pf">
          {c.partes.map((p, i) => (
            <span key={i} className="linha-pf" title={p.dica} aria-label={`${p.prefixo === "P" ? "Pré-leitura" : "Leitura final"}: ${p.dica ?? p.texto}`}>
              <b className="letra-pf" aria-hidden="true">{p.prefixo}</b>
              <span aria-hidden="true" className={p.estado === "resultado" ? (p.nao_ok ? "contagem-nao-ok" : undefined) : `estado-celula estado-${p.estado}`}>
                {p.texto}
              </span>
            </span>
          ))}
        </span>
      );
    if (c.partes)
      return (
        <>
          {c.partes.map((p, i) => (
            <span key={i} className={p.estado === "resultado" ? (p.nao_ok ? "contagem-nao-ok" : undefined) : `estado-celula estado-${p.estado}`}>
              {i > 0 && <span className="texto-secundario"> · </span>}
              {p.prefixo ? `${p.prefixo}: ` : ""}
              {p.texto}
            </span>
          ))}
        </>
      );
    return <span className={c.nao_ok ? "contagem-nao-ok" : undefined}>{c.texto}</span>;
  }
  // Tanques terra: para onde vai o tanque; sem revisão ainda em cinza, sem destino (prévia) "—"
  if (coluna.formato === "destino")
    return !texto ? <span className="texto-secundario">—</span> : texto.endsWith("sem revisão ainda") ? <span className="texto-secundario">{texto}</span> : <>{texto}</>;
  if (coluna.formato === "origem_terra") return !texto ? <span className="texto-secundario">—</span> : <>{texto}</>;
  if (coluna.formato === "tanque_navio")
    return (
      <>
        {texto}
        {linha.navio ? <span className="texto-secundario" style={{ display: "block" }}>{String(linha.navio)}</span> : null}
      </>
    );
  if (coluna.formato === "amostra" && texto) return <span className={`etiqueta ${texto === "Fresh" ? "etiqueta-fresh" : "etiqueta-past"}`}>{texto}</span>;
  return <>{texto}</>;
}

/** `embutida`: dentro da aba Resultados de um app (26/10): sem a faixa do título, e o endereço guarda a aba do app. */
export default function PaginaDeDados({ def, embutida = false }: { def: DefinicaoDePagina; embutida?: boolean }) {
  const marcaApp = useMarca();
  const { pessoa } = useSessao();
  // importar resultados antigos (TAB e Coliformes, 29/11): quem registra resultado; depois de importar, lista e gráfico recarregam
  const [versaoImportacao, setVersaoImportacao] = useState(0);
  const importar = useImportarResultados(def.importar ?? "tab", () => setVersaoImportacao((v) => v + 1));
  const podeImportar = !!def.importar && !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useSearchParams();
  const aplicados = useMemo(() => filtrosDoEndereco(busca, def.filtros), [busca, def.filtros]);
  const pagina = Math.max(1, Number(busca.get("pagina")) || 1);
  // a busca (24/10): texto em qualquer coluna, em todos os registros (a API procura), e segue para o Excel e a impressão
  const termo = (busca.get("busca") ?? "").trim();
  const [texto, setTexto] = useState(termo);
  const comBusca = useMemo(() => (termo ? { ...aplicados, busca: termo } : aplicados), [aplicados, termo]);

  const [rascunho, setRascunho] = useState<Record<string, string>>(aplicados);
  const [filtrosAbertos, setFiltrosAbertos] = useState(false);
  const [dadosDoServidor, setDados] = useState<Pagina | null>(null);
  // lado a lado (27/11): todas as linhas do filtro, agrupadas aqui; a paginação é feita sobre as linhas já agrupadas
  const [agrupado, setAgrupado] = useState<(Agrupada & { cortado: boolean }) | null>(null);
  const [erro, setErro] = useState("");
  const [orientacao, setOrientacao] = useState(def.impressao);
  const [paraImprimir, setParaImprimir] = useState<Record<string, unknown>[] | null>(null);
  const [preparando, setPreparando] = useState(false);
  const [avisoImpressao, setAvisoImpressao] = useState("");
  const [menuImprimir, setMenuImprimir] = useState(false);
  const [dashboard, setDashboard] = useState<{ linhas: Linha[]; total: number } | null>(null);
  const [dashboardAberto, setDashboardAberto] = useState(!!def.resultado || !!def.dashboard?.aberto);
  // o gráfico de resultado vai para a impressão como imagem, em cima da tabela (26/10)
  const canvasDoGrafico = useRef<HTMLCanvasElement | null>(null);
  const [imagemDoGrafico, setImagemDoGrafico] = useState<string | null>(null);

  useEffect(() => setRascunho(aplicados), [aplicados]);
  useEffect(() => setTexto(termo), [termo]);
  useEffect(() => {
    if (texto.trim() === termo) return;
    const t = window.setTimeout(() => irPara(aplicados, 1, texto.trim()), 300);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [texto]);

  /** Todas as linhas do filtro (até LIMITE_IMPRESSAO), numa chamada só: o servidor devolve sem contar nem montar o resumo (leva 3). */
  const lerTodas = useCallback(async () => {
    const parte = await lerJson<Pagina>(`${def.api}?${consulta({ ...comBusca, ...def.fixos }, { tudo: "true", por_pagina: LIMITE_IMPRESSAO })}`);
    return { linhas: parte.linhas, total: parte.total };
  }, [def.api, def.fixos, comBusca]);

  const buscarTodas = lerTodas;

  const resumoGuardado = useRef<{ chave: string; em: number; resumo?: ItemDeSituacao[] | null; resumo_coluna?: string | null } | null>(null);
  // Tanques terra tem a sua própria tabela (Coleta | Análise | Tanque | Navio e Normal | Stress); Tanques navio segue a de sempre
  const tipoAgrupar: TipoDeAgrupamento | undefined = def.agrupar === "tanques" && def.fixos?.origem === "Terra" ? "tanques-terra" : def.agrupar === "tanques" && def.fixos?.origem === "Navio" ? "tanques-navio" : def.agrupar;
  const paginaDoServidor = def.agrupar ? 1 : pagina; // agrupado: a página é fatiada aqui, sem buscar de novo
  const carregar = useCallback(async () => {
    try {
      if (def.agrupar) {
        const { linhas, total } = await lerTodas();
        setAgrupado({ ...agruparLinhas(tipoAgrupar as TipoDeAgrupamento, linhas), cortado: total > linhas.length });
        setErro("");
        return;
      }
      // o resumo por situação só é pedido de novo quando o filtro muda ou já passou o intervalo da atualização: ao só trocar de
      // página, o do servidor (que conta o filtro todo) continua valendo, e a API não recalcula (resumo=false)
      const chave = JSON.stringify([def.api, comBusca, def.fixos, versaoImportacao]);
      const guardado = resumoGuardado.current;
      const reaproveitar = !!guardado && guardado.chave === chave && Date.now() - guardado.em < ATUALIZAR_A_CADA_MS - 1000;
      const nova = await lerJson<Pagina>(
        `${def.api}?${consulta({ ...comBusca, ...def.fixos }, { pagina: paginaDoServidor, por_pagina: POR_PAGINA, ...(reaproveitar ? { resumo: "false" } : {}) })}`,
      );
      if (reaproveitar && guardado) {
        nova.resumo = guardado.resumo;
        nova.resumo_coluna = guardado.resumo_coluna;
      } else {
        resumoGuardado.current = { chave, em: Date.now(), resumo: nova.resumo, resumo_coluna: nova.resumo_coluna };
      }
      setDados(nova);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar a página.");
    }
  }, [def.api, def.agrupar, tipoAgrupar, def.fixos, comBusca, paginaDoServidor, lerTodas, versaoImportacao]);

  useAtualizacaoAutomatica(carregar, ATUALIZAR_A_CADA_MS);

  function irPara(valores: Record<string, string>, novaPagina = 1, novoTermo = termo) {
    const limpos = Object.fromEntries(Object.entries(valores).filter(([, v]) => v.trim() !== ""));
    const manter = embutida ? Object.fromEntries(["aba", "tabela"].flatMap((k) => (busca.get(k) ? [[k, busca.get(k) as string]] : []))) : {};
    setBusca(consulta({ ...manter, ...(novoTermo ? { ...limpos, busca: novoTermo } : limpos) }, novaPagina > 1 ? { pagina: novaPagina } : {}));
  }

  function aplicar(evento: FormEvent) {
    evento.preventDefault();
    irPara(rascunho);
    setFiltrosAbertos(false);
  }

  function tirar(chave: string) {
    const resto = { ...aplicados };
    for (const k of [chave, ...(def.filtros.find((f) => f.chave === chave)?.junto ?? [])]) delete resto[k];
    irPara(resto);
  }


  // o Dashboard acompanha o filtro da tela (pedido de 25/10)
  useEffect(() => {
    if (!dashboardAberto || def.resultado) return;
    let vivo = true;
    buscarTodas().then(
      (r) => vivo && setDashboard(r),
      () => vivo && setDashboard({ linhas: [], total: 0 }),
    );
    return () => {
      vivo = false;
    };
  }, [dashboardAberto, buscarTodas, def.resultado]);

  async function imprimir() {
    setAvisoImpressao("");
    if (dados && dados.total > LIMITE_IMPRESSAO) {
      setAvisoImpressao(`São ${dados.total} linhas: para imprimir, filtre até ${LIMITE_IMPRESSAO} ou use o Excel.`);
      return;
    }
    setPreparando(true);
    try {
      const { linhas: bruto, total: totalDoFiltro } = await buscarTodas();
      if (totalDoFiltro > bruto.length) {
        // agrupado: as linhas de origem passam do limite (antes lia tudo, página por página); melhor avisar que imprimir pela metade
        setAvisoImpressao(`São ${totalDoFiltro} linhas: para imprimir, filtre até ${LIMITE_IMPRESSAO} ou use o Excel.`);
        return;
      }
      const todas = def.agrupar ? agruparLinhas(tipoAgrupar as TipoDeAgrupamento, bruto).linhas : bruto;
      let imagem: string | null = null;
      try {
        imagem = dashboardAberto && canvasDoGrafico.current ? canvasDoGrafico.current.toDataURL("image/png") : null;
      } catch {
        imagem = null; // sem o desenho (ex.: navegador sem canvas), imprime só a tabela
      }
      setImagemDoGrafico(imagem);
      setParaImprimir(todas);
    } catch (e) {
      setAvisoImpressao(e instanceof Error ? e.message : "Não foi possível preparar a impressão.");
    } finally {
      setPreparando(false);
    }
  }

  // Com as linhas prontas, abre a janela de impressão do navegador; ao fechar, volta à tela normal.
  useEffect(() => {
    if (!paraImprimir) return;
    const fim = () => setParaImprimir(null);
    window.addEventListener("afterprint", fim, { once: true });
    window.print();
    return () => window.removeEventListener("afterprint", fim);
  }, [paraImprimir]);

  // com o agrupamento, a página mostrada é uma fatia das linhas agrupadas e o resumo é contado nelas
  const dados = useMemo<Pagina | null>(() => {
    if (!def.agrupar) return dadosDoServidor;
    if (!agrupado) return null;
    const resumo = resumoDasLinhas(agrupado.linhas);
    return {
      total: agrupado.linhas.length,
      pagina,
      por_pagina: POR_PAGINA,
      linhas: agrupado.linhas.slice((pagina - 1) * POR_PAGINA, pagina * POR_PAGINA),
      resumo,
      resumo_coluna: "situacao",
    };
  }, [def.agrupar, dadosDoServidor, agrupado, pagina]);
  const colunas = def.agrupar && agrupado ? agrupado.colunas : def.colunas;
  const totalPaginas = dados ? Math.max(1, Math.ceil(dados.total / POR_PAGINA)) : 1;
  const etiquetas = def.filtros.filter((f) => aplicados[f.chave]);
  // a fábrica à vista, em pílulas (26/10): o filtro mais usado no recebimento e no embarque, sem abrir o funil
  const filtroFabrica = def.filtros.find((f) => f.chave === "fabrica" && f.tipo === "opcoes");
  // "Digitados hoje" (pílula ligada/desligada junto das fábricas): só os lotes com resultado gravado hoje
  const filtroHoje = def.filtros.find((f) => f.tipo === "alternar");
  const descritos = [...(termo ? [`Busca: ${termo}`] : []), ...etiquetas.map((f) => `${f.rotulo}: ${valorDoFiltro(f, aplicados[f.chave], aplicados)}`)];
  const textoDosFiltros = descritos.length ? descritos.join(" · ") : "Sem filtro (todos os registros)";

  const acoes = (
    <>
      {(def.resultado || def.dashboard) && (
        <Dica texto={def.resultado ? "Mostra ou esconde o gráfico do resultado, com o filtro da tela" : "Mostra ou esconde o gráfico com o filtro da tela: colunas ou tendência"}>
          <button type="button" className="botao botao-secundario" aria-pressed={dashboardAberto} onClick={() => setDashboardAberto(!dashboardAberto)}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
            </svg>
            Gráfico
          </button>
        </Dica>
      )}
      <Dica texto="Baixa o Excel só com o que está filtrado">
        <a className="botao-icone" aria-label="Exportar Excel" href={`${def.api}/excel?${consulta({ ...comBusca, ...def.fixos })}`} download>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
            <path d="M14 3v6h6M9 13l6 6M15 13l-6 6" />
          </svg>
        </a>
      </Dica>
      {podeImportar && importar.botoes}
      <div className="menu-imprimir">
        <Dica texto="Imprime a lista com o filtro atual (você escolhe o papel)">
          <button
            type="button"
            className="botao-icone"
            aria-label="Imprimir"
            aria-expanded={menuImprimir}
            onClick={() => setMenuImprimir(!menuImprimir)}
            disabled={preparando || !dados}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M6 9V3h12v6M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2" />
              <rect x="6" y="14" width="12" height="7" />
            </svg>
          </button>
        </Dica>
        {menuImprimir && (
          <div className="menu-imprimir-opcoes" role="group" aria-label="Papel">
            {(["em pé", "deitado"] as const).map((o) => (
              <button
                key={o}
                type="button"
                aria-pressed={orientacao === o}
                onClick={() => {
                  setOrientacao(o);
                  setMenuImprimir(false);
                  void imprimir();
                }}
              >
                A4 {o}
              </button>
            ))}
          </div>
        )}
      </div>
    </>
  );

  return (
    <section className="pagina-dados">
      <div className="so-tela">
        {embutida ? (
          <div className="barra-da-tabela">
            <h2>{def.titulo}</h2>
            <div className="acoes-icone">{acoes}</div>
          </div>
        ) : (
          <CabecalhoDaPagina
            icone={VISUAL_DAS_PAGINAS[def.caminho]?.icone ?? "coletas"}
            cor={VISUAL_DAS_PAGINAS[def.caminho]?.cor ?? "geral"}
            titulo={def.titulo}
            descricao={def.descricao}
            acoes={acoes}
          />
        )}
        {preparando && <p className="texto-secundario">Preparando a impressão...</p>}

        <div className="busca-com-filtro">
          <label className="busca-redonda">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
            <input
              type="search"
              aria-label={`Pesquisar em ${def.titulo}`}
              placeholder="Pesquisar load, lote, tanque, navio, nome..."
              maxLength={60}
              value={texto}
              onChange={(e) => setTexto(e.target.value)}
            />
          </label>
          <button
            type="button"
            className="botao-filtro"
            aria-label="Filtros"
            aria-expanded={filtrosAbertos}
            onClick={() => setFiltrosAbertos(!filtrosAbertos)}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M4 6h16M7 12h10M10 18h4" />
            </svg>
            {etiquetas.length > 0 && <span className="abas-contador">{etiquetas.length}</span>}
          </button>
        </div>
        <div className="linha-pilulas">
        {filtroFabrica && (
          <div className="seletor-de-tabela pilulas-fabrica" role="group" aria-label="Fábrica">
            {["", ...(filtroFabrica.opcoes ?? [])].map((f) => (
              <button
                key={f || "todas"}
                type="button"
                aria-pressed={f ? fabricasDe(aplicados.fabrica).includes(f) : !aplicados.fabrica}
                onClick={() => irPara({ ...aplicados, fabrica: alternarFabrica(aplicados.fabrica, f) })}
              >
                {f || "Todas as fábricas"}
              </button>
            ))}
          </div>
        )}
        {filtroHoje && (
          <div className="seletor-de-tabela pilulas-fabrica" role="group" aria-label={filtroHoje.rotulo}>
            <button
              type="button"
              aria-pressed={aplicados[filtroHoje.chave] === "true"}
              onClick={() => {
                const resto = { ...aplicados };
                if (resto[filtroHoje.chave] === "true") delete resto[filtroHoje.chave];
                else resto[filtroHoje.chave] = "true";
                irPara(resto);
              }}
            >
              {filtroHoje.rotulo}
            </button>
          </div>
        )}
        </div>
        {avisoImpressao && (
          <p className="mensagem-erro" role="alert">
            {avisoImpressao}
          </p>
        )}

        {filtrosAbertos && (
          <form className="cartao formulario-filtros" onSubmit={aplicar} aria-label="Filtros">
            <div className="grade-filtros">
              {def.filtros.filter((f) => f !== filtroFabrica && f.tipo !== "oculto" && f.tipo !== "alternar").map((f) =>
                f.tipo === "navio" ? (
                  <div key={f.chave} className="campo-navio-viagem">
                    <SeletorNavioViagem
                      valor={rascunho.viagem_id ? Number(rascunho.viagem_id) : null}
                      navioInicial={rascunho.navio_id ? Number(rascunho.navio_id) : null}
                      soEmAndamento={false}
                      todasAsViagens
                      onNavio={(navio) =>
                        setRascunho((r) => ({ ...r, navio_id: navio ? String(navio.id) : "", navio_nome: navio?.nome ?? "", viagem_id: "", viagem_nome: "" }))
                      }
                      onChange={(v) => setRascunho((r) => ({ ...r, viagem_id: v ? String(v.id) : "", viagem_nome: v ? v.viagem : "" }))}
                    />
                  </div>
                ) : (
                <label key={f.chave} className="campo">
                  {f.rotulo}
                  {f.tipo === "opcoes" ? (
                    <select value={rascunho[f.chave] ?? ""} onChange={(e) => setRascunho({ ...rascunho, [f.chave]: e.target.value })}>
                      <option value="">Todos</option>
                      {f.opcoes?.map((o) => (
                        <option key={o} value={o}>
                          {f.rotulos?.[o] ?? o}
                        </option>
                      ))}
                    </select>
                  ) : (
                    f.tipo === "data" ? (
                      <CampoData aria-label={f.rotulo} value={rascunho[f.chave] ?? ""} onChange={(e) => setRascunho({ ...rascunho, [f.chave]: e.target.value })} />
                    ) : (
                    <input
                      type={f.tipo === "numero" ? "number" : "text"}
                      inputMode={f.tipo === "numero" ? "numeric" : undefined}
                      placeholder={f.dica}
                      value={rascunho[f.chave] ?? ""}
                      onChange={(e) => setRascunho({ ...rascunho, [f.chave]: e.target.value })}
                    />
                    )
                  )}
                </label>
                ),
              )}
            </div>
            <div className="botoes-lado">
              <button type="submit" className="botao botao-principal">
                Filtrar
              </button>
              <button type="button" className="botao botao-simples" onClick={() => irPara({})}>
                Limpar filtros
              </button>
            </div>
          </form>
        )}

        {etiquetas.length > 0 && (
          <ul className="etiquetas-filtro" aria-label="Filtros usados">
            {etiquetas.map((f) => (
              <li key={f.chave}>
                {f.rotulo}: <strong>{valorDoFiltro(f, aplicados[f.chave], aplicados)}</strong>
                <button type="button" aria-label={`Limpar filtro ${f.rotulo}`} onClick={() => tirar(f.chave)}>
                  x
                </button>
              </li>
            ))}
          </ul>
        )}

        {podeImportar && importar.painel}

        {erro && (
          <div className="cartao" role="alert">
            <p className="mensagem-erro">{erro}</p>
            <button type="button" className="botao botao-simples" onClick={() => void carregar()}>
              Tentar de novo
            </button>
          </div>
        )}
        {!dados && !erro && <p className="carregando">Carregando...</p>}

        {/* "Por situação" e o gráfico lado a lado no computador (varredura de 28/11); no resto, um embaixo do outro */}
        <div className={def.resultado?.tipo === "positivos" ? "resultados-topo resultados-topo-positivos" : "resultados-topo"}>
        {dados && !erro && !def.semResumo && dados.resumo && dados.resumo.length > 0 && dados.total > 0 && (
          <section className="cartao" aria-label="Por situação">
            <h2>
              {dados.resumo_coluna === "status" ? "Por status" : "Por situação"} <span className="contador">{dados.total}</span>
            </h2>
            <BarrasPorSituacao
              itens={dados.resumo}
              escolhido={dados.resumo_coluna ? aplicados[dados.resumo_coluna] : undefined}
              aoEscolher={
                !def.agrupar && dados.resumo_coluna && def.filtros.some((f) => f.chave === dados.resumo_coluna)
                  ? (rotulo) => {
                      const chave = dados.resumo_coluna as string;
                      irPara(aplicados[chave] === rotulo ? Object.fromEntries(Object.entries(aplicados).filter(([k]) => k !== chave)) : { ...aplicados, [chave]: rotulo });
                    }
                  : undefined
              }
            />
          </section>
        )}

        {dashboardAberto && def.resultado && (
          <Suspense fallback={<p className="carregando">Montando o gráfico...</p>}>
            {def.resultado.tipo === "positivos" ? (
              <TabPositivos key={versaoImportacao} teste={def.resultado.teste} aoDesenhar={(c) => (canvasDoGrafico.current = c)} />
            ) : def.resultado.tipo === "lotes" ? (
              <GraficoLotes api={def.api} consulta={consulta({ ...comBusca, ...def.fixos })} aoDesenhar={(c) => (canvasDoGrafico.current = c)} />
            ) : (
              <GraficoResultado
                formaInicial="bar"
                api={def.resultado.api ?? def.api}
                consulta={consulta({ ...comBusca, ...def.fixos })}
                rotuloData={def.resultado.data}
                aoDesenhar={(c) => (canvasDoGrafico.current = c)}
              />
            )}
          </Suspense>
        )}
        {dashboardAberto &&
          !def.resultado &&
          (dashboard ? (
            <Dashboard def={def} linhas={dashboard.linhas} total={dashboard.total} inicial={def.dashboard} aoFechar={() => setDashboardAberto(false)} />
          ) : (
            <p className="carregando">Montando o dashboard...</p>
          ))}
        </div>

        {dados && !erro && (
          <>
            <p className="texto-secundario">
              {dados.total === 1 ? "1 registro" : `${dados.total} registros`}
              {dados.total > 0 && ` · página ${pagina} de ${totalPaginas}`}
            </p>
            {agrupado?.cortado && def.agrupar && (
              <p className="texto-secundario" role="status">
                Mostrando os {LIMITE_IMPRESSAO} registros mais recentes do filtro: filtre por período para ver o resto.
              </p>
            )}
            {(tipoAgrupar === "tanques-terra" || tipoAgrupar === "tanques-navio") && dados.linhas.length > 0 && <LegendaPF />}
            {dados.linhas.length === 0 ? (
              <div className="cartao">
                <p>Nenhum registro com esses filtros.</p>
              </div>
            ) : (
              <Tabela
                colunas={colunas}
                linhas={dados.linhas}
                link={def.linkDaLinha}
                excluir={pessoa?.pode.includes("usar_lixeira") ? def.excluirLinha : undefined}
                aoExcluir={() => void carregar()}
              />
            )}
            {totalPaginas > 1 && (
              <nav className="paginacao" aria-label="Páginas da lista">
                <button type="button" className="botao-secundario" disabled={pagina <= 1} onClick={() => irPara(aplicados, pagina - 1)}>
                  Anterior
                </button>
                <span>
                  {pagina} de {totalPaginas}
                </span>
                <button type="button" className="botao-secundario" disabled={pagina >= totalPaginas} onClick={() => irPara(aplicados, pagina + 1)}>
                  Próxima
                </button>
              </nav>
            )}
          </>
        )}
      </div>

      {paraImprimir && (
        <div className="so-impressao" data-testid="impressao">
          {/* só o tamanho do papel muda por página; margem e "Página X de Y" ficam no estilos.css */}
          <style>{`@page { size: A4 ${orientacao === "deitado" ? "landscape" : "portrait"}; }`}</style>
          <h1>{nomeDoApp(marcaApp)} · {def.titulo}</h1>
          <p>
            {textoDosFiltros}
            <br />
            {paraImprimir.length} registros · impresso em{" "}
            {formatar(new Date().toISOString(), "dataHora")}
          </p>
          {imagemDoGrafico && <img className="grafico-impressao" src={imagemDoGrafico} alt="Gráfico do resultado com o filtro da tela" />}
          <Tabela colunas={colunas} linhas={paraImprimir} />
        </div>
      )}
    </section>
  );
}

/** A legenda da tabela de Tanques terra: o que é P e F, o que a data sozinha quer dizer e as siglas das colunas. */
function LegendaPF() {
  return (
    <ul className="legenda-pf" aria-label="Legenda da tabela">
      <li><b className="letra-pf">P</b> pré-leitura</li>
      <li><b className="letra-pf">F</b> leitura final</li>
      <li>Só a data, ainda sem leitura:</li>
      {(["para_ler", "em_analise", "atrasado"] as const).map((e) => (
        <li key={e}>
          <span className={`estado-celula estado-${e}`}>dd/mm</span> {ROTULO_DO_ESTADO[e].toLowerCase()}
        </li>
      ))}
      <li className="texto-secundario">Prof. = profundidade · Sup. = superfície</li>
    </ul>
  );
}

/** Cabeçalho em dois níveis quando há colunas com `grupo`: o grupo (Normal, Stress) em cima, atravessando as colunas dele. */
function CabecalhoDaTabela({ colunas }: { colunas: Coluna[] }) {
  if (!colunas.some((c) => c.grupo)) {
    return (
      <thead>
        <tr>
          {colunas.map((c) => (
            <th key={c.chave} scope="col">
              {c.rotulo}
            </th>
          ))}
        </tr>
      </thead>
    );
  }
  const alto: { chave: string; grupo?: string; coluna?: Coluna; largura: number }[] = [];
  for (const c of colunas) {
    const ultimo = alto[alto.length - 1];
    if (c.grupo && ultimo?.grupo === c.grupo) ultimo.largura += 1;
    else alto.push({ chave: c.chave, grupo: c.grupo, coluna: c.grupo ? undefined : c, largura: 1 });
  }
  return (
    <thead>
      <tr>
        {alto.map((g) =>
          g.coluna ? (
            <th key={g.chave} scope="col" rowSpan={2}>
              {g.coluna.rotulo}
            </th>
          ) : (
            <th key={g.chave} scope="colgroup" colSpan={g.largura} className="grupo-de-colunas">
              {g.grupo}
            </th>
          ),
        )}
      </tr>
      <tr>
        {colunas
          .filter((c) => c.grupo)
          .map((c) => (
            <th key={c.chave} scope="col" className={ehPrimeiraDoGrupo(colunas, c) ? "inicio-de-grupo" : undefined}>
              {c.rotulo}
            </th>
          ))}
      </tr>
    </thead>
  );
}

function ehPrimeiraDoGrupo(colunas: Coluna[], c: Coluna): boolean {
  const i = colunas.indexOf(c);
  return !!c.grupo && (i === 0 || colunas[i - 1].grupo !== c.grupo);
}

function Tabela({
  colunas: colunasDaPagina,
  linhas,
  link,
  excluir,
  aoExcluir,
}: {
  colunas: Coluna[];
  linhas: Record<string, unknown>[];
  link?: (l: Record<string, unknown>) => string;
  excluir?: DefinicaoDePagina["excluirLinha"];
  aoExcluir?: () => void;
}) {
  const exclusao = useExclusaoEmLinha();
  const colunas = excluir ? [...colunasDaPagina, { chave: "__acoes", rotulo: "Ações" }] : colunasDaPagina;
  const agrupada = colunas.some((c) => c.grupo);
  const tabela = (
    <table className={agrupada ? "tabela-dados tabela-normal-stress" : "tabela-dados"}>
      <CabecalhoDaTabela colunas={colunas} />
      <tbody>
        {linhas.map((linha, n) => {
          const alvo = excluir?.(linha) ?? null;
          return (
            <Fragment key={n}>
          <tr>
            {colunas.map((c) => (
              <td
                key={c.chave}
                data-rotulo={c.grupo ? `${c.grupo} · ${c.rotulo}` : c.rotulo}
                className={[c.principal ? "principal" : "", ehPrimeiraDoGrupo(colunas, c) ? "inicio-de-grupo" : ""].filter(Boolean).join(" ") || undefined}
              >
                {c.chave === "__acoes" ? (
                  alvo && <BotaoDaLinha oQue={alvo.oQue} aoClicar={() => exclusao.abrir(n)} />
                ) : c.principal && link ? (
                  <Link to={link(linha)}>
                    <Celula coluna={c} linha={linha} />
                  </Link>
                ) : (
                  <Celula coluna={c} linha={linha} />
                )}
              </td>
            ))}
          </tr>
          {alvo && exclusao.aberta(n) && (
            <LinhaDeConfirmacao
              colunas={colunas.length}
              tipo={alvo.tipo}
              id={alvo.id}
              oQue={alvo.oQue}
              aoExcluir={() => {
                exclusao.fechar();
                aoExcluir?.();
              }}
              aoCancelar={exclusao.fechar}
            />
          )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
  return <div className={agrupada ? "tabela-rolavel" : "tabela-rolagem"}>{tabela}</div>;
}
