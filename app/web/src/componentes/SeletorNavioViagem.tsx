import { useEffect, useState } from "react";

import { lerJson } from "../api";
import type { NavioLista, ViagemResumo } from "../paginas/navios/tipos";

/**
 * Seletor navio + viagem (N06), o mesmo em todas as telas que escolhem um navio (coletas, embarque, laudos...). Navio da lista de
 * "Nossos navios" (só os ativos), depois a viagem dele; ninguém digita nome de navio. `onChange` devolve a viagem escolhida (ou null).
 * A tela que usa só guarda o `viagem.id`.
 */
interface Props {
  valor: number | null;
  onChange: (viagem: ViagemResumo | null) => void;
  /** só viagens em andamento (o padrão das telas de coleta); false mostra as encerradas também */
  soEmAndamento?: boolean;
  rotuloNavio?: string;
  rotuloViagem?: string;
  /** devolve o navio escolhido (ou null): para os filtros, que aceitam o navio sem escolher a viagem (N12) */
  onNavio?: (navio: NavioLista | null) => void;
  /** navio já escolhido ao abrir (o filtro volta como estava) */
  navioInicial?: number | null;
  /** nos filtros: "Todos os navios" e "Todas as viagens" no lugar do "Escolha..." */
  todasAsViagens?: boolean;
  /** só navios atracados (com revisão atual) e só as viagens que têm revisão: "Navio atracado (com revisão)" do tanque terra */
  soComRevisao?: boolean;
}

/** Rótulo da viagem: só o número. O destino é por tanque (uma viagem leva tanques a destinos diferentes), nunca da viagem inteira. */
function rotuloDaViagem(v: ViagemResumo | undefined): string | undefined {
  return v ? v.viagem : undefined;
}

export default function SeletorNavioViagem({
  valor,
  onChange,
  soEmAndamento = true,
  rotuloNavio = "Navio",
  rotuloViagem = "Viagem",
  onNavio,
  navioInicial = null,
  todasAsViagens = false,
  soComRevisao = false,
}: Props) {
  const [navios, setNavios] = useState<NavioLista[]>([]);
  const [viagens, setViagens] = useState<ViagemResumo[]>([]);
  const [navioId, setNavioId] = useState<number | null>(navioInicial);
  const [erro, setErro] = useState("");

  // a tela que escolhe o navio por fora (ex.: "Fazer compostas") muda o navioInicial: o seletor acompanha
  useEffect(() => {
    if (navioInicial !== null) setNavioId(navioInicial);
  }, [navioInicial]);

  useEffect(() => {
    lerJson<NavioLista[]>(`/navios?so_ativos=true${soComRevisao ? "&so_com_revisao=true" : ""}`)
      .then(setNavios)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar os navios."));
  }, [soComRevisao]);

  useEffect(() => {
    if (navioId === null) {
      setViagens([]);
      return;
    }
    lerJson<ViagemResumo[]>(`/navios/viagens?navio_id=${navioId}${soEmAndamento ? "&so_andamento=true" : ""}${soComRevisao ? "&so_com_revisao=true" : ""}`)
      .then(setViagens)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar as viagens."));
  }, [navioId, soEmAndamento, soComRevisao]);

  function escolherNavio(texto: string) {
    const id = texto ? Number(texto) : null;
    setNavioId(id);
    onChange(null);
    onNavio?.(id === null ? null : (navios.find((n) => n.id === id) ?? null));
  }

  return (
    <div className="seletor-navio-viagem">
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <label className="campo">
        {rotuloNavio}
        <select value={navioId ?? ""} title={navios.find((n) => n.id === navioId)?.nome} onChange={(e) => escolherNavio(e.target.value)}>
          <option value="">{todasAsViagens ? "Todos os navios" : "Escolha o navio"}</option>
          {navios.map((n) => (
            <option key={n.id} value={n.id}>
              {n.nome}
            </option>
          ))}
        </select>
      </label>
      <label className="campo">
        {rotuloViagem}
        <select
          value={valor !== null && viagens.some((v) => v.id === valor) ? valor : ""}
          title={rotuloDaViagem(viagens.find((v) => v.id === valor))}
          disabled={navioId === null}
          onChange={(e) => onChange(viagens.find((v) => v.id === Number(e.target.value)) ?? null)}
        >
          <option value="">{navioId === null ? "Escolha o navio antes" : viagens.length ? (todasAsViagens ? "Todas as viagens" : "Escolha a viagem") : "Nenhuma viagem"}</option>
          {viagens.map((v) => (
            <option key={v.id} value={v.id}>
              {rotuloDaViagem(v)}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
