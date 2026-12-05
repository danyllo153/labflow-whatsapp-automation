import { hojeEmSaoPaulo } from "../paginas/analises/comum";
import { formatarData } from "../datas";

/**
 * O cartão de uma caixa do arquivo de contra-amostras (29/11): um componente só para as caixas do Recebimento, do Embarque
 * (navios) e as bags dos tanques terra. Livre: borda tracejada e apagado. Ocupada: fundo levemente colorido, ícone de caixa e a
 * quantidade em destaque. O prazo vem em palavras e em cor: perto (3 dias ou menos) laranja, vencido vermelho. As cores vêm das
 * variáveis do tema (claro e escuro). Todo texto entra como texto (nunca innerHTML).
 */

export type EstadoDoCartao = "livre" | "ocupada" | "vencida" | "descartada";

export interface DadosDoCartao {
  estado: EstadoDoCartao;
  titulo: string; // o número da caixa (ou a data da coleta da bag)
  sobre?: string; // linha pequena acima do título (ex.: "Bag")
  quantidade?: number | null; // em destaque, quando ocupada
  unidade?: string; // "loads", "amostras", "bag"...
  rotulo?: string; // o embarque (navio e viagem), o tanque...
  descarte?: string | null; // AAAA-MM-DD
}

export const DIAS_PERTO = 3;

/** Dias de hoje (São Paulo) até a data AAAA-MM-DD; negativo = já passou. */
export function diasAte(data: string, hoje: string = hojeEmSaoPaulo()): number {
  const [a1, m1, d1] = data.split("-").map(Number);
  const [a2, m2, d2] = hoje.split("-").map(Number);
  return Math.round((Date.UTC(a1, m1 - 1, d1) - Date.UTC(a2, m2 - 1, d2)) / 86_400_000);
}

const dataCurta = (d: string) => formatarData(d);

export type Prazo = "normal" | "perto" | "vencido";

export function prazoDaCaixa(descarte: string | null | undefined, hoje?: string): { texto: string; tom: Prazo; dias: number | null } {
  if (!descarte) return { texto: "", tom: "normal", dias: null };
  const dias = diasAte(descarte, hoje);
  if (dias < 0) return { texto: dias === -1 ? "venceu ontem" : `venceu há ${-dias} dias`, tom: "vencido", dias };
  if (dias === 0) return { texto: "descarta hoje", tom: "perto", dias };
  if (dias === 1) return { texto: "descarta amanhã", tom: "perto", dias };
  if (dias <= DIAS_PERTO) return { texto: `descarta em ${dias} dias`, tom: "perto", dias };
  if (dias <= 90) return { texto: `descarta em ${dias} dias`, tom: "normal", dias };
  return { texto: `descarta em ${dataCurta(descarte)}`, tom: "normal", dias }; // longe: a data diz mais que "em 700 dias"
}

function IconeDeCaixa() {
  return (
    <svg className="caixa-icone" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 8 12 3 3 8v8l9 5 9-5z" />
      <path d="m3 8 9 5 9-5" />
      <path d="M12 13v8" />
    </svg>
  );
}

export function CartaoDeCaixa({
  dados, pressionado, aoClicar, rotuloAcessivel, extra = "", hoje,
}: {
  dados: DadosDoCartao;
  pressionado?: boolean;
  aoClicar: () => void;
  rotuloAcessivel: string;
  extra?: string; // classe a mais (ex.: "caixa-cartao-bag")
  hoje?: string;
}) {
  const { estado, titulo, sobre, quantidade, unidade, rotulo, descarte } = dados;
  const prazo = prazoDaCaixa(descarte, hoje);
  const tom = estado === "vencida" ? "vencido" : estado === "ocupada" ? prazo.tom : "normal";
  const classe = ["caixa-cartao", `caixa-${estado}`, estado === "ocupada" && tom === "perto" ? "caixa-perto" : "", extra].filter(Boolean).join(" ");
  return (
    <button type="button" className={classe} aria-pressed={pressionado} aria-label={rotuloAcessivel} onClick={aoClicar}>
      <span className="caixa-topo">
        {estado !== "livre" && <IconeDeCaixa />}
        <span className="caixa-titulo">
          {sobre && <span className="caixa-sobre">{sobre}</span>}
          <strong>{titulo}</strong>
        </span>
      </span>
      {estado === "livre" ? (
        <span className="caixa-livre-texto">livre</span>
      ) : (
        <>
          {quantidade != null && (
            <span className="caixa-quantidade">
              <b>{quantidade}</b> {unidade}
            </span>
          )}
          {rotulo && <span className="caixa-rotulo">{rotulo}</span>}
          {estado === "descartada" ? (
            <span className="caixa-prazo prazo-descartada">descartada</span>
          ) : (
            descarte && <span className={`caixa-prazo prazo-${tom}`}>{prazo.texto}</span>
          )}
        </>
      )}
    </button>
  );
}

export interface ItemDaLegenda {
  estado: EstadoDoCartao;
  descarte?: string | null;
}

/** A legenda do topo da grade: quantas livres, ocupadas, vencendo (3 dias ou menos) e vencidas. */
export function LegendaDeCaixas({ itens, hoje }: { itens: ItemDaLegenda[]; hoje?: string }) {
  const livres = itens.filter((i) => i.estado === "livre").length;
  const vencidas = itens.filter((i) => i.estado === "vencida").length;
  const ocupadas = itens.filter((i) => i.estado === "ocupada").length;
  const vencendo = itens.filter((i) => i.estado === "ocupada" && i.descarte && prazoDaCaixa(i.descarte, hoje).tom === "perto").length;
  const chips: { chave: string; classe: string; n: number; rotulo: string }[] = [
    { chave: "livres", classe: "legenda-livre", n: livres, rotulo: "livres" },
    { chave: "ocupadas", classe: "legenda-ocupada", n: ocupadas, rotulo: "ocupadas" },
    { chave: "vencendo", classe: "legenda-perto", n: vencendo, rotulo: "vencendo em até 3 dias" },
    { chave: "vencidas", classe: "legenda-vencida", n: vencidas, rotulo: "vencidas" },
  ];
  return (
    <ul className="legenda-caixas" aria-label="Legenda das caixas">
      {chips.map((c) => (
        <li key={c.chave} className={c.classe}>
          <span className="legenda-amostra" aria-hidden="true" />
          <strong>{c.n}</strong> {c.rotulo}
        </li>
      ))}
    </ul>
  );
}
