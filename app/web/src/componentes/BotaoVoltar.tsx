import { useLocation, useNavigate } from "react-router-dom";

/** Página-mãe lógica, para quando a pessoa abriu a página direto (sem histórico dentro do app). */
export function paginaMae(caminho: string): string {
  if (/^\/navios\/(viagem\/[^/]+|nossos|destinos)$/.test(caminho)) return "/navios";
  if (/^\/paginas\/navios\/[^/]+$/.test(caminho)) return "/navios";
  const filha = /^(\/paginas\/(?:coletas))\/[^/]+$/.exec(caminho);
  if (filha) return filha[1];
  if (/^\/analises\/[^/]+$/.test(caminho) || /^\/paginas\/[^/]+$/.test(caminho)) return "/paginas"; // lista de Análises
  if (/^\/paginas\/[^/]+\/[^/]+$/.test(caminho)) return "/paginas";
  if (caminho === "/conta/senha") return "/conta";
  if (caminho === "/turno/relatorio") return "/turno";
  return "/";
}

/** "← Voltar" fixo no topo do conteúdo das páginas internas: volta no histórico; sem histórico, vai à página-mãe. Não aparece no início. */
export default function BotaoVoltar() {
  const { pathname, key } = useLocation();
  const navegar = useNavigate();
  if (pathname === "/") return null;
  const temAnterior = key !== "default"; // "default" = primeira página aberta nesta sessão do app
  return (
    <div className="barra-voltar">
      <button type="button" className="botao-secundario botao-voltar" onClick={() => (temAnterior ? navegar(-1) : navegar(paginaMae(pathname), { replace: true }))}>
        ← Voltar
      </button>
    </div>
  );
}
