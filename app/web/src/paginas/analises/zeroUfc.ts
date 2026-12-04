/**
 * Contagem UFC (C.T 48h, B.L 72h, B.L 120h): digitar 0 vira "<10" (swab "<1") ao sair do campo. Pedido do cliente, 04/12/2026.
 * Quem decide é o servidor (a mesma regra roda lá); aqui só se mostra antes de enviar. Recebimento NFC: o campo é o LIDO na placa,
 * então 0 vira "<1" e o servidor multiplica pela diluição do lote (10^1 → <10, 10^2 → <100). Não usar em TAB, Coliformes, temperatura, pH...
 */
export function zeroParaMenorQue(texto: string, menorQue = "<10"): string {
  return /^\s*=?\s*0+(?:[.,]0*)?\s*$/.test(texto) ? menorQue : texto;
}
