import { useSearchParams } from "react-router-dom";

import Dica from "../componentes/Dica";
import { usePendentes } from "../componentes/BlocosDoDia";
import { BotaoImprimir, CabecalhoDaPagina } from "../componentes/CabecalhoDaPagina";
import { LeituraDasSuperficies } from "./aguas/Superficies";
import { LeituraDaAguaDeConsumo } from "./aguas/AguaConsumo";
import { LeituraDaAguaDoProcesso } from "./aguas/AguaProcesso";
import { LeituraDoEmbarque } from "./analises/Embarque";
import { LeituraDoNfc } from "./analises/RecebimentoNfc";
import { LeituraDoRecebimento } from "./analises/RecebimentoFcoj";
import { LeituraDosTanques } from "./analises/Tanques";
import { LeituraDoTeste } from "./analises/Testes";
import LeituraDrops from "./LeituraDrops";
import RelatorioDoDia from "./RelatorioDoDia";
import "./leituras.css";

/**
 * Leituras (pedido de 27/10): o relatório do dia (o que já foi lido e o que ainda sai, com os botões de ler tudo de uma vez)
 * e uma aba para a leitura de cada análise, onde se digita o resultado. O histórico dos resultados fica na página de cada
 * análise (aba Resultados). O número de cada aba é o que falta ler (GET /leituras/pendentes); o atalho do Turno abre a aba
 * certa (?aba=...).
 */

const ABAS = [
  { aba: "dia", rotulo: "Relatório do dia", grupo: "" },
  { aba: "recebimento", rotulo: "Recebimento concentrado", grupo: "Recebimento concentrado" },
  { aba: "embarque", rotulo: "Embarque FCOJ", grupo: "Embarque FCOJ" },
  { aba: "recebimento-nfc", rotulo: "Recebimento NFC", grupo: "Recebimento NFC" },
  { aba: "tanques-terra", rotulo: "Tanques terra", grupo: "Tanques terra" },
  { aba: "tanques-navio", rotulo: "Tanques navio", grupo: "navio" },
  { aba: "drops", rotulo: "Drops", grupo: "Drops" },
  { aba: "agua-processo", rotulo: "Água do processo", grupo: "Água do processo" },
  { aba: "cip-linha", rotulo: "CIP linha de embarque", grupo: "CIP linha de embarque" },
  { aba: "cip-baia", rotulo: "CIP baia", grupo: "CIP baia" },
  { aba: "tab", rotulo: "TAB", grupo: "TAB" },
  { aba: "coliformes", rotulo: "Coliformes", grupo: "Coliformes" },
  { aba: "agua-consumo", rotulo: "Água de consumo", grupo: "Água de consumo" },
];

/**
 * CT-B1 (S2 + D16): as 13 abas em 4 grupos numa linha só. O endereço (?aba=) continua sendo o da aba antiga;
 * o grupo é calculado a partir dela, então todo link antigo abre a mesma aba (e o grupo certo).
 */
const GRUPOS = [
  { id: "dia", rotulo: "Dia", dica: "O relatório do dia e as rotinas da bancada: águas, CIP, TAB e coliformes", abas: ["dia", "agua-consumo", "agua-processo", "cip-linha", "cip-baia", "tab", "coliformes"] },
  { id: "recebimento", rotulo: "Recebimento", dica: "Leitura do que chega: concentrado e NFC", abas: ["recebimento", "recebimento-nfc"] },
  { id: "tanques", rotulo: "Tanques", dica: "Placas dos tanques de terra e drops", abas: ["tanques-terra", "drops"] },
  { id: "navios", rotulo: "Navios", dica: "Embarque FCOJ e tanques de navio", abas: ["embarque", "tanques-navio"] },
];

// os grupos da API que não são das abas fixas são os navios
const FIXOS = new Set(ABAS.map((a) => a.grupo).filter(Boolean));

export default function Leituras() {
  const [params, setParams] = useSearchParams();
  const pendentes = usePendentes();
  const aba = ABAS.some((a) => a.aba === params.get("aba")) ? (params.get("aba") as string) : "dia";

  const contar = (grupo: string) =>
    (pendentes?.leituras ?? [])
      .filter((g) => (grupo === "navio" ? !FIXOS.has(g.grupo) : g.grupo === grupo))
      .reduce((n, g) => n + g.itens.reduce((m, i) => m + i.quantidade, 0), 0); // para hoje e atrasadas (01/11: só as atrasadas escondia o "ler hoje")
  const numeroDa = (id: string) => {
    const a = ABAS.find((x) => x.aba === id);
    return a && a.grupo ? contar(a.grupo) : 0;
  };
  const grupoAtual = GRUPOS.find((g) => g.abas.includes(aba)) ?? GRUPOS[0];
  const irParaGrupo = (g: (typeof GRUPOS)[number]) => setParams({ aba: g.abas.includes(aba) ? aba : g.abas[0] });

  return (
    <section className="pagina-leituras">
      <CabecalhoDaPagina
        icone="leituras"
        cor="geral"
        voltar={false}
        titulo="Leituras"
        descricao="O relatório do dia e a leitura de cada análise: clique na análise, digite o resultado e confira antes de gravar. O histórico fica na página de cada análise."
        acoes={aba === "dia" ? <BotaoImprimir aoClicar={() => window.print()} /> : undefined}
      />
      <nav className="leituras-grupos" aria-label="Partes de Leituras">
        {GRUPOS.map((g) => {
          const total = g.abas.reduce((n, id) => n + numeroDa(id), 0);
          return (
            <Dica key={g.id} texto={g.dica}>
              <button type="button" aria-current={grupoAtual.id === g.id ? "page" : undefined} onClick={() => irParaGrupo(g)}>
                {g.rotulo}
                {total > 0 && <span className="abas-contador">{total}</span>}
              </button>
            </Dica>
          );
        })}
      </nav>
      {grupoAtual.abas.length > 1 && (
        <nav className="leituras-sub" aria-label={`Leituras de ${grupoAtual.rotulo}`}>
          {grupoAtual.abas.map((id) => {
            const a = ABAS.find((x) => x.aba === id)!;
            const n = numeroDa(id);
            return (
              <button key={id} type="button" aria-current={aba === id ? "page" : undefined} onClick={() => setParams({ aba: id })}>
                {a.rotulo}
                {n > 0 && <span className="abas-contador">{n}</span>}
              </button>
            );
          })}
        </nav>
      )}
      {aba === "dia" && <RelatorioDoDia embutido />}
      {aba === "recebimento" && <LeituraDoRecebimento analiseInicial={params.get("analise") ?? ""} />}
      {aba === "embarque" && <LeituraDoEmbarque />}
      {aba === "recebimento-nfc" && <LeituraDoNfc />}
      {aba === "tanques-terra" && <LeituraDosTanques origem="terra" />}
      {aba === "tanques-navio" && <LeituraDosTanques origem="navio" navio={params.get("navio") ?? undefined} />}
      {aba === "drops" && <LeituraDrops />}
      {aba === "agua-processo" && <LeituraDaAguaDoProcesso />}
      {aba === "cip-linha" && <LeituraDasSuperficies tipo="Linha" />}
      {aba === "cip-baia" && <LeituraDasSuperficies tipo="Baia" />}
      {aba === "tab" && <LeituraDoTeste qual="TAB" />}
      {aba === "coliformes" && <LeituraDoTeste qual="COLIFORMES" />}
      {aba === "agua-consumo" && <LeituraDaAguaDeConsumo />}
    </section>
  );
}
