import { useCallback, useEffect, useRef, useState } from "react";

import { enviarArquivo, enviarJson, lerJson } from "../../api";

/**
 * Aba Anexos da página do navio (N14): o que aparece sozinho (desvios e laudos das coletas da viagem), o que foi ligado à mão
 * e os PDFs enviados (até 10 MB). Ler: todos; ligar, enviar e desligar: quem registra coleta. Desligar só tira da viagem.
 * Todo texto vem do servidor e entra só pelo React (nunca innerHTML); os links vêm do servidor (rotas próprias de laudo e desvio, que conferem a permissão).
 */
interface Item {
  chave: string;
  origem: "automatico" | "manual" | "enviado";
  tipo: "desvio" | "laudo" | "arquivo";
  titulo: string;
  detalhe: string;
  data: string | null;
  situacao: string;
  anexo_id: number | null;
  baixavel: boolean;
  link?: string | null;
}
interface Candidato extends Item {
  ref_id: number;
}

const LIMITE_MB = 10;
const ROTULO_ORIGEM = { automatico: "Automático", manual: "Ligado à mão", enviado: "PDF enviado" } as const;
const ROTULO_TIPO = { desvio: "Desvio", laudo: "Laudo", arquivo: "PDF" } as const;

export default function Anexos({ viagemId, podeEscrever }: { viagemId: number; podeEscrever: boolean }) {
  const base = `/navios/viagens/${viagemId}/anexos`;
  const [itens, setItens] = useState<Item[] | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [ligando, setLigando] = useState<"desvio" | "laudo" | null>(null);
  const [candidatos, setCandidatos] = useState<Candidato[]>([]);
  const [escolhido, setEscolhido] = useState("");
  const entrada = useRef<HTMLInputElement>(null);

  const carregar = useCallback(async () => {
    try {
      setItens((await lerJson<{ itens: Item[] }>(base)).itens);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar os anexos.");
    }
  }, [base]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function abrirLigar(tipo: "desvio" | "laudo") {
    if (ligando === tipo) {
      setLigando(null);
      return;
    }
    setErro("");
    try {
      setCandidatos(await lerJson<Candidato[]>(`${base}/candidatos?tipo=${tipo}`));
      setEscolhido("");
      setLigando(tipo);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível listar.");
    }
  }

  async function ligar() {
    if (!ligando || !escolhido) return;
    setOcupado(true);
    try {
      await enviarJson(`${base}/ligar`, { tipo: ligando, ref_id: Number(escolhido) });
      setLigando(null);
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível ligar.");
    } finally {
      setOcupado(false);
    }
  }

  async function enviar(arquivo: File | undefined) {
    if (!arquivo) return;
    setErro("");
    if (arquivo.size > LIMITE_MB * 1024 * 1024) {
      setErro(`Arquivo grande demais (máximo ${LIMITE_MB} MB).`);
      return;
    }
    if (!/\.pdf$/i.test(arquivo.name)) {
      setErro("Só arquivo PDF.");
      return;
    }
    setOcupado(true);
    try {
      await enviarArquivo(`${base}/arquivo?nome=${encodeURIComponent(arquivo.name)}`, arquivo, "POST", "application/pdf");
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível enviar o PDF.");
    } finally {
      setOcupado(false);
      if (entrada.current) entrada.current.value = "";
    }
  }

  async function desligar(item: Item) {
    if (item.anexo_id === null) return;
    setOcupado(true);
    try {
      await enviarJson(`${base}/${item.anexo_id}`, undefined, "DELETE");
      await carregar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível desligar.");
    } finally {
      setOcupado(false);
    }
  }

  return (
    <section aria-label="Anexos da viagem">
      <p className="texto-secundario">
        Desvios e laudos desta viagem aparecem sozinhos. Você pode ligar outro à mão ou enviar um PDF (até {LIMITE_MB} MB). Desligar só tira da lista: o desvio, o laudo e o PDF não são apagados.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {podeEscrever && (
        <div className="acoes">
          <button type="button" className="botao-secundario" disabled={ocupado} onClick={() => void abrirLigar("desvio")}>
            Ligar um desvio
          </button>
          <button type="button" className="botao-secundario" disabled={ocupado} onClick={() => void abrirLigar("laudo")}>
            Ligar um laudo
          </button>
          <label className="botao-secundario">
            Enviar PDF
            <input ref={entrada} type="file" accept="application/pdf,.pdf" disabled={ocupado} hidden onChange={(e) => void enviar(e.target.files?.[0])} />
          </label>
        </div>
      )}
      {podeEscrever && ligando && (
        <div className="acoes" role="group" aria-label={ligando === "desvio" ? "Ligar um desvio" : "Ligar um laudo"}>
          <select aria-label={ligando === "desvio" ? "Desvio a ligar" : "Laudo a ligar"} value={escolhido} onChange={(e) => setEscolhido(e.target.value)}>
            <option value="">{candidatos.length ? "Escolha..." : "Nada para ligar"}</option>
            {candidatos.map((c) => (
              <option key={c.ref_id} value={c.ref_id}>
                {[c.titulo, c.detalhe, c.data].filter(Boolean).join(" · ")}
              </option>
            ))}
          </select>
          <button type="button" className="botao" disabled={ocupado || !escolhido} onClick={() => void ligar()}>
            Ligar
          </button>
        </div>
      )}
      {itens === null && !erro && <p className="texto-secundario">Carregando...</p>}
      {itens !== null && itens.length === 0 && <p className="texto-secundario">Nenhum anexo nesta viagem ainda.</p>}
      {itens !== null && itens.length > 0 && (
        <div className="rolagem-horizontal">
          <table className="tabela-dados" aria-label="Anexos da viagem">
            <thead>
              <tr>
                <th>Tipo</th>
                <th>Anexo</th>
                <th>Detalhe</th>
                <th>Data</th>
                <th>Origem</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {itens.map((i) => (
                <tr key={i.chave}>
                  <td>{ROTULO_TIPO[i.tipo]}</td>
                  <td>{i.titulo}</td>
                  <td>{[i.detalhe, i.situacao].filter(Boolean).join(" · ")}</td>
                  <td>{i.data ?? ""}</td>
                  <td>{ROTULO_ORIGEM[i.origem]}</td>
                  <td>
                    {i.link && (
                      <a href={i.link} target="_blank" rel="noopener noreferrer">
                        Abrir PDF
                      </a>
                    )}{" "}
                    {i.baixavel && i.anexo_id !== null && (
                      <a href={`${base}/${i.anexo_id}/arquivo`} target="_blank" rel="noopener noreferrer">
                        Baixar
                      </a>
                    )}{" "}
                    {podeEscrever && i.anexo_id !== null && (
                      <button type="button" className="botao-secundario" disabled={ocupado} onClick={() => void desligar(i)} aria-label={`Desligar ${i.titulo}`}>
                        Desligar
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
