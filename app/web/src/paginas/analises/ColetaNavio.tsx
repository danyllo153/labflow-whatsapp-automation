import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { lerJson } from "../../api";
import { CampoData } from "../../componentes/CampoData";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { formatar } from "../dados/formatos";
import { corSegura, type ViagemResumo } from "../navios/tipos";
import { focarPrimeiro, hojeEmSaoPaulo, PreviaDaGravacao, RegistradoNoTopo, useGravacao } from "./comum";

/**
 * Coleta de tanque do navio (N08, pedido de 02/12): navio + viagem pelo seletor (ninguém digita o nome), os tanques da REVISÃO ATUAL
 * viram botões com check (iguais aos da Água do processo), "Registrar todos" e "Desmarcar". Cada tanque é uma coleta própria
 * (2P e 2S = 2 coletas); o TT que encheu o tanque aparece só como informação. Viagem sem revisão não coleta. Tudo que vem da API
 * (nome de navio, destino) entra na tela como texto.
 */

interface TanqueDaRevisao {
  codigo: string;
  produto: string | null;
  item: string | null;
  tt: string | null;
  destino: string | null;
  destino_cor: string | null;
  coletado: boolean;
  data_coleta: string | null;
}

interface QuadroTT {
  coletados: { tt: string; tipo: string; id: number; tanques: string[]; data: string | null }[];
  faltando: { tt: string; tanques: string[] }[];
}

interface Disponiveis {
  viagem_id: number;
  navio: string;
  viagem: string;
  tem_revisao: boolean;
  revisao: { numero: number; data: string } | null;
  tanques: TanqueDaRevisao[];
  sem_nfc?: boolean;
  mensagem?: string | null;
  tt: QuadroTT;
}

