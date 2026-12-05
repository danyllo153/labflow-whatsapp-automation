import { useCallback, useEffect, useRef, useState } from "react";

import Dica from "../../componentes/Dica";
import { enviarArquivo, lerJson } from "../../api";
import BotaoExcluir from "../../componentes/BotaoExcluir";
import { formatar } from "../dados/formatos";

/**
 * "Importar planilha" dos Tanquinhos de FCOJ (tarefa C34): lê o histórico das bombas (a planilha mensal do laboratório), mostra a
 * PRÉVIA (quantas bombas entram, quantas já existem, quais linhas têm erro) e só grava no "Confirmar". Reimportar o mesmo arquivo
 * não duplica. Desfazer: excluir a importação (vai para a Lixeira, de onde volta por 30 dias). Todo texto vem da API e entra pelo
 * React (textContent), nunca como HTML.
 */
const BASE = "/fcoj-micro/importar-bombas";
const TIPO_BINARIO = "application/octet-stream";

interface ErroDeLinha {
  aba: string;
  linha: number;
  motivo: string;
}
interface Exemplo {
  aba: string;
  linha: number;
  data_coleta: string;
  nome: string;
  swab: boolean;
  resultado: string;
}
interface Previa {
  lidas: number;
  novas: number;
  ja_existem: number;
  ja_importadas: number;
  ja_no_app: number;
  sem_resultado: number;
  com_erro: number;
  erros: ErroDeLinha[];
  mais_erros: number;
  periodo_de: string | null;
  periodo_ate: string | null;
  coletas_novas: number;
  com_swab: number;
  exemplos: Exemplo[];
  abas_lidas: number;
  abas_puladas: number;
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

export default function ImportarBombas({ aoMudar }: { aoMudar: () => void | Promise<void> }) {
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<File | null>(null);
  const [previa, setPrevia] = useState<Previa | null>(null);
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [listaAberta, setListaAberta] = useState(false);
  const [lista, setLista] = useState<Importacao[] | null>(null);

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
    setArquivo(null);
    setPrevia(null);
    setErro("");
    if (entrada.current) entrada.current.value = "";
  }

  async function escolher(f: File | undefined) {
    if (!f) return;
    setArquivo(f);
    setPrevia(null);
    setErro("");
    setFeito("");
    setOcupado(true);
    try {
      setPrevia(await enviarArquivo<Previa>(`${BASE}/previa`, f, "POST", TIPO_BINARIO));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível ler a planilha.");
    } finally {
      setOcupado(false);
    }
  }

  async function confirmar() {
    if (!arquivo) return;
    setOcupado(true);
    setErro("");
    try {
      const r = await enviarArquivo<Gravado>(`${BASE}/gravar?arquivo=${encodeURIComponent(arquivo.name)}`, arquivo, "POST", TIPO_BINARIO);
      fechar();
      setFeito(r.importadas > 0 ? `${r.importadas} bomba(s) importada(s). Já aparecem em Resultados.` : r.texto);
      await aoMudar();
      if (listaAberta) void carregarLista();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível importar.");
    } finally {
      setOcupado(false);
    }
  }

