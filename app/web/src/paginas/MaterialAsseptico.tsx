import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../componentes/CabecalhoDaPagina";
import { Link } from "react-router-dom";

import { enviarJson, lerJson } from "../api";
import QuemFez, { usePessoasAtivas } from "../componentes/QuemFez";
import SeletorDeDias, { dm } from "../componentes/SeletorDeDias";
import LaudoEsterilizacao from "./LaudoEsterilizacao";

/**
 * Controle de Material Asséptico (07 §7.2; APP-041): o que foi usado em cada dia de análise. O app sugere os ciclos do
 * dia anterior e os esterilizados depois dele; o analista confirma, tira ou acrescenta livremente. Os lotes das placas
 * (P pequenas, G grandes para tanques de NFC) são anotação livre. Quem salva fica como responsável pelo preenchimento.
 */

interface Uso {
  ponteiras: string | null;
  agua_diluicao: string | null;
  placas: string | null;
  meios: string | null;
}

interface Registro extends Uso {
  ct: string | null; // nulo = resultado pendente
  bl: string | null;
  quem: string;
  quando: string;
}

export interface DiaDoMaterial {
  dia: string; // AAAA-MM-DD
  pode_preencher: boolean;
  registro: Registro | null;
  sugestao: Uso;
  recentes: string[];
}

const CAMPOS: { chave: keyof Uso; rotulo: string; dica: string }[] = [
  { chave: "ponteiras", rotulo: "Ponteira / pipeta", dica: "Ciclos, ex.: A954, A959" },
  { chave: "agua_diluicao", rotulo: "Água de diluição", dica: "Ciclos, ex.: A953" },
  { chave: "placas", rotulo: "Placa de Petri", dica: "Lotes: P (pequenas) e G (grandes, tanques de NFC)" },
  { chave: "meios", rotulo: "Meio de cultura", dica: "Ciclos, ex.: A964, A969" },
];

const LAUDO = {
  base: "/material-asseptico/laudos",
  nomes: "material-asseptico",
  titulo: "Laudo de material asséptico",
  rotulo: "Laudo de material asséptico",
  explicacao: "Nove dias por página, com o que foi usado em cada um e o nome de quem preencheu. O Visto é à mão, na folha impressa.",
  unidade: "dias",
};

export default function MaterialAsseptico() {
  const [hoje, setHoje] = useState<string | null>(null);
  const [dia, setDia] = useState<string | null>(null);
  const [dados, setDados] = useState<DiaDoMaterial | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);

  const carregar = useCallback(async (escolhido: string | null) => {
    try {
      const novo = await lerJson<DiaDoMaterial>(escolhido ? `/material-asseptico?dia=${escolhido}` : "/material-asseptico");
      setDados(novo);
      setHoje((h) => h ?? novo.dia);
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar o material asséptico.");
    }
  }, []);

  useEffect(() => {
    void carregar(dia);
  }, [carregar, dia]);

  const abas = [{ aba: "principal", rotulo: "Material do dia" }, ...(dados?.pode_preencher ? [{ aba: "laudo", rotulo: "Laudo" }] : [])];
  const [aba, irPara] = useAba(abas);
  return (
    <section className="pagina-material">
      <CabecalhoDaPagina
        icone="material"
        cor="rotina"
        titulo="Material asséptico"
        descricao={
          <>
            O que foi usado nas análises do dia: os ciclos vêm da <Link to="/esterilizacao">Esterilização</Link>, e você pode
            acrescentar o que saiu do roteiro.
          </>
        }
      />
      <AbasDaPagina titulo="Material asséptico" abas={abas} aba={aba} irPara={irPara} />
      {aba === "principal" && (
        <>
          {erro && (
            <div className="cartao" role="alert">
              <p className="mensagem-erro">{erro}</p>
            </div>
          )}
          {!dados && !erro && <p className="carregando">Carregando...</p>}
          {dados && hoje && (
            <>
              <SeletorDeDias hoje={hoje} escolhido={dados.dia} preenchidos={dados.recentes} aoEscolher={setDia} />
              <Formulario key={dados.dia} dados={dados} aoSalvar={(d) => (setDados(d), setVersao((v) => v + 1))} />
            </>
          )}
        </>
      )}
      {aba === "laudo" && dados?.pode_preencher && <LaudoEsterilizacao versao={versao} config={LAUDO} />}
    </section>
  );
}

