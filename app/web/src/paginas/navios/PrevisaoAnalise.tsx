import { useEffect, useState } from "react";

import { lerJson } from "../../api";

/**
 * Aba "Previsão de análise" da página do navio: só leitura, calculada no servidor da revisão atual.
 * Textos só pelo React (nunca innerHTML). Valor nulo seria fórmula não definida (hoje todas têm fórmula).
 */
interface Linha {
  chave: string;
  rotulo: string;
  unidade: string;
  valor: number | null;
  detalhe?: string | null;
}

interface Previsao {
  tem_revisao: boolean;
  revisao?: number;
  n_fcoj?: number;
  t_nfc?: number;
  marcas?: Record<string, boolean>;
  fcoj?: Linha[];
  nfc?: Linha[];
  total?: Linha[];
  tanques_por_analise?: Record<string, string[]>;
}

const MARCAS = ["FCOJ", "NFC", "Coliforme", "Howard", "TAB"];
const ANALISES = ["Coliforme", "Howard", "TAB"];

function Valor({ l }: { l: Linha }) {
  if (l.valor === null) return <span className="texto-secundario">a definir</span>;
  return (
    <>
      {l.valor.toLocaleString("pt-BR")}
      {l.unidade && <span className="texto-secundario"> {l.unidade}</span>}
      {l.detalhe && <span className="texto-secundario"> ({l.detalhe})</span>}
    </>
  );
}

function Detalhe({ titulo, linhas, vazio }: { titulo: string; linhas: Linha[]; vazio: string }) {
  return (
    <section className="cartao" aria-label={titulo}>
      <h2>{titulo}</h2>
      {linhas.length === 0 ? (
        <p className="texto-secundario">{vazio}</p>
      ) : (
        <table className="tabela-dados tabela-previsao" aria-label={`Detalhe ${titulo}`}>
          <tbody>
            {linhas.map((l) => (
              <tr key={l.chave}>
                <th scope="row">{l.rotulo}</th>
                <td>
                  <Valor l={l} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default function PrevisaoAnalise({ viagemId }: { viagemId: number }) {
  const [dados, setDados] = useState<Previsao | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    lerJson<Previsao>(`/navios/viagens/${viagemId}/previsao-analise`)
      .then(setDados)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [viagemId]);
  if (erro)
    return (
      <p className="mensagem-erro" role="alert">
        {erro}
      </p>
    );
  if (!dados) return <p className="texto-secundario">Carregando...</p>;
  if (!dados.tem_revisao) return <p className="texto-secundario">Sem revisão ainda</p>;
  const marcas = dados.marcas ?? {};
  const porAnalise = dados.tanques_por_analise ?? {};
  return (
    <>
      <p className="previsao-marcas" aria-label="Marcas da previsão">
        {MARCAS.map((m) => (
          <span key={m} className={marcas[m] ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-neutra"}>
            {marcas[m] ? m : `${m}: não`}
          </span>
        ))}
      </p>
      <div className="previsao-contagens">
        <div className="previsao-contagem">
          <span className="numero">{dados.n_fcoj ?? 0}</span>
          <span className="rotulo">Amostras FCOJ</span>
        </div>
        <div className="previsao-contagem">
          <span className="numero">{dados.t_nfc ?? 0}</span>
          <span className="rotulo">Tanques NFC</span>
        </div>
      </div>
      <section className="cartao" aria-label="Quantidade total">
        <h2>Quantidade total</h2>
        <div className="previsao-total">
          {(dados.total ?? []).map((l) => (
            <div key={l.chave} className="previsao-item">
              <span className="numero">{l.valor === null ? "a definir" : l.valor.toLocaleString("pt-BR")}</span>
              <span className="rotulo">
                {l.rotulo}
                {l.unidade ? ` (${l.unidade})` : ""}
              </span>
              {l.detalhe && <span className="volume">{l.detalhe}</span>}
            </div>
          ))}
        </div>
      </section>
      <Detalhe titulo="FCOJ" linhas={dados.fcoj ?? []} vazio="Sem amostras FCOJ nesta revisão." />
      <Detalhe titulo="NFC" linhas={dados.nfc ?? []} vazio="Sem tanques NFC nesta revisão." />
      <section className="cartao" aria-label="Tanques por análise">
        <h2>Tanques para cada análise</h2>
        <table className="tabela-dados tabela-previsao" aria-label="Tanques por análise">
          <tbody>
            {ANALISES.map((a) => (
              <tr key={a}>
                <th scope="row">{a}</th>
                <td>{(porAnalise[a] ?? []).join(" / ") || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
