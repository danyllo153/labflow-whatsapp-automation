import { useCallback, useEffect, useRef, useState } from "react";

import { enviarArquivo, lerJson } from "../../api";
import BotaoExcluir from "../../componentes/BotaoExcluir";
import { formatarData } from "../../datas";

/**
 * Importar o histórico de desvios da planilha do laboratório (migration 126, P22): "Importar planilha" faz uma PRÉVIA antes de gravar
 * (quantos desvios entram, quantos já existem e quais linhas têm erro) e só grava no "Importar" da própria tela. A coluna Origem é a
 * fábrica: só vale nome do cadastro; o que não bate vem com a mais parecida sugerida e a pessoa confirma ou escolhe "sem fábrica".
 * Desfazer: excluir a importação (vai para a Lixeira). Todo texto vem da API e entra pelo React (nunca innerHTML).
 */
interface ErroDeLinha {
  aba: string;
  linha: number;
  motivo: string;
}
interface Exemplo {
  aba: string;
  linha: number;
  data_ocorrencia: string;
  local: string | null;
  produto: string | null;
  fabrica: string | null;
  ocorrencia: string;
}
interface FabricaAConferir {
  como_veio: string;
  chave: string;
  linhas: number;
  sugestao: string | null;
}
export interface PreviaDosDesvios {
  lidas: number;
  novas: number;
  ja_existem: number;
  ja_importadas: number;
  repetidas_no_arquivo: number;
  com_erro: number;
  erros: ErroDeLinha[];
  mais_erros: number;
  motivos: { motivo: string; quantidade: number }[];
  abas_lidas: string[];
  abas_ignoradas: string[];
  periodo_de: string | null;
  periodo_ate: string | null;
  exemplos: Exemplo[];
  fabricas_a_conferir: FabricaAConferir[];
  fabricas_cadastro: string[];
  sem_fabrica: number;
}
interface Gravado {
  importacao_id: number | null;
  importadas: number;
  ja_existem: number;
  com_erro: number;
  texto: string;
}
interface Importacao {
  id: number;
  arquivo: string | null;
  linhas: number;
  importado_por: string | null;
  importado_em: string;
}

const BASE = "/paginas/desvios-historico";
const TIPO_BINARIO = "application/octet-stream";

function dia(iso: string | null): string {
  return iso ? formatarData(iso) : "";
}

