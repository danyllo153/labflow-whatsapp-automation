import { useCallback, useEffect, useRef, useState } from "react";

import { enviarArquivo, lerJson } from "../../api";
import BotaoExcluir from "../../componentes/BotaoExcluir";
import { CampoData } from "../../componentes/CampoData";
import { formatarData } from "../../datas";

/**
 * Importar pH e CRL da água de consumo semanal por planilha (P25, migration 128).
 * A pessoa escolhe a planilha de monitoramento (aba "Coleta Semanal"); o app mostra a PRÉVIA (quantos dias de coleta entram, quantos já
 * existem, quais linhas têm erro e os pontos que não casaram com os do cadastro, para a pessoa escolher) e só grava no "Importar".
 * Cada dia de uma unidade vira uma coleta semanal com pH e cloro; o E.coli continua sendo digitado em Leituras.
 * Desfazer: excluir a importação (vai para a Lixeira). Todo texto da planilha vem da API e entra pelo React (nunca innerHTML).
 */
interface ErroDeLinha {
  linha: number;
  motivo: string;
}
interface MotivoContado {
  motivo: string;
  quantidade: number;
}
interface PontoDoApp {
  id: number;
  nome: string;
  ordem: number;
}
interface PontoAConferir {
  chave: string;
  unidade: string;
  pt: number | null;
  nome: string;
  blocos: number;
  sugestao: number | null;
}
interface BlocoExemplo {
  unidade: string;
  dia: string;
  linhas: number;
  linha: number;
}
export interface PreviaFq {
  blocos_lidos: number;
  blocos_novos: number;
  linhas_novas: number;
  ja_existem: number;
  ja_importados: number;
  ja_no_app: number;
  repetidos_no_arquivo: number;
  fora_do_periodo: number;
  com_erro: number;
  erros: ErroDeLinha[];
  mais_erros: number;
  motivos: MotivoContado[];
  linhas_ignoradas: number;
  avisos: ErroDeLinha[];
  com_aviso: number;
  arredondadas: number;
  por_unidade: Record<string, number>;
  periodo_de: string | null;
  periodo_ate: string | null;
  exemplos: BlocoExemplo[];
  a_conferir: PontoAConferir[];
  pontos_do_app: Record<string, PontoDoApp[]>;
}
interface Gravado {
  importacao_id: number | null;
  coletas: number;
  linhas: number;
  ja_existem: number;
  com_erro: number;
  texto: string;
}
interface Importacao {
  id: number;
  arquivo: string | null;
  coletas: number;
  importado_por: string | null;
  importado_em: string;
}

const BASE = "/aguas/consumo/importar-fq";
const TIPO_BINARIO = "application/octet-stream";
const IGNORAR = "0";
const NOME_UNIDADE: Record<string, string> = { TMG: "TMG (Guarujá)", Santos: "Santos" };

function dia(iso: string | null): string {
  return iso ? formatarData(iso) : "";
}

function consulta(de: string, ate: string, ajustes?: Record<string, string>): string {
  const partes: string[] = [];
  if (de) partes.push(`de=${encodeURIComponent(de)}`);
  if (ate) partes.push(`ate=${encodeURIComponent(ate)}`);
  if (ajustes) {
    const numeros = Object.fromEntries(Object.entries(ajustes).map(([k, v]) => [k, Number(v)]));
    partes.push(`ajustes=${encodeURIComponent(JSON.stringify(numeros))}`);
  }
  return partes.join("&");
}

