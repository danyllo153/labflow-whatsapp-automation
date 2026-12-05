import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../../api";
import Dica from "../../componentes/Dica";
import { useSessao } from "../../sessao";
import "../cadastros.css";
import { IcFechar, IcLapis, IcDesligar, IcMais, IcReativar, IcSalvar } from "../cadastrosIcones";

/**
 * Destinos dos navios (N16): nome, cor, grupo/país (EUA => Howard nos tanques FCOJ), regra "TAB individual (sem composta)" e ativo.
 * Tela própria (fora de Administração), aberta pelo botão "Destinos" da aba Navios. Ler: todos; escrever: quem registra coleta.
 * Nomes e regras reais só entram pelo app. Todo texto vai para a tela como texto (nunca HTML).
 */

interface Destino {
  id: number;
  nome: string;
  cor: string;
  grupo: string | null;
  tab_individual: boolean;
  ativo: boolean;
  exige_howard: boolean;
}

const COR = /^#[0-9A-Fa-f]{6}$/;
const PALETA = ["#2e9e5b", "#e0b100", "#2f6fd0", "#d9534f", "#e8739a", "#8e5bd0", "#2aa7a7", "#e07b28", "#7a7f87"];

export default function Destinos() {
  const { pessoa } = useSessao();
  const podeEscrever = !!pessoa?.pode.includes("registrar_coleta");
  const [lista, setLista] = useState<Destino[] | null>(null);
  const [editando, setEditando] = useState<number | null>(null);
  const [nome, setNome] = useState("");
  const [cor, setCor] = useState(PALETA[0]);
  const [grupo, setGrupo] = useState("");
  const [tab, setTab] = useState(false);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<Destino[]>("/navios/destinos"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  function limpar() {
    setEditando(null);
    setNome("");
    setCor(PALETA[0]);
    setGrupo("");
    setTab(false);
  }

  function editar(d: Destino) {
    setEditando(d.id);
    setNome(d.nome);
    setCor(d.cor);
    setGrupo(d.grupo ?? "");
    setTab(d.tab_individual);
    setAviso("");
  }

  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    setAviso("");
    const n = nome.trim();
    if (!n || n.length > 60 || /[<>\n\r]/.test(n)) {
      setErro("Nome: de 1 a 60 letras, sem os sinais < e >.");
      return;
    }
    if (!COR.test(cor)) {
      setErro("Escolha uma cor no formato #RRGGBB.");
      return;
    }
    const corpo = { nome: n, cor, grupo: grupo.trim() || null, tab_individual: tab };
    try {
      setLista(
        editando === null
          ? await enviarJson<Destino[]>("/navios/destinos", corpo)
          : await enviarJson<Destino[]>(`/navios/destinos/${editando}`, corpo, "PUT"),
      );
      setErro("");
      setAviso(editando === null ? "Destino cadastrado." : "Destino atualizado.");
      limpar();
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  async function mudarAtivo(d: Destino, ativo: boolean) {
    setAviso("");
    try {
      setLista(await enviarJson<Destino[]>(`/navios/destinos/${d.id}/ativo`, { ativo }, "PUT"));
      setErro("");
      setAviso(ativo ? "Destino reativado." : "Destino desativado.");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  return (
    <section>
      <h1>Destinos</h1>
      <p className="texto-secundario">
        Cada destino tem uma cor e regras de análise. Nos tanques FCOJ: Coliformes sempre; Howard quando o grupo é EUA; e "TAB individual" quando marcado
        (o tanque não entra em composta). Tanques NFC não mudam. Mudar a regra não altera amostras já montadas. Desativar não apaga.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}
      {podeEscrever && (
        <form onSubmit={salvar} aria-label={editando === null ? "Novo destino" : "Editar destino"} className="cartao corrigir-horario cad-form">
          <h2>{editando === null ? "Novo destino" : "Editar destino"}</h2>
          <label className="campo">
            Nome
            <input type="text" maxLength={60} autoComplete="off" value={nome} onChange={(e) => setNome(e.target.value)} />
          </label>
          <label className="campo">
            Grupo/país (EUA faz Howard)
            <input type="text" maxLength={40} autoComplete="off" value={grupo} onChange={(e) => setGrupo(e.target.value)} />
          </label>
          <fieldset className="campo">
            <legend>Cor</legend>
            <div className="cad-cores">
            {PALETA.map((c) => (
              <button
                key={c}
                type="button"
                aria-label={`Cor ${c}`}
                aria-pressed={cor.toLowerCase() === c}
                onClick={() => setCor(c)}
                style={{ background: c, width: 28, height: 28, marginRight: 6, border: cor.toLowerCase() === c ? "3px solid currentColor" : "1px solid #888", borderRadius: 6 }}
              />
            ))}
            <input type="color" aria-label="Outra cor" value={COR.test(cor) ? cor : PALETA[0]} onChange={(e) => setCor(e.target.value)} />
            </div>
          </fieldset>
          <label className="marcar-feito destino-tab cad-opcao">
            <input type="checkbox" checked={tab} onChange={(e) => setTab(e.target.checked)} /> TAB individual (sem composta)
          </label>
          <div className="cad-botoes">
            <button type="submit" className="botao botao-principal">
              {editando === null ? <IcMais /> : <IcSalvar />}
              {editando === null ? "Cadastrar" : "Salvar"}
            </button>
            {editando !== null && (
              <button type="button" className="botao botao-secundario" onClick={limpar}>
                <IcFechar />
                Cancelar
              </button>
            )}
          </div>
        </form>
      )}
      <section className="cartao" aria-label="Destinos cadastrados">
        <h2>Cadastrados</h2>
        {lista && lista.length === 0 && <p className="texto-secundario">Nenhum destino cadastrado ainda.</p>}
        <ul className="cad-lista">
          {lista?.map((d) => (
            <li key={d.id}>
              <div>
                <span
                  aria-hidden="true"
                  style={{ display: "inline-block", width: 14, height: 14, borderRadius: 4, marginRight: 6, background: COR.test(d.cor) ? d.cor : "transparent" }}
                />
                <span>{d.nome}</span>
                {d.grupo && <span> · {d.grupo}</span>}{" "}
                {d.exige_howard && <span className="etiqueta etiqueta-neutra">Howard</span>}{" "}
                {d.tab_individual && <span className="etiqueta etiqueta-neutra">TAB individual</span>}{" "}
                <span className={d.ativo ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-neutra"}>{d.ativo ? "Ativo" : "Desativado"}</span>
              </div>
              {podeEscrever && (
                <div className="cad-acoes">
                  <button type="button" className="botao botao-secundario" onClick={() => editar(d)} aria-label={`Editar ${d.nome}`}>
                    <IcLapis />
                    Editar
                  </button>
                  <Dica texto={d.ativo ? "Tira o destino das listas de escolha. Não apaga nada." : "Põe o destino de volta nas listas de escolha."}>
                    <button type="button" className="botao botao-secundario" onClick={() => void mudarAtivo(d, !d.ativo)} aria-label={`${d.ativo ? "Desativar" : "Reativar"} ${d.nome}`}>
                      {d.ativo ? <IcDesligar /> : <IcReativar />}
                      {d.ativo ? "Desativar" : "Reativar"}
                    </button>
                  </Dica>
                </div>
              )}
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
