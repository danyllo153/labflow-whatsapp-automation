/** Itens do menu (07 §Visual): no celular é a barra de baixo, no computador o menu lateral. */
export interface ItemDoMenu {
  caminho: string;
  rotulo: string;
  pronto: boolean; // false = a tela ainda não existe ("Em breve")
  tarefa?: string; // tarefa da Fase C que entrega a tela
  pode?: string; // só aparece para quem tem esta permissão (GET /me → pode)
  soNoMenuLateral?: boolean; // no celular a barra de baixo tem só os 5 fixos; o resto fica em "Minha conta"
}

/** O Coletor só vê a página Coletas e o Turno (o check-in), pedido de 01/11: nada de Análises, Leituras nem busca. */
export const TELAS_DO_COLETOR = ["/paginas/coletas", "/turno"];

export const MENU: ItemDoMenu[] = [
  { caminho: "/", rotulo: "Início", pronto: true },
  { caminho: "/turno", rotulo: "Turno", pronto: true },
  { caminho: "/paginas", rotulo: "Análises", pronto: true },
  { caminho: "/esterilizacao", rotulo: "Esterilização", pronto: true },
  { caminho: "/leituras", rotulo: "Leituras", pronto: true, pode: "ver_paginas" },
  { caminho: "/paginas/coletas", rotulo: "Coletas", pronto: true, soNoMenuLateral: true }, // página própria (26/10), também do Coletor // o relatório do dia, na barra do celular
  { caminho: "/navios", rotulo: "Navios", pronto: true, pode: "ver_paginas", soNoMenuLateral: true }, // cadastro "Nossos navios" (N03); embaixo de Coletas
  { caminho: "/analises/desvios", rotulo: "Desvios", pronto: true, pode: "ver_paginas", soNoMenuLateral: true }, // item próprio, logo abaixo de Navios (antes ficava no grupo NFC)
  { caminho: "/arquivo", rotulo: "Arquivo", pronto: true, pode: "ver_paginas", soNoMenuLateral: true }, // contra-amostras (PB21)
  { caminho: "/assistente", rotulo: "Assistente", pronto: false, tarefa: "Fase D", soNoMenuLateral: true },
  { caminho: "/admin/turnos", rotulo: "Turnos e estufas", pronto: true, pode: "configurar_turnos", soNoMenuLateral: true },
  { caminho: "/admin/coletas-excluidas", rotulo: "Coletas excluídas", pronto: true, pode: "configurar_turnos", soNoMenuLateral: true },
  { caminho: "/admin/lixeira", rotulo: "Lixeira", pronto: true, pode: "usar_lixeira", soNoMenuLateral: true },
  { caminho: "/admin/limites", rotulo: "Limites", pronto: true, pode: "configurar_turnos", soNoMenuLateral: true },
  { caminho: "/admin/email-destinatarios", rotulo: "Destinatários do e-mail", pronto: true, pode: "configurar_turnos", soNoMenuLateral: true },
  { caminho: "/admin/fabrica-apelidos", rotulo: "Apelidos de fábrica", pronto: true, pode: "ver_paginas", soNoMenuLateral: true },
  { caminho: "/admin/pessoas", rotulo: "Pessoas", pronto: true, pode: "gerenciar_pessoas", soNoMenuLateral: true },
];
