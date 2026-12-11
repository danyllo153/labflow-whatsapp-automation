import { useState, type FormEvent } from "react";

import { ErroDaApi, enviarJson } from "../../api";
import { CampoData } from "../../componentes/CampoData";
import { formatarData } from "../../datas";
import { prazoPorExtenso, somarDias, type AtividadeExtra } from "../AtividadesExtras";
import "../atividadesExtras.css";

/**
 * Admin → Pessoas → "Atividade extra": as atividades de uma pessoa (abertas, e as feitas há pouco para reabrir) e o formulário
 * para dar uma nova ou editar uma. Grava pelas rotas /atividades-extras (só o Admin).
 */

const MAXIMO = 300;

interface Props {
  nome: string;
  usuarioId: number;
  itens: AtividadeExtra[];
  hoje: string;
  aoMudar: () => Promise<void>;
}

export default function PainelAtividadeExtra({ nome, usuarioId, itens, hoje, aoMudar }: Props) {
  const [editando, setEditando] = useState<AtividadeExtra | null>(null);
  const [texto, setTexto] = useState("");
  const [inicio, setInicio] = useState(hoje);
  const [prazo, setPrazo] = useState("");
  const [excluindo, setExcluindo] = useState<AtividadeExtra | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState("");

  function limpar() {
    setEditando(null);
    setTexto("");
    setInicio(hoje);
    setPrazo("");
  }

  function editar(a: AtividadeExtra) {
    setEditando(a);
    setTexto(a.texto);
    setInicio(a.inicio);
    setPrazo(a.prazo);
    setErro("");
  }

  async function executar(fazer: () => Promise<unknown>, falha: string) {
    setOcupado(true);
    setErro("");
    try {
      await fazer();
      await aoMudar();
      return true;
    } catch (x) {
      setErro(x instanceof ErroDaApi ? x.message : falha);
      return false;
    } finally {
      setOcupado(false);
    }
  }

  async function salvar(e: FormEvent) {
    e.preventDefault();
    if (!texto.trim()) return setErro("Escreva o que fazer.");
    if (!inicio) return setErro("Diga a data de início (DD/MM/AAAA).");
    if (!prazo) return setErro("Diga a data limite (DD/MM/AAAA).");
    if (prazo < inicio) return setErro("A data limite não pode ser antes da data de início.");
    const ok = await executar(
      () =>
        editando
          ? enviarJson(`/atividades-extras/${editando.id}`, { texto: texto.trim(), inicio, prazo }, "PUT")
          : enviarJson("/atividades-extras", { usuario_id: usuarioId, texto: texto.trim(), inicio, prazo }),
      "Não foi possível gravar.",
    );
    if (ok) limpar();
  }

  const abertas = itens.filter((a) => a.estado === "aberta");
  const feitas = itens.filter((a) => a.estado === "feita");

  return (
    <div className="painel-atividades-extras" aria-label={`Atividade extra de ${nome}`}>
      <h3>Atividades extras de {nome}</h3>
      {itens.length === 0 && <p className="texto-secundario">Nenhuma atividade extra em aberto.</p>}
      {(abertas.length > 0 || feitas.length > 0) && (
        <ul className="atividades-extras-da-pessoa">
          {abertas.map((a) => (
            <li key={a.id}>
              <span>
                {a.texto}
                <small className="texto-secundario">
                  {" "}
                  · de {formatarData(a.inicio)} até {formatarData(a.prazo)} ({prazoPorExtenso(a.dias_restantes)})
                </small>
                {a.vencida && <span className="etiqueta etiqueta-nao-ok">vencida</span>}
              </span>
              {excluindo?.id === a.id ? (
                <span className="confirmar" role="dialog" aria-label="Confirmar exclusão">
                  Excluir esta atividade extra?{" "}
                  <button
                    type="button"
                    className="botao botao-principal botao-pequeno"
                    disabled={ocupado}
                    onClick={() => void executar(() => enviarJson(`/atividades-extras/${a.id}`, undefined, "DELETE"), "Não foi possível excluir.").then(() => setExcluindo(null))}
                  >
                    Excluir
                  </button>{" "}
                  <button type="button" className="botao botao-simples botao-pequeno" onClick={() => setExcluindo(null)}>
                    Cancelar
                  </button>
                </span>
              ) : (
                <span className="botoes-lado">
                  <button type="button" className="botao-secundario botao-da-linha" aria-label={`Editar a atividade: ${a.texto}`} onClick={() => editar(a)}>
                    Editar
                  </button>
                  <button type="button" className="botao-secundario botao-da-linha botao-excluir" aria-label={`Excluir a atividade: ${a.texto}`} onClick={() => setExcluindo(a)}>
                    Excluir
                  </button>
                </span>
              )}
            </li>
          ))}
          {feitas.map((a) => (
            <li key={a.id}>
              <span className="texto-secundario">
                <s>{a.texto}</s> · Feita em {formatarData(a.sanada_em)}
                {a.feita_por ? ` por ${a.feita_por}` : ""}
              </span>
              <button
                type="button"
                className="botao-secundario botao-da-linha"
                disabled={ocupado}
                aria-label={`Reabrir a atividade: ${a.texto}`}
                onClick={() => void executar(() => enviarJson(`/atividades-extras/${a.id}/desfazer`), "Não foi possível reabrir.")}
              >
                Reabrir
              </button>
            </li>
          ))}
        </ul>
      )}

      <form className="form-atividade-extra" aria-label={editando ? "Editar atividade extra" : "Nova atividade extra"} onSubmit={salvar}>
        <h3>{editando ? "Editar atividade extra" : "Nova atividade extra"}</h3>
        <label className="campo">
          O que fazer
          <input value={texto} maxLength={MAXIMO} onChange={(e) => setTexto(e.target.value)} />
        </label>
        <p className="texto-secundario">
          {texto.length}/{MAXIMO} letras
        </p>
        <div className="grade-datas">
          <label className="campo">
            Data de início
            <CampoData value={inicio} onChange={(e) => setInicio(e.target.value)} aria-label="Data de início" />
          </label>
          <label className="campo">
            Data limite
            <CampoData value={prazo} min={inicio || undefined} onChange={(e) => setPrazo(e.target.value)} aria-label="Data limite" />
          </label>
          <span className="atalhos-prazo" aria-label="Atalhos de prazo">
            {[7, 15, 30].map((n) => (
              <button key={n} type="button" className="botao botao-simples botao-pequeno" onClick={() => setPrazo(somarDias(inicio || hoje, n))}>
                +{n} dias
              </button>
            ))}
          </span>
        </div>
        <div className="botoes-lado">
          <button type="submit" className="botao botao-principal" disabled={ocupado}>
            {ocupado ? "Gravando..." : editando ? "Salvar alterações" : "Dar atividade extra"}
          </button>
          {editando && (
            <button type="button" className="botao botao-simples" onClick={limpar}>
              Cancelar edição
            </button>
          )}
        </div>
      </form>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
    </div>
  );
}
