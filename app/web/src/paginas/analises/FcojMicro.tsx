import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../../api";
import { CampoData } from "../../componentes/CampoData";
import { CabecalhoDaPagina } from "../../componentes/CabecalhoDaPagina";
import { formatar } from "../dados/formatos";

/**
 * Tanquinhos de FCOJ (Contagem e B.L) e Swab SRK (C.T e B.L, diluição 1 por padrão): pedidos P18 e P19 (leva de 02/12).
 * No menu Análises FCOJ, junto do Recebimento e do Embarque FCOJ. Registrar passa pela prévia antes do Confirmar.
 * A cor vem da situação que a API calcula pelos limites cadastrados (Admin › Limites, com vigência); sem limite
 * cadastrado a linha fica sem cor e diz "Sem limite cadastrado". Toda a escrita na tela é por textContent (React).
 */

type Qual = "tanquinhos" | "swab-srk";
type Situacao = "sem_limite" | "ok" | "alerta" | "acao" | "pendente";

interface Linha {
  id: number | null;
  identificacao: string;
  coletado_em: string;
  diluicao: number | null;
  ct: number | null;
  bl: number | null;
  ct_situacao: Situacao;
  bl_situacao: Situacao;
  situacao: Situacao;
  texto: string;
  registrado_por: string | null;
}

interface Lista {
  titulo: string;
  nome_da_acao: string;
  pode_lancar: boolean;
  tem_limites: boolean;
  itens: Linha[];
}

const TEXTOS: Record<Qual, { titulo: string; icone: string; cor: string; ct: string; descricao: string }> = {
  tanquinhos: {
    titulo: "Tanquinhos de FCOJ",
    icone: "recebimento-fcoj",
    cor: "fcoj",
    ct: "Contagem",
    descricao: "Contagem e B.L de cada tanquinho, com a situação pelo alerta e pela ação.",
  },
  "swab-srk": {
    titulo: "Swab SRK",
    icone: "embarque-fcoj",
    cor: "embarque",
    ct: "C.T",
    descricao: "C.T e B.L de cada swab, com a diluição (1 por padrão) e a situação pelo alerta e pelo limite.",
  },
};

export function classeDaSituacaoMicro(s: Situacao): string {
  if (s === "ok") return "etiqueta etiqueta-ok";
  if (s === "acao") return "etiqueta etiqueta-nao-ok";
  if (s === "alerta") return "etiqueta etiqueta-pendente";
  return "etiqueta etiqueta-neutra"; // sem limite ou sem resultado: nada de verde nem de vermelho
}

function hojeEmSaoPaulo(): string {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("pt-BR", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" })
      .formatToParts(new Date())
      .map((x) => [x.type, x.value]),
  );
  return `${p.year}-${p.month}-${p.day}`;
}

/** "12,5" ou "12.5" -> 12.5; vazio -> null; texto ou negativo -> undefined (inválido). */
function numero(texto: string): number | null | undefined {
  const t = texto.trim().replace(",", ".");
  if (t === "") return null;
  if (!/^\d+(\.\d+)?$/.test(t)) return undefined;
  const n = Number(t);
  return Number.isFinite(n) ? n : undefined;
}

function mostrar(n: number | null): string {
  return n === null ? "—" : String(n).replace(".", ",");
}

