import { useState, type FormEvent } from "react";

import { enviarJson } from "../api";

/**
 * "Corrigir" de um registro (29/11): os campos que a pessoa digitou ao registrar, abertos na própria tela (nada de janela), com
 * Salvar e Cancelar. A API valida como o registro e grava quem, quando e o valor antigo no histórico. Se o registro está numa folha
 * de laudo que já foi finalizada, o aviso fica na tela: é preciso reimprimir para sair com o valor novo.
 */
export interface CampoCorrigivel {
  chave: string;
  rotulo: string;
  valor: string;
  tipo?: "text" | "date" | "number" | "textarea";
  maxLength?: number;
}

export interface Corrigido {
  rotulo: string;
  folha_finalizada: boolean;
}

export const AVISO_FOLHA_FINALIZADA = "Esta folha já foi finalizada: reimprima para sair com o valor novo.";

interface Base {
  tipo: string;
  id: number;
  /** o que está sendo corrigido, em poucas palavras ("o lote L-1"): vai no nome do botão e do formulário */
  oQue: string;
  campos: CampoCorrigivel[];
  aoCorrigir: (resposta: Corrigido, enviados: Record<string, string>) => void;
}

/** O formulário com os campos, Salvar e Cancelar. Telas com tabela o põem numa linha inteira embaixo do registro. */
export function FormularioDeCorrecao({ tipo, id, oQue, campos, aoCorrigir, aoCancelar }: Base & { aoCancelar: () => void }) {
  const [valores, setValores] = useState<Record<string, string>>(Object.fromEntries(campos.map((c) => [c.chave, c.valor])));
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    const mudados = Object.fromEntries(campos.filter((c) => valores[c.chave] !== c.valor).map((c) => [c.chave, valores[c.chave]]));
    if (Object.keys(mudados).length === 0) {
      setErro("Nada mudou: os valores novos são iguais aos atuais.");
      return;
    }
    setOcupado(true);
    setErro("");
    try {
      aoCorrigir(await enviarJson<Corrigido>("/corrigir", { tipo, id, campos: mudados }), mudados as Record<string, string>);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível corrigir.");
      setOcupado(false);
    }
  }

  return (
    <form className="corrigir-registro" onSubmit={salvar} aria-label={`Corrigir ${oQue}`}>
      <div className="linha-formulario">
        {campos.map((c) => (
          <label key={c.chave} className={c.tipo === "textarea" ? "campo campo-largo" : "campo"}>
            {c.rotulo}
            {c.tipo === "textarea" ? (
              <textarea rows={2} maxLength={c.maxLength} value={valores[c.chave]} onChange={(e) => setValores({ ...valores, [c.chave]: e.target.value })} />
            ) : (
              <input
                type={c.tipo ?? "text"}
                maxLength={c.maxLength}
                value={valores[c.chave]}
                onChange={(e) => setValores({ ...valores, [c.chave]: e.target.value })}
              />
            )}
          </label>
        ))}
      </div>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <div className="botoes-lado">
        <button type="submit" className="botao botao-principal" disabled={ocupado}>
          Salvar
        </button>
        <button type="button" className="botao botao-simples" disabled={ocupado} onClick={aoCancelar}>
          Cancelar
        </button>
      </div>
    </form>
  );
}

/** O botão "Corrigir" que abre o formulário ali mesmo (listas). */
export default function BotaoCorrigir(base: Base) {
  const [aberto, setAberto] = useState(false);
  const [aviso, setAviso] = useState("");
  if (!aberto) {
    return (
      <>
        <button type="button" className="link-botao link-excluir" aria-label={`Corrigir ${base.oQue}`} onClick={() => (setAviso(""), setAberto(true))}>
          Corrigir
        </button>
        {aviso && (
          <p className="texto-secundario aviso-folha-finalizada" role="status">
            {aviso}
          </p>
        )}
      </>
    );
  }
  return (
    <FormularioDeCorrecao
      {...base}
      aoCorrigir={(r, enviados) => {
        setAberto(false);
        setAviso(r.folha_finalizada ? AVISO_FOLHA_FINALIZADA : "");
        base.aoCorrigir(r, enviados);
      }}
      aoCancelar={() => setAberto(false)}
    />
  );
}

/** Linha de tabela com o formulário (a pergunta ocupa a linha inteira e não alarga a tabela, como a confirmação de exclusão). */
export function LinhaDeCorrecao({ colunas, ...resto }: Base & { colunas: number; aoCancelar: () => void }) {
  return (
    <tr>
      <td colSpan={colunas}>
        <div className="confirmar-na-tabela">
          <FormularioDeCorrecao {...resto} />
        </div>
      </td>
    </tr>
  );
}
