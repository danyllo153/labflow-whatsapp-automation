import { useEffect, useId, useState } from "react";

import { lerJson } from "../api";
import type { NavioLista } from "../paginas/navios/tipos";

/** Tamanho máximo da viagem digitada (o servidor e o banco repetem a regra). */
export const MAX_VIAGEM_SEM_REVISAO = 20;

export interface NavioQueVaiEmbarcarValor {
  navioId: number | null;
  navioNome?: string; // para a caixa "O que vai ser criado" dizer o destino
  viagem: string;
}

/** A viagem digitada só vale sem espaço nas pontas, de 1 a 20 caracteres, sem < nem > (texto, nunca HTML). */
export function viagemSemRevisaoValida(texto: string): boolean {
  const t = texto.trim();
  return t.length >= 1 && t.length <= MAX_VIAGEM_SEM_REVISAO && !/[<>\u0000-\u001f\u007f]/.test(t);
}

/**
 * Destino do tanque terra de um navio que ainda vai embarcar (sem revisão): navio da lista de "Nossos navios" (a frota inteira, ativos e desativados, atracados ou não: ainda não se sabe qual vai embarcar) e a
 * viagem digitada. Quando a revisão dessa viagem for cadastrada, o app liga o tanque coletado a ela sozinho.
 */
export default function NavioQueVaiEmbarcar({ valor, onChange }: { valor: NavioQueVaiEmbarcarValor; onChange: (v: NavioQueVaiEmbarcarValor) => void }) {
  const [navios, setNavios] = useState<NavioLista[]>([]);
  const [erro, setErro] = useState("");
  const idAjuda = useId();

  useEffect(() => {
    lerJson<NavioLista[]>("/navios")
      .then(setNavios)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar os navios."));
  }, []);

  return (
    <div className="seletor-navio-viagem">
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <label className="campo">
        Navio que vai embarcar
        <select
          value={valor.navioId ?? ""}
          title={navios.find((n) => n.id === valor.navioId)?.nome}
          onChange={(e) => onChange({ ...valor, navioId: e.target.value ? Number(e.target.value) : null, navioNome: navios.find((n) => String(n.id) === e.target.value)?.nome })}
        >
          <option value="">Escolha o navio</option>
          {navios.map((n) => (
            <option key={n.id} value={n.id}>
              {n.ativo ? n.nome : `${n.nome} (desativado)`}
            </option>
          ))}
        </select>
      </label>
      <label className="campo">
        Viagem
        <input
          maxLength={MAX_VIAGEM_SEM_REVISAO}
          value={valor.viagem}
          placeholder="ex.: V001"
          aria-describedby={idAjuda}
          onChange={(e) => onChange({ ...valor, viagem: e.target.value })}
          onBlur={() => onChange({ ...valor, viagem: valor.viagem.trim() })}
        />
      </label>
      <p id={idAjuda} className="texto-secundario">
        Navio ainda sem revisão: quando a revisão desta viagem for cadastrada, o tanque aparece ligado a ela sozinho.
      </p>
    </div>
  );
}
