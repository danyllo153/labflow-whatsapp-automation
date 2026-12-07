import { classeDaSituacao } from "../dados/formatos";
import { CartaoDeHoje, useListaDeHoje } from "./ListaDeHoje";

/**
 * S14: as listas "hoje" do Recebimento NFC e do Embarque FCOJ, embaixo do formulário de Registrar (como o "Recebido hoje" do
 * FCOJ e o "Lançado hoje" dos Tanquinhos). Só leitura, mesmas rotas de leitura das telas; atualizam quando `versao` muda.
 */
interface LoteNfcDeHoje {
  id: number;
  load: string;
  fabrica: string | null;
  lote: number;
  amostra: string;
  diluicao: number;
  recebido_em: string;
  situacao: string;
}

export function NfcRecebidosHoje({ versao, hoje }: { versao: number; hoje: string }) {
  const { linhas, erro } = useListaDeHoje<LoteNfcDeHoje>("/analises/recebimento-nfc/hoje", versao, (l) => l.filter((x) => x.recebido_em === hoje));
  return (
    <CartaoDeHoje
      titulo="Recebido hoje"
      vazio="Nada registrado hoje ainda."
      erro={erro}
      linhas={linhas}
      chave={(l) => l.id}
      colunas={[
        { titulo: "Load", celula: (l) => l.load },
        { titulo: "Fábrica", celula: (l) => l.fabrica ?? "—" },
        { titulo: "Lote", celula: (l) => `${l.lote} ${l.amostra}` },
        { titulo: "Diluição", celula: (l) => `10^${l.diluicao}` },
        { titulo: "Situação", celula: (l) => <span className={classeDaSituacao(l.situacao)}>{l.situacao}</span> },
      ]}
    />
  );
}

interface AmostraDeHoje {
  id: number;
  embarque: string;
  amostra: string;
  load: string | null;
  data: string;
  situacao?: string;
}

export function EmbarcadosHoje({ versao, hoje }: { versao: number; hoje: string }) {
  const { linhas, erro } = useListaDeHoje<AmostraDeHoje>("/analises/embarque/amostras?dias=1", versao, (l) => l.filter((x) => x.data === hoje));
  return (
    <CartaoDeHoje
      titulo="Registrado hoje"
      vazio="Nada registrado hoje ainda."
      erro={erro}
      linhas={linhas}
      chave={(l) => l.id}
      colunas={[
        { titulo: "Embarque", celula: (l) => l.embarque },
        { titulo: "Amostra", celula: (l) => l.amostra },
        { titulo: "Load", celula: (l) => l.load ?? "—" },
        {
          titulo: "Situação",
          celula: (l) => (l.situacao ? <span className={classeDaSituacao(l.situacao === "Para hoje" ? "Vence hoje" : l.situacao)}>{l.situacao}</span> : "—"),
        },
      ]}
    />
  );
}
