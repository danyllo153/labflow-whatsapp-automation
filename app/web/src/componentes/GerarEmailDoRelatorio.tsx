import { useState } from "react";

/**
 * "Gerar e-mail" do Relatório do dia (P31, C40): baixa um .eml de rascunho (X-Unsent: 1) com os destinatários do Admin e o Excel do
 * dia anexado. O app NÃO envia nada: a pessoa abre o arquivo no Outlook, confere e envia. Erro (ex.: nenhum destinatário
 * cadastrado) aparece na tela como texto, nunca como arquivo baixado.
 */
export default function GerarEmailDoRelatorio({ dia }: { dia: string }) {
  const [erro, setErro] = useState("");
  const [aviso, setAviso] = useState("");
  const [gerando, setGerando] = useState(false);

  async function gerar() {
    setErro("");
    setAviso("");
    setGerando(true);
    try {
      const r = await fetch(`/relatorio-diario/email?dia=${encodeURIComponent(dia)}`, { credentials: "same-origin" });
      if (!r.ok) {
        let msg = "Não foi possível gerar o e-mail. Tente de novo.";
        try {
          const corpo = await r.json();
          if (typeof corpo?.detail === "string") msg = corpo.detail;
        } catch {
          // sem JSON: fica a mensagem padrão
        }
        setErro(msg);
        return;
      }
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `relatorio-diario-${dia}.eml`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setAviso("E-mail gerado — abra o arquivo baixado para abrir no Outlook.");
    } catch {
      setErro("Sem conexão com o servidor. Confira a internet e tente de novo.");
    } finally {
      setGerando(false);
    }
  }

  return (
    <>
      <button type="button" className="botao-secundario" onClick={() => void gerar()} disabled={gerando} aria-label="Gerar o e-mail do relatório do dia (rascunho para o Outlook)">
        {gerando ? "Gerando..." : "Gerar e-mail"}
      </button>
      {aviso && (
        <p className="mensagem-ok" role="status">
          {aviso}
        </p>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
    </>
  );
}
