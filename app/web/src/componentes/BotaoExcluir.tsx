import { useEffect, useState } from "react";

import Dica from "./Dica";
import { enviarJson, lerJson } from "../api";

/**
 * "Excluir" de um registro (Lixeira, 29/11): o botão abre a confirmação na própria linha (nada de janela do navegador);
 * confirmar manda o registro, e o que depende dele, para a Lixeira, de onde dá para restaurar por 30 dias. O tipo é o da lista
 * fechada da API (loads, testes, coletas...) e o id é o do registro.
 */
export interface Excluido {
  lixeira_id: number;
  rotulo: string;
  itens: number;
}

/** Dica do botão Excluir (S6): o aviso aparece antes mesmo do clique. */
export const AVISO_LIXEIRA = "Vai para a Lixeira por 30 dias; dá para restaurar";

interface Confirmacao {
  tipo: string;
  id: number;
  /** o que está sendo excluído, em poucas palavras ("o lote 3 do load 90001"): vai no aviso e no nome do botão */
  oQue: string;
  /** chamado depois de excluir (recarregar a lista) */
  aoExcluir: (excluido: Excluido) => void;
}

/** A pergunta "Excluir isto?" com Excluir e Cancelar. Telas com a linha de edição própria (tabelas) usam só esta parte. */
export function ConfirmarExclusao({ tipo, id, oQue, aoExcluir, aoCancelar }: Confirmacao & { aoCancelar: () => void }) {
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");
  // o que vai junto, dito ANTES de excluir (a API roda o fecho e desfaz); se o servidor recusa, a recusa aparece e não dá para excluir
  const [junto, setJunto] = useState<{ o_que: string; quantidade: number }[] | null>(null);
  const [recusa, setRecusa] = useState("");

  useEffect(() => {
    let vivo = true;
    lerJson<{ junto: { o_que: string; quantidade: number }[] }>(`/lixeira/previa?tipo=${encodeURIComponent(tipo)}&id=${id}`).then(
      (r) => vivo && setJunto(r.junto),
      (e) => vivo && setRecusa(e instanceof Error ? e.message : "Não foi possível conferir o que vai junto."),
    );
    return () => {
      vivo = false;
    };
  }, [tipo, id]);

  async function excluir() {
    setOcupado(true);
    setErro("");
    try {
      const feito = await enviarJson<Excluido>("/lixeira/excluir", { tipo, id });
      aoExcluir(feito);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir.");
      setOcupado(false);
    }
  }

  return (
    <div className="confirmar-exclusao" role="group" aria-label={`Confirmar exclusão: ${oQue}`}>
      {recusa ? (
        <p className="mensagem-erro" role="alert">
          {recusa}
        </p>
      ) : (
        <p>
          Excluir {oQue}
          {junto === null ? "…" : junto.length > 0 ? ` e ${junto.map((j) => `${j.quantidade} ${j.o_que}`).join(", ")}` : ""}? Vai para a Lixeira e dá para
          restaurar por 30 dias.
        </p>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <div className="botoes-lado">
        <button type="button" className="botao botao-perigo" disabled={ocupado || junto === null || !!recusa} onClick={() => void excluir()}>
          Excluir
        </button>
        <button type="button" className="botao botao-simples" disabled={ocupado} onClick={aoCancelar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

interface Props extends Confirmacao {
  /** texto do botão que abre a confirmação */
  texto?: string;
  className?: string;
}

export default function BotaoExcluir({ texto = "Excluir", className = "link-botao link-excluir", ...registro }: Props) {
  const [confirmando, setConfirmando] = useState(false);
  if (!confirmando) {
    return (
      <Dica texto="Vai para a Lixeira por 30 dias; dá para restaurar.">
        <button type="button" className={className} aria-label={`Excluir ${registro.oQue}`} onClick={() => setConfirmando(true)}>
          {texto}
        </button>
      </Dica>
    );
  }
  return <ConfirmarExclusao {...registro} aoCancelar={() => setConfirmando(false)} />;
}

/**
 * Para tabelas: o botão "Excluir" fica na coluna Ações e a pergunta abre numa linha inteira logo abaixo do registro.
 * Uso: `const exclusao = useExclusaoEmLinha();` ... `<BotaoDaLinha oQue="..." aoClicar={() => exclusao.abrir(l.id)} />` na célula e,
 * depois do `</tr>` do registro, `{exclusao.aberta(l.id) && <LinhaDeConfirmacao colunas={9} .../>}`.
 */
export function useExclusaoEmLinha() {
  const [aberto, setAberto] = useState<number | string | null>(null);
  return { abrir: setAberto, fechar: () => setAberto(null), aberta: (chave: number | string) => aberto === chave };
}

export function BotaoDaLinha({ oQue, aoClicar }: { oQue: string; aoClicar: () => void }) {
  return (
    <button type="button" className="link-botao link-excluir" aria-label={`Excluir ${oQue}`} title={AVISO_LIXEIRA} onClick={aoClicar}>
      Excluir
    </button>
  );
}

export function LinhaDeConfirmacao({ colunas, ...resto }: Confirmacao & { colunas: number; aoCancelar: () => void }) {
  return (
    <tr>
      <td colSpan={colunas}>
        <div className="confirmar-na-tabela">
          <ConfirmarExclusao {...resto} />
        </div>
      </td>
    </tr>
  );
}
