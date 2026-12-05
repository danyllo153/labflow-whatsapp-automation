import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { enviarJson, lerJson } from "../api";
import { formatar } from "./dados/formatos";
import Dica from "../componentes/Dica";
import "./cadastros.css";
import { IcLapis, IcDesligar, IcLixeira, IcMais, IcReativar, IcSalvar, IcFechar } from "./cadastrosIcones";
import { ExcluirRevisaoDoNavio } from "./navios/ExcluirRevisao";
import { MSG_NOME_COM_VIAGEM, nomeLevaViagem } from "./navios/tipos";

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
  situacao: "atracado" | "ativo" | "desativado";
  viagem_atracada: string | null;
}

/** O que a confirmação de "Excluir navio" mostra (GET /navios/{id}/exclusao): o que vai junto e o que impede. */
interface ResumoExclusao {
  viagens: number;
  revisoes: number;
  amostras_previstas: number;
  registrado: Record<string, number>;
  pode_excluir: boolean;
  motivo: string | null;
}

function etiqueta(n: Navio): string {
  if (n.situacao === "atracado") return `Atracado (revisão da viagem ${n.viagem_atracada})`;
  return n.situacao === "desativado" ? "Desativado" : "Ativo";
}

/** "Excluir o navio X de vez? Sai junto com 2 viagens e 1 revisão (sem amostra registrada)..." — só o que não é zero. */
function textoDaConfirmacao(nome: string, r: ResumoExclusao): string {
  const juntos = [
    r.viagens ? plural(r.viagens, "viagem", "viagens") : "",
    r.revisoes ? plural(r.revisoes, "revisão", "revisões") : "",
  ].filter(Boolean);
  if (juntos.length === 0) return `Excluir o navio ${nome}? Fica 30 dias na Lixeira, de onde dá para restaurar.`;
  return `Excluir o navio ${nome} de vez? Sai junto com ${juntos.join(" e ")}. Fica 30 dias na Lixeira, de onde dá para restaurar.`;
}

const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