export default function ImportarAguaFq({ aoMudar }: { aoMudar: () => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [aberto, setAberto] = useState(false);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [previa, setPrevia] = useState<PreviaFq | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [feito, setFeito] = useState("");
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [escolhas, setEscolhas] = useState<Record<string, string>>({});
  const [lista, setLista] = useState<Importacao[] | null>(null);
  const [listaAberta, setListaAberta] = useState(false);

  const carregarLista = useCallback(async () => {
    try {
      setLista(await lerJson<Importacao[]>(BASE));
    } catch {
      setLista([]);
    }
  }, []);
  useEffect(() => {
    if (listaAberta) void carregarLista();
  }, [listaAberta, carregarLista]);

  function fechar() {
    setAberto(false);
    setArquivo(null);
    setPrevia(null);
    setErro("");
    setEscolhas({});
    if (entrada.current) entrada.current.value = "";
  }

  async function ler(f: File, desde: string, ateDia: string) {
    setAberto(true);
    setArquivo(f);
    setPrevia(null);
    setErro("");
    setFeito("");
    setOcupado(true);
    try {
      const nova = await enviarArquivo<PreviaFq>(`${BASE}/previa?${consulta(desde, ateDia)}`, f, "POST", TIPO_BINARIO);
      setPrevia(nova);
      setEscolhas(Object.fromEntries(nova.a_conferir.map((p) => [p.chave, p.sugestao != null ? String(p.sugestao) : ""])));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível ler a planilha.");
    } finally {
      setOcupado(false);
    }
  }

  function mudarData(desde: string, ateDia: string) {
    setDe(desde);
    setAte(ateDia);
    if (arquivo) void ler(arquivo, desde, ateDia);
  }

  const faltaEscolher = (previa?.a_conferir ?? []).some((p) => !escolhas[p.chave]);

  async function importar() {
    if (!arquivo || !previa) return;
    setOcupado(true);
    setErro("");
    try {
      const r = await enviarArquivo<Gravado>(
        `${BASE}/gravar?arquivo=${encodeURIComponent(arquivo.name)}&${consulta(de, ate, escolhas)}`,
        arquivo,
        "POST",
        TIPO_BINARIO,
      );
      fechar();
      setFeito(r.coletas > 0 ? `${r.texto} Falta só o E.coli e os coliformes, em Leituras.` : r.texto);
      aoMudar();
      if (listaAberta) void carregarLista();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível importar.");
    } finally {
      setOcupado(false);
    }
  }

  const aConferir = previa?.a_conferir ?? [];

  return (
    <section className="cartao importar-resultados" aria-label="Importar pH e CRL da planilha">
      <div className="importar-topo">
        <h2>Importar pH e CRL da planilha</h2>
        <div className="botoes-lado">
          <button type="button" className="botao botao-simples" onClick={() => entrada.current?.click()}>
            Importar planilha
          </button>
          <button type="button" className="link-botao" aria-expanded={listaAberta} onClick={() => setListaAberta(!listaAberta)}>
            {listaAberta ? "Esconder importações feitas" : "Importações feitas"}
          </button>
        </div>
        <input
          ref={entrada}
          type="file"
          hidden
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="Planilha de monitoramento da água de consumo"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void ler(f, de, ate);
          }}
        />
      </div>
      <p className="texto-secundario">
        A planilha de monitoramento (aba Coleta Semanal): cada dia de TMG e de Santos vira uma coleta semanal com o pH e o CRL já lançados. A
        físico-química só existe nos pontos do semanal.
      </p>
      {feito && (
        <p className="mensagem-ok" role="status">
          {feito}
        </p>
      )}
      {!aberto && erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aberto && (
        <div className="importar-previa" aria-live="polite">
          <p>
            Arquivo: <strong>{arquivo?.name}</strong>
          </p>
          <div className="linha-formulario" role="group" aria-label="Período a importar">
            <label className="campo">
              Importar de <CampoData value={de} aria-label="Importar a partir de" disabled={ocupado} onChange={(e) => mudarData(e.target.value, ate)} />
            </label>
            <label className="campo">
              até <CampoData value={ate} aria-label="Importar até" disabled={ocupado} onChange={(e) => mudarData(de, e.target.value)} />
            </label>
            <span className="texto-secundario">(deixe vazio para trazer tudo)</span>
          </div>
          {ocupado && !previa && !erro && <p className="carregando">Lendo a planilha...</p>}
          {erro && (
            <p className="mensagem-erro" role="alert">
              {erro}
            </p>
          )}
          {previa && (
            <>
              <ul className="importar-contagem">
                <li>
                  <strong>{previa.blocos_novos}</strong> {previa.blocos_novos === 1 ? "coleta entra" : "coletas entram"}, com <strong>{previa.linhas_novas}</strong>{" "}
                  {previa.linhas_novas === 1 ? "ponto" : "pontos"}
                  {previa.blocos_novos > 0 && (
                    <span className="texto-secundario">
                      {" "}
                      (de {dia(previa.periodo_de)} a {dia(previa.periodo_ate)}
                      {Object.entries(previa.por_unidade).map(([u, n]) => `; ${NOME_UNIDADE[u] ?? u}: ${n}`)})
                    </span>
                  )}
                </li>
                <li>
                  <strong>{previa.ja_existem}</strong> {previa.ja_existem === 1 ? "dia já existe e será ignorado" : "dias já existem e serão ignorados"}
                  {previa.ja_existem > 0 && (
                    <span className="texto-secundario">
                      {" "}
                      ({previa.ja_importados} já importados, {previa.ja_no_app} já no app, {previa.repetidos_no_arquivo} repetidos no arquivo)
                    </span>
                  )}
                </li>
                <li className={previa.com_erro > 0 ? "importar-com-erro" : undefined}>
                  <strong>{previa.com_erro}</strong> {previa.com_erro === 1 ? "linha com erro (não entra)" : "linhas com erro (não entram)"}
                </li>
                {previa.fora_do_periodo > 0 && (
                  <li>
                    <strong>{previa.fora_do_periodo}</strong> {previa.fora_do_periodo === 1 ? "dia fica" : "dias ficam"} fora do período escolhido (não{" "}
                    {previa.fora_do_periodo === 1 ? "entra" : "entram"})
                  </li>
                )}
                {previa.com_aviso > 0 && (
                  <li className="importar-com-erro">
                    <strong>{previa.com_aviso}</strong> {previa.com_aviso === 1 ? "valor tinha sinal (< ou >) e entra sem o sinal" : "valores tinham sinal (< ou >) e entram sem o sinal"}
                    <ul className="texto-secundario" aria-label="Avisos por linha">
                      {previa.avisos.map((a) => (
                        <li key={`${a.linha}-${a.motivo}`}>
                          Linha {a.linha}: {a.motivo}
                        </li>
                      ))}
                    </ul>
                  </li>
                )}
                {previa.arredondadas > 0 && (
                  <li className="texto-secundario">
                    {previa.arredondadas} {previa.arredondadas === 1 ? "valor tinha" : "valores tinham"} mais de 2 casas e {previa.arredondadas === 1 ? "entra" : "entram"}{" "}
                    com 2.
                  </li>
                )}
              </ul>
              {previa.motivos.length > 1 && (
                <ul className="importar-contagem texto-secundario" aria-label="Linhas com erro por motivo">
                  {previa.motivos.map((m) => (
                    <li key={m.motivo}>
                      {m.quantidade} × {m.motivo}
                    </li>
                  ))}
                </ul>
              )}
              {aConferir.length > 0 && (
                <div className="tabela-rolagem importar-fabricas">
                  <table className="tabela-dados">
                    <caption>Pontos que não casaram com os do cadastro: escolha o ponto do app (ou ignore). Nenhum ponto novo é criado.</caption>
                    <thead>
                      <tr>
                        <th>Unidade</th>
                        <th>Pt.</th>
                        <th>Veio na planilha</th>
                        <th>Dias</th>
                        <th>Ponto do app</th>
                      </tr>
                    </thead>
                    <tbody>
                      {aConferir.map((p) => (
                        <tr key={p.chave}>
                          <td>{NOME_UNIDADE[p.unidade] ?? p.unidade}</td>
                          <td>{p.pt ?? "—"}</td>
                          <td>{p.nome}</td>
                          <td>{p.blocos}</td>
                          <td>
                            <select
                              aria-label={`Ponto do app para ${p.nome} (${NOME_UNIDADE[p.unidade] ?? p.unidade})`}
                              value={escolhas[p.chave] ?? ""}
                              disabled={ocupado}
                              onChange={(e) => setEscolhas({ ...escolhas, [p.chave]: e.target.value })}
                            >
                              <option value="">{p.sugestao != null ? "Escolha..." : "Sem sugestão: escolha..."}</option>
                              {(previa.pontos_do_app[p.unidade] ?? []).map((q) => (
                                <option key={q.id} value={q.id}>
                                  {q.nome}
                                  {q.id === p.sugestao ? " (mesmo número)" : ""}
                                </option>
                              ))}
                              <option value={IGNORAR}>Ignorar este ponto</option>
                            </select>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {previa.exemplos.length > 0 && (
                <div className="tabela-rolagem">
                  <table className="tabela-dados">
                    <caption>As primeiras coletas que entram</caption>
                    <thead>
                      <tr>
                        <th>Linha</th>
                        <th>Unidade</th>
                        <th>Dia</th>
                        <th>Pontos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previa.exemplos.map((e) => (
                        <tr key={`${e.unidade}-${e.dia}`}>
                          <td>{e.linha}</td>
                          <td>{NOME_UNIDADE[e.unidade] ?? e.unidade}</td>
                          <td>{dia(e.dia)}</td>
                          <td>{e.linhas}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {previa.erros.length > 0 && (
                <div className="tabela-rolagem importar-erros">
                  <table className="tabela-dados">
                    <caption>Linhas com erro: corrija na planilha e importe de novo (o que já entrou é ignorado)</caption>
                    <thead>
                      <tr>
                        <th>Linha</th>
                        <th>Motivo</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previa.erros.map((e) => (
                        <tr key={`${e.linha}-${e.motivo}`}>
                          <td>{e.linha}</td>
                          <td className="importar-motivo">{e.motivo}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {previa.mais_erros > 0 && <p className="texto-secundario">e mais {previa.mais_erros} linhas com erro.</p>}
                </div>
              )}
            </>
          )}
          <div className="botoes-lado">
            {previa && (
              <button type="button" className="botao botao-principal" disabled={ocupado || previa.blocos_novos === 0 || faltaEscolher} onClick={() => void importar()}>
                {ocupado
                  ? "Importando..."
                  : previa.blocos_novos === 0
                    ? "Nada novo para importar"
                    : faltaEscolher
                      ? "Escolha os pontos acima"
                      : `Importar ${previa.blocos_novos} ${previa.blocos_novos === 1 ? "coleta" : "coletas"}`}
              </button>
            )}
            <button type="button" className="botao botao-simples" disabled={ocupado} onClick={fechar}>
              Cancelar
            </button>
          </div>
        </div>
      )}
      {listaAberta && (
        <div className="importar-lista">
          {lista === null ? (
            <p className="carregando">Carregando...</p>
          ) : lista.length === 0 ? (
            <p className="texto-secundario">Nenhuma importação valendo. As excluídas ficam 30 dias na Lixeira.</p>
          ) : (
            <ul>
              {lista.map((i) => (
                <li key={i.id}>
                  <span>
                    <strong>{i.coletas}</strong> {i.coletas === 1 ? "coleta" : "coletas"} · {i.importado_em} · {i.importado_por ?? "—"}
                    {i.arquivo ? ` · ${i.arquivo}` : ""}
                  </span>
                  <BotaoExcluir
                    tipo="importacoes_agua_fq"
                    id={i.id}
                    oQue={`a importação de ${i.coletas} coleta(s) de ${i.importado_em}`}
                    texto="Excluir importação"
                    aoExcluir={() => {
                      void carregarLista();
                      aoMudar();
                    }}
                  />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
