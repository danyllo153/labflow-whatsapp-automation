import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { enviarJson, lerJson } from "../../api";
import {
  chaveDestino,
  corSegura,
  formatarData,
  MSG_NOME_COM_VIAGEM,
  nomeLevaViagem,
  type DestinoCadastro,
  type Leitura,
  type Montagem,
  type NavioLista,
  type NovoDestino,
  type TanqueEditavel,
  type ViagemResumo,
} from "./tipos";

/**
 * Prévia editável da revisão lida (N06) e da nova revisão de uma viagem (N07). Nada é gravado até o único Confirmar:
 * "Criar navio e montar amostras" (viagemId nulo) ou "Salvar como revisão atual" (nova revisão), numa transação só no servidor.
 * Navio, destinos e nomes de tanque vêm de PDF/texto: entram na tela só como texto (React), nunca como HTML.
 */
interface Props {
  leitura: Leitura;
  nomeArquivo: string | null;
  /** nulo = criar navio/viagem; número = id da viagem que recebe a nova revisão */
  viagemId: number | null;
  onGravado: (viagemId: number) => void;
  onCancelar: () => void;
}

const PALETA = ["#2e9e5b", "#e0b100", "#2f6fd0", "#d9534f", "#e8739a", "#8e5bd0", "#2aa7a7", "#e07b28", "#7a7f87"];
const NOVO_NAVIO = "__novo";

let contador = 0;
const comChave = (t: Omit<TanqueEditavel, "chave">): TanqueEditavel => ({ ...t, itens: t.itens ?? (t.item ? [t.item] : []), chave: ++contador });

/** Mesmo código que o servidor guarda: nomes sem espaço, em maiúsculas, separados por "/". */
const codigoDe = (texto: string): string =>
  texto
    .split("/")
    .map((x) => x.replace(/\s+/g, "").toUpperCase())
    .filter(Boolean)
    .join("/");
const tanqueEmBranco = (): TanqueEditavel =>
  comChave({ tq_navio: "", ton: null, loads: [], item: null, itens: [], tts: [], destino: null, fase: null, linha: null, origens: [], vazio: false, posicao: null });

const lista = (texto: string): string[] =>
  texto
    .split(/[,;/]/)
    .map((x) => x.trim())
    .filter(Boolean);

function resumoAmostras(am: { analise: string }[]): string {
  const normais = am.filter((a) => a.analise === "Normal").length;
  const stress = am.filter((a) => a.analise === "Stress").length;
  const partes = [];
  if (normais) partes.push(`${normais} Normal`);
  if (stress) partes.push(`${stress} Stress`);
  return partes.join(" + ") || "sem amostras";
}

interface PerguntaSobrescrever {
  existe: boolean;
  numero: number;
  atual: boolean;
  coletas: number;
  sem_tanque: string[];
}

