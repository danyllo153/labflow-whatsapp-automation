import { useCallback, useEffect, useState } from "react";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../componentes/CabecalhoDaPagina";
import { Link } from "react-router-dom";

import { lerJson } from "../api";
import SeletorDeDias, { dm } from "../componentes/SeletorDeDias";
import { useSessao } from "../sessao";
import LaudoEsterilizacao from "./LaudoEsterilizacao";

/**
 * Controle de Incubação e Leitura (APP-040): um dia de incubação por bloco, com as amostras plaqueadas no dia (tanques
 * com N/ST, recebimento, embarque, NFC, águas, baias e linhas), o lote de cada meio em uso naquele dia e as datas de
 * leitura. Tudo vem do que foi registrado (bot e app); TAB e Coliformes não entram. O dia entra na folha quando fecha.
 */

export interface DiaDeIncubacao {
  dia: string;
  amostras: string[];
  meios: Record<string, string | null>;
  leituras: Record<string, string | null>;
  na_folha: boolean;
  parcial?: boolean;
}

const MEIOS = ["OSA", "PDA", "PCA", "Wort"];
const LEITURAS: [string, string][] = [
  ["48h", "OSA/PCA 48h"],
  ["72h", "PDA 72h"],
  ["120h", "PDA 120h"],
  ["240h", "Wort 240h"],
];

const LAUDO = {
  base: "/laudos/incubacao",
  titulo: "Laudo de incubação e leitura",
  rotulo: "Laudo de incubação e leitura",
  explicacao:
    "Um dia de incubação por bloco, 7 por folha. O dia entra na folha já no dia do plaqueamento; as leituras que ainda não chegaram ficam em branco e o PDF vai se completando. Em \"Quem vai no laudo\" você escolhe o Nome do responsável; o Visto é à mão.",
  unidade: "dias",
  nomes: "incubacao",
};

export default function IncubacaoLeitura() {
  const { pessoa, lite } = useSessao();
  const [hoje, setHoje] = useState<string | null>(null);
  const [dia, setDia] = useState<string | null>(null);
  const [dados, setDados] = useState<DiaDeIncubacao | null>(null);
  const [erro, setErro] = useState("");

  const carregar = useCallback(async (escolhido: string | null) => {
    try {
      const novo = await lerJson<DiaDeIncubacao>(escolhido ? `/incubacao?dia=${escolhido}` : "/incubacao");
      setDados(novo);
      setHoje((h) => h ?? novo.dia);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar o dia de incubação.");
    }
  }, []);

  useEffect(() => {
    void carregar(dia);
  }, [carregar, dia]);

  const abas = [{ aba: "principal", rotulo: "Incubação" }, ...(pessoa?.pode.includes("registrar_analise") ? [{ aba: "laudo", rotulo: "Laudo" }] : [])];
  const [aba, irPara] = useAba(abas);
  return (
    <section className="pagina-material">
      <CabecalhoDaPagina
        icone="incubacao"
        cor="rotina"
        titulo="Incubação e leitura"
        descricao={
          <>
            O que foi plaqueado em cada dia e quando ler. Vem do que foi registrado{lite ? "" : " no bot e no app"}; TAB e Coliformes não entram. Os
            lotes dos meios saem sozinhos no laudo (o lote em uso de cada meio, em Meios e lotes).
          </>
        }
      />
      <AbasDaPagina titulo="Incubação e leitura" abas={abas} aba={aba} irPara={irPara} />
      {aba === "principal" && (
        <>
          {erro && (
            <div className="cartao" role="alert">
              <p className="mensagem-erro">{erro}</p>
            </div>
          )}
          {!dados && !erro && <p className="carregando">Carregando...</p>}
          {hoje && <SeletorDeDias hoje={hoje} escolhido={dados?.dia ?? hoje} preenchidos={[]} aoEscolher={setDia} />}
          {dados && (
            <div className="cartao" aria-label={`Incubação de ${dm(dados.dia)}`}>
              <h2>
                Incubação de {dm(dados.dia)}{" "}
                <span className={dados.na_folha ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-neutra"}>
                  {dados.na_folha ? (dados.parcial ? "Na folha · Em andamento" : "Na folha") : dados.dia === hoje ? "Entra na folha ao abrir o laudo" : "Ainda fora da folha"}
                </span>
              </h2>
              {dados.amostras.length === 0 ? (
                <p className="texto-secundario">Nada plaqueado neste dia (fora TAB e Coliformes).</p>
              ) : (
                <ul className="lista-simples" aria-label="Amostras">
                  {dados.amostras.map((linha) => (
                    <li key={linha}>{linha}</li>
                  ))}
                </ul>
              )}
              {LEITURAS.some(([chave]) => dados.leituras[chave]) && (
                <p className="texto-secundario leituras-do-dia">
                  Ler em:{" "}
                  {LEITURAS.filter(([chave]) => dados.leituras[chave])
                    .map(([chave, rotulo]) => `${rotulo} ${dm(dados.leituras[chave] as string)}`)
                    .join(" · ")}
                </p>
              )}
              {MEIOS.some((m) => dados.meios[m] === null) && (
                <p className="texto-secundario">
                  Meio usado sem nenhum lote recebido até este dia: cadastre o lote em <Link to="/meios-lotes">Meios e lotes</Link>.
                </p>
              )}
            </div>
          )}
        </>
      )}
      {aba === "laudo" && pessoa?.pode.includes("registrar_analise") && <LaudoEsterilizacao versao={0} config={LAUDO} />}
    </section>
  );
}
