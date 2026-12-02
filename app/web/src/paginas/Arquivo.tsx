import { CampoData } from "../componentes/CampoData";
import { Fragment, useCallback, useEffect, useState, type FormEvent } from "react";

import { AbasDaPagina, CabecalhoDaPagina } from "../componentes/CabecalhoDaPagina";
import { enviarArquivo, enviarJson, lerJson } from "../api";
import { AVISO_FOLHA_FINALIZADA, LinhaDeCorrecao } from "../componentes/BotaoCorrigir";
import { BotaoDaLinha, LinhaDeConfirmacao, useExclusaoEmLinha } from "../componentes/BotaoExcluir";
import { useSessao } from "../sessao";
import { dm } from "../componentes/SeletorDeDias";
import { CartaoDeCaixa, LegendaDeCaixas, type DadosDoCartao } from "../componentes/CartaoDeCaixa";
import { AcoesDeDescarte, BagsDaCaixa, ConfigurarFaixas } from "./ArquivoCaixas";
import { hojeEmSaoPaulo, mensagem, Numeros, PreviaDaGravacao, SoQuemGrava, useGravacao } from "./analises/comum";
import LaudoEsterilizacao, { IconeAcao } from "./LaudoEsterilizacao";

// Os laudos da contra-amostra (26/10), como o papel: a folha impressa fecha com o traço nas linhas vazias.
const LAUDO_CONTRA_EMBARQUE = {
  base: "/laudos/contra-embarque",
  titulo: "Laudo da contra-amostra do embarque",
  rotulo: "Laudo da contra-amostra do embarque",
  explicacao: "Uma folha por caixa de navio: os loads de FCOJ (com a quantidade de amostras) e os potes de NFC dos tanques, com a data de descarte; o navio vai em letra grande na Observação.",
  unidade: "linhas",
};
const LAUDO_CONTRA_RECEBIMENTO = {
  base: "/laudos/contra-recebimento",
  titulo: "Laudo da contra-amostra do recebimento",
  rotulo: "Laudo da contra-amostra do recebimento",
  explicacao: "Uma folha corrida, na ordem em que os loads foram arquivados: caixa, load, lotes e a data de descarte.",
  unidade: "loads",
};

/**
 * Arquivo de contra-amostras (PB21, migration 105 do bot; spec 11): as caixas de navio, do recebimento (as faixas vêm do Admin › Faixas) e dos
 * tanques de terra (caixa = número do tanque), o que tem em cada uma e quando vence. O vencido fica em vermelho (ninguém é
 * avisado). Arquivar o recebimento e descartar usam as mesmas funções do bot, com a prévia e um Confirmar.
 */

type Tipo = "navio" | "recebimento" | "tanque";

export interface Caixa {
  tipo: Tipo;
  numero: number;
  familia: string | null;
  navio: string | null;
  viagem: string | null;
  itens: number;
  amostras: number;
  descarte_em: string | null;
  situacao: "Disponível" | "Em uso" | "Vencida";
  itens_vencidos: number;
  ultima_amostra?: string | null; // caixa de navio (PB24): a última amostra do navio
  inicio_em?: string | null; // a data inicial: escolhida à mão ou a última amostra + 5 dias
  inicio_fixado?: boolean;
  da_planilha?: boolean; // veio da planilha (carga inicial): o laudo é o PDF pronto que se sobe nela (01/11)
  laudo_pdf?: boolean; // já tem o PDF do laudo
  pendentes?: number; // bags, potes e FCOJ que ainda esperam alguém marcar "Arquivado" (P03, 02/12)
}

interface Arquivo {
  caixas: Caixa[];
  sugerida_recebimento: number | null;
  pode_gravar: boolean;
}

interface Item {
  item: string;
  descricao: string;
  navio: string | null;
  viagem: string | null;
  tanque: string | null;
  load: string | null;
  lotes: string | null;
  quantidade: number | null;
  data_ref: string | null;
  data_descarte: string | null;
  situacao: "Arquivado" | "Vencido" | "Descartado";
  descartado_em: string | null;
  ref_id: number | null;
  pendente_arquivar?: boolean; // bag, pote e FCOJ só contam como arquivados depois que alguém marca
  arquivado_por?: string | null;
  arquivado_em?: string | null;
}