export default function PreviaRevisao({ leitura, nomeArquivo, viagemId, onGravado, onCancelar }: Props) {
  const modoNovo = viagemId === null;
  const [tanques, setTanques] = useState<TanqueEditavel[]>(() => leitura.tanques.map(comChave));
  const [navios, setNavios] = useState<NavioLista[]>([]);
  const [destinos, setDestinos] = useState<DestinoCadastro[] | null>(null);
  const [navioSel, setNavioSel] = useState<string>(leitura.navio_id !== null ? String(leitura.navio_id) : NOVO_NAVIO);
  const [navioNome, setNavioNome] = useState(leitura.navio_lido ?? "");
  const [viagem, setViagem] = useState(leitura.viagem ?? "");
  const [destinoViagem, setDestinoViagem] = useState(() => {
    const cont = new Map<string, number>();
    leitura.tanques.forEach((t) => t.destino && cont.set(t.destino, (cont.get(t.destino) ?? 0) + 1));
    return [...cont.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
  });
  const [numero, setNumero] = useState(String(leitura.numero ?? 1));
  const [data, setData] = useState(leitura.data ?? "");
  const [novos, setNovos] = useState<Record<string, NovoDestino>>({});
  const [montagem, setMontagem] = useState<Montagem | null>(null);
  const [viagensDoNavio, setViagensDoNavio] = useState<ViagemResumo[]>([]);
  const [erro, setErro] = useState("");
  const [gravando, setGravando] = useState(false);
  const [pergunta, setPergunta] = useState<PerguntaSobrescrever | null>(null);

  useEffect(() => {
    void lerJson<NavioLista[]>("/navios?so_ativos=true").then(setNavios).catch(() => undefined);
    void lerJson<DestinoCadastro[]>("/navios/destinos")
      .then(setDestinos)
      .catch(() => setDestinos([]));
  }, []);

  useEffect(() => {
    if (!modoNovo || navioSel === NOVO_NAVIO) {
      setViagensDoNavio([]);
      return;
    }
    void lerJson<ViagemResumo[]>(`/navios/viagens?navio_id=${navioSel}`).then(setViagensDoNavio).catch(() => undefined);
  }, [modoNovo, navioSel]);

  const ativos = useMemo(() => (destinos ?? []).filter((d) => d.ativo), [destinos]);
  const conhecidos = useMemo(() => new Set((destinos ?? []).map((d) => chaveDestino(d.nome))), [destinos]);
  const desconhecidos = useMemo(() => {
    if (destinos === null) return [];
    const nomes = new Map<string, string>();
    tanques.forEach((t) => {
      const k = chaveDestino(t.destino);
      if (t.destino && k && !conhecidos.has(k) && !nomes.has(k)) nomes.set(k, t.destino);
    });
    return [...nomes.values()];
  }, [tanques, conhecidos, destinos]);

  const novosUsados = useMemo(
    () => desconhecidos.map((n) => novos[chaveDestino(n)]).filter((n): n is NovoDestino => !!n),
    [desconhecidos, novos],
  );

  const corpoTanques = useMemo(
    () =>
      tanques.map((t) => ({
        tq_navio: t.tq_navio,
        ton: t.ton,
        loads: t.loads,
        item: t.itens[0]?.match(/^\d+/)?.[0] ?? t.item,
        itens: t.itens,
        tts: t.tts,
        destino: t.destino,
        destino_id: null,
        fase: t.fase,
        linha: t.linha,
        origens: t.origens,
        vazio: t.vazio,
        posicao: t.posicao,
      })),
    [tanques],
  );

  const semTanque = tanques.length === 0 || tanques.some((t) => !t.tq_navio.trim());

  // a montagem (amostras e análises por destino) é refeita a cada edição, sem gravar nada
  useEffect(() => {
    if (destinos === null) return; // espera o cadastro de destinos chegar
    const em = setTimeout(() => {
      if (semTanque) {
        setMontagem(null);
        return;
      }
      enviarJson<Montagem>("/navios/revisao/montar", { tanques: corpoTanques, viagem_id: viagemId, novos_destinos: novosUsados })
        .then((m) => {
          setMontagem(m);
          setErro("");
        })
        .catch((e: unknown) => {
          setMontagem(null);
          setErro(e instanceof Error ? e.message : "Não foi possível montar as amostras.");
        });
    }, 200);
    return () => clearTimeout(em);
  }, [corpoTanques, novosUsados, viagemId, destinos, semTanque]);

  function mudar(chave: number, campos: Partial<TanqueEditavel>) {
    setTanques((atual) => atual.map((t) => (t.chave === chave ? { ...t, ...campos } : t)));
  }

  function trocarDestino(antigo: string, novo: string) {
    setTanques((atual) => atual.map((t) => (t.destino === antigo ? { ...t, destino: novo } : t)));
  }

  const normaViagem = (v: string) => v.trim().replace(/^0+(?=.)/, "").toLowerCase();
  const jaExiste = useMemo((): number | null => {
    if (!modoNovo) return null;
    const achada = viagensDoNavio.find((v) => normaViagem(v.viagem) === normaViagem(viagem));
    if (achada) return achada.id;
    if (leitura.viagem_existente && navioSel === String(leitura.navio_id) && viagem === leitura.viagem) return leitura.viagem_existente.id;
    return null;
  }, [modoNovo, viagensDoNavio, viagem, leitura, navioSel]);

  const faltaDestino = desconhecidos.some((n) => !novos[chaveDestino(n)]);
  const podeGravar =
    !gravando &&
    !faltaDestino &&
    !semTanque &&
    !!data &&
    Number(numero) >= 1 &&
    (!modoNovo || (!!viagem.trim() && (navioSel !== NOVO_NAVIO || (!!navioNome.trim() && !nomeLevaViagem(navioNome))) && jaExiste === null));

  async function gravar(sobrescrever = false) {
    setErro("");
    setPergunta(null);
    setGravando(true);
    try {
      const base = { tanques: corpoTanques, novos_destinos: novosUsados, numero: Number(numero), data, nome_arquivo: nomeArquivo };
      if (modoNovo) {
        const r = await enviarJson<{ viagem_id: number }>("/navios/viagens", {
          ...base,
          navio_id: navioSel === NOVO_NAVIO ? null : Number(navioSel),
          navio_nome: navioSel === NOVO_NAVIO ? navioNome : null,
          viagem: viagem.trim(),
          destino: destinoViagem.trim() || null,
        });
        onGravado(r.viagem_id);
      } else {
        if (!sobrescrever) {
          // número que já existe na viagem: pergunta antes (e diz quantas coletas dependem dela), em vez de recusar
          const previa = await enviarJson<PerguntaSobrescrever>(`/navios/viagens/${viagemId}/revisoes/${Number(numero)}/sobrescrever-previa`, {
            tanques: corpoTanques,
            novos_destinos: novosUsados,
          });
          if (previa.existe) {
            setPergunta(previa);
            return;
          }
        }
        await enviarJson(`/navios/viagens/${viagemId}/revisoes`, sobrescrever ? { ...base, sobrescrever: true } : base);
        onGravado(viagemId);
      }
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setGravando(false);
    }
  }

  const porCodigo = new Map((montagem?.tanques ?? []).map((t) => [t.codigo, t]));
  const comp = montagem?.comparacao;

  return (
    <div className="previa-revisao">
      {leitura.avisos.length > 0 && (
        <ul className="avisos-leitura" aria-label="Avisos da leitura">
          {leitura.avisos.map((a, i) => (
            <li key={i}>{a}</li>
          ))}
        </ul>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <fieldset className="cartao previa-cabecalho">
        <legend>{modoNovo ? "Navio e viagem" : "Nova revisão"}</legend>
        {modoNovo && (
          <>
            <label className="campo">
              Navio
              <select value={navioSel} onChange={(e) => setNavioSel(e.target.value)}>
                {navios.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.nome}
                  </option>
                ))}
                <option value={NOVO_NAVIO}>Criar navio novo</option>
              </select>
            </label>
            {navioSel === NOVO_NAVIO && (
              <label className="campo">
                Nome do navio novo
                <input type="text" maxLength={40} value={navioNome} onChange={(e) => setNavioNome(e.target.value)} />
                {nomeLevaViagem(navioNome) && (
                  <span className="mensagem-erro" role="alert">
                    {MSG_NOME_COM_VIAGEM}
                  </span>
                )}
              </label>
            )}
            <label className="campo">
              Viagem
              <input type="text" maxLength={12} value={viagem} onChange={(e) => setViagem(e.target.value)} />
            </label>
            <label className="campo">
              Destino da viagem
              <input type="text" maxLength={60} list="destinos-cadastrados" value={destinoViagem} onChange={(e) => setDestinoViagem(e.target.value)} />
              <datalist id="destinos-cadastrados">
                {ativos.map((d) => (
                  <option key={d.id} value={d.nome} />
                ))}
              </datalist>
            </label>
          </>
        )}
        <label className="campo">
          Revisão nº
          <input type="number" min={1} max={99} value={numero} onChange={(e) => setNumero(e.target.value)} />
        </label>
        <label className="campo">
          Data da revisão
          <input type="date" value={data} onChange={(e) => setData(e.target.value)} />
        </label>
        {nomeArquivo && <p className="texto-secundario">Arquivo: {nomeArquivo}</p>}
        {jaExiste !== null && (
          <p className="mensagem-erro" role="alert">
            Essa viagem já existe para o navio: suba como nova revisão na <Link to={`/navios/viagem/${jaExiste}`}>página do navio</Link>.
          </p>
        )}
      </fieldset>

      {desconhecidos.map((nome) => {
        const k = chaveDestino(nome);
        const novo = novos[k];
        return (
          <section key={k} className="cartao destino-novo" aria-label={`Destino ${nome} fora do cadastro`}>
            <h3>Destino fora do cadastro: {nome}</h3>
            <label className="campo">
              Usar um destino do cadastro
              <select value="" onChange={(e) => e.target.value && trocarDestino(nome, e.target.value)}>
                <option value="">Escolher...</option>
                {ativos.map((d) => (
                  <option key={d.id} value={d.nome}>
                    {d.nome}
                  </option>
                ))}
              </select>
            </label>
            <label className="campo">
              <input
                type="checkbox"
                checked={!!novo}
                onChange={(e) =>
                  setNovos((a) => {
                    const c = { ...a };
                    if (e.target.checked) c[k] = { nome, cor: PALETA[Object.keys(a).length % PALETA.length], grupo: null, tab_individual: false };
                    else delete c[k];
                    return c;
                  })
                }
              />{" "}
              Cadastrar {nome} agora
            </label>
            {novo && (
              <div className="destino-novo-campos">
                <fieldset className="campo">
                  <legend>Cor</legend>
                  {PALETA.map((c) => (
                    <button
                      key={c}
                      type="button"
                      aria-label={`Cor ${c} para ${nome}`}
                      aria-pressed={novo.cor === c}
                      className="amostra-cor"
                      style={{ background: c, outline: novo.cor === c ? "3px solid currentColor" : "none" }}
                      onClick={() => setNovos((a) => ({ ...a, [k]: { ...novo, cor: c } }))}
                    />
                  ))}
                </fieldset>
                <label className="campo">
                  Grupo/país (EUA faz Howard)
                  <input type="text" maxLength={40} value={novo.grupo ?? ""} onChange={(e) => setNovos((a) => ({ ...a, [k]: { ...novo, grupo: e.target.value || null } }))} />
                </label>
                <label className="campo">
                  <input type="checkbox" checked={novo.tab_individual} onChange={(e) => setNovos((a) => ({ ...a, [k]: { ...novo, tab_individual: e.target.checked } }))} /> TAB individual (sem composta)
                </label>
              </div>
            )}
          </section>
        );
      })}

      {comp && (
        <section className="cartao comparacao" aria-label="O que muda na revisão">
          <h3>O que muda{comp.numero_atual ? ` (revisão ${comp.numero_atual} para ${numero})` : ""}</h3>
          <p>
            <strong>Entram:</strong> {comp.entram.join(", ") || "nenhum"}
          </p>
          <p>
            <strong>Saem:</strong> {comp.saem.join(", ") || "nenhum"}
          </p>
          {comp.saem_com_coleta.length > 0 && (
            <p className="texto-secundario">{comp.saem_com_coleta.join(", ")}: já coletado, fica como "fora da revisão atual" (nunca é apagado).</p>
          )}
          <p>
            <strong>Mudam:</strong>
          </p>
          <ul>
            {comp.mudam.length === 0 && <li>nenhum</li>}
            {comp.mudam.map((m) => (
              <li key={m.tanque}>
                {m.tanque}:{" "}
                {Object.entries(m.campos)
                  .map(([campo, [antes, depois]]) => `${campo} ${String(antes ?? "(vazio)")} → ${String(depois ?? "(vazio)")}`)
                  .join("; ")}
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="cartao" aria-label="Tanques da revisão">
        <h3>Tanques ({tanques.length})</h3>
        <div className="rolagem-horizontal">
          <table className="tabela-dados">
            <thead>
              <tr>
                <th>Tanque</th>
                <th>Toneladas</th>
                <th>Item</th>
                <th>TT</th>
                <th>Destino</th>
                <th>Amostras e análises</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {tanques.map((t, i) => {
                const m = porCodigo.get(codigoDe(t.tq_navio));
                const nome = t.tq_navio || `linha ${i + 1}`;
                return (
                  <tr key={t.chave}>
                    <td>
                      <input type="text" aria-label={`Tanque da linha ${i + 1}`} maxLength={40} value={t.tq_navio} onChange={(e) => mudar(t.chave, { tq_navio: e.target.value })} size={8} />
                    </td>
                    <td>
                      <input
                        type="number"
                        min={0}
                        aria-label={`Toneladas do tanque ${nome}`}
                        value={t.ton ?? ""}
                        disabled={t.vazio}
                        onChange={(e) => mudar(t.chave, { ton: e.target.value === "" ? null : Number(e.target.value) })}
                        style={{ width: "6em" }}
                      />
                    </td>
                    <td>
                      <input type="text" aria-label={`Item do tanque ${nome}`} value={t.itens.join(" / ")} disabled={t.vazio} onChange={(e) => mudar(t.chave, { itens: lista(e.target.value), item: null })} size={6} />
                    </td>
                    <td>
                      <input type="text" aria-label={`TT do tanque ${nome}`} defaultValue={t.tts.join(", ")} disabled={t.vazio} onChange={(e) => mudar(t.chave, { tts: lista(e.target.value) })} size={6} />
                    </td>
                    <td>
                      <select aria-label={`Destino do tanque ${nome}`} value={t.destino ?? ""} disabled={t.vazio} onChange={(e) => mudar(t.chave, { destino: e.target.value || null })}>
                        <option value="">(sem destino)</option>
                        {t.destino && !conhecidos.has(chaveDestino(t.destino)) && <option value={t.destino}>{t.destino} (fora do cadastro)</option>}
                        {ativos.map((d) => (
                          <option key={d.id} value={d.nome}>
                            {d.nome}
                          </option>
                        ))}
                      </select>
                      {corSegura(m?.destino_cor) && <span className="amostra-cor" aria-hidden="true" style={{ background: corSegura(m?.destino_cor) }} />}
                    </td>
                    <td>
                      {t.vazio ? (
                        <span className="texto-secundario">Empty: sem amostra</span>
                      ) : m ? (
                        <>
                          <span>{resumoAmostras(m.amostras)}</span>
                          {m.extras.map((x) => (
                            <span key={x} className="etiqueta etiqueta-neutra">
                              {x}
                            </span>
                          ))}
                        </>
                      ) : (
                        <span className="texto-secundario">...</span>
                      )}
                    </td>
                    <td>
                      <button type="button" className="botao-secundario" aria-label={`Tirar o tanque ${nome}`} onClick={() => setTanques((a) => a.filter((x) => x.chave !== t.chave))}>
                        Tirar
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p>
          <button type="button" className="botao-secundario" onClick={() => setTanques((a) => [...a, tanqueEmBranco()])}>
            Adicionar tanque
          </button>
        </p>
      </section>

      {montagem && (
        <section className="cartao" aria-label="Pré-montagem">
          <h3>Pré-montagem: {montagem.total_amostras} amostras</h3>
          {montagem.avisos.map((a) => (
            <p key={a} className="texto-secundario">
              {a}
            </p>
          ))}
          <p>
            <strong>TT coletados:</strong>{" "}
            {montagem.tt.coletados.map((c) => `${c.tt} (${c.tipo === "previa" ? "prévia" : "definitivo"})`).join(", ") || "nenhum"}
          </p>
          <p>
            <strong>TT faltando:</strong> {montagem.tt.faltando.map((f) => f.tt).join(", ") || "nenhum"}
          </p>
          {montagem.compostas_sugeridas.length > 0 && (
            <p className="texto-secundario">Compostas sugeridas: {montagem.compostas_sugeridas.map((g) => g.join(" ")).join(" | ")}</p>
          )}
        </section>
      )}

      {pergunta && (
        <section className="cartao" role="alertdialog" aria-label="Sobrescrever revisão" aria-describedby="pergunta-sobrescrever">
          <p id="pergunta-sobrescrever">
            <strong>
              A revisão {pergunta.numero} já existe nesta viagem. {pergunta.atual ? "Deseja sobrescrever a atual?" : "Deseja sobrescrever?"}
            </strong>
          </p>
          <p>Os tanques, as posições da planta, as amostras previstas e a contra amostra passam a seguir a revisão nova.</p>
          {pergunta.coletas > 0 && (
            <p>
              Já {pergunta.coletas === 1 ? "existe 1 amostra coletada" : `existem ${pergunta.coletas} amostras coletadas`} ligadas a ela: nenhuma é apagada. As que combinam com um
              tanque e uma análise da revisão nova continuam valendo.
              {pergunta.sem_tanque.length > 0 &&
                ` Ficam sem tanque correspondente na revisão nova (guardadas na viagem, como "fora da revisão atual"): ${pergunta.sem_tanque.join(", ")}.`}
            </p>
          )}
          <p className="acoes">
            <button type="button" className="botao botao-principal" disabled={gravando} onClick={() => void gravar(true)}>
              {pergunta.coletas > 0 ? "Sim, sobrescrever e manter as coletas" : "Sim, sobrescrever"}
            </button>{" "}
            <button type="button" className="botao-secundario" onClick={() => setPergunta(null)}>
              Não
            </button>
          </p>
        </section>
      )}

      <p className="acoes">
        <button type="button" className="botao botao-principal" disabled={!podeGravar} onClick={() => void gravar()}>
          {modoNovo ? "Criar navio e montar amostras" : "Salvar como revisão atual"}
        </button>{" "}
        <button type="button" className="botao-secundario" onClick={onCancelar}>
          Cancelar
        </button>
        {data && <span className="texto-secundario"> Revisão de {formatarData(data)}</span>}
      </p>
    </div>
  );
}
