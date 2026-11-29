import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { enviarArquivo, enviarJson, lerJson } from "../api";
import { CartaoDeCaixa, LegendaDeCaixas, type DadosDoCartao } from "../componentes/CartaoDeCaixa";
import { dm } from "../componentes/SeletorDeDias";
import { mensagem, PreviaDaGravacao, Recados, useGravacao } from "./analises/comum";
import { IconeAcao } from "./LaudoEsterilizacao";

/**
 * Caixas do embarque e bags dos tanques terra (29/11; migration 115): trocar a caixa do navio, "Marcar como descartada" e
 * desfazer, a seção de bags (uma por tanque, um cartão por bag) e a configuração das faixas de cada navio (com a importação,
 * uma vez, da planilha do laboratório). A regra mora no banco; aqui ficam as telas.
 */

type Tipo = "navio" | "recebimento" | "tanque";

const dataBr = (d: string | null) => (d ? `${dm(d)}/${d.slice(0, 4)}` : "-");

// --- marcar como descartada, desfazer e trocar de caixa --------------------------------------------------------------------

interface UltimoDescarte {
  em: string;
  por: string | null;
  automatico: boolean;
  reabrivel: boolean;
}

/** Os botões do detalhe de uma caixa (navio ou recebimento): Marcar como descartada (com confirmação) e, na caixa livre,
 * Desfazer o descarte. Na caixa de navio ocupada, também Trocar de caixa. */
export function AcoesDeDescarte({
  tipo, numero, ocupada, pode, aoMudar,
}: {
  tipo: Exclude<Tipo, "tanque">;
  numero: number;
  ocupada: boolean;
  pode: boolean;
  aoMudar: () => void;
}) {
  const descartar = useGravacao("/arquivo/descartar-manual", () => aoMudar());
  const reabrir = useGravacao("/arquivo/reabrir", () => aoMudar());
  const trocar = useGravacao("/arquivo/trocar-caixa", () => (setTrocando(false), aoMudar()));
  const [ultimo, setUltimo] = useState<UltimoDescarte | null>(null);
  const [trocando, setTrocando] = useState(false);
  const [nova, setNova] = useState("");

  useEffect(() => {
    let vivo = true;
    setUltimo(null);
    lerJson<UltimoDescarte | null>(`/arquivo/descarte/${tipo}/${numero}`).then(
      (r) => vivo && setUltimo(r),
      () => vivo && setUltimo(null),
    );
    return () => {
      vivo = false;
    };
  }, [tipo, numero, ocupada]);

  const ocupadaSemPrevia = !descartar.previa && !trocar.previa && !reabrir.previa;
  return (
    <div className="acoes-descarte">
      {ultimo && (
        <p className="texto-secundario" role="status">
          Última saída da caixa: {ultimo.em}
          {ultimo.automatico ? ", liberada sozinha no dia do descarte" : ultimo.por ? `, marcada como descartada por ${ultimo.por}` : ""}.
        </p>
      )}
      {pode && ocupadaSemPrevia && !trocando && (
        <div className="botoes-lado">
          {ocupada && (
            <button type="button" className="botao-secundario" disabled={descartar.enviando} onClick={() => void descartar.ver({ tipo, numero })}>
              Marcar como descartada
            </button>
          )}
          {!ocupada && ultimo?.reabrivel && (
            <button type="button" className="botao-secundario" disabled={reabrir.enviando} onClick={() => void reabrir.ver({ tipo, numero })}>
              Desfazer o descarte
            </button>
          )}
          {ocupada && tipo === "navio" && (
            <button type="button" className="botao-secundario" onClick={() => setTrocando(true)}>
              Trocar de caixa
            </button>
          )}
        </div>
      )}
      {pode && trocando && !trocar.previa && (
        <form
          className="linha-formulario"
          aria-label="Trocar a caixa do navio"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            if (nova) void trocar.ver({ numero, nova: Number(nova) });
          }}
        >
          <label className="campo campo-hora">
            Nova caixa
            <input inputMode="numeric" required value={nova} onChange={(e) => setNova(e.target.value)} />
          </label>
          <button type="submit" className="botao botao-principal" disabled={trocar.enviando || !nova}>
            Revisar
          </button>
          <button type="button" className="botao botao-simples" onClick={() => setTrocando(false)}>
            Cancelar
          </button>
        </form>
      )}
      <PreviaDaGravacao g={descartar} titulo="Marcar como descartada" />
      <PreviaDaGravacao g={reabrir} titulo="Desfazer o descarte" />
      <PreviaDaGravacao g={trocar} titulo="Trocar de caixa" />
    </div>
  );
}