// o que cada item da caixa é na Lixeira (o laudo de FCOJ do navio nasce do embarque, que não se exclui por aqui)
const TIPO_NA_LIXEIRA: Record<string, string> = { bag: "arquivo_amostras", pote: "arquivo_amostras", recebimento: "arquivo_recebimento", carga: "arquivo_navios" };

type Aba = "vencidas" | Tipo | "faixas" | "laudo";

const ABAS: { aba: Aba; rotulo: string }[] = [
  { aba: "vencidas", rotulo: "Para descartar" },
  { aba: "navio", rotulo: "Navios" },
  { aba: "recebimento", rotulo: "Recebimento" },
  { aba: "tanque", rotulo: "Tanques terra" },
  { aba: "faixas", rotulo: "Faixas" },
  { aba: "laudo", rotulo: "Laudo" },
];

const NOME_DO_TIPO: Record<Tipo, string> = { navio: "Navio", recebimento: "Recebimento", tanque: "Tanque terra" };

const dataBr = (d: string | null) => (d ? `${dm(d)}/${d.slice(0, 4)}` : "-");

const estadoDaCaixa = (c: Caixa): DadosDoCartao["estado"] => (c.situacao === "Disponível" ? "livre" : c.situacao === "Vencida" ? "vencida" : "ocupada");

/** O que o cartão de uma caixa mostra: o número, a quantidade em destaque, o embarque (navio e viagem) e o prazo. */
function dadosDoCartao(c: Caixa, comTipo: boolean): DadosDoCartao {
  const base: DadosDoCartao = { estado: estadoDaCaixa(c), titulo: String(c.numero), sobre: comTipo ? NOME_DO_TIPO[c.tipo] : undefined, descarte: c.descarte_em };
  if (c.tipo === "navio") {
    return { ...base, rotulo: c.navio ? `${c.navio} ${c.viagem ?? ""}`.trim() : undefined, quantidade: c.amostras > 0 ? c.amostras : null, unidade: c.amostras === 1 ? "amostra" : "amostras" };
  }
  if (c.tipo === "tanque") return { ...base, quantidade: c.itens, unidade: c.itens === 1 ? "bag" : "bags" };
  return { ...base, quantidade: c.itens, unidade: c.itens === 1 ? "load" : "loads" };
}

function GradeDeCaixas({ caixas, escolhida, aoEscolher, comTipo }: { caixas: Caixa[]; escolhida: Caixa | null; aoEscolher: (c: Caixa) => void; comTipo?: boolean }) {
  return (
    <ul className="grade-caixas" aria-label="Caixas">
      {caixas.map((c) => (
        <li key={`${c.tipo}-${c.numero}`}>
          <CartaoDeCaixa
            dados={dadosDoCartao(c, !!comTipo)}
            pressionado={escolhida?.tipo === c.tipo && escolhida.numero === c.numero}
            rotuloAcessivel={`Caixa ${c.numero}, ${NOME_DO_TIPO[c.tipo]}, ${c.situacao}`}
            aoClicar={() => aoEscolher(c)}
          />
        </li>
      ))}
    </ul>
  );
}

/** Navios: uma seção por faixa (família), com o título da faixa e as caixas dela. */
function SecoesDeNavios({ caixas, escolhida, aoEscolher }: { caixas: Caixa[]; escolhida: Caixa | null; aoEscolher: (c: Caixa) => void }) {
  const faixas = new Map<string, Caixa[]>();
  for (const c of caixas) faixas.set(c.familia ?? "Sem faixa", [...(faixas.get(c.familia ?? "Sem faixa") ?? []), c]);
  return (
    <>
      {[...faixas.entries()].map(([nome, lista]) => {
        const numeros = lista.map((c) => c.numero);
        const ocupadas = lista.filter((c) => c.situacao !== "Disponível").length;
        return (
          <section key={nome} className="secao-caixas" aria-label={`Faixa de ${nome}`}>
            <h3>
              {nome}{" "}
              <small>
                caixas {Math.min(...numeros)} a {Math.max(...numeros)} · {ocupadas} ocupada(s), {lista.length - ocupadas} livre(s)
              </small>
            </h3>
            <GradeDeCaixas caixas={lista} escolhida={escolhida} aoEscolher={aoEscolher} />
          </section>
        );
      })}
    </>
  );
}

