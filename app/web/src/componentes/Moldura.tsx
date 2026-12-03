import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { nomeDoApp, useMarca } from "../marca";
import { MENU, TELAS_DO_COLETOR } from "../menu";
import { useSessao } from "../sessao";
import BotaoVoltar from "./BotaoVoltar";
import BotaoTema from "./BotaoTema";
import BuscaRapida from "./BuscaRapida";
import ChipEquipe from "./ChipEquipe";
import FaixaDemonstracao, { SeloDemonstracao, useDemonstracao } from "./FaixaDemonstracao";
import Icone from "./Icone";
import MenuConta from "./MenuConta";
import MenuNavegacao from "./MenuNavegacao";

/**
 * Moldura de todas as telas (APP-032; visual repaginado em 24/10, APP-049): menu lateral no computador e no tablet, com
 * as análises em grupos (26/10, MenuNavegacao); barra no topo com o chip do turno, as configurações e o avatar. No
 * celular: o mesmo menu numa gaveta (o botão de três linhas no topo ou "Análises" na barra de baixo) e a barra de baixo
 * com o dia a dia.
 */

const BARRA_DO_CELULAR = ["/", "/turno", "/leituras", "/esterilizacao"];
export default function Moldura() {
  const { pessoa, lite } = useSessao();
  const { pathname } = useLocation();
  const [gaveta, setGaveta] = useState(false); // o menu no celular
  const demonstracao = useDemonstracao();
  useEffect(() => setGaveta(false), [pathname]);
  const coletor = pessoa?.cargo === "Coletor"; // só Coletas e Turno (01/11)
  const barra = coletor
    ? MENU.filter((i) => TELAS_DO_COLETOR.includes(i.caminho))
    : MENU.filter((item) => !item.soNoMenuLateral && BARRA_DO_CELULAR.includes(item.caminho) && (!item.pode || pessoa?.pode.includes(item.pode)));

  return (
    <div className="moldura">
      <aside id="menu-lateral" className={`menu-lateral${gaveta ? " aberta" : ""}`} aria-label="Menu">
        <div className="menu-lateral-topo">
          <Marca noMenu />
          {!lite && (
            <button type="button" className="botao-icone fechar-gaveta" aria-label="Fechar o menu" onClick={() => setGaveta(false)}>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <path d="M6 6l12 12M18 6 6 18" />
              </svg>
            </button>
          )}
        </div>
        <MenuNavegacao />
      </aside>
      {gaveta && !lite && <div className="gaveta-fundo" aria-hidden="true" onClick={() => setGaveta(false)} />}

      <div className="coluna">
        <header className="topo-celular">
          {!lite && (
            <button type="button" className="botao-icone" aria-label="Abrir o menu" aria-expanded={gaveta} aria-controls="menu-lateral" onClick={() => setGaveta(true)}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <path d="M4 6h16M4 12h16M4 18h16" />
              </svg>
            </button>
          )}
          <Marca />
          <Saudacao nome={pessoa?.nome || pessoa?.usuario} />
          <span className="topo-espaco" />
          {!coletor && <BuscaRapida />}
          <SeloDemonstracao ativo={demonstracao} />
          <ChipEquipe />
          <BotaoTema />
          <MenuConta />
        </header>

        <main className="conteudo">
          <FaixaDemonstracao ativo={demonstracao} />
          <BotaoVoltar />
          <Outlet />
        </main>
      </div>

      {!lite && (
      <nav className="barra-baixo" aria-label="Menu do celular">
        {barra.map((item) => (
          <NavLink key={item.caminho} to={item.caminho} end={item.caminho === "/"} className="item-barra">
            <Icone caminho={item.caminho} />
            <span>{item.rotulo}</span>
          </NavLink>
        ))}
        {!coletor && (
          <button type="button" className="item-barra" aria-expanded={gaveta} aria-controls="menu-lateral" onClick={() => setGaveta(true)}>
            <svg className="icone" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M4 6h16M4 12h16M4 18h16" />
            </svg>
            <span>Análises</span>
          </button>
        )}
      </nav>
      )}
    </div>
  );
}

/** "Bom dia, Ana" e o dia no topo do computador (visual StarAdmin, 26/10); "hoje" é sempre o de São Paulo. */
function Saudacao({ nome }: { nome?: string }) {
  const agora = new Date();
  const hora = Number(agora.toLocaleString("pt-BR", { hour: "2-digit", hour12: false, timeZone: "America/Sao_Paulo" }));
  const ola = hora < 12 ? "Bom dia" : hora < 18 ? "Boa tarde" : "Boa noite";
  const dia = agora.toLocaleDateString("pt-BR", { weekday: "long", day: "2-digit", month: "2-digit", timeZone: "America/Sao_Paulo" });
  return (
    <div className="saudacao-topo">
      <strong>
        {ola}
        {nome && (
          <>
            , <b>{nome.split(" ")[0]}</b>
          </>
        )}
      </strong>
      <span>{dia.charAt(0).toUpperCase() + dia.slice(1)}</span>
    </div>
  );
}

/**
 * Logo: o frasco num círculo, com o nome ao lado; na Lite, com logo em dados\marca, a logo inteira (nome no alt e no title).
 * No menu lateral azul, a logo BRANCA (logo-branco.svg/.png) quando existe; sem ela, a logo normal numa pastilha branca.
 * Só no menu, com logo, vêm abaixo o nome do app em negrito, o subtítulo e o tracinho laranja.
 */
function Marca({ noMenu = false }: { noMenu?: boolean }) {
  const marca = useMarca();
  const branca = noMenu && marca.logo_branco === true;
  const nomeApp = nomeDoApp(marca); // nome-janela.txt da Lite vale sobre o nome padrão (sem marca.json)
  return (
    <div className={`marca${marca.logo && noMenu ? " marca-com-nome" : ""}`}>
      {marca.logo ? (
        <>
          <img
            className={`marca-logo marca-logo-imagem${branca ? " marca-logo-branca" : ""}`}
            src={branca ? "/marca/logo-branco" : "/marca/logo.png"}
            alt={nomeApp}
            title={nomeApp}
          />
          {noMenu && (
            <span className="marca-app" aria-hidden="true">
              <strong className="marca-app-nome">{nomeApp}</strong>
              {nomeApp === "LabFlow" && <small className="marca-app-sub">LabFlow</small>}
              <span className="marca-traco" />
            </span>
          )}
        </>
      ) : (
        <>
          <span className="marca-logo" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M9 3h6M10 3v6.5L4.6 18.2A1.8 1.8 0 0 0 6.1 21h11.8a1.8 1.8 0 0 0 1.5-2.8L14 9.5V3M7.5 15h9" />
          </svg>
          </span>
          <span className="marca-nome">{nomeApp}</span>
        </>
      )}
    </div>
  );
}