// --- bags dos tanques terra ---------------------------------------------------------------------------------------------------

export interface Bag {
  id: number;
  coleta_id: number;
  tanque: string;
  data_coleta: string;
  data_descarte: string;
  situacao: "Arquivado" | "Vencido" | "Descartado";
  descartado_em: string | null;
  descartado_por: string | null;
  automatico: boolean;
  registrado_por: string | null;
}

interface Bags {
  tanques: { tanque: string; bags: Bag[] }[];
  pode_gravar: boolean;
}

function dadosDaBag(b: Bag): DadosDoCartao {
  return {
    estado: b.situacao === "Descartado" ? "descartada" : b.situacao === "Vencido" ? "vencida" : "ocupada",
    sobre: "Bag",
    titulo: dm(b.data_coleta),
    rotulo: `coleta ${dataBr(b.data_coleta)}`,
    descarte: b.data_descarte,
  };
}

/** Uma seção por tanque terra, com um cartão por bag (1 bag por coleta NFC do tanque; descarte 1 ano depois da coleta). */
export function BagsDosTanques({ pode, aoMudar }: { pode: boolean; aoMudar: () => void }) {
  const [dados, setDados] = useState<Bags | null>(null);
  const [erro, setErro] = useState("");
  const [descartadas, setDescartadas] = useState(false);
  const [escolhida, setEscolhida] = useState<number | null>(null);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<Bags>(`/arquivo/bags${descartadas ? "?descartadas=true" : ""}`));
      setErro("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar as bags."));
    }
  }, [descartadas]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  const todas = dados?.tanques.flatMap((t) => t.bags) ?? [];
  const bag = escolhida !== null ? (todas.find((b) => b.id === escolhida) ?? null) : null;
  const legenda = todas.filter((b) => b.situacao !== "Descartado").map((b) => ({ estado: b.situacao === "Vencido" ? ("vencida" as const) : ("ocupada" as const), descarte: b.data_descarte }));
  const livres = (dados?.tanques ?? []).filter((t) => t.bags.every((b) => b.situacao === "Descartado")).length;

  return (
    <div className="bags-dos-tanques">
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {dados && (
        <>
          {bag && <DetalheDaBag bag={bag} pode={pode} aoFechar={() => setEscolhida(null)} aoMudar={() => (void carregar(), aoMudar())} />}
          <LegendaDeCaixas itens={[...Array.from({ length: livres }, () => ({ estado: "livre" as const })), ...legenda]} />
          <div className="botoes-lado">
            <button type="button" className="botao-secundario" aria-pressed={descartadas} onClick={() => setDescartadas((d) => !d)}>
              {descartadas ? "Esconder descartadas" : "Mostrar descartadas"}
            </button>
          </div>
          {dados.tanques.map((t) => (
            <section key={t.tanque} className="secao-caixas" aria-label={`Tanque terra ${t.tanque}`}>
              <h3>
                Tanque terra {t.tanque}{" "}
                <small>{t.bags.filter((b) => b.situacao !== "Descartado").length} bag(s) guardada(s)</small>
              </h3>
              {t.bags.length === 0 ? (
                <p className="secao-vazia">Sem bags neste tanque.</p>
              ) : (
                <ul className="grade-caixas" aria-label={`Bags do tanque ${t.tanque}`}>
                  {t.bags.map((b) => (
                    <li key={b.id}>
                      <CartaoDeCaixa
                        dados={dadosDaBag(b)}
                        extra="caixa-cartao-bag"
                        pressionado={escolhida === b.id}
                        rotuloAcessivel={`Bag do tanque ${t.tanque}, coleta de ${dataBr(b.data_coleta)}, ${b.situacao}`}
                        aoClicar={() => setEscolhida(b.id)}
                      />
                    </li>
                  ))}
                </ul>
              )}
            </section>
          ))}
        </>
      )}
    </div>
  );
}