export default function FcojMicro({ qual }: { qual: Qual }) {
  const t = TEXTOS[qual];
  const [lista, setLista] = useState<Lista | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [identificacao, setIdentificacao] = useState("");
  const [dia, setDia] = useState(hojeEmSaoPaulo);
  const [ct, setCt] = useState("");
  const [bl, setBl] = useState("");
  const [diluicao, setDiluicao] = useState("1");
  const [previa, setPrevia] = useState<Linha | null>(null);

  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<Lista>(`/fcoj-micro/${qual}`));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, [qual]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  function corpo(previaDoServidor: boolean) {
    const vct = numero(ct);
    const vbl = numero(bl);
    if (vct === undefined || vbl === undefined) throw new Error("Use só números, sem sinal de menos (ex.: 12 ou 12,5).");
    if (vct === null && vbl === null) throw new Error(`Preencha ${t.ct} ou B.L.`);
    const d = Number(diluicao);
    if (qual === "swab-srk" && (!Number.isInteger(d) || d < 1)) throw new Error("A diluição é um número inteiro, 1 ou mais.");
    return { identificacao: identificacao.trim(), coletado_em: dia, ct: vct, bl: vbl, diluicao: qual === "swab-srk" ? d : 1, previa: previaDoServidor };
  }

  async function conferir(evento: FormEvent) {
    evento.preventDefault();
    setErro("");
    setAviso("");
    try {
      setPrevia(await enviarJson<Linha>(`/fcoj-micro/${qual}`, corpo(true)));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível conferir.");
    }
  }

  async function confirmar() {
    setErro("");
    try {
      await enviarJson<Linha>(`/fcoj-micro/${qual}`, corpo(false));
      setPrevia(null);
      setIdentificacao("");
      setCt("");
      setBl("");
      setDiluicao("1");
      setAviso(`${t.titulo}: resultado registrado.`);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível registrar.");
    }
  }

  return (
    <section className="app-analise">
      <CabecalhoDaPagina icone={t.icone} cor={t.cor} titulo={t.titulo} descricao={t.descricao} />
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}
      {lista && !lista.tem_limites && (
        <p className="texto-secundario" role="note">
          Ainda não há limite cadastrado: os resultados aparecem sem cor. O Admin cadastra em Administração › Limites.
        </p>
      )}

      {lista?.pode_lancar && (
        <form className="cartao" onSubmit={conferir} aria-label={`Registrar ${t.titulo}`}>
          <h2>Registrar resultado</h2>
          <label className="campo">
            Identificação da amostra
            <input value={identificacao} maxLength={40} required onChange={(e) => { setIdentificacao(e.target.value); setPrevia(null); }} />
          </label>
          <div className="campo">
            <label htmlFor="micro-data">Data da coleta</label>
            <CampoData id="micro-data" value={dia} max={hojeEmSaoPaulo()} required onChange={(e) => { setDia(e.target.value); setPrevia(null); }} />
          </div>
          <label className="campo">
            {t.ct}
            <input inputMode="decimal" value={ct} onChange={(e) => { setCt(e.target.value); setPrevia(null); }} />
          </label>
          <label className="campo">
            B.L
            <input inputMode="decimal" value={bl} onChange={(e) => { setBl(e.target.value); setPrevia(null); }} />
          </label>
          {qual === "swab-srk" && (
            <label className="campo">
              Diluição
              <input inputMode="numeric" value={diluicao} onChange={(e) => { setDiluicao(e.target.value); setPrevia(null); }} />
            </label>
          )}
          {previa ? (
            <div role="group" aria-label="Prévia do que vai para o banco">
              <p>
                <strong>{previa.identificacao}</strong> · {formatar(previa.coletado_em, "data")} · {t.ct} {mostrar(previa.ct)} · B.L {mostrar(previa.bl)}
                {previa.diluicao !== null && ` · diluição ${previa.diluicao}`}
              </p>
              <p>
                <span className={classeDaSituacaoMicro(previa.situacao)}>{previa.texto}</span>
              </p>
              <div className="botoes-lado">
                <button type="button" className="botao" onClick={() => void confirmar()}>
                  Confirmar
                </button>
                <button type="button" className="botao-secundario" onClick={() => setPrevia(null)}>
                  Corrigir
                </button>
              </div>
            </div>
          ) : (
            <button type="submit" className="botao">
              Conferir
            </button>
          )}
        </form>
      )}

      {lista && lista.itens.length === 0 && (
        <div className="cartao">
          <p>Nenhum resultado registrado ainda.</p>
        </div>
      )}
      {lista && lista.itens.length > 0 && (
        <div className="cartao">
          <h2>Resultados</h2>
          <div className="tabela-rolavel">
            <table className="tabela-dados">
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Amostra</th>
                  {qual === "swab-srk" && <th>Diluição</th>}
                  <th>{t.ct}</th>
                  <th>B.L</th>
                  <th>Situação</th>
                </tr>
              </thead>
              <tbody>
                {lista.itens.map((l) => (
                  <tr key={l.id ?? l.identificacao}>
                    <td>{formatar(l.coletado_em, "data")}</td>
                    <td>{l.identificacao}</td>
                    {qual === "swab-srk" && <td>{l.diluicao}</td>}
                    <td>
                      {l.ct !== null ? <span className={classeDaSituacaoMicro(l.ct_situacao)}>{mostrar(l.ct)}</span> : lista.pode_lancar && l.id !== null ? <Completar qual={qual} id={l.id} campo="ct" rotulo={t.ct} aoSalvar={carregar} aoErro={setErro} /> : "—"}
                    </td>
                    <td>
                      {l.bl !== null ? <span className={classeDaSituacaoMicro(l.bl_situacao)}>{mostrar(l.bl)}</span> : lista.pode_lancar && l.id !== null ? <Completar qual={qual} id={l.id} campo="bl" rotulo="B.L" aoSalvar={carregar} aoErro={setErro} /> : "—"}
                    </td>
                    <td>
                      <span className={classeDaSituacaoMicro(l.situacao)}>{l.texto}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}

/** O resultado que ainda não foi lido (Contagem/C.T ou B.L): digita e salva só o que estava vazio. */
function Completar({
  qual, id, campo, rotulo, aoSalvar, aoErro,
}: {
  qual: Qual; id: number; campo: "ct" | "bl"; rotulo: string; aoSalvar: () => Promise<void>; aoErro: (m: string) => void;
}) {
  const [valor, setValor] = useState("");
  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    const n = numero(valor);
    if (n === undefined || n === null) {
      aoErro("Use só números, sem sinal de menos (ex.: 12 ou 12,5).");
      return;
    }
    try {
      await enviarJson(`/fcoj-micro/${qual}/${id}`, { [campo]: n }, "PUT");
      aoErro("");
      await aoSalvar();
    } catch (e) {
      aoErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }
  return (
    <form onSubmit={salvar} aria-label={`Completar ${rotulo} da amostra ${id}`} className="botoes-lado">
      <input aria-label={`${rotulo} da amostra ${id}`} inputMode="decimal" size={6} value={valor} onChange={(e) => setValor(e.target.value)} />
      <button type="submit" className="botao-secundario">
        Salvar
      </button>
    </form>
  );
}
