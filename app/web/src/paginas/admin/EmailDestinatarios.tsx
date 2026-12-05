import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../../api";
import Dica from "../../componentes/Dica";
import "../cadastros.css";
import { IcDesligar, IcMais, IcReativar } from "../cadastrosIcones";

/**
 * Admin → Destinatários do e-mail (P31, C40): a lista de quem recebe o rascunho gerado em "Gerar e-mail" no Relatório do dia.
 * O Admin inclui e desativa (nada é apagado). O app não envia e-mail: só monta o arquivo que o Outlook abre como rascunho.
 */

interface Destinatario {
  id: number;
  email: string;
  nome: string | null;
  ativo: boolean;
  criado_por: string | null;
  criado_em: string;
}

const UM_ENDERECO = /^[^@\s;,<>"()\[\]]+@[^@\s;,<>"()\[\]]+\.[^@\s;,<>"()\[\]]+$/;

export default function EmailDestinatarios() {
  const [lista, setLista] = useState<Destinatario[] | null>(null);
  const [email, setEmail] = useState("");
  const [nome, setNome] = useState("");
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<Destinatario[]>("/admin/email-destinatarios"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function incluir(evento: FormEvent) {
    evento.preventDefault();
    setAviso("");
    if (!UM_ENDERECO.test(email) || email.length > 254) {
      setErro("Digite um único e-mail válido, sem espaço, vírgula nem ponto e vírgula.");
      return;
    }
    try {
      setLista(await enviarJson<Destinatario[]>("/admin/email-destinatarios", { email, nome: nome.trim() || null }));
      setEmail("");
      setNome("");
      setErro("");
      setAviso("Destinatário cadastrado.");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  async function mudar(d: Destinatario, ativo: boolean) {
    setAviso("");
    try {
      setLista(await enviarJson<Destinatario[]>(`/admin/email-destinatarios/${d.id}`, { ativo }, "PUT"));
      setErro("");
      setAviso(ativo ? "Destinatário reativado." : "Destinatário desativado.");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }

  return (
    <section>
      <h1>Destinatários do e-mail</h1>
      <p className="texto-secundario">
        Quem entra no "Para" do e-mail gerado no Relatório do dia (Leituras › Gerar e-mail). O app não envia nada: ele cria um rascunho com o
        Excel anexado, que abre no Outlook para a pessoa conferir e enviar. Desativar tira da lista sem apagar.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && <p role="status">{aviso}</p>}
      <form onSubmit={incluir} aria-label="Novo destinatário" className="cartao corrigir-horario cad-form">
        <h2>Novo destinatário</h2>
        <label className="campo">
          E-mail
          <input type="text" inputMode="email" autoComplete="off" maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="campo">
          Nome (opcional)
          <input type="text" maxLength={120} value={nome} onChange={(e) => setNome(e.target.value)} />
        </label>
        <button type="submit" className="botao botao-principal">
          <IcMais />
          Cadastrar
        </button>
      </form>
      <section className="cartao" aria-label="Destinatários cadastrados">
        <h2>Cadastrados</h2>
        {lista && lista.length === 0 && <p className="texto-secundario">Nenhum destinatário cadastrado ainda.</p>}
        <ul className="cad-lista">
          {lista?.map((d) => (
            <li key={d.id}>
              <div>
                <span>
                  {d.nome ? `${d.nome} · ` : ""}
                  {d.email}
                </span>{" "}
                <span className={d.ativo ? "etiqueta etiqueta-ok" : "etiqueta etiqueta-neutra"}>{d.ativo ? "Ativo" : "Desativado"}</span>
              </div>
              <div className="cad-acoes cad-acoes-unica">
                <Dica texto={d.ativo ? "Tira da lista do \"Para\" do e-mail. Não apaga." : "Volta a receber o e-mail do relatório."}>
                  <button type="button" className="botao botao-secundario" onClick={() => void mudar(d, !d.ativo)} aria-label={`${d.ativo ? "Desativar" : "Reativar"} ${d.email}`}>
                    {d.ativo ? <IcDesligar /> : <IcReativar />}
                    {d.ativo ? "Desativar" : "Reativar"}
                  </button>
                </Dica>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </section>
  );
}
