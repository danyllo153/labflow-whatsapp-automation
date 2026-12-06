import { useState } from "react";

/**
 * Pergunta "Salvar mesmo assim?" quando o resultado passa do alerta ou da ação (CT-C6, S5). Reutilizável por qualquer tela de
 * lançamento: `const aviso = useAvisoDeLimite(); aviso.pedir(pergunta, () => salvar())` e `<AvisoDeLimite aviso={aviso} />`.
 * Pergunta nula grava direto; com pergunta, só grava no "Salvar mesmo assim"; "Cancelar" não grava nada. O texto vai pelo React.
 */
export interface AvisoPendente {
  pergunta: string;
  salvar: () => void | Promise<void>;
}

export function useAvisoDeLimite() {
  const [pendente, setPendente] = useState<AvisoPendente | null>(null);
  return {
    pendente,
    /** true = gravou direto (nada a perguntar); false = abriu a pergunta e espera a resposta. */
    pedir(pergunta: string | null, salvar: () => void | Promise<void>): boolean {
      if (!pergunta) {
        void salvar();
        return true;
      }
      setPendente({ pergunta, salvar });
      return false;
    },
    cancelar: () => setPendente(null),
    confirmar() {
      const p = pendente;
      setPendente(null);
      if (p) void p.salvar();
    },
  };
}

export function AvisoDeLimite({ aviso }: { aviso: ReturnType<typeof useAvisoDeLimite> }) {
  if (!aviso.pendente) return null;
  return (
    <div className="botoes-lado aviso-limite" role="alertdialog" aria-label="Resultado fora do limite">
      <span className="mensagem-erro">{aviso.pendente.pergunta}</span>
      <button type="button" className="botao botao-principal" onClick={aviso.confirmar}>
        Salvar mesmo assim
      </button>
      <button type="button" className="botao-secundario" onClick={aviso.cancelar}>
        Cancelar
      </button>
    </div>
  );
}
