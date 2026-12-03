import { useRef, useState, type DragEvent } from "react";

import { enviarArquivo, enviarJson } from "../../api";
import type { Leitura } from "./tipos";

/**
 * Arrastar o PDF/.docx da revisão ou colar o texto. Só LÊ e devolve a prévia (nada é gravado); o arquivo não fica em disco,
 * só o nome dele acompanha a revisão. Textos entram na tela só como texto (nunca HTML).
 */
interface Props {
  onLida: (leitura: Leitura, nomeArquivo: string | null) => void;
}

const TIPOS = /\.(pdf|docx)$/i;
const LIMITE = 5 * 1024 * 1024;

export default function LeitorRevisao({ onLida }: Props) {
  const [texto, setTexto] = useState("");
  const [erro, setErro] = useState("");
  const [lendo, setLendo] = useState(false);
  const [sobre, setSobre] = useState(false);
  const entrada = useRef<HTMLInputElement>(null);

  async function lerArquivo(arquivo: File) {
    setErro("");
    if (!TIPOS.test(arquivo.name)) {
      setErro("Só PDF ou .docx.");
      return;
    }
    if (arquivo.size > LIMITE) {
      setErro("Arquivo grande demais (máximo 5 MB).");
      return;
    }
    setLendo(true);
    try {
      const tipo = /\.pdf$/i.test(arquivo.name) ? "application/pdf" : "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
      onLida(await enviarArquivo<Leitura>("/navios/revisao/ler-arquivo", arquivo, "POST", tipo), arquivo.name);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não consegui ler o arquivo.");
    } finally {
      setLendo(false);
    }
  }

  async function lerTexto() {
    setErro("");
    if (!texto.trim()) {
      setErro("Cole o texto da revisão.");
      return;
    }
    setLendo(true);
    try {
      onLida(await enviarJson<Leitura>("/navios/revisao/ler", { texto }), null);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não consegui ler o texto.");
    } finally {
      setLendo(false);
    }
  }

  function soltar(e: DragEvent) {
    e.preventDefault();
    setSobre(false);
    const arquivo = e.dataTransfer.files?.[0];
    if (arquivo) void lerArquivo(arquivo);
  }

  return (
    <div className="leitor-revisao">
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <div
        className={sobre ? "zona-soltar sobre" : "zona-soltar"}
        data-testid="zona-soltar"
        onDragOver={(e) => {
          e.preventDefault();
          setSobre(true);
        }}
        onDragLeave={() => setSobre(false)}
        onDrop={soltar}
      >
        <p>Arraste aqui o PDF ou o .docx da revisão</p>
        <button type="button" className="botao-secundario" onClick={() => entrada.current?.click()} disabled={lendo}>
          Escolher arquivo
        </button>
        <input
          ref={entrada}
          type="file"
          accept=".pdf,.docx"
          aria-label="Arquivo da revisão"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void lerArquivo(f);
            e.target.value = "";
          }}
        />
      </div>
      <p className="texto-secundario">ou cole o texto da revisão:</p>
      <label className="campo">
        Texto da revisão
        <textarea rows={6} value={texto} maxLength={100000} onChange={(e) => setTexto(e.target.value)} />
      </label>
      <button type="button" className="botao" onClick={() => void lerTexto()} disabled={lendo}>
        {lendo ? "Lendo..." : "Ler o texto"}
      </button>
    </div>
  );
}
