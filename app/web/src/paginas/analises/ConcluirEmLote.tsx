/** Concluir em lote (CT-C1, S4): o botão "Concluir (N)" das listas marcáveis. O servidor aceita no máximo 50 itens por vez
 * (POST /analises/concluir-lote); acima disso o botão fica desligado e a tela explica o que fazer. */

export const MAXIMO_POR_VEZ = 50;
export const URL_DO_LOTE = "/analises/concluir-lote";

export function BotaoConcluirLote({ quantidade, enviando, aoVer }: { quantidade: number; enviando: boolean; aoVer: () => void }) {
  const demais = quantidade > MAXIMO_POR_VEZ;
  return (
    <>
      <button type="button" className="botao botao-principal" disabled={quantidade === 0 || demais || enviando} onClick={aoVer}>
        Concluir ({quantidade})
      </button>
      {demais && (
        <p className="texto-secundario" role="status">
          Marque no máximo {MAXIMO_POR_VEZ} por vez. Conclua estes e volte para os outros.
        </p>
      )}
    </>
  );
}
