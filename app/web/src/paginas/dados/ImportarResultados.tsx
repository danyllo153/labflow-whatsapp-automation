import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { enviarArquivo, lerJson } from "../../api";
import BotaoExcluir from "../../componentes/BotaoExcluir";

/**
 * Importar resultados antigos de TAB e Coliformes (29/11): "Baixar modelo" (o app gera o .xlsx na hora) e "Importar resultados".
 * A importação faz uma PRÉVIA antes de gravar (quantas linhas entram, quantas já existem e quais têm erro) e só grava no
 * "Importar" da própria tela (nada de janela do navegador). Desfazer: excluir a importação (vai para a Lixeira).
 * Todo texto vem da API e entra pelo React (nunca innerHTML).
 */
export type TesteImportavel = "tab" | "coliformes";

interface ErroDeLinha {
  linha: number;
  motivo: string;
}
interface Exemplo {
  linha: number;
  data_coleta: string;
  origem: string;
  referencia: string;
  alvo: string;
  fabrica: string | null;
  resultado: string;
}
export interface PreviaDaImportacao {
  teste: string;
  lidas: number;
  novas: number;
  ja_existem: number;
  ja_importadas: number;
  ja_no_app: number;
  repetidas_no_arquivo: number;
  com_erro: number;
  erros: ErroDeLinha[];
  mais_erros: number;
  positivas_novas: number;
  periodo_de: string | null;
  periodo_ate: string | null;
  exemplos: Exemplo[];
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

const BASE = "/paginas/importar-resultados";
const NOME = { tab: "TAB", coliformes: "Coliformes" } as const;
const TIPO_BINARIO = "application/octet-stream";

function dia(iso: string | null): string {
  return iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "";
}

/**
 * Estado da importação. Devolve os dois pedaços da tela: `botoes` (vão na barra de ações, ao lado do Exportar Excel) e `painel`
 * (vai abaixo do cabeçalho: prévia, erros e a lista das importações).
 */
export function useImportarResultados(teste: TesteImportavel, aoMudar: () => void): { botoes: ReactNode; painel: ReactNode } {
  const entrada = useRef<HTMLInputElement>(null);
  const [aberto, setAberto] = useState(false);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [previa, setPrevia] = useState<PreviaDaImportacao | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [feito, setFeito] = useState("");
  const [lista, setLista] = useState<Importacao[] | null>(null);
  const [listaAberta, setListaAberta] = useState(false);

  const carregarLista = useCallback(async () => {
    try {
      setLista(await lerJson<Importacao[]>(`${BASE}/${teste}`));
    } catch {
      setLista([]);
    }
  }, [teste]);
  useEffect(() => {
    if (listaAberta) void carregarLista();
  }, [listaAberta, carregarLista]);

  function fechar() {
    setAberto(false);
    setArquivo(null);
    setPrevia(null);
    setErro("");
    if (entrada.current) entrada.current.value = "";
  }

  async function escolher(f: File | undefined) {
    if (!f) return;
    setAberto(true);
    setArquivo(f);
    setPrevia(null);
    setErro("");
    setFeito("");
    setOcupado(true);
    try {
      setPrevia(await enviarArquivo<PreviaDaImportacao>(`${BASE}/${teste}/previa`, f, "POST", TIPO_BINARIO));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível ler a planilha.");
    } finally {
      setOcupado(false);
    }
  }

  async function importar() {
    if (!arquivo) return;
    setOcupado(true);
    setErro("");
    try {
      const r = await enviarArquivo<Gravado>(`${BASE}/${teste}/gravar?arquivo=${encodeURIComponent(arquivo.name)}`, arquivo, "POST", TIPO_BINARIO);
      fechar();
      setFeito(r.importadas > 0 ? `${r.importadas} resultado(s) importado(s). Os gráficos e a lista já mostram.` : r.texto);
      aoMudar();
      if (listaAberta) void carregarLista();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível importar.");
    } finally {
      setOcupado(false);
    }
  }

  const botoes = (
    <>
      <a className="botao-icone" href={`${BASE}/${teste}/modelo`} download title={`Baixar o modelo do ${NOME[teste]} (Excel)`}>
        Baixar modelo
      </a>
      <button type="button" className="botao-icone" onClick={() => entrada.current?.click()} title="Importar resultados antigos de uma planilha">
        Importar resultados
      </button>
      <button type="button" className="botao-icone" aria-pressed={listaAberta} onClick={() => setListaAberta(!listaAberta)} title="Ver e desfazer as importações já feitas">
        Importações feitas
      </button>
      <input
        ref={entrada}
        type="file"
        hidden
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        aria-label="Planilha de resultados"
        onChange={(e) => void escolher(e.target.files?.[0])}
      />
    </>
  );

  const painel =
    aberto || feito || listaAberta ? (
      <section className="cartao importar-resultados" aria-label={`Importar resultados de ${NOME[teste]}`}>
        <div className="importar-topo">
          <h2>Importar resultados antigos de {NOME[teste]}</h2>
          <button type="button" className="link-botao" aria-expanded={listaAberta} onClick={() => setListaAberta(!listaAberta)}>
            {listaAberta ? "Esconder importações feitas" : "Importações feitas"}
          </button>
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
                    <strong>{previa.novas}</strong> {previa.novas === 1 ? "resultado entra" : "resultados entram"}
                    {previa.novas > 0 && (
                      <span className="texto-secundario">
                        {" "}
                        ({previa.positivas_novas} {previa.positivas_novas === 1 ? "positivo" : "positivos"}, de {dia(previa.periodo_de)} a {dia(previa.periodo_ate)})
                      </span>
                    )}
                  </li>
                  <li>
                    <strong>{previa.ja_existem}</strong> {previa.ja_existem === 1 ? "já existe e será ignorado" : "já existem e serão ignorados"}
                    {previa.ja_existem > 0 && (
                      <span className="texto-secundario">
                        {" "}
                        ({previa.ja_importadas} já importados, {previa.ja_no_app} já no app, {previa.repetidas_no_arquivo} repetidos no arquivo)
                      </span>
                    )}
                  </li>
                  <li className={previa.com_erro > 0 ? "importar-com-erro" : undefined}>
                    <strong>{previa.com_erro}</strong> {previa.com_erro === 1 ? "linha com erro (não entra)" : "linhas com erro (não entram)"}
                  </li>
                </ul>
                {previa.exemplos.length > 0 && (
                  <div className="tabela-rolagem">
                    <table className="tabela-dados">
                      <caption>As primeiras linhas que entram</caption>
                      <thead>
                        <tr>
                          <th>Linha</th>
                          <th>Coleta</th>
                          <th>Origem</th>
                          <th>Load, tanque ou navio</th>
                          <th>Composta / lote</th>
                          <th>Fábrica</th>
                          <th>Resultado</th>
                        </tr>
                      </thead>
                      <tbody>
                        {previa.exemplos.map((e) => (
                          <tr key={e.linha}>
                            <td>{e.linha}</td>
                            <td>{dia(e.data_coleta)}</td>
                            <td>{e.origem}</td>
                            <td>{e.referencia}</td>
                            <td>{e.alvo}</td>
                            <td>{e.fabrica ?? "—"}</td>
                            <td>{e.resultado}</td>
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
                          <tr key={e.linha}>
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
                <button type="button" className="botao botao-principal" disabled={ocupado || previa.novas === 0} onClick={() => void importar()}>
                  {ocupado ? "Importando..." : previa.novas === 0 ? "Nada novo para importar" : `Importar ${previa.novas} ${previa.novas === 1 ? "resultado" : "resultados"}`}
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
                      <strong>{i.linhas}</strong> {i.linhas === 1 ? "resultado" : "resultados"} · {i.importado_em} · {i.importado_por ?? "—"}
                      {i.arquivo ? ` · ${i.arquivo}` : ""}
                    </span>
                    <BotaoExcluir
                      tipo="importacoes_resultados"
                      id={i.id}
                      oQue={`a importação de ${i.linhas} resultado(s) de ${i.importado_em}`}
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
    ) : null;

  return { botoes, painel };
}
