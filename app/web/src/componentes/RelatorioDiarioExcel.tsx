import { useState } from "react";

import { hojeEmSaoPaulo } from "../paginas/analises/comum";

/**
 * Relatório diário de leituras em Excel (29/11): o do dia e o de um período (uma aba por dia, a mais nova primeiro), no layout da
 * planilha do laboratório. É só um endereço de download (a API monta o arquivo).
 */
export default function RelatorioDiarioExcel({ dia }: { dia?: string }) {
  const hoje = hojeEmSaoPaulo();
  const [de, setDe] = useState(hoje);
  const [ate, setAte] = useState(hoje);
  const periodoValido = !!de && !!ate && de <= ate;
  return (
    <section className="cartao relatorio-diario-excel" aria-label="Relatório diário de leituras">
      <h2>Relatório diário de leituras</h2>
      <p className="texto-secundario">A planilha do laboratório: o que teve leitura lançada em cada dia, com a situação (ok ou o que ficou fora do limite).</p>
      <div className="botoes-lado">
        <a className="botao botao-principal" href={`/relatorio-diario/excel?dia=${dia ?? hoje}`} download>
          Relatório do dia (Excel)
        </a>
      </div>
      <div className="linha-formulario">
        <label className="campo campo-hora">
          De
          <input type="date" value={de} max={ate || undefined} onChange={(e) => setDe(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Até
          <input type="date" value={ate} min={de || undefined} onChange={(e) => setAte(e.target.value)} />
        </label>
        {periodoValido ? (
          <a className="botao botao-simples" href={`/relatorio-diario/excel?de=${de}&ate=${ate}`} download>
            Relatório de período (Excel)
          </a>
        ) : (
          <span className="botao botao-simples" aria-disabled="true">
            Relatório de período (Excel)
          </span>
        )}
      </div>
    </section>
  );
}