interface DetalheBagResposta {
  bag: Bag;
  folhas_nfc: { pagina_id: number; finalizada: boolean }[];
  rastreio: string;
}

function DetalheDaBag({ bag, pode, aoFechar, aoMudar }: { bag: Bag; pode: boolean; aoFechar: () => void; aoMudar: () => void }) {
  const [detalhe, setDetalhe] = useState<DetalheBagResposta | null>(null);
  const [erro, setErro] = useState("");
  const descartar = useGravacao("/arquivo/descartar-manual", () => aoMudar());
  const reabrir = useGravacao("/arquivo/reabrir", () => aoMudar());

  useEffect(() => {
    let vivo = true;
    setDetalhe(null);
    lerJson<DetalheBagResposta>(`/arquivo/bags/${bag.id}`).then(
      (r) => vivo && setDetalhe(r),
      (e) => vivo && setErro(mensagem(e, "Não foi possível abrir a bag.")),
    );
    return () => {
      vivo = false;
    };
  }, [bag.id, bag.situacao]);

  const titulo = `Bag do tanque ${bag.tanque} · coleta de ${dataBr(bag.data_coleta)}`;
  const emPrevia = !!descartar.previa || !!reabrir.previa;
  return (
    <article className="cartao conteudo-caixa" aria-label={titulo}>
      <h2>
        {titulo}{" "}
        <span className={bag.situacao === "Vencido" ? "etiqueta etiqueta-nao-ok" : bag.situacao === "Arquivado" ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-ok"}>
          {bag.situacao === "Arquivado" ? "Guardada" : bag.situacao === "Vencido" ? "Vencida" : "Descartada"}
        </span>
      </h2>
      <dl className="ficha-caixa">
        <div>
          <dt>O que é</dt>
          <dd>Amostra NFC do tanque terra {bag.tanque} (1 bag por coleta)</dd>
        </div>
        <div>
          <dt>Coleta</dt>
          <dd>{dataBr(bag.data_coleta)}</dd>
        </div>
        <div>
          <dt>Descarte</dt>
          <dd>{dataBr(bag.data_descarte)}</dd>
        </div>
        {bag.registrado_por && (
          <div>
            <dt>Coleta registrada por</dt>
            <dd>{bag.registrado_por}</dd>
          </div>
        )}
        {bag.situacao === "Descartado" && (
          <div>
            <dt>Descartada</dt>
            <dd>
              {bag.descartado_em}
              {bag.automatico ? " (liberada sozinha no dia do descarte)" : bag.descartado_por ? ` por ${bag.descartado_por}` : ""}
            </dd>
          </div>
        )}
      </dl>
      {erro && <p className="mensagem-erro">{erro}</p>}
      <div className="botoes-lado acoes-caixa">
        {detalhe?.folhas_nfc.map((f, i) => (
          <a key={f.pagina_id} className="botao-secundario" href={`/laudos/nfc-tanques/${f.pagina_id}/pdf`} target="_blank" rel="noreferrer">
            <IconeAcao nome="pdf" /> {detalhe.folhas_nfc.length > 1 ? `Laudo NFC (folha ${i + 1})` : "Laudo NFC"}
            {!f.finalizada && " · em preenchimento"}
          </a>
        ))}
        {detalhe && (
          <Link className="botao-secundario" to={detalhe.rastreio}>
            Rastrear a coleta
          </Link>
        )}
        {pode && !emPrevia && bag.situacao !== "Descartado" && (
          <button type="button" className="botao-secundario" disabled={descartar.enviando} onClick={() => void descartar.ver({ tipo: "tanque", numero: Number(bag.tanque) || 0, id: bag.id })}>
            Marcar como descartada
          </button>
        )}
        {pode && !emPrevia && bag.situacao === "Descartado" && (
          <button type="button" className="botao-secundario" disabled={reabrir.enviando} onClick={() => void reabrir.ver({ tipo: "tanque", numero: Number(bag.tanque) || 0, id: bag.id })}>
            Desfazer o descarte
          </button>
        )}
        <button type="button" className="botao botao-simples" onClick={aoFechar}>
          Fechar
        </button>
      </div>
      <PreviaDaGravacao g={descartar} titulo="Marcar como descartada" />
      <PreviaDaGravacao g={reabrir} titulo="Desfazer o descarte" />
    </article>
  );
}

// --- faixas de cada navio e importação da planilha ------------------------------------------------------------------------------

interface Faixa {
  nome: string;
  de: number;
  ate: number;
  caixas: number;
  ocupadas: number;
}

interface FaixasDaApi {
  faixas: Faixa[];
  liberacao: { tipo: Tipo; ativa: boolean }[];
  pode_configurar: boolean;
}

interface Importada {
  texto: string;
  familias: number;
  caixas_importadas: number;
  ignoradas: Record<string, number>;
  sem_amostra: number;
}

const MOTIVOS: Record<string, string> = {
  ja_vencidas: "já vencidas",
  ja_existiam: "já cadastradas",
  fora_das_faixas: "fora das faixas",
  sem_data: "sem data de descarte",
  caixa_ocupada: "caixa já ocupada",
  sem_navio_ou_viagem: "sem navio ou viagem",
};

const ROTULO_LIBERACAO: Record<Tipo, string> = {
  navio: "Caixas de navio (embarque)",
  tanque: "Bags dos tanques terra",
  recebimento: "Caixas do recebimento",
};

/** A tela de configuração (Admin): a faixa de caixas de cada navio, a importação da planilha do laboratório e a liberação
 * sozinha da caixa no dia do descarte. Os nomes dos navios são cadastrados aqui (nada vem no código). */
export function ConfigurarFaixas({ aoMudar }: { aoMudar: () => void }) {
  const [dados, setDados] = useState<FaixasDaApi | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [novo, setNovo] = useState({ nome: "", de: "", ate: "" });
  const [edicao, setEdicao] = useState<Record<string, { nome: string; de: string; ate: string }>>({});
  const [tirando, setTirando] = useState<string | null>(null);
  const [importando, setImportando] = useState(false);
  const [importada, setImportada] = useState<Importada | null>(null);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<FaixasDaApi>("/arquivo/faixas"));
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar as faixas."));
    }
  }, []);
  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function salvar(corpo: { nome: string; de: number; ate: number; nome_antigo?: string }) {
    setErro("");
    setAviso("");
    try {
      const r = await enviarJson<{ texto: string }>("/arquivo/faixas", corpo, "PUT");
      setAviso(r.texto);
      setNovo({ nome: "", de: "", ate: "" });
      setEdicao({});
      await carregar();
      aoMudar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível salvar a faixa."));
    }
  }

  async function tirar(nome: string) {
    setErro("");
    setAviso("");
    try {
      const r = await enviarJson<{ texto: string }>("/arquivo/faixas/remover", { nome });
      setAviso(r.texto);
      setTirando(null);
      await carregar();
      aoMudar();
    } catch (e) {
      setTirando(null);
      setErro(mensagem(e, "Não foi possível tirar a faixa."));
    }
  }

  async function liberar(tipo: Tipo, ativa: boolean) {
    setErro("");
    try {
      const r = await enviarJson<{ texto: string }>("/arquivo/liberacao", { tipo, ativa }, "PUT");
      setAviso(`${ROTULO_LIBERACAO[tipo]}: ${r.texto}`);
      await carregar();
      aoMudar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível mudar a liberação."));
    }
  }

  async function importar(arquivo: File | undefined) {
    if (!arquivo) return;
    setImportando(true);
    setErro("");
    setAviso("");
    setImportada(null);
    try {
      const r = await enviarArquivo<Importada>("/arquivo/importar-planilha", arquivo);
      setImportada(r);
      await carregar();
      aoMudar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível importar a planilha."));
    } finally {
      setImportando(false);
    }
  }

  if (!dados) return erro ? <p className="mensagem-erro" role="alert">{erro}</p> : <p className="carregando">Carregando...</p>;
  if (!dados.pode_configurar) return <p className="texto-secundario">Só o Admin configura as faixas das caixas.</p>;

  const ignoradas = importada ? Object.entries(importada.ignoradas).filter(([, n]) => n > 0).map(([k, n]) => `${n} ${MOTIVOS[k] ?? k}`) : [];
  const campoFaixa = (nome: string, k: "nome" | "de" | "ate") => edicao[nome]?.[k] ?? (k === "nome" ? nome : String(dados.faixas.find((f) => f.nome === nome)?.[k === "de" ? "de" : "ate"] ?? ""));
  const mudou = (f: Faixa) => campoFaixa(f.nome, "nome") !== f.nome || campoFaixa(f.nome, "de") !== String(f.de) || campoFaixa(f.nome, "ate") !== String(f.ate);
  const mudar = (f: Faixa, k: "nome" | "de" | "ate", v: string) =>
    setEdicao((e) => ({ ...e, [f.nome]: { nome: campoFaixa(f.nome, "nome"), de: campoFaixa(f.nome, "de"), ate: campoFaixa(f.nome, "ate"), [k]: v } }));

  return (
    <div className="faixas-config">
      <section className="cartao" aria-label="Faixas de caixas por navio">
        <h2>Faixas de caixas por navio</h2>
        <p className="texto-secundario">Cada navio tem uma faixa de caixas. O embarque novo vai direto para a próxima caixa livre da faixa do navio; faixa cheia, o app avisa. Uma faixa não pode pegar caixas de outro navio nem do recebimento (121 a 153).</p>
        <div className="tabela-rolavel">
          <table className="tabela-arquivo">
            <thead>
              <tr>
                <th>Navio</th>
                <th>Caixa de</th>
                <th>Até</th>
                <th>Ocupadas</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {dados.faixas.length === 0 && (
                <tr>
                  <td colSpan={5}>Nenhuma faixa cadastrada: cadastre abaixo ou importe a planilha.</td>
                </tr>
              )}
              {dados.faixas.map((f) => (
                <tr key={f.nome}>
                  <td>
                    <input className="nome-faixa" aria-label={`Nome da faixa ${f.nome}`} maxLength={40} value={campoFaixa(f.nome, "nome")} onChange={(e) => mudar(f, "nome", e.target.value)} />
                  </td>
                  <td>
                    <input inputMode="numeric" aria-label={`Primeira caixa de ${f.nome}`} value={campoFaixa(f.nome, "de")} onChange={(e) => mudar(f, "de", e.target.value)} />
                  </td>
                  <td>
                    <input inputMode="numeric" aria-label={`Última caixa de ${f.nome}`} value={campoFaixa(f.nome, "ate")} onChange={(e) => mudar(f, "ate", e.target.value)} />
                  </td>
                  <td>
                    {f.ocupadas} de {f.caixas}
                  </td>
                  <td className="acoes-celula">
                    {mudou(f) && (
                      <button type="button" className="link-botao" aria-label={`Salvar a faixa ${f.nome}`} onClick={() => void salvar({ nome: campoFaixa(f.nome, "nome"), de: Number(campoFaixa(f.nome, "de")), ate: Number(campoFaixa(f.nome, "ate")), nome_antigo: f.nome })}>
                        Salvar
                      </button>
                    )}
                    {tirando === f.nome ? (
                      <>
                        <span>Tirar a faixa?</span>{" "}
                        <button type="button" className="link-botao link-excluir" aria-label={`Confirmar tirar a faixa ${f.nome}`} onClick={() => void tirar(f.nome)}>
                          Sim, tirar
                        </button>{" "}
                        <button type="button" className="link-botao" onClick={() => setTirando(null)}>
                          Não
                        </button>
                      </>
                    ) : (
                      <button type="button" className="link-botao link-excluir" aria-label={`Tirar a faixa ${f.nome}`} onClick={() => setTirando(f.nome)}>
                        Tirar
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <form
          className="campos-linha"
          aria-label="Nova faixa"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void salvar({ nome: novo.nome, de: Number(novo.de), ate: Number(novo.ate) });
          }}
        >
          <label className="campo">
            Navio (nome, sem a viagem)
            <input required maxLength={40} placeholder="ex.: O.ALFA" value={novo.nome} onChange={(e) => setNovo((n) => ({ ...n, nome: e.target.value }))} />
          </label>
          <label className="campo campo-hora">
            Caixa de
            <input required inputMode="numeric" value={novo.de} onChange={(e) => setNovo((n) => ({ ...n, de: e.target.value }))} />
          </label>
          <label className="campo campo-hora">
            Até
            <input required inputMode="numeric" value={novo.ate} onChange={(e) => setNovo((n) => ({ ...n, ate: e.target.value }))} />
          </label>
          <button type="submit" className="botao botao-principal">
            Cadastrar faixa
          </button>
        </form>
      </section>

      <section className="cartao" aria-label="Importar a planilha do arquivo">
        <h2>Importar planilha do arquivo</h2>
        <p className="texto-secundario">
          Uma vez, no computador do laboratório: lê a aba EMBARQUE da planilha de contra-amostras (.xls ou .xlsx) e preenche as faixas de cada navio e as caixas ocupadas, com a data de descarte. O que já está cadastrado é pulado, então repetir não duplica nada. A planilha não é guardada.
        </p>
        <div className="botoes-lado">
          <label className="botao botao-principal">
            {importando ? "Importando..." : "Importar planilha do arquivo"}
            <input
              type="file"
              accept=".xls,.xlsx,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
              hidden
              disabled={importando}
              aria-label="Planilha do arquivo de embarque"
              onChange={(e) => {
                void importar(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </label>
        </div>
        {importada && (
          <p className="mensagem-ok" role="status">
            {importada.texto}
            {ignoradas.length > 0 && ` Pulados: ${ignoradas.join(", ")}.`}
            {importada.sem_amostra > 0 && ` ${importada.sem_amostra} linha(s) sem amostra guardada.`}
          </p>
        )}
      </section>

      <section className="cartao" aria-label="Liberar sozinha no dia do descarte">
        <h2>Liberar sozinha no dia do descarte</h2>
        <p className="texto-secundario">Ligado: a caixa (ou a bag) fica livre sozinha na data de descarte. Desligado: ela fica vermelha em &quot;Para descartar&quot; até alguém descartar.</p>
        <ul className="lista-simples">
          {dados.liberacao.map((l) => (
            <li key={l.tipo} className="linha-turno">
              <label>
                <input type="checkbox" checked={l.ativa} onChange={(e) => void liberar(l.tipo, e.target.checked)} /> {ROTULO_LIBERACAO[l.tipo]}
              </label>
            </li>
          ))}
        </ul>
      </section>
      <Recados erro={erro} feito={aviso} />
    </div>
  );
}
