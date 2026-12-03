import { useEffect, useState } from "react";

import { enviarJson, lerJson } from "../../api";
import { formatarData } from "./tipos";

/**
 * Excluir revisão de navio (pedido do lab). A confirmação é na própria tela; quem decide é o servidor: revisão atual com coleta é
 * recusada ("Essa revisão já tem N coletas: não pode ser excluída") e a única revisão da viagem também. Revisão antiga sai sem
 * mexer na atual. Textos só pelo React.
 */
export interface RevisaoExcluivel {
  numero: number;
  atual: boolean;
  coletas?: number;
  pode_excluir?: boolean;
  data_revisao?: string;
}

export function BotaoExcluirRevisao({ viagemId, revisao, onExcluida }: { viagemId: number; revisao: RevisaoExcluivel; onExcluida: () => void }) {
  const [confirmando, setConfirmando] = useState(false);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");

  async function excluir() {
    setEnviando(true);
    setErro("");
    try {
      await enviarJson(`/navios/viagens/${viagemId}/revisoes/${revisao.numero}`, undefined, "DELETE");
      setConfirmando(false);
      onExcluida();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir.");
    } finally {
      setEnviando(false);
    }
  }

  if (!confirmando)
    return (
      <button type="button" className="botao botao-secundario" aria-label={`Excluir revisão ${revisao.numero}`} onClick={() => setConfirmando(true)}>
        Excluir revisão
      </button>
    );
  return (
    <div role="alertdialog" aria-label={`Confirmar exclusão da revisão ${revisao.numero}`} className="cartao">
      <p>
        <strong>Excluir a revisão {revisao.numero}?</strong>{" "}
        {revisao.atual
          ? "Ela é a atual: a revisão anterior passa a ser a atual e as amostras previstas desta revisão saem."
          : "Ela é antiga: a revisão atual não muda."}{" "}
        Coletas e análises nunca são apagadas.
      </p>
      {!erro && revisao.atual && (revisao.coletas ?? 0) > 0 && (
        <p className="mensagem-erro">
          Essa revisão já tem {revisao.coletas === 1 ? "1 amostra coletada" : `${revisao.coletas} amostras coletadas`}: não pode ser excluída.
        </p>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <p>
        <button type="button" className="botao botao-principal" disabled={enviando} onClick={() => void excluir()}>
          Sim, excluir
        </button>{" "}
        <button type="button" className="botao botao-secundario" onClick={() => setConfirmando(false)}>
          Cancelar
        </button>
      </p>
    </div>
  );
}

interface ViagemLinha {
  id: number;
  viagem: string;
}

/** Opção junto do "Desativar" em Nossos navios: escolhe a viagem, vê as revisões dela e exclui uma. */
export function ExcluirRevisaoDoNavio({ navioId }: { navioId: number }) {
  const [viagens, setViagens] = useState<ViagemLinha[] | null>(null);
  const [viagemId, setViagemId] = useState("");
  const [revisoes, setRevisoes] = useState<RevisaoExcluivel[]>([]);
  const [versao, setVersao] = useState(0);
  const [erro, setErro] = useState("");

  useEffect(() => {
    lerJson<ViagemLinha[]>(`/navios/viagens?navio_id=${navioId}`)
      .then(setViagens)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [navioId]);

  useEffect(() => {
    if (!viagemId) return;
    lerJson<RevisaoExcluivel[]>(`/navios/viagens/${viagemId}/revisoes`)
      .then(setRevisoes)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar."));
  }, [viagemId, versao]);

  return (
    <div className="cartao" aria-label="Excluir revisão do navio" role="group">
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {viagens && viagens.length === 0 && <p className="texto-secundario">Esse navio ainda não tem viagem.</p>}
      {viagens && viagens.length > 0 && (
        <label className="campo">
          Viagem
          <select value={viagemId} onChange={(e) => setViagemId(e.target.value)}>
            <option value="">Escolha a viagem</option>
            {viagens.map((v) => (
              <option key={v.id} value={v.id}>
                {v.viagem}
              </option>
            ))}
          </select>
        </label>
      )}
      {viagemId &&
        revisoes.map((r) => (
          <div key={r.numero} className="bloco-revisao" aria-label={`Revisão ${r.numero} da viagem`} role="group">
            <p>
              Revisão {r.numero} {r.atual ? "(atual)" : "(antiga)"}
              {r.data_revisao ? ` de ${formatarData(r.data_revisao)}` : ""}
            </p>
            <BotaoExcluirRevisao viagemId={Number(viagemId)} revisao={r} onExcluida={() => setVersao((v) => v + 1)} />
          </div>
        ))}
    </div>
  );
}
