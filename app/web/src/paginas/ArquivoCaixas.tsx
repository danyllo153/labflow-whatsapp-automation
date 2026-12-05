import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { enviarArquivo, enviarJson, lerJson } from "../api";
import { mensagem, PreviaDaGravacao, Recados, useGravacao } from "./analises/comum";
import { IconeAcao } from "./LaudoEsterilizacao";
import { formatarData } from "../datas";

/**
 * Caixas do embarque e bags dos tanques terra (29/11; migration 115): trocar a caixa do navio, "Marcar como descartada" e
 * desfazer, a seção de bags (uma por tanque, um cartão por bag) e a configuração das faixas de cada navio (com a importação,
 * uma vez, da planilha do laboratório). A regra mora no banco; aqui ficam as telas.
 */

type Tipo = "navio" | "recebimento" | "tanque";

const dataBr = (d: string | null) => formatarData(d);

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
  tipo, numero, ocupada, pode, podeDescartar, aoMudar,
}: {
  tipo: Exclude<Tipo, "tanque">;
  numero: number;
  ocupada: boolean;
  pode: boolean;
  podeDescartar: boolean; // descartar e desfazer valem para qualquer logado (ver_paginas); trocar de caixa segue o registrar_analise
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
      {(pode || podeDescartar) && ocupadaSemPrevia && !trocando && (
        <div className="botoes-lado">
          {podeDescartar && ocupada && (
            <button type="button" className="botao-secundario" disabled={descartar.enviando} onClick={() => void descartar.ver({ tipo, numero })}>
              Marcar como descartada
            </button>
          )}
          {podeDescartar && !ocupada && ultimo?.reabrivel && (
            <button type="button" className="botao-secundario" disabled={reabrir.enviando} onClick={() => void reabrir.ver({ tipo, numero })}>
              Desfazer o descarte
            </button>
          )}
          {pode && ocupada && tipo === "navio" && (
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
      <PreviaDaGravacao g={descartar} titulo="Marcar como descartada" rotulo="Confirmar descarte" />
      <PreviaDaGravacao g={reabrir} titulo="Desfazer o descarte" rotulo="Desfazer" />
      <PreviaDaGravacao g={trocar} titulo="Trocar de caixa" rotulo="Trocar caixa" />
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
  pendente_arquivar?: boolean; // só vale como arquivada depois que alguém marca (P03)
  arquivado_por?: string | null;
  arquivado_em?: string | null;
}

interface Bags {
  tanques: { tanque: string; bags: Bag[] }[];
  pode_gravar: boolean;
}

interface DetalheBagResposta {
  bag: Bag;
  folhas_nfc: { pagina_id: number; finalizada: boolean }[];
  rastreio: string;
}

/** O detalhe de uma caixa de tanque terra: a lista das bags dela (uma por coleta NFC), com a data da coleta, o descarte, o laudo
 * NFC, o rastreio e, por bag, Marcar como descartada e Desfazer (com confirmação). */
export function BagsDaCaixa({ caixa, pode, podeDescartar, aoFechar, aoMudar }: { caixa: { numero: number }; pode: boolean; podeDescartar: boolean; aoFechar: () => void; aoMudar: () => void }) {
  const [linhas, setLinhas] = useState<DetalheBagResposta[] | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  const descartar = useGravacao("/arquivo/descartar-manual", () => (setVersao((v) => v + 1), aoMudar()));
  const reabrir = useGravacao("/arquivo/reabrir", () => (setVersao((v) => v + 1), aoMudar()));
  const [erroMarca, setErroMarca] = useState("");

  /** "Arquivada" só quando a pessoa marca (P03): grava quem e quando. */
  async function marcar(url: string, corpo: Record<string, unknown>) {
    setErroMarca("");
    try {
      await enviarJson(url, corpo);
      setVersao((v) => v + 1);
      aoMudar();
    } catch (e) {
      setErroMarca(mensagem(e, "Não foi possível marcar como arquivada."));
    }
  }

  useEffect(() => {
    let vivo = true;
    lerJson<Bags>("/arquivo/bags?descartadas=true")
      .then(async (r) => {
        const bags = r.tanques.find((t) => t.tanque === String(caixa.numero))?.bags ?? [];
        const detalhes = await Promise.all(bags.map((b) => lerJson<DetalheBagResposta>(`/arquivo/bags/${b.id}`)));
        if (vivo) setLinhas(detalhes);
      })
      .catch((e) => vivo && setErro(mensagem(e, "Não foi possível abrir a caixa.")));
    return () => {
      vivo = false;
    };
  }, [caixa.numero, versao]);

  const emPrevia = !!descartar.previa || !!reabrir.previa;
  const titulo = `Caixa ${caixa.numero} · Tanque terra`;
  return (
    <article className="cartao conteudo-caixa" aria-label={titulo}>
      <h2>{titulo}</h2>
      <p className="texto-secundario">Uma bag por coleta NFC do tanque; cada bag vence 1 ano depois da coleta.</p>
      {erro && <p className="mensagem-erro">{erro}</p>}
      {!linhas && !erro && <p className="carregando">Carregando...</p>}
      {linhas && linhas.length === 0 && <p className="texto-secundario">Caixa vazia.</p>}
      {linhas && linhas.length > 0 && (
        <div className="tabela-rolavel">
          <table className="tabela-arquivo">
            <thead>
              <tr>
                <th>Tanque</th>
                <th>Coleta</th>
                <th>Descarte</th>
                <th>Situação</th>
                <th>Laudo NFC</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {linhas.map(({ bag, folhas_nfc, rastreio }) => (
                <tr key={bag.id} className={bag.situacao === "Vencido" ? "linha-vencida" : bag.situacao === "Descartado" ? "linha-descartada" : undefined}>
                  <td>{bag.tanque}</td>
                  <td>{dataBr(bag.data_coleta)}</td>
                  <td>{dataBr(bag.data_descarte)}</td>
                  <td>
                    {bag.situacao === "Descartado"
                      ? `Descartada em ${bag.descartado_em}${bag.automatico ? " (sozinha)" : bag.descartado_por ? ` por ${bag.descartado_por}` : ""}`
                      : bag.situacao === "Vencido" ? "Vencida" : bag.pendente_arquivar ? "Pendente para arquivar" : "Arquivada"}
                    {bag.situacao === "Vencido" && bag.pendente_arquivar && " · pendente para arquivar"}
                    {bag.situacao !== "Descartado" && !bag.pendente_arquivar && bag.arquivado_em && (
                      <span className="texto-secundario"> · {bag.arquivado_por ? `por ${bag.arquivado_por} ` : ""}em {bag.arquivado_em}</span>
                    )}
                  </td>
                  <td>
                    {folhas_nfc.length === 0 ? "-" : folhas_nfc.map((f, i) => (
                      <a key={f.pagina_id} href={`/laudos/nfc-tanques/${f.pagina_id}/pdf`} target="_blank" rel="noreferrer">
                        <IconeAcao nome="pdf" /> {folhas_nfc.length > 1 ? `Laudo NFC (folha ${i + 1})` : "Laudo NFC"}{" "}
                      </a>
                    ))}
                  </td>
                  <td className="acoes-celula">
                    <Link className="link-botao" to={rastreio} aria-label={`Rastrear a coleta de ${dataBr(bag.data_coleta)}`}>
                      Rastrear
                    </Link>
                    {pode && !emPrevia && bag.situacao !== "Descartado" && bag.pendente_arquivar && (
                      <button type="button" className="link-botao" aria-label={`Marcar como arquivada a bag de ${dataBr(bag.data_coleta)}`} onClick={() => void marcar("/arquivo/marcar-arquivado", { item: "bag", ref_id: bag.id })}>
                        Marcar arquivada
                      </button>
                    )}
                    {podeDescartar && !emPrevia && bag.situacao !== "Descartado" && (
                      <button type="button" className="link-botao" aria-label={`Marcar como descartada a bag de ${dataBr(bag.data_coleta)}`} onClick={() => void descartar.ver({ tipo: "tanque", numero: caixa.numero, id: bag.id })}>
                        Marcar como descartada
                      </button>
                    )}
                    {podeDescartar && !emPrevia && bag.situacao === "Descartado" && (
                      <button type="button" className="link-botao" aria-label={`Desfazer o descarte da bag de ${dataBr(bag.data_coleta)}`} onClick={() => void reabrir.ver({ tipo: "tanque", numero: caixa.numero, id: bag.id })}>
                        Desfazer o descarte
                      </button>
                    )}
                  </td>
                </tr>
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
      <PreviaDaGravacao g={descartar} titulo="Marcar como descartada" rotulo="Confirmar descarte" />
      <PreviaDaGravacao g={reabrir} titulo="Desfazer o descarte" rotulo="Desfazer" />
      <div className="botoes-lado acoes-caixa">
        <button type="button" className="botao botao-simples" onClick={aoFechar}>
          Fechar
        </button>
      </div>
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

interface FaixaRecebimento {
  de: number;
  ate: number;
  caixas: number;
  ocupadas: number;
}

interface FaixasRecebimentoDaApi {
  faixas: FaixaRecebimento[];
  texto: string;
  pode_configurar: boolean;
}

interface FaixasDaApi {
  faixas: Faixa[];
  pode_configurar: boolean;
}

interface Importada {
  texto: string;
  familias: number;
  caixas_importadas: number;
  vencidas?: number;
  ignoradas: Record<string, number>;
  sem_amostra: number;
}

const MOTIVOS: Record<string, string> = {
  ja_existiam: "já cadastradas",
  fora_das_faixas: "fora das faixas",
  sem_data: "sem data de descarte",
  caixa_ocupada: "caixa já ocupada",
  sem_navio_ou_viagem: "sem navio ou viagem",
};

/** As caixas do recebimento (P04, 02/12): o Admin marca quais caixas ou intervalos são do recebimento, como nas faixas dos
 * navios. Acrescentar é na hora; tirar recusa (e diz quais) se alguma caixa tem ou já teve amostra. */
function FaixasDoRecebimento({ aoMudar }: { aoMudar: () => void }) {
  const [dados, setDados] = useState<FaixasRecebimentoDaApi | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [novo, setNovo] = useState({ de: "", ate: "" });
  const [tirando, setTirando] = useState<string | null>(null);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<FaixasRecebimentoDaApi>("/arquivo/faixas-recebimento"));
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar as caixas do recebimento."));
    }
  }, []);
  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function acrescentar(e: FormEvent) {
    e.preventDefault();
    setErro("");
    setAviso("");
    try {
      const r = await enviarJson<{ texto: string }>("/arquivo/faixas-recebimento", { de: Number(novo.de), ate: Number(novo.ate) }, "PUT");
      setAviso(r.texto);
      setNovo({ de: "", ate: "" });
      await carregar();
      aoMudar();
    } catch (err) {
      setErro(mensagem(err, "Não foi possível acrescentar as caixas."));
    }
  }

  async function tirar(f: FaixaRecebimento) {
    setErro("");
    setAviso("");
    setTirando(null);
    try {
      const r = await enviarJson<{ texto: string }>("/arquivo/faixas-recebimento/remover", { de: f.de, ate: f.ate });
      setAviso(r.texto);
      await carregar();
      aoMudar();
    } catch (err) {
      setErro(mensagem(err, "Não foi possível tirar as caixas."));
    }
  }

  if (!dados) return erro ? <p className="mensagem-erro" role="alert">{erro}</p> : null;
  return (
    <section className="cartao" aria-label="Caixas do recebimento">
      <h2>Caixas do recebimento</h2>
      <p className="texto-secundario">
        Estas são as caixas onde se arquivam os loads do recebimento. Agora: {dados.texto}. Acrescente um intervalo ou tire o que não é mais do recebimento; uma caixa que tem (ou já teve) amostra não sai.
      </p>
      <div className="tabela-rolavel">
        <table className="tabela-arquivo">
          <thead>
            <tr>
              <th>Caixa de</th>
              <th>Até</th>
              <th>Caixas</th>
              <th>Em uso</th>
              <th>Ações</th>
            </tr>
          </thead>
          <tbody>
            {dados.faixas.length === 0 && (
              <tr>
                <td colSpan={5}>Nenhuma caixa do recebimento definida: acrescente abaixo.</td>
              </tr>
            )}
            {dados.faixas.map((f) => {
              const chave = `${f.de}-${f.ate}`;
              return (
                <tr key={chave}>
                  <td>{f.de}</td>
                  <td>{f.ate}</td>
                  <td>{f.caixas}</td>
                  <td>{f.ocupadas}</td>
                  <td className="acoes-celula">
                    {tirando === chave ? (
                      <>
                        <span>Tirar estas caixas do recebimento?</span>{" "}
                        <button type="button" className="link-botao link-excluir" aria-label={`Confirmar tirar as caixas ${f.de} a ${f.ate} do recebimento`} onClick={() => void tirar(f)}>
                          Sim, tirar
                        </button>{" "}
                        <button type="button" className="link-botao" onClick={() => setTirando(null)}>
                          Não
                        </button>
                      </>
                    ) : (
                      <button type="button" className="link-botao link-excluir" aria-label={`Tirar as caixas ${f.de} a ${f.ate} do recebimento`} onClick={() => setTirando(chave)}>
                        Tirar
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <form className="campos-linha" aria-label="Acrescentar caixas do recebimento" onSubmit={(e) => void acrescentar(e)}>
        <label className="campo campo-hora">
          Caixa de
          <input required inputMode="numeric" value={novo.de} onChange={(e) => setNovo((n) => ({ ...n, de: e.target.value }))} />
        </label>
        <label className="campo campo-hora">
          Até
          <input required inputMode="numeric" value={novo.ate} onChange={(e) => setNovo((n) => ({ ...n, ate: e.target.value }))} />
        </label>
        <button type="submit" className="botao botao-principal">
          Acrescentar ao recebimento
        </button>
      </form>
      <Recados erro={erro} feito={aviso} />
    </section>
  );
}

/** A tela de configuração (Admin): a faixa de caixas de cada navio, a importação da planilha do laboratório (nada
 * se descarta sozinho). Os nomes dos navios são cadastrados aqui (nada vem no código). */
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
      <FaixasDoRecebimento aoMudar={aoMudar} />
      <section className="cartao" aria-label="Faixas de caixas por navio">
        <h2>Faixas de caixas por navio</h2>
        <p className="texto-secundario"><strong>Faixa</strong> é o intervalo de caixas (da primeira à última) reservado para um navio. Cada navio tem uma faixa de caixas. O embarque novo vai direto para a próxima caixa livre da faixa do navio; faixa cheia, o app avisa. Uma faixa não pode pegar caixas de outro navio nem do recebimento (veja "Caixas do recebimento", acima).</p>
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
                <tr
                  key={f.nome}
                  onKeyDown={(e) => {
                    // S12: Enter num campo da linha salva a faixa (só se algo mudou); Esc não apaga o digitado
                    if (e.key === "Enter" && e.target instanceof HTMLInputElement && mudou(f)) {
                      e.preventDefault();
                      void salvar({ nome: campoFaixa(f.nome, "nome"), de: Number(campoFaixa(f.nome, "de")), ate: Number(campoFaixa(f.nome, "ate")), nome_antigo: f.nome });
                    }
                  }}
                >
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

      <Recados erro={erro} feito={aviso} />
    </div>
  );
}
