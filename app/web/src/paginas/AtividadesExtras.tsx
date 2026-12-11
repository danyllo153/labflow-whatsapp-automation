import { useCallback, useState, type FormEvent } from "react";

import { ErroDaApi, enviarJson, lerJson } from "../api";
import { useAtualizacaoAutomatica } from "../atualizacaoAutomatica";
import { CampoData } from "../componentes/CampoData";
import { formatarData, formatarDiaMes } from "../datas";
import "./atividadesExtras.css";

/**
 * Atividade extra (migration 154): tarefa avulsa, com prazo, que o Admin dá a uma pessoa em Admin → Pessoas.
 * Aqui fica o aviso vermelho "Atividades extras" do Turno e do Início (as de quem está no turno e as de quem está logado)
 * e os pedaços que a tela Pessoas reaproveita (tipo, "faltam N dias", somar dias).
 */

export interface AtividadeExtra {
  id: number;
  usuario_id: number;
  nome: string;
  sou_eu: boolean;
  texto: string;
  inicio: string; // AAAA-MM-DD
  prazo: string;
  dias_restantes: number; // negativo: vencida há N dias
  vencida: boolean;
  estado: "aberta" | "feita";
  sanada_em: string | null;
  feita_por: string | null;
  pode_concluir: boolean;
}

export interface ListaDeAtividadesExtras {
  hoje: string;
  turno?: string;
  itens: AtividadeExtra[];
}

export const ATIVIDADES_EXTRAS_A_CADA_MS = 60_000;

/** "faltam 30 dias", "vence hoje", "vencida há 3 dias". */
export function prazoPorExtenso(dias: number): string {
  if (dias === 0) return "vence hoje";
  if (dias === 1) return "falta 1 dia";
  if (dias > 1) return `faltam ${dias} dias`;
  return dias === -1 ? "vencida há 1 dia" : `vencida há ${-dias} dias`;
}

/** Soma dias a uma data AAAA-MM-DD (sem depender do fuso do aparelho). */
export function somarDias(iso: string, dias: number): string {
  const [a, m, d] = iso.split("-").map(Number);
  const data = new Date(Date.UTC(a, m - 1, d + dias));
  return data.toISOString().slice(0, 10);
}

/** Lê as atividades do turno e as renova a cada minuto; sem rede ou sem rota, fica vazio (o resto da tela segue). */
export function useAtividadesExtrasDoTurno() {
  const [lista, setLista] = useState<ListaDeAtividadesExtras | null>(null);
  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<ListaDeAtividadesExtras>("/atividades-extras/turno"));
    } catch {
      setLista(null);
    }
  }, []);
  useAtualizacaoAutomatica(carregar, ATIVIDADES_EXTRAS_A_CADA_MS);
  return { lista, recarregar: carregar };
}

function LinhaAberta({ a, hoje, aoMudar }: { a: AtividadeExtra; hoje: string; aoMudar: () => Promise<void> }) {
  const [concluindo, setConcluindo] = useState(false);
  const [data, setData] = useState(hoje);
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");

  async function confirmar(e: FormEvent) {
    e.preventDefault();
    if (!data) return;
    setOcupado(true);
    setErro("");
    try {
      await enviarJson(`/atividades-extras/${a.id}/concluir`, { sanada_em: data });
      await aoMudar();
    } catch (x) {
      setErro(x instanceof ErroDaApi ? x.message : "Não foi possível dar como feita.");
    } finally {
      setOcupado(false);
    }
  }

  return (
    <li className={`atividade-extra-linha${a.vencida ? " atividade-extra-vencida" : ""}`}>
      <div className="atividade-extra-texto">
        <span>
          <strong>Atividade extra</strong> · {a.nome}: {a.texto}
        </span>
        <span className="atividade-extra-prazo">
          prazo {formatarData(a.prazo)} ({prazoPorExtenso(a.dias_restantes)})
          {a.vencida && <span className="etiqueta etiqueta-nao-ok">vencida</span>}
        </span>
      </div>
      {a.pode_concluir && !concluindo && (
        <button type="button" className="botao botao-simples botao-pequeno" aria-label={`Feito: ${a.texto}`} onClick={() => setConcluindo(true)}>
          Feito
        </button>
      )}
      {concluindo && (
        <form className="atividade-extra-confirmar" aria-label="Confirmar atividade extra feita" onSubmit={confirmar}>
          <label>
            Feita em
            <CampoData value={data} max={hoje} min={a.inicio} required onChange={(e) => setData(e.target.value)} aria-label="Data em que foi feita" />
          </label>
          <button type="submit" className="botao botao-principal botao-pequeno" disabled={ocupado || !data}>
            {ocupado ? "Gravando..." : "OK"}
          </button>
          <button type="button" className="botao botao-simples botao-pequeno" disabled={ocupado} onClick={() => setConcluindo(false)}>
            Cancelar
          </button>
        </form>
      )}
      {erro && (
        <p className="mensagem-erro atividade-extra-erro" role="alert">
          {erro}
        </p>
      )}
    </li>
  );
}

function LinhaFeita({ a, aoMudar }: { a: AtividadeExtra; aoMudar: () => Promise<void> }) {
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");
  async function desfazer() {
    setOcupado(true);
    setErro("");
    try {
      await enviarJson(`/atividades-extras/${a.id}/desfazer`);
      await aoMudar();
    } catch (x) {
      setErro(x instanceof ErroDaApi ? x.message : "Não foi possível desfazer.");
    } finally {
      setOcupado(false);
    }
  }
  return (
    <li className="atividade-extra-linha atividade-extra-feita">
      <div className="atividade-extra-texto">
        <span>
          <s>
            Atividade extra · {a.nome}: {a.texto}
          </s>
        </span>
        <span className="atividade-extra-prazo">Feita em {formatarDiaMes(a.sanada_em)}</span>
      </div>
      {a.pode_concluir && (
        <button type="button" className="link-botao" disabled={ocupado} aria-label={`Desfazer: ${a.texto}`} onClick={() => void desfazer()}>
          Desfazer
        </button>
      )}
      {erro && (
        <p className="mensagem-erro atividade-extra-erro" role="alert">
          {erro}
        </p>
      )}
    </li>
  );
}

/** O bloco vermelho: some quando não há atividade (aberta ou feita hoje). */
export default function AvisoAtividadesExtras() {
  const { lista, recarregar } = useAtividadesExtrasDoTurno();
  if (!lista || lista.itens.length === 0) return null;
  const abertas = lista.itens.filter((a) => a.estado === "aberta");
  return (
    <section className="aviso-atividades-extras" aria-label="Atividades extras" role="region">
      <h2>
        Atividades extras <span className="contador">{abertas.length}</span>
      </h2>
      <ul>
        {lista.itens.map((a) =>
          a.estado === "aberta" ? (
            <LinhaAberta key={a.id} a={a} hoje={lista.hoje} aoMudar={recarregar} />
          ) : (
            <LinhaFeita key={a.id} a={a} aoMudar={recarregar} />
          ),
        )}
      </ul>
    </section>
  );
}