function Formulario({ dados, aoSalvar }: { dados: DiaDoMaterial; aoSalvar: (d: DiaDoMaterial) => void }) {
  const base = dados.registro ?? dados.sugestao;
  const [valores, setValores] = useState<Record<keyof Uso, string>>({
    ponteiras: base.ponteiras ?? "",
    agua_diluicao: base.agua_diluicao ?? "",
    placas: base.placas ?? "",
    meios: base.meios ?? "",
  });
  const [ct, setCt] = useState(dados.registro?.ct ?? "");
  const [bl, setBl] = useState(dados.registro?.bl ?? "");
  const [excluindo, setExcluindo] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState("");
  const [salvo, setSalvo] = useState(false);
  const { pessoas, eu } = usePessoasAtivas();
  const [quemFez, setQuemFez] = useState<number | null>(null); // null = quem está logado

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    try {
      aoSalvar(await enviarJson<DiaDoMaterial>(`/material-asseptico/${dados.dia}`, { ...valores, ct, bl, responsavel_id: quemFez ?? eu }, "PUT"));
      setSalvo(true);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    } finally {
      setEnviando(false);
    }
  }

  async function excluir() {
    setErro("");
    try {
      aoSalvar(await enviarJson<DiaDoMaterial>(`/material-asseptico/${dados.dia}/excluir`, { motivo }));
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível excluir.");
    }
  }

  const pendente = dados.registro && (dados.registro.ct === null || dados.registro.bl === null);

  return (
    <form className="cartao" onSubmit={salvar} aria-label="Material do dia">
      <h2>Material do dia {dm(dados.dia)}</h2>
      <p className="texto-secundario">
        {dados.registro
          ? `Preenchido por ${dados.registro.quem} em ${dados.registro.quando}. Salvar de novo deixa no nome escolhido em Quem fez.`
          : "Ainda não preenchido: o app sugeriu o que estava em uso. Confira, tire o que acabou e acrescente o que usou."}
      </p>
      {CAMPOS.map((c) => (
        <label key={c.chave} className="campo">
          {c.rotulo}
          <input
            maxLength={200}
            placeholder={c.dica}
            value={valores[c.chave]}
            disabled={!dados.pode_preencher}
            onChange={(e) => setValores({ ...valores, [c.chave]: e.target.value })}
          />
        </label>
      ))}
      <div className="linha-formulario">
        <label className="campo campo-hora">
          C.T. (UFC/ml)
          <input maxLength={10} value={ct} placeholder="pendente" disabled={!dados.pode_preencher} onChange={(e) => setCt(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          B.L. (UFC/ml)
          <input maxLength={10} value={bl} placeholder="pendente" disabled={!dados.pode_preencher} onChange={(e) => setBl(e.target.value)} />
        </label>
      </div>
      {dados.pode_preencher && (
        <div className="botoes-lado">
          <button type="button" className="botao botao-simples" onClick={() => (setCt("<1"), setBl("<1"))}>
            &lt;1 em todos
          </button>
          {pendente && <span className="etiqueta etiqueta-pendente">Resultado pendente</span>}
        </div>
      )}
      <p className="texto-secundario">C.T. e B.L. em branco ficam pendentes: lance quando ler as placas.</p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {salvo && !erro && (
        <p className="texto-secundario" role="status">
          Salvo.
        </p>
      )}
      {dados.pode_preencher ? (
        <div className="botoes-lado">
          <QuemFez pessoas={pessoas} eu={eu} valor={quemFez} aoMudar={setQuemFez} />
          <button type="submit" className="botao botao-principal" disabled={enviando}>
            {dados.registro ? "Salvar correção" : "Salvar o dia"}
          </button>
          {dados.registro && !excluindo && (
            <button type="button" className="botao botao-simples" onClick={() => setExcluindo(true)}>
              Excluir o dia
            </button>
          )}
        </div>
      ) : (
        <p className="texto-secundario">O seu cargo vê o material asséptico, mas não preenche.</p>
      )}
      {excluindo && (
        <div className="corrigir-horario" role="group" aria-label={`Excluir o dia ${dm(dados.dia)}`}>
          <p>O dia sai do laudo (fica guardado, com quem excluiu e o motivo) e pode ser lançado de novo.</p>
          <label className="campo">
            Motivo (opcional)
            <input maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
          </label>
          <div className="botoes-lado">
            <button type="button" className="botao botao-perigo" onClick={() => void excluir()}>
              Excluir
            </button>
            <button type="button" className="botao botao-simples" onClick={() => setExcluindo(false)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </form>
  );
}
