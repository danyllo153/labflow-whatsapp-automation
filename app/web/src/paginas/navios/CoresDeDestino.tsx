import { useEffect, useState } from "react";

import { lerJson } from "../../api";
import { corSegura } from "./tipos";

/** Cor de cada destino do cadastro (Navios > Destinos), por nome sem diferenciar maiúscula. Falhou ou sem cadastro: sem cor (neutro). */
export function useCoresDeDestino(): (nome: string | null | undefined) => string | undefined {
  const [mapa, setMapa] = useState<Record<string, string>>({});
  useEffect(() => {
    let vivo = true;
    lerJson<{ nome: string; cor: string }[]>("/navios/destinos")
      .then((lista) => {
        if (!vivo || !Array.isArray(lista)) return;
        setMapa(Object.fromEntries(lista.map((d) => [d.nome.trim().toLowerCase(), d.cor])));
      })
      .catch(() => undefined);
    return () => {
      vivo = false;
    };
  }, []);
  return (nome) => corSegura(nome ? mapa[nome.trim().toLowerCase()] : undefined);
}

/** "Destino: X" com uma bolinha na cor do destino; o texto fica na cor normal (legível no claro e no escuro). */
export function DestinoColorido({ nome, cor, rotulo = "" }: { nome: string; cor: string | undefined; rotulo?: string }) {
  return (
    <span className="destino-colorido" style={cor ? { borderLeftColor: cor } : undefined}>
      {cor && <span className="amostra-cor" aria-hidden="true" style={{ background: cor }} />}
      {rotulo}
      {nome}
    </span>
  );
}