export default function ColetaNavio({ aoGravar, coletor }: { aoGravar: () => void; coletor: boolean }) {
  const [viagemId, setViagemId] = useState<number | null>(null);
  const [disp, setDisp] = useState<Disponiveis | null>(null);
  const [erroCarga, setErroCarga] = useState("");
  const [marcados, setMarcados] = useState<string[]>([]);
  const [data, setData] = useState(hojeEmSaoPaulo());
  const [coletadoPor, setColetadoPor] = useState("");

  const carregar = useCallback(async (id: number) => {
    try {
      setDisp(await lerJson<Disponiveis>(`/analises/tanques-navio/viagens/${id}/coleta`));
      setErroCarga("");
    } catch (e) {
      setDisp(null);
      setErroCarga(e instanceof Error ? e.message : "Não foi possível carregar os tanques da revisão.");
    }
  }, []);

  useEffect(() => {
    setMarcados([]);
    setDisp(null);
    if (viagemId !== null) void carregar(viagemId);
  }, [viagemId, carregar]);

  const formulario = useRef<HTMLFormElement>(null);
  // depois de gravar a tela volta limpa: navio, viagem e data ficam; tanques e "coletado por" saem
  const g = useGravacao("/analises/tanques-navio/coleta", () => {
    setMarcados([]);
    setColetadoPor("");
    if (viagemId !== null) void carregar(viagemId).then(() => focarPrimeiro(formulario.current));
    aoGravar();
  });
  const primeiroLivre = (disp?.tanques ?? []).find((t) => !t.coletado)?.codigo;

  const livres = (disp?.tanques ?? []).filter((t) => !t.coletado).map((t) => t.codigo);
  const alternar = (codigo: string) => {
    g.voltar();
    setMarcados((m) => (m.includes(codigo) ? m.filter((x) => x !== codigo) : [...m, codigo]));
  };

  return (
    <form
      ref={formulario}
      className="cartao"
      aria-label="Registrar coleta do navio"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (viagemId !== null) void g.ver({ viagem_id: viagemId, tanques: marcados, data, coletado_por: coletadoPor });
      }}
    >
      <h2>Registrar coleta do navio</h2>
      <RegistradoNoTopo g={g} />
      <p className="texto-secundario">
        Escolha o navio e a viagem: os tanques da revisão atual aparecem como botões. Cada tanque é uma coleta (cria os drops D5, D10 e D15
        e o pote no arquivo).
      </p>
      <SeletorNavioViagem valor={viagemId} onChange={(v: ViagemResumo | null) => (g.voltar(), setViagemId(v ? v.id : null))} />
      {erroCarga && (
        <p className="mensagem-erro" role="alert">
          {erroCarga}
        </p>
      )}
      {disp && !disp.tem_revisao && (
        <div className="aviso-turno-faixa" role="alert">
          <p>
            <strong>Esta viagem ainda não tem revisão.</strong> Cadastre a revisão em <Link to={`/navios/viagem/${disp.viagem_id}`}>Navios</Link>{" "}
            antes de coletar os tanques do navio.
          </p>
        </div>
      )}
      {disp?.tem_revisao && disp.sem_nfc && (
        <div className="aviso-turno-faixa" role="alert">
          <p>
            <strong>{disp.mensagem ?? "Esta revisão não tem tanques NFC (129)."}</strong> Só o item 129 aparece para coletar aqui.
          </p>
        </div>
      )}
      {disp?.tem_revisao && !disp.sem_nfc && (
        <>
          <p className="texto-secundario">
            Revisão {disp.revisao?.numero} de {formatar(disp.revisao?.data, "data")} · {disp.tanques.length} tanques NFC (129). Clique para marcar ou
            desmarcar; o que já foi coletado fica riscado.
          </p>
          <div className="botoes-lado">
            <button type="button" className="botao botao-simples botao-pequeno" disabled={livres.length === 0} onClick={() => (g.voltar(), setMarcados(livres))}>
              Registrar todos
            </button>
            <button type="button" className="botao botao-simples botao-pequeno" disabled={marcados.length === 0} onClick={() => (g.voltar(), setMarcados([]))}>
              Desmarcar
            </button>
          </div>
          <div className="botoes-tipo" role="group" aria-label="Tanques do navio">
            {disp.tanques.map((t) => (
              <button
                key={t.codigo}
                type="button"
                className="botao-secundario botao-tipo"
                aria-pressed={marcados.includes(t.codigo)}
                data-primeiro={t.codigo === primeiroLivre ? "" : undefined}
                disabled={t.coletado}
                title={t.coletado ? `Já coletado em ${formatar(t.data_coleta, "data")}` : (t.destino ?? undefined)}
                style={{ ...(t.coletado ? { textDecoration: "line-through" } : {}), ...(corSegura(t.destino_cor) ? { borderLeft: `5px solid ${corSegura(t.destino_cor)}` } : {}) }}
                onClick={() => alternar(t.codigo)}
              >
                {t.codigo}
                {t.tt && <small className="texto-secundario"> · TT {t.tt}</small>}
              </button>
            ))}
          </div>
          <div className="linha-formulario">
            <label className="campo">
              Data
              <CampoData required max={hojeEmSaoPaulo()} value={data} onChange={(e) => (g.voltar(), setData(e.target.value))} />
            </label>
            {!coletor && (
              <label className="campo">
                Coletado por (se não foi você)
                <input maxLength={60} value={coletadoPor} placeholder="opcional" onChange={(e) => (g.voltar(), setColetadoPor(e.target.value))} />
              </label>
            )}
          </div>
          {!g.previa && (
            <button type="submit" className="botao botao-principal" disabled={g.enviando || marcados.length === 0}>
              Revisar ({marcados.length})
            </button>
          )}
          <QuadroTTDaViagem tt={disp.tt} />
        </>
      )}
      <PreviaDaGravacao g={g} feitoNoTopo />
    </form>
  );
}

/** TT coletados × faltando da viagem (só leitura; a ligação TT → tanques vem da revisão). */
export function QuadroTTDaViagem({ tt }: { tt: QuadroTT }) {
  if (tt.coletados.length === 0 && tt.faltando.length === 0) return null;
  return (
    <section aria-label="Tanques terra da revisão">
      <h3>Tanques terra (TT) da revisão</h3>
      <ul className="lista-simples">
        {tt.coletados.map((c) => (
          <li key={`${c.id}-${c.tanques.join("")}`}>
            TT {c.tt} coletado ({c.tipo === "previa" ? "prévia" : "definitivo"}
            {c.data ? `, ${formatar(c.data, "data")}` : ""}) · encheu {c.tanques.join(", ")}
          </li>
        ))}
        {tt.faltando.map((f) => (
          <li key={`f-${f.tt}`}>
            TT {f.tt} <strong>falta coletar</strong> · enche {f.tanques.join(", ")}
          </li>
        ))}
      </ul>
    </section>
  );
}