export default function NossosNavios() {
  const [navios, setNavios] = useState<Navio[] | null>(null);
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [novo, setNovo] = useState("");
  const [editando, setEditando] = useState<number | null>(null);
  const [nomeEditado, setNomeEditado] = useState("");
  const [excluindoRevisao, setExcluindoRevisao] = useState<number | null>(null);
  const [excluindoNavio, setExcluindoNavio] = useState<{ id: number; resumo: ResumoExclusao } | null>(null);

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
    if (nomeLevaViagem(nome)) return setErro(""); // o aviso já está abaixo do campo; não repete no topo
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

  async function pedirExclusao(navio: Navio) {
    try {
      setExcluindoNavio({ id: navio.id, resumo: await lerJson<ResumoExclusao>(`/navios/${navio.id}/exclusao`) });
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível conferir o navio.");
    }
  }

  async function excluirNavio(navio: Navio) {
    if (await gravar(() => enviarJson(`/navios/${navio.id}`, undefined, "DELETE"), `${navio.nome} excluído (fica 30 dias na Lixeira).`)) {
      setExcluindoNavio(null);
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
        mas o histórico dele continua abrindo. Excluir navio é para cadastro errado ou sem amostra: com amostra registrada, desative. O
        nome do navio nunca leva a viagem: ela vem da revisão.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}

      <form onSubmit={criar} aria-label="Novo navio" className="corrigir-horario cad-linha">
        <label className="campo">
          Nome do navio
          <input value={novo} maxLength={40} onChange={(e) => setNovo(e.target.value)} />
          {nomeLevaViagem(novo) && (
            <span className="mensagem-erro" role="alert">
              {MSG_NOME_COM_VIAGEM}
            </span>
          )}
        </label>
        <button type="submit" className="botao botao-principal">
          <IcMais />
          Cadastrar navio
        </button>
      </form>

      {navios && navios.length === 0 && <p className="texto-secundario">Nenhum navio cadastrado ainda.</p>}
      {navios?.map((n) => (
        <section key={n.id} className="cartao" aria-label={`Navio ${n.nome}`}>
          <h2 className={n.ativo ? undefined : "navio-desativado"}>
            {n.nome} <span className={`etiqueta ${n.situacao === "atracado" ? "etiqueta-ok" : n.situacao === "ativo" ? "etiqueta-no-prazo" : "etiqueta-pendente"}`}>{etiqueta(n)}</span>
          </h2>
          <p className="texto-secundario">
            {n.viagens === 1 ? "1 viagem" : `${n.viagens} viagens`}
            {n.nomes_antigos.length > 0 &&
              ` · Nomes antigos: ${n.nomes_antigos.map((a) => `${a.nome} (até ${formatar(a.ate, "data")})`).join(", ")}`}
            {n.apelidos.length > 0 && ` · Apelidos: ${n.apelidos.join(", ")}`}
          </p>
          {editando === n.id ? (
            <form onSubmit={(e) => renomear(e, n)} aria-label={`Renomear ${n.nome}`} className="corrigir-horario cad-linha">
              <label className="campo">
                Novo nome
                <input value={nomeEditado} maxLength={40} onChange={(e) => setNomeEditado(e.target.value)} />
              </label>
              <span className="cad-botoes">
                <button type="submit" className="botao botao-principal">
                  <IcSalvar />
                  Salvar nome
                </button>
                <button type="button" className="botao botao-secundario" onClick={() => setEditando(null)}>
                  <IcFechar />
                  Cancelar
                </button>
              </span>
            </form>
          ) : (
            <div className="cad-botoes">
              <Dica texto="Troca o nome. O nome antigo fica guardado e as coletas antigas continuam ligadas.">
                <button
                  type="button"
                  className="botao botao-secundario"
                  onClick={() => {
                    setEditando(n.id);
                    setNomeEditado(n.nome);
                  }}
                >
                  <IcLapis />
                  Renomear
                </button>
              </Dica>
              <Dica texto={n.ativo ? "Tira o navio das listas de escolha. O histórico continua abrindo." : "Põe o navio de volta nas listas de escolha."}>
                <button
                  type="button"
                  className="botao botao-secundario"
                  onClick={() =>
                    gravar(() => enviarJson(`/navios/${n.id}`, { ativo: !n.ativo }, "PATCH"), n.ativo ? `${n.nome} desativado.` : `${n.nome} ativado.`)
                  }
                >
                  {n.ativo ? <IcDesligar /> : <IcReativar />}
                  {n.ativo ? "Desativar" : "Reativar"}
                </button>
              </Dica>
              <Dica texto="Apaga a revisão de uma viagem cadastrada por engano. Você escolhe qual na lista.">
                <button
                  type="button"
                  className="botao botao-perigo"
                  aria-expanded={excluindoRevisao === n.id}
                  onClick={() => (setExcluindoNavio(null), setExcluindoRevisao(excluindoRevisao === n.id ? null : n.id))}
                >
                  <IcLixeira />
                  Excluir revisão
                </button>
              </Dica>
              <Dica texto="Vai para a Lixeira por 30 dias; dá para restaurar lá. Navio com amostra registrada: desative.">
                <button
                  type="button"
                  className="botao botao-perigo"
                  aria-label={`Excluir navio ${n.nome}`}
                  aria-expanded={excluindoNavio?.id === n.id}
                  onClick={() => (setExcluindoRevisao(null), excluindoNavio?.id === n.id ? setExcluindoNavio(null) : void pedirExclusao(n))}
                >
                  <IcLixeira />
                  Excluir navio
                </button>
              </Dica>
            </div>
          )}
          {excluindoNavio?.id === n.id && (
            <div role="alertdialog" aria-label={`Confirmar exclusão de ${n.nome}`} className="aviso-exclusao">
              {excluindoNavio.resumo.pode_excluir ? (
                <>
                  <p>{textoDaConfirmacao(n.nome, excluindoNavio.resumo)}</p>
                  <div className="cad-botoes">
                    <button type="button" className="botao botao-perigo" onClick={() => void excluirNavio(n)}>
                      Sim, excluir navio
                    </button>
                    <button type="button" className="botao botao-secundario" onClick={() => setExcluindoNavio(null)}>
                      Cancelar
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <p>{excluindoNavio.resumo.motivo}</p>
                  <button type="button" className="botao botao-secundario" onClick={() => setExcluindoNavio(null)}>
                    Fechar
                  </button>
                </>
              )}
            </div>
          )}
          {excluindoRevisao === n.id && <ExcluirRevisaoDoNavio navioId={n.id} />}
        </section>
      ))}
    </section>
  );
}