export default function ArquivoDeContraAmostras() {
  const { pessoa } = useSessao();
  const [dados, setDados] = useState<Arquivo | null>(null);
  const [erro, setErro] = useState("");
  const [aba, setAba] = useState<Aba>("vencidas");
  const [escolhida, setEscolhida] = useState<Caixa | null>(null);

  const carregar = useCallback(async () => {
    try {
      const novo = await lerJson<Arquivo>("/arquivo");
      setDados(novo);
      setEscolhida((e) => (e ? novo.caixas.find((c) => c.tipo === e.tipo && c.numero === e.numero) ?? null : null));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar o arquivo.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  const vencidas = dados?.caixas.filter((c) => c.situacao === "Vencida") ?? [];
  const daAba = aba === "vencidas" ? vencidas : (dados?.caixas.filter((c) => c.tipo === aba) ?? []);
  // a busca (load ou navio) abre a caixa achada na aba dela
  const abrir = (tipo: Tipo, numero: number) => {
    const c = dados?.caixas.find((x) => x.tipo === tipo && x.numero === numero);
    if (!c) return;
    setAba(tipo);
    setEscolhida(c);
  };
  const pode = !!dados?.pode_gravar && !!pessoa?.pode.includes("registrar_analise");

  return (
    <section className="pagina-arquivo">
      <CabecalhoDaPagina
        icone="arquivo"
        cor="rotina"
        titulo="Arquivo de contra-amostras"
        descricao="As caixas de navio, do recebimento e dos tanques de terra, o que tem em cada uma e quando vence. O que venceu fica em vermelho."
      />
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {dados && (
        <>
          <Numeros
            itens={[
              { rotulo: "Para descartar", valor: vencidas.length, tom: vencidas.length ? "nao-ok" : "hoje" },
              { rotulo: "Em uso", valor: dados.caixas.filter((c) => c.situacao === "Em uso").length, tom: "neutro" },
              { rotulo: "Livres", valor: dados.caixas.filter((c) => c.situacao === "Disponível").length, tom: "ok" },
            ]}
          />
          <BuscaDeLoad aoAbrir={abrir} />
          <AbasDaPagina
            titulo="Arquivo"
            abas={ABAS.filter((a) => (a.aba !== "laudo" || pode) && (a.aba !== "faixas" || !!pessoa?.pode.includes("configurar_turnos"))).map((a) => ({ ...a, contador: a.aba === "vencidas" ? vencidas.length : undefined }))}
            aba={aba}
            irPara={(a) => {
              setAba(a as Aba);
              setEscolhida(null);
            }}
          />
          {aba === "recebimento" && (
            <SoQuemGrava pode={pode}>
              <ArquivarRecebimento sugerida={dados.sugerida_recebimento} aoGravar={() => void carregar()} />
            </SoQuemGrava>
          )}
          {aba === "laudo" && pode && (
            <>
              <LaudoEsterilizacao versao={0} config={LAUDO_CONTRA_RECEBIMENTO} />
              <LaudoEsterilizacao versao={0} config={LAUDO_CONTRA_EMBARQUE} />
            </>
          )}
          {escolhida?.tipo === "tanque" && <BagsDaCaixa caixa={escolhida} pode={pode} aoFechar={() => setEscolhida(null)} aoMudar={() => void carregar()} />}
          {escolhida && escolhida.tipo !== "tanque" && <ConteudoDaCaixa caixa={escolhida} pode={pode} aoFechar={() => setEscolhida(null)} aoMudar={() => void carregar()} />}
          {aba === "faixas" && <ConfigurarFaixas aoMudar={() => void carregar()} />}
          {aba !== "laudo" && aba !== "faixas" && (
            <>
              {daAba.length > 0 && <LegendaDeCaixas itens={daAba.map((c) => ({ estado: estadoDaCaixa(c), descarte: c.descarte_em }))} />}
              {daAba.length === 0 ? (
                <p className="texto-secundario">{aba === "vencidas" ? "Nada vencido: nenhuma caixa para descartar." : "Nenhuma caixa cadastrada."}</p>
              ) : aba === "navio" ? (
                <SecoesDeNavios caixas={daAba} escolhida={escolhida} aoEscolher={setEscolhida} />
              ) : (
                <GradeDeCaixas caixas={daAba} escolhida={escolhida} aoEscolher={setEscolhida} comTipo={aba === "vencidas"} />
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}

function ConteudoDaCaixa({ caixa, pode, aoFechar, aoMudar }: { caixa: Caixa; pode: boolean; aoFechar: () => void; aoMudar: () => void }) {
  const [itens, setItens] = useState<Item[] | null>(null);
  const [historico, setHistorico] = useState(false);
  const [erro, setErro] = useState("");
  const g = useGravacao("/arquivo/descartar", () => aoMudar());
  const exclusao = useExclusaoEmLinha();
  const [corrigindo, setCorrigindo] = useState<number | null>(null);
  const [avisoDaFolha, setAvisoDaFolha] = useState("");
  const [versao, setVersao] = useState(0);
  const recarregarCaixa = () => (setVersao((v) => v + 1), aoMudar());
  const [erroMarca, setErroMarca] = useState("");
  const [marcando, setMarcando] = useState(false);

  /** "Arquivado" só quando a pessoa marca: grava quem e quando (P03). Sem prévia: é um clique de conferência. */
  async function marcar(url: string, corpo: Record<string, unknown>) {
    setMarcando(true);
    setErroMarca("");
    try {
      await enviarJson(url, corpo);
      recarregarCaixa();
    } catch (e) {
      setErroMarca(mensagem(e, "Não foi possível marcar como arquivado."));
    } finally {
      setMarcando(false);
    }
  }

  useEffect(() => {
    let vivo = true;
    setItens(null);
    lerJson<{ itens: Item[] }>(`/arquivo/${caixa.tipo}/${caixa.numero}${historico ? "?descartados=true" : ""}`).then(
      (r) => vivo && setItens(r.itens),
      (e) => vivo && setErro(e instanceof Error ? e.message : "Não foi possível abrir a caixa."),
    );
    return () => {
      vivo = false;
    };
  }, [caixa, historico, versao]);

  // o laudo de contra-amostra da caixa (navio e recebimento; o tanque não tem)
  const [folhas, setFolhas] = useState<FolhaDoLaudo[] | null>(null);
  useEffect(() => {
    let vivo = true;
    setFolhas(null);
    if (caixa.tipo !== "tanque")
      lerJson<FolhaDoLaudo[]>(`/arquivo/${caixa.tipo}/${caixa.numero}/laudo`).then(
        (r) => vivo && setFolhas(r),
        () => vivo && setFolhas([]),
      );
    return () => {
      vivo = false;
    };
  }, [caixa]);

  const titulo = `Caixa ${caixa.numero} · ${NOME_DO_TIPO[caixa.tipo]}${caixa.navio ? ` · ${caixa.navio} ${caixa.viagem ?? ""}` : ""}`;
  return (
    <article className="cartao conteudo-caixa" aria-label={titulo}>
      <h2>
        {titulo}{" "}
        <span className={caixa.situacao === "Vencida" ? "etiqueta etiqueta-nao-ok" : caixa.situacao === "Em uso" ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-ok"}>
          {caixa.situacao === "Disponível" ? "Livre" : caixa.situacao}
        </span>
      </h2>
      <p className="texto-secundario">
        {caixa.tipo === "navio"
          ? `A caixa sai inteira quando tudo vence${caixa.descarte_em ? `: ${dataBr(caixa.descarte_em)}` : ""}. NFC vence 1 ano e FCOJ 2 anos depois da data inicial.`
          : caixa.tipo === "recebimento"
            ? "Cada load vence 7 dias depois de arquivado; descartar tira só o que venceu."
            : "Cada bag vence 1 ano depois da coleta; descartar tira só o que venceu."}
      </p>
      <dl className="ficha-caixa">
        {caixa.tipo === "navio" && (
          <div>
            <dt>Embarque</dt>
            <dd>{caixa.navio ? `${caixa.navio} ${caixa.viagem ?? ""}`.trim() : "caixa livre"}</dd>
          </div>
        )}
        <div>
          <dt>{caixa.tipo === "recebimento" ? "Loads" : caixa.tipo === "tanque" ? "Bags" : "Amostras"}</dt>
          <dd>{caixa.tipo === "navio" ? caixa.amostras : caixa.itens}</dd>
        </div>
        <div>
          <dt>{caixa.tipo === "navio" ? "Descarte da caixa" : "Próximo descarte"}</dt>
          <dd>{dataBr(caixa.descarte_em)}</dd>
        </div>
        {!!caixa.pendentes && (
          <div>
            <dt>Pendentes para arquivar</dt>
            <dd>{caixa.pendentes}</dd>
          </div>
        )}
      </dl>
      {caixa.tipo === "navio" && caixa.navio && <DataInicialDoNavio caixa={caixa} pode={pode} aoMudar={aoMudar} />}
      {erro && <p className="mensagem-erro">{erro}</p>}
      {!itens && !erro && <p className="carregando">Carregando...</p>}
      {avisoDaFolha && (
        <p className="texto-secundario aviso-folha-finalizada" role="status">
          {avisoDaFolha}
        </p>
      )}
      {itens && itens.length === 0 && <p className="texto-secundario">Caixa vazia.</p>}
      {itens && itens.length > 0 && (
        <div className="tabela-rolavel">
          <table className="tabela-arquivo">
            <thead>
              <tr>
                <th>O quê</th>
                <th>Load / lotes</th>
                <th>Qtd.</th>
                <th>{caixa.tipo === "recebimento" ? "Arquivado" : "Coleta / embarque"}</th>
                <th>Descarte</th>
                <th>Situação</th>
                {pode && <th>Ações</th>}
              </tr>
            </thead>
            <tbody>
              {itens.map((i, n) => (
                <Fragment key={n}>
                <tr className={i.situacao === "Vencido" ? "linha-vencida" : i.situacao === "Descartado" ? "linha-descartada" : undefined}>
                  <td>{i.descricao}</td>
                  <td>{[i.load, i.lotes && `lotes ${i.lotes}`].filter(Boolean).join(" · ") || "-"}</td>
                  <td>{i.quantidade ?? "-"}</td>
                  <td>{dataBr(i.data_ref)}</td>
                  <td>{dataBr(i.data_descarte)}</td>
                  <td>
                    {i.situacao === "Descartado" && i.descartado_em ? `Descartado em ${i.descartado_em}` : i.situacao}
                    {i.pendente_arquivar && i.situacao !== "Descartado" && (
                      <>
                        {" "}
                        <span className="etiqueta etiqueta-pendente">Pendente para arquivar</span>
                      </>
                    )}
                    {i.situacao !== "Descartado" && !i.pendente_arquivar && i.arquivado_em && (
                      <span className="texto-secundario"> · arquivado {i.arquivado_por ? `por ${i.arquivado_por} ` : ""}em {i.arquivado_em}</span>
                    )}
                  </td>
                  {pode && (
                    <td className="acoes-celula">
                      {i.pendente_arquivar && i.situacao !== "Descartado" && i.ref_id !== null && (
                        <button type="button" className="link-botao" disabled={marcando} aria-label={`Marcar como arquivado o item ${i.descricao}`} onClick={() => void marcar("/arquivo/marcar-arquivado", { item: i.item, ref_id: i.ref_id })}>
                          Marcar arquivado
                        </button>
                      )}
                      {i.item === "recebimento" && i.ref_id !== null && (
                        <button type="button" className="link-botao link-excluir" aria-label={`Corrigir o item ${i.descricao}`} onClick={() => (setAvisoDaFolha(""), setCorrigindo(n))}>
                          Corrigir
                        </button>
                      )}
                      {TIPO_NA_LIXEIRA[i.item] && i.ref_id !== null && <BotaoDaLinha oQue={`o item ${i.descricao}`} aoClicar={() => exclusao.abrir(n)} />}
                    </td>
                  )}
                </tr>
                {corrigindo === n && i.item === "recebimento" && i.ref_id !== null && (
                  <LinhaDeCorrecao
                    colunas={7}
                    tipo="arquivo_recebimento"
                    id={i.ref_id}
                    oQue={`o item ${i.descricao}`}
                    campos={[
                      { chave: "caixa", rotulo: "Caixa (das faixas do recebimento)", valor: String(caixa.numero), tipo: "number" },
                      { chave: "data_arquivada", rotulo: "Arquivado em", valor: i.data_ref ?? "", tipo: "date" },
                    ]}
                    aoCorrigir={(r, enviados) => {
                      setCorrigindo(null);
                      const movido = enviados.caixa && Number(enviados.caixa) !== caixa.numero ? `Movido para a caixa ${enviados.caixa}.` : "";
                      setAvisoDaFolha([movido, r.folha_finalizada ? AVISO_FOLHA_FINALIZADA : ""].filter(Boolean).join(" "));
                      void recarregarCaixa();
                    }}
                    aoCancelar={() => setCorrigindo(null)}
                  />
                )}
                {exclusao.aberta(n) && TIPO_NA_LIXEIRA[i.item] && i.ref_id !== null && (
                  <LinhaDeConfirmacao
                    colunas={7}
                    tipo={TIPO_NA_LIXEIRA[i.item]}
                    id={i.ref_id}
                    oQue={`o item ${i.descricao}`}
                    aoExcluir={() => (exclusao.fechar(), void recarregarCaixa())}
                    aoCancelar={exclusao.fechar}
                  />
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {erroMarca && (
        <p className="mensagem-erro" role="alert">
          {erroMarca}
        </p>
      )}
      <div className="botoes-lado acoes-caixa">
        {pode && !!caixa.pendentes && (
          <button type="button" className="botao botao-principal" disabled={marcando} onClick={() => void marcar("/arquivo/marcar-caixa", { tipo: caixa.tipo, numero: caixa.numero })}>
            Marcar tudo como arquivado
          </button>
        )}
        {pode && caixa.situacao === "Vencida" && !g.previa && (
          <button type="button" className="botao botao-principal" disabled={g.enviando} onClick={() => void g.ver({ tipo: caixa.tipo, numero: caixa.numero })}>
            Descartar o que venceu
          </button>
        )}
        <button type="button" className="botao-secundario" onClick={() => setHistorico((h) => !h)} aria-pressed={historico}>
          {historico ? "Esconder descartados" : "Ver descartados"}
        </button>
        {/* 01/11: a caixa da planilha abre o PDF do laudo que foi subido nela */}
        {caixa.da_planilha && caixa.laudo_pdf && (
          <a className="botao-secundario" href={`/arquivo/navio/${caixa.numero}/laudo-pdf`} target="_blank" rel="noreferrer">
            <IconeAcao nome="pdf" /> Laudo
          </a>
        )}
        {caixa.da_planilha && pode && <SubirLaudoPdf caixa={caixa} aoMudar={aoMudar} />}
        {/* 01/11: no lugar do Imprimir (que imprimia a tela), o laudo de contra-amostra onde a caixa está */}
        {folhas?.map((f, i) => (
          <a key={f.pagina_id} className="botao-secundario" href={`/laudos/${f.laudo}/${f.pagina_id}/pdf`} target="_blank" rel="noreferrer">
            <IconeAcao nome="pdf" /> {folhas.length > 1 ? `Laudo (folha ${i + 1})` : "Laudo"}
            {!f.finalizada && " · em preenchimento"}
          </a>
        ))}
        <button type="button" className="botao botao-simples" onClick={aoFechar}>
          Fechar
        </button>
      </div>
      <PreviaDaGravacao g={g} titulo="Descartar" />
      {caixa.tipo !== "tanque" && <AcoesDeDescarte tipo={caixa.tipo} numero={caixa.numero} ocupada={caixa.situacao !== "Disponível"} pode={pode} aoMudar={recarregarCaixa} />}
    </article>
  );
}

/** A data inicial da caixa de navio (PB24, 01/11): a última amostra do navio + 5 dias, ou a escolhida à mão; dela contam o
 * 1 ano do pote e os 2 anos do FCOJ. Escolher ou voltar à automática mostra a prévia com o descarte e pede Confirmar. */
function DataInicialDoNavio({ caixa, pode, aoMudar }: { caixa: Caixa; pode: boolean; aoMudar: () => void }) {
  const [editando, setEditando] = useState(false);
  const [data, setData] = useState(caixa.inicio_em ?? "");
  const g = useGravacao("/arquivo/data-inicial", () => {
    setEditando(false);
    aoMudar();
  });
  const origem = caixa.inicio_fixado
    ? "escolhida à mão"
    : caixa.ultima_amostra
      ? `última amostra em ${dataBr(caixa.ultima_amostra)} + 5 dias`
      : "";
  return (
    <div className="data-inicial-navio">
      <p>
        <strong>Data inicial:</strong> {caixa.inicio_em ? dataBr(caixa.inicio_em) : "sem amostra registrada"}
        {origem && <span className="texto-secundario"> ({origem})</span>}
      </p>
      {pode && !editando && !g.previa && (
        <div className="botoes-lado">
          <button type="button" className="botao-secundario" onClick={() => setEditando(true)}>
            Data inicial
          </button>
          {caixa.inicio_fixado && (
            <button type="button" className="botao-secundario" disabled={g.enviando} onClick={() => void g.ver({ numero: caixa.numero, data: null })}>
              Voltar à automática
            </button>
          )}
        </div>
      )}
      {pode && editando && !g.previa && (
        <form
          className="linha-formulario"
          aria-label="Escolher a data inicial"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (data) void g.ver({ numero: caixa.numero, data });
          }}
        >
          <label className="campo">
            Data inicial
            <CampoData value={data} required onChange={(e) => setData(e.target.value)} />
          </label>
          <button type="submit" className="botao botao-principal" disabled={g.enviando || !data}>
            Ver o descarte
          </button>
          <button type="button" className="botao botao-simples" onClick={() => setEditando(false)}>
            Cancelar
          </button>
        </form>
      )}
      <PreviaDaGravacao g={g} titulo="Data inicial" />
    </div>
  );
}

/** Caixa de navio da planilha (01/11): sobe o PDF do laudo pronto; o botão Laudo passa a abrir esse PDF. Outro PDF troca. */
function SubirLaudoPdf({ caixa, aoMudar }: { caixa: Caixa; aoMudar: () => void }) {
  const [enviando, setEnviando] = useState(false);
  const [aviso, setAviso] = useState("");
  const [erro, setErro] = useState("");
  async function subir(arquivo: File | undefined) {
    if (!arquivo) return;
    setEnviando(true);
    setErro("");
    try {
      const r = await enviarArquivo<{ texto: string }>(
        `/arquivo/navio/${caixa.numero}/laudo-pdf?nome=${encodeURIComponent(arquivo.name.slice(0, 200))}`,
        arquivo,
      );
      setAviso(r.texto);
      aoMudar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível subir o PDF.");
    } finally {
      setEnviando(false);
    }
  }
  return (
    <>
      <label className="botao-secundario">
        {enviando ? "Enviando..." : caixa.laudo_pdf ? "Trocar o PDF do laudo" : "Subir o laudo (PDF)"}
        <input
          type="file"
          accept="application/pdf,.pdf"
          hidden
          disabled={enviando}
          aria-label={`PDF do laudo da caixa ${caixa.numero}`}
          onChange={(e) => {
            void subir(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </label>
      {aviso && <span className="mensagem-ok">{aviso}</span>}
      {erro && <span className="mensagem-erro">{erro}</span>}
    </>
  );
}

interface FolhaDoLaudo {
  laudo: string;
  pagina_id: number;
  finalizada: boolean;
}

interface Achado {
  tipo: Tipo;
  caixa: number;
  load: string;
  navio?: string | null;
  lotes: string | null;
  data_ref: string | null;
  data_descarte: string | null;
  situacao: string;
}

/** Em qual caixa está um load (26/10) ou um navio (01/11, "NAVIO TESTE 1"): a caixa, os lotes e quando vence; tocar abre a caixa. */
function BuscaDeLoad({ aoAbrir }: { aoAbrir: (tipo: Tipo, numero: number) => void }) {
  const [load, setLoad] = useState("");
  const [achados, setAchados] = useState<Achado[] | null>(null);
  const [erro, setErro] = useState("");

  async function buscar(evento: FormEvent) {
    evento.preventDefault();
    if (!load.trim()) return;
    try {
      setAchados(await lerJson<Achado[]>(`/arquivo/busca?load=${encodeURIComponent(load.trim())}`));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível procurar.");
    }
  }

  return (
    <form className="cartao busca-arquivo" onSubmit={buscar} role="search" aria-label="Procurar load no arquivo">
      <div className="campos-linha">
        <label className="campo">
          Localizar caixa
          <input maxLength={40} placeholder="Load ou navio (ex.: 90001 ou NAVIO TESTE 1)" value={load} onChange={(e) => setLoad(e.target.value)} />
        </label>
        <button type="submit" className="botao botao-principal">
          Buscar
        </button>
      </div>
      {erro && <p className="mensagem-erro">{erro}</p>}
      {achados && achados.length === 0 && <p className="texto-secundario">Nenhuma caixa com {load.trim()} (ou já foi descartado).</p>}
      {achados && achados.length > 0 && (
        <ul className="lista-simples" aria-label="Caixas do load">
          {achados.map((a, i) => (
            <li key={i} className="linha-turno">
              <span>
                <strong>Caixa {a.caixa}</strong> ({NOME_DO_TIPO[a.tipo]}) · {a.navio ?? `load ${a.load}`}
                {a.lotes ? ` · lotes ${a.lotes}` : ""}
                {a.data_ref ? ` · arquivado ${dataBr(a.data_ref)}` : ""} · vence {dataBr(a.data_descarte)}
              </span>
              <button type="button" className="botao-secundario" onClick={() => aoAbrir(a.tipo, a.caixa)} aria-label={`Abrir a caixa ${a.caixa}`}>
                Abrir a caixa
              </button>
            </li>
          ))}
        </ul>
      )}
    </form>
  );
}

function ArquivarRecebimento({ sugerida, aoGravar }: { sugerida: number | null; aoGravar: () => void }) {
  const [campos, setCampos] = useState({ load: "", lotes: "", caixa: sugerida ? String(sugerida) : "", data: hojeEmSaoPaulo() });
  const g = useGravacao("/arquivo/arquivar", () => {
    setCampos((c) => ({ ...c, load: "", lotes: "" }));
    aoGravar();
  });
  const muda = (k: keyof typeof campos) => (e: { target: { value: string } }) => setCampos((c) => ({ ...c, [k]: e.target.value }));

  function ver(evento: FormEvent) {
    evento.preventDefault();
    void g.ver({ ...campos, caixa: Number(campos.caixa) });
  }

  return (
    <form className="cartao arquivar-recebimento" onSubmit={ver} aria-label="Arquivar recebimento">
      <h2>Arquivar recebimento</h2>
      <p className="texto-secundario">
        Load e lotes na caixa (a sugerida é a {sugerida ?? "-"}). A caixa fica para descarte quando todos os loads dela vencem (7 dias depois de arquivados).
      </p>
      <div className="campos-linha">
        <label className="campo">
          Load
          <input inputMode="numeric" required maxLength={20} value={campos.load} onChange={muda("load")} />
        </label>
        <label className="campo">
          Lotes
          <input required maxLength={200} placeholder="1-12, 14" value={campos.lotes} onChange={muda("lotes")} />
        </label>
        <label className="campo campo-hora">
          Caixa
          <input inputMode="numeric" required value={campos.caixa} onChange={muda("caixa")} />
        </label>
        <label className="campo campo-hora">
          Data
          <CampoData required value={campos.data} onChange={muda("data")} />
        </label>
      </div>
      {!g.previa && (
        <button type="submit" className="botao botao-principal" disabled={g.enviando}>
          Revisar
        </button>
      )}
      <PreviaDaGravacao g={g} titulo="Arquivar" />
    </form>
  );
}
