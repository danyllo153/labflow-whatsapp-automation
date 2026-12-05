import Dica from "../componentes/Dica";
import { useCallback, useEffect, useState } from "react";

import { enviarJson, lerJson } from "../api";

/**
 * "Pendências para o próximo turno" (pedido do laboratório, 03/12/2026): ao lado de "O que foi feito", o analista passa ao turno
 * seguinte um texto livre, "Preparar <meio>" (com ou sem plaquear) e "Esterilizar <item>", tudo num clique só. No turno seguinte
 * elas chegam em "Para fazer agora" como herdadas (AtividadesDoTurno) e ficam lá até alguém marcar.
 * As listas de meios e de itens vêm da API (um lugar só: pendencias_turno.py); aqui nada é fixo.
 */

export interface PendenciaPassada {
  id: number;
  texto: string;
  quem: string | null;
  quando: string; // HH:MM
  resolvida: boolean;
}

export interface DadosPendencias {
  turno: string;
  dia: string;
  pode_passar: boolean;
  meios: string[];
  itens_esterilizar: string[];
  limite_texto: number;
  passadas: PendenciaPassada[];
}

type Escolha = { tipo: "preparar"; nome: string; plaquear: boolean } | { tipo: "esterilizar"; nome: string };

const rotulo = (e: Escolha) => (e.tipo === "preparar" ? `Preparar ${e.nome}` : `Esterilizar ${e.nome}`);
const mesma = (a: Escolha, b: Escolha) => a.tipo === b.tipo && a.nome === b.nome;

export default function PendenciasProximoTurno() {
  const [dados, setDados] = useState<DadosPendencias | null>(null);
  const [erro, setErro] = useState("");
  const [texto, setTexto] = useState("");
  const [escolhas, setEscolhas] = useState<Escolha[]>([]);
  const [aberta, setAberta] = useState<"preparar" | "esterilizar" | null>(null);
  const [enviando, setEnviando] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<DadosPendencias>("/turno/pendencias"));
    } catch {
      /* um extra da tela: sem ele o resto do turno segue */
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  if (!dados) return null;

  function alternar(nova: Escolha) {
    setEscolhas((atual) => (atual.some((e) => mesma(e, nova)) ? atual.filter((e) => !mesma(e, nova)) : [...atual, nova]));
  }

  function plaquear(nome: string, valor: boolean) {
    setEscolhas((atual) => atual.map((e) => (e.tipo === "preparar" && e.nome === nome ? { ...e, plaquear: valor } : e)));
  }

  async function passar() {
    setEnviando(true);
    setErro("");
    const itens = [
      ...(texto.trim() ? [{ tipo: "livre", texto: texto.trim() }] : []),
      ...escolhas.map((e) => (e.tipo === "preparar" ? { tipo: "preparar", meio: e.nome, plaquear: e.plaquear } : { tipo: "esterilizar", item: e.nome })),
    ];
    try {
      setDados(await enviarJson<DadosPendencias>("/turno/pendencias", { itens }));
      setTexto("");
      setEscolhas([]);
      setAberta(null);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setEnviando(false);
    }
  }

  async function jaResolvi(id: number) {
    setErro("");
    try {
      setDados(await enviarJson<DadosPendencias>(`/turno/pendencias/${id}/retirar`, {}, "PUT"));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível marcar como resolvida.");
    }
  }

  const nada = !texto.trim() && escolhas.length === 0;
  const lista = aberta === "preparar" ? dados.meios : aberta === "esterilizar" ? dados.itens_esterilizar : [];

  return (
    <section className="cartao pendencias-proximo-turno" aria-label="Pendências para o próximo turno">
      <h2>
        Pendências para o próximo turno <span className="contador">{dados.passadas.length}</span>
      </h2>
      {dados.pode_passar && (
        <>
          <div className="linha-registro">
            <label className="campo">
              <span>Pendência escrita</span>
              <input
                value={texto}
                maxLength={dados.limite_texto}
                onChange={(e) => setTexto(e.target.value)}
                placeholder="Escreva a pendência"
              />
            </label>
            <Dica texto="Escolhe os meios que o próximo turno precisa preparar">
              <button
                type="button"
                className="botao botao-secundario"
                aria-pressed={aberta === "preparar"}
                onClick={() => setAberta(aberta === "preparar" ? null : "preparar")}
              >
                Preparar
              </button>
            </Dica>
            <Dica texto="Escolhe os itens que o próximo turno precisa esterilizar">
              <button
                type="button"
                className="botao botao-secundario"
                aria-pressed={aberta === "esterilizar"}
                onClick={() => setAberta(aberta === "esterilizar" ? null : "esterilizar")}
              >
                Esterilizar
              </button>
            </Dica>
          </div>

          {aberta && (
            <div className="filtro-pessoas pendencias-opcoes" role="group" aria-label={aberta === "preparar" ? "Meios para preparar" : "Itens para esterilizar"}>
              {lista.map((nome) => {
                const escolha: Escolha = aberta === "preparar" ? { tipo: "preparar", nome, plaquear: false } : { tipo: "esterilizar", nome };
                return (
                  <button
                    key={nome}
                    type="button"
                    className="pilula"
                    aria-pressed={escolhas.some((e) => mesma(e, escolha))}
                    onClick={() => alternar(escolha)}
                  >
                    {nome}
                  </button>
                );
              })}
            </div>
          )}

          {escolhas.length > 0 && (
            <ul className="pendencias-escolhidas" aria-label="Escolhidas para passar">
              {escolhas.map((e) => (
                <li key={`${e.tipo}-${e.nome}`}>
                  <span className="texto-registro">{rotulo(e)}</span>
                  {e.tipo === "preparar" && (
                    <label className="marcar-feito">
                      <input type="checkbox" checked={e.plaquear} onChange={(ev) => plaquear(e.nome, ev.target.checked)} />
                      <span>Plaquear: sim</span>
                    </label>
                  )}
                  <button type="button" className="botao botao-simples" onClick={() => alternar(e)} aria-label={`Tirar ${rotulo(e)}`}>
                    Tirar
                  </button>
                </li>
              ))}
            </ul>
          )}

          <div className="botoes-lado">
            <button type="button" className="botao botao-principal" disabled={enviando || nada} onClick={() => void passar()}>
              Passar como pendência
            </button>
          </div>
        </>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {dados.passadas.length === 0 ? (
        <p className="texto-secundario">Nada passado ao próximo turno ainda.</p>
      ) : (
        <ul className="linha-do-tempo">
          {dados.passadas.map((p) => (
            <li key={p.id}>
              <span className="etiqueta etiqueta-tipo-livre">{p.resolvida ? "Resolvida" : "Passada"}</span>
              <span className="texto-registro">{p.texto}</span>
              <span className="texto-secundario quem-registro">{p.quem}</span>
              <span className="hora-registro">{p.quando}</span>
              {dados.pode_passar && !p.resolvida && (
                <button type="button" className="botao botao-simples botao-pequeno" aria-label={`Já resolvi: ${p.texto}`} onClick={() => void jaResolvi(p.id)}>
                  Já resolvi
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
