import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { enviarJson, lerJson } from "../api";
import { formatar } from "./dados/formatos";
import { ExcluirRevisaoDoNavio } from "./navios/ExcluirRevisao";

/**
 * Navios › Nossos navios (P08, tarefa N03): a lista dos navios do laboratório. Criar, renomear (o nome velho vai para "nomes
 * antigos") e desativar (some das listas de escolha; o histórico fica). Todos os textos entram pelo React (nunca innerHTML).
 */

interface Navio {
  id: number;
  nome: string;
  ativo: boolean;
  nomes_antigos: { nome: string; ate: string }[];
  apelidos: string[];
  viagens: number;
}

export default function NossosNavios() {
  const [navios, setNavios] = useState<Navio[] | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [novo, setNovo] = useState("");
  const [editando, setEditando] = useState<number | null>(null);
  const [nomeEditado, setNomeEditado] = useState("");
  const [excluindoRevisao, setExcluindoRevisao] = useState<number | null>(null);

  const carregar = useCallback(async () => {
    try {
      setNavios(await lerJson<Navio[]>("/navios"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function gravar(chamada: () => Promise<unknown>, mensagem: string) {
    try {
      await chamada();
      setErro("");
      setAviso(mensagem);
      await carregar();
      return true;
    } catch (e) {
      setAviso("");
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
      return false;
    }
  }

  async function criar(evento: FormEvent) {
    evento.preventDefault();
    const nome = novo.trim();
    if (!nome) return setErro("Digite o nome do navio.");
    if (await gravar(() => enviarJson("/navios", { nome }), `Navio ${nome.toUpperCase()} cadastrado.`)) setNovo("");
  }

  async function renomear(evento: FormEvent, navio: Navio) {
    evento.preventDefault();
    const nome = nomeEditado.trim();
    if (!nome) return setErro("Digite o novo nome.");
    if (await gravar(() => enviarJson(`/navios/${navio.id}`, { nome }, "PATCH"), `${navio.nome} agora se chama ${nome.toUpperCase()}.`)) {
      setEditando(null);
    }
  }

  return (
    <section>
      <p>
        <Link to="/navios">← Navios</Link>
      </p>
      <h1>Nossos navios</h1>
      <p className="texto-secundario">
        Ao renomear, o nome antigo fica guardado e as coletas antigas continuam ligadas. Navio desativado some das listas de escolha,
        mas o histórico dele continua abrindo.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}

      <form onSubmit={criar} aria-label="Novo navio" className="corrigir-horario">
        <label className="campo">
          Nome do navio
          <input value={novo} maxLength={40} onChange={(e) => setNovo(e.target.value)} />
        </label>
        <button type="submit" className="botao">
          Cadastrar navio
        </button>
      </form>

      {navios && navios.length === 0 && <p className="texto-secundario">Nenhum navio cadastrado ainda.</p>}
      {navios?.map((n) => (
        <section key={n.id} className="cartao" aria-label={`Navio ${n.nome}`}>
          <h2>
            {n.nome} {!n.ativo && <small className="texto-secundario">(desativado)</small>}
          </h2>
          <p className="texto-secundario">
            {n.viagens === 1 ? "1 viagem" : `${n.viagens} viagens`}
            {n.nomes_antigos.length > 0 &&
              ` · Nomes antigos: ${n.nomes_antigos.map((a) => `${a.nome} (até ${formatar(a.ate, "data")})`).join(", ")}`}
            {n.apelidos.length > 0 && ` · Apelidos: ${n.apelidos.join(", ")}`}
          </p>
          {editando === n.id ? (
            <form onSubmit={(e) => renomear(e, n)} aria-label={`Renomear ${n.nome}`} className="corrigir-horario">
              <label className="campo">
                Novo nome
                <input value={nomeEditado} maxLength={40} onChange={(e) => setNomeEditado(e.target.value)} />
              </label>
              <button type="submit" className="botao">
                Salvar nome
              </button>{" "}
              <button type="button" className="botao botao-secundario" onClick={() => setEditando(null)}>
                Cancelar
              </button>
            </form>
          ) : (
            <p>
              <button
                type="button"
                className="botao botao-secundario"
                onClick={() => {
                  setEditando(n.id);
                  setNomeEditado(n.nome);
                }}
              >
                Renomear
              </button>{" "}
              <button
                type="button"
                className="botao botao-secundario"
                onClick={() =>
                  gravar(() => enviarJson(`/navios/${n.id}`, { ativo: !n.ativo }, "PATCH"), n.ativo ? `${n.nome} desativado.` : `${n.nome} ativado.`)
                }
              >
                {n.ativo ? "Desativar" : "Ativar"}
              </button>{" "}
              <button
                type="button"
                className="botao botao-secundario"
                aria-expanded={excluindoRevisao === n.id}
                onClick={() => setExcluindoRevisao(excluindoRevisao === n.id ? null : n.id)}
              >
                Excluir revisão
              </button>
            </p>
          )}
          {excluindoRevisao === n.id && <ExcluirRevisaoDoNavio navioId={n.id} />}
        </section>
      ))}
    </section>
  );
}