export default function ImportarDesvios({ aoMudar }: { aoMudar: () => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [aberto, setAberto] = useState(false);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [previa, setPrevia] = useState<PreviaDosDesvios | null>(null);
  const [conferir, setConferir] = useState<FabricaAConferir[]>([]);
  const [escolhas, setEscolhas] = useState<Record<string, string>>({}); // chave normalizada -> fábrica do cadastro ("" = sem fábrica)
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [feito, setFeito] = useState("");
  const [lista, setLista] = useState<Importacao[] | null>(null);
  const [listaAberta, setListaAberta] = useState(false);

  const carregarLista = useCallback(async () => {
    try {
      setLista(await lerJson<Importacao[]>(`${BASE}/importacoes`));
    } catch {
      setLista([]);
    }
  }, []);
  useEffect(() => {
    if (listaAberta) void carregarLista();
  }, [listaAberta, carregarLista]);

  const ajustesEm = (e: Record<string, string>) => JSON.stringify(Object.fromEntries(Object.entries(e).map(([k, v]) => [k, v === "" ? null : v])));
  const consulta = (e: Record<string, string>) => (Object.keys(e).length ? `?ajustes_fabricas=${encodeURIComponent(ajustesEm(e))}` : "");

  function fechar() {
    setAberto(false);
    setArquivo(null);
    setPrevia(null);
    setConferir([]);
    setEscolhas({});
    setErro("");
    if (entrada.current) entrada.current.value = "";
  }

  async function ler(f: File, e: Record<string, string>, primeira: boolean) {
    setOcupado(true);
    setErro("");
    try {
      let p = await enviarArquivo<PreviaDosDesvios>(`${BASE}/previa${consulta(e)}`, f, "POST", TIPO_BINARIO);
      if (primeira) {
        // a lista de fábricas a conferir fica fixa (depois de escolher, a API já não as lista); a sugestão já vem escolhida
        const padrao = Object.fromEntries(p.fabricas_a_conferir.map((x) => [x.chave, x.sugestao ?? ""]));
        setConferir(p.fabricas_a_conferir);
        setEscolhas(padrao);
        if (p.fabricas_a_conferir.some((x) => x.sugestao)) {
          p = await enviarArquivo<PreviaDosDesvios>(`${BASE}/previa${consulta(padrao)}`, f, "POST", TIPO_BINARIO); // contas com as sugestões
        }
      }
      setPrevia(p);
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível ler a planilha.");
    } finally {
      setOcupado(false);
    }
  }

  async function escolher(f: File | undefined) {
    if (!f) return;
    setAberto(true);
    setArquivo(f);
    setPrevia(null);
    setFeito("");
    await ler(f, {}, true);
  }

  function escolherFabrica(chave: string, valor: string) {
    const novas = { ...escolhas, [chave]: valor };
    setEscolhas(novas);
    if (arquivo) void ler(arquivo, novas, false);
  }

  async function importar() {
    if (!arquivo) return;
    setOcupado(true);
    setErro("");
    try {
      const r = await enviarArquivo<Gravado>(
        `${BASE}/gravar?arquivo=${encodeURIComponent(arquivo.name)}${Object.keys(escolhas).length ? `&ajustes_fabricas=${encodeURIComponent(ajustesEm(escolhas))}` : ""}`,
        arquivo,
        "POST",
        TIPO_BINARIO,
      );
      fechar();
      setFeito(r.importadas > 0 ? `${r.importadas} desvio(s) importado(s). O histórico já mostra.` : r.texto);
      aoMudar();
      if (listaAberta) void carregarLista();
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível importar.");
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section className="cartao importar-resultados" aria-label="Importar histórico de desvios">
      <div className="importar-topo">
        <h2>Importar histórico de desvios</h2>
        <div className="botoes-lado">
          <button type="button" className="botao botao-simples" onClick={() => entrada.current?.click()} title="Importar a planilha de desvios do laboratório (.xlsx)">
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
          aria-label="Planilha de desvios"
          onChange={(e) => void escolher(e.target.files?.[0])}
        />
      </div>
      {feito && (
        <p className="mensagem-ok" role="status">
          {feito}
        </p>
      )}
      {aberto && (
        <div className="importar-previa" aria-live="polite">
          <p>
            Arquivo: <strong>{arquivo?.name}</strong>
            {previa && <span className="texto-secundario"> · abas lidas: {previa.abas_lidas.join(", ")}</span>}
          </p>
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
                  <strong>{previa.novas}</strong> {previa.novas === 1 ? "desvio entra" : "desvios entram"}
                  {previa.novas > 0 && (
                    <span className="texto-secundario">
                      {" "}
                      (de {dia(previa.periodo_de)} a {dia(previa.periodo_ate)}
                      {previa.sem_fabrica > 0 ? `; ${previa.sem_fabrica} sem fábrica` : ""})
                    </span>
                  )}
                </li>
                <li>
                  <strong>{previa.ja_existem}</strong> {previa.ja_existem === 1 ? "já existe e será ignorado" : "já existem e serão ignorados"}
                  {previa.ja_existem > 0 && (
                    <span className="texto-secundario">
                      {" "}
                      ({previa.ja_importadas} já importados, {previa.repetidas_no_arquivo} repetidos no arquivo)
                    </span>
                  )}
                </li>
                <li className={previa.com_erro > 0 ? "importar-com-erro" : undefined}>
                  <strong>{previa.com_erro}</strong> {previa.com_erro === 1 ? "linha com erro (não entra)" : "linhas com erro (não entram)"}
                </li>
                {previa.abas_ignoradas.length > 0 && (
                  <li>
                    <strong>{previa.abas_ignoradas.length}</strong> {previa.abas_ignoradas.length === 1 ? "aba não segue o formato e foi pulada" : "abas não seguem o formato e foram puladas"}{" "}
                    <span className="texto-secundario">({previa.abas_ignoradas.join(", ")})</span>
                  </li>
                )}
              </ul>
              {conferir.length > 0 && (
                <div className="importar-fabricas">
                  <h3>Fábricas fora do cadastro</h3>
                  <p className="texto-secundario">
                    A coluna Origem é a fábrica, e só vale a do cadastro. Confira a sugestão ou escolha &quot;Sem fábrica&quot;; o desvio entra do mesmo jeito.
                  </p>
                  <ul>
                    {conferir.map((f) => (
                      <li key={f.chave}>
                        <label>
                          <strong>{f.como_veio}</strong> <span className="texto-secundario">({f.linhas} {f.linhas === 1 ? "linha" : "linhas"})</span>{" "}
                          <select
                            aria-label={`Fábrica para ${f.como_veio}`}
                            value={escolhas[f.chave] ?? ""}
                            disabled={ocupado}
                            onChange={(e) => escolherFabrica(f.chave, e.target.value)}
                          >
                            <option value="">Sem fábrica</option>
                            {previa.fabricas_cadastro.map((n) => (
                              <option key={n} value={n}>
                                {n}
                                {n === f.sugestao ? " (sugerida)" : ""}
                              </option>
                            ))}
                          </select>
                        </label>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {previa.motivos.length > 1 && (
                <ul className="importar-contagem texto-secundario" aria-label="Linhas com erro por motivo">
                  {previa.motivos.map((m) => (
                    <li key={m.motivo}>
                      {m.quantidade} × {m.motivo}
                    </li>
                  ))}
                </ul>
              )}
              {previa.exemplos.length > 0 && (
                <div className="tabela-rolagem">
                  <table className="tabela-dados">
                    <caption>As primeiras linhas que entram</caption>
                    <thead>
                      <tr>
                        <th>Linha</th>
                        <th>Data</th>
                        <th>Navio / local</th>
                        <th>Produto</th>
                        <th>Fábrica</th>
                        <th>Ocorrência</th>
                      </tr>
                    </thead>
                    <tbody>
                      {previa.exemplos.map((e) => (
                        <tr key={`${e.aba}-${e.linha}`}>
                          <td>
                            {e.aba} · {e.linha}
                          </td>
                          <td>{dia(e.data_ocorrencia)}</td>
                          <td>{e.local ?? "—"}</td>
                          <td>{e.produto ?? "—"}</td>
                          <td>{e.fabrica ?? "—"}</td>
                          <td>{e.ocorrencia}</td>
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
                        <tr key={`${e.aba}-${e.linha}-${e.motivo}`}>
                          <td>
                            {e.aba} · {e.linha}
                          </td>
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
              <button type="button" className="botao botao-principal" disabled={ocupado || previa.novas === 0} onClick={() => void importar()}>
                {ocupado ? "Importando..." : previa.novas === 0 ? "Nada novo para importar" : `Importar ${previa.novas} ${previa.novas === 1 ? "desvio" : "desvios"}`}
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
                    <strong>{i.linhas}</strong> {i.linhas === 1 ? "desvio" : "desvios"} · {i.importado_em} · {i.importado_por ?? "—"}
                    {i.arquivo ? ` · ${i.arquivo}` : ""}
                  </span>
                  <BotaoExcluir
                    tipo="importacoes_desvios"
                    id={i.id}
                    oQue={`a importação de ${i.linhas} desvio(s) de ${i.importado_em}`}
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
