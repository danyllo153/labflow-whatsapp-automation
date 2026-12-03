import { useState } from "react";
import { createPortal } from "react-dom";

import LeitorRevisao from "./LeitorRevisao";
import PreviaRevisao from "./PreviaRevisao";
import type { Leitura } from "./tipos";

/**
 * Janela "Novo navio" (N06): arrastar o PDF/.docx ou colar o texto, conferir a prévia editável e criar tudo de uma vez.
 * Também serve de "Nova revisão" na página do navio (`viagemId`): a mesma prévia, mostrando o que entra, sai e muda.
 */
interface Props {
  viagemId?: number | null;
  titulo?: string;
  onGravado: (viagemId: number) => void;
  onFechar: () => void;
}

export default function NovoNavio({ viagemId = null, titulo, onGravado, onFechar }: Props) {
  const [lida, setLida] = useState<{ leitura: Leitura; arquivo: string | null } | null>(null);
  const nome = titulo ?? (viagemId === null ? "Novo navio" : "Nova revisão");

  // no <body>, por cima de tudo: o fundo escuro cobre também o menu lateral e a barra do topo
  return createPortal(
    <div className="janela-fundo">
      <div className="janela cartao" role="dialog" aria-modal="true" aria-label={nome}>
        <div className="janela-topo">
          <h2>{nome}</h2>
          <button type="button" className="botao-secundario" onClick={onFechar} aria-label="Fechar a janela">
            Fechar
          </button>
        </div>
        {lida === null ? (
          <LeitorRevisao onLida={(leitura, arquivo) => setLida({ leitura, arquivo })} />
        ) : (
          <PreviaRevisao leitura={lida.leitura} nomeArquivo={lida.arquivo} viagemId={viagemId} onGravado={onGravado} onCancelar={() => setLida(null)} />
        )}
      </div>
    </div>,
    document.body,
  );
}