  const aberto = arquivo !== null;
  return (
    <section className="cartao importar-resultados" aria-label="Importar planilha das bombas">
      <div className="importar-topo">
        <h2>Importar histórico das bombas</h2>
        <div className="botoes-lado">
          <Dica texto="Lê a planilha mensal das bombas do laboratório e mostra o que vai entrar antes de gravar">
            <button type="button" className="botao botao-principal" onClick={() => entrada.current?.click()}>
              Importar planilha
            </button>
          </Dica>
          <button type="button" className="botao botao-simples" aria-expanded={listaAberta} onClick={() => setListaAberta(!listaAberta)}>
            {listaAberta ? "Esconder importações feitas" : "Importações feitas"}
          </button>
        </div>
        <input
          ref={entrada}
          type="file"
          hidden
          accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="Planilha das bombas"
          onChange={(e) => void escolher(e.target.files?.[0])}
        />
      </div>
      {feito && (
        <p className="mensagem-ok" role="status">
          {feito}
        </p>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aberto && !previa && !erro && <p className="carregando">Lendo a planilha...</p>}
      {aberto && previa && (
        <div className="importar-previa" role="group" aria-label="Prévia da importação" aria-live="polite">
          <p>
            Li <strong>{previa.lidas}</strong> linhas de bomba em {previa.abas_lidas} {previa.abas_lidas === 1 ? "aba" : "abas"}.{" "}
            <strong>{previa.novas}</strong> {previa.novas === 1 ? "entra" : "entram"}
            {previa.novas > 0 && previa.periodo_de && previa.periodo_ate && (
              <>
                {" "}
                em {previa.coletas_novas} {previa.coletas_novas === 1 ? "coleta" : "coletas"} (de {formatar(previa.periodo_de, "data")} a {formatar(previa.periodo_ate, "data")}
                {previa.com_swab > 0 ? `, ${previa.com_swab} com Swab` : ""})
              </>
            )}
            .
          </p>
          <ul>
            {previa.ja_existem > 0 && (
              <li>
                {previa.ja_existem} já existem e não entram de novo ({previa.ja_importadas} de importação anterior, {previa.ja_no_app} já registradas no app).
              </li>
            )}
            {previa.sem_resultado > 0 && <li>{previa.sem_resultado} sem nenhum resultado lido (só traço ou vazio): ficam de fora.</li>}
            {previa.com_erro > 0 && <li>{previa.com_erro} com erro: não entram (veja abaixo).</li>}
          </ul>
          {previa.exemplos.length > 0 && (
            <div className="tabela-rolavel">
              <table className="tabela-dados">
                <caption>Primeiras que vão entrar</caption>
                <thead>
                  <tr>
                    <th>Coleta</th>
                    <th>Bomba</th>
                    <th>Resultados</th>
                  </tr>
                </thead>
                <tbody>
                  {previa.exemplos.map((x) => (
                    <tr key={`${x.aba}-${x.linha}`}>
                      <td>{formatar(x.data_coleta, "data")}</td>
                      <td>
                        {x.nome}
                        {x.swab ? " (Swab)" : ""}
                      </td>
                      <td>{x.resultado}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {previa.erros.length > 0 && (
            <div className="tabela-rolavel">
              <table className="tabela-dados">
                <caption>Linhas com erro</caption>
                <thead>
                  <tr>
                    <th>Aba</th>
                    <th>Linha</th>
                    <th>Motivo</th>
                  </tr>
                </thead>
                <tbody>
                  {previa.erros.map((x) => (
                    <tr key={`${x.aba}-${x.linha}`}>
                      <td>{x.aba}</td>
                      <td>{x.linha}</td>
                      <td>{x.motivo}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {previa.mais_erros > 0 && <p className="texto-secundario">e mais {previa.mais_erros} linhas com erro.</p>}
            </div>
          )}
          <div className="botoes-lado">
            <button type="button" className="botao botao-principal" disabled={ocupado || previa.novas === 0} onClick={() => void confirmar()}>
              {ocupado ? "Importando..." : previa.novas === 0 ? "Nada novo para importar" : "Confirmar"}
            </button>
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
                    <strong>{i.linhas}</strong> {i.linhas === 1 ? "bomba" : "bombas"} · {i.importado_em} · {i.importado_por ?? "—"}
                    {i.arquivo ? ` · ${i.arquivo}` : ""}
                  </span>
                  <BotaoExcluir
                    tipo="importacoes_resultados"
                    id={i.id}
                    oQue={`a importação de ${i.linhas} bomba(s) de ${i.importado_em}`}
                    texto="Excluir importação"
                    aoExcluir={() => {
                      void carregarLista();
                      void aoMudar();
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
