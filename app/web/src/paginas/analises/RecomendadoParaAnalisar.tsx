import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { lerJson } from "../../api";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { formatar } from "../dados/formatos";

/**
 * Tanques do navio, painel (N08, P10 de 02/12): "Recomendado para analisar" = tanques já coletados da viagem e ainda não analisados.
 * NFC (item 129): Normal e Stress (o Stress 24 h depois do Normal); FCOJ: as análises extras do destino. Só lista; quem grava é a
 * aba Análise (o link leva o navio, o frasco e o tanque). Texto da API entra sempre como texto.
 */

interface Recomendado {
  codigo: string;
  produto: string | null;
  item: string | null;
  destino: string | null;
  destino_cor: string | null;
  data_coleta: string;
  nfc: boolean;
  recomendado: ("Normal" | "Stress")[];
  stress_a_partir: string | null;
  extras: string[];
}

interface Resposta {
  viagem_id: number;
  navio: string;
  viagem: string;
  tanques: Recomendado[];
}

const COR = /^#[0-9a-fA-F]{6}$/;

export default function RecomendadoParaAnalisar() {
  const [viagemId, setViagemId] = useState<number | null>(null);
  const [dados, setDados] = useState<Resposta | null>(null);
  const [erro, setErro] = useState("");

  useEffect(() => {
    setDados(null);
    setErro("");
    if (viagemId === null) return;
    lerJson<Resposta>(`/analises/tanques-navio/viagens/${viagemId}/recomendado`)
      .then(setDados)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar o que analisar."));
  }, [viagemId]);

  const caminho = (d: Resposta, frasco: string, tanque: string) =>
    `/analises/tanques-navio?${new URLSearchParams({ aba: "analise", frasco, navio: `${d.navio} ${d.viagem}`.slice(0, 40), tanques: tanque })}`;

  return (
    <div className="cartao" aria-label="Recomendado para analisar">
      <h2>Recomendado para analisar</h2>
      <p className="texto-secundario">Escolha o navio e a viagem: aparecem os tanques já coletados e ainda não analisados.</p>
      <SeletorNavioViagem valor={viagemId} onChange={(v) => setViagemId(v ? v.id : null)} />
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {dados && dados.tanques.length === 0 && <p className="texto-secundario">Nada para analisar nesta viagem.</p>}
      {dados && dados.tanques.length > 0 && (
        <ul className="lista-simples">
          {dados.tanques.map((t) => (
            <li key={t.codigo}>
              <strong>{t.codigo}</strong>{" "}
              {t.destino && (
                <span>
                  {t.destino_cor && COR.test(t.destino_cor) && <span className="amostra-cor" style={{ background: t.destino_cor }} aria-hidden="true" />}
                  {t.destino}
                </span>
              )}{" "}
              <span className="texto-secundario">coletado em {formatar(t.data_coleta, "data")}</span>
              <div className="botoes-lado">
                {t.recomendado.map((frasco) => (
                  <Link key={frasco} className="botao botao-simples botao-pequeno" to={caminho(dados, frasco, t.codigo)}>
                    {frasco}
                  </Link>
                ))}
                {t.stress_a_partir && <span className="texto-secundario">Stress a partir de {formatar(t.stress_a_partir, "data")}</span>}
                {t.recomendado.includes("Stress") && !t.stress_a_partir && <span className="texto-secundario">Stress 24 h depois do Normal</span>}
              </div>
              {t.extras.length > 0 && <p className="texto-secundario">Também: {t.extras.join(", ")}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
