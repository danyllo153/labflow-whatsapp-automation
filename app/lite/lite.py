"""LabFlow Lite: roda o app inteiro (API, telas e PostgreSQL) a partir de uma pasta de rede, sem Docker nem servidor.

Como funciona (spec: docs/specs/lims/12-versao-lite.md):
- A pasta de rede (G:) guarda só os DADOS: labflow.dump (cópia do banco), backups, o aviso de qual PC está com o LabFlow aberto.
- UM PC POR VEZ (decisão de 27/11): o PC que abre primeiro liga um PostgreSQL local (pasta do próprio PC), restaura o banco do G:,
  liga o app SÓ em 127.0.0.1 e grava o aviso em dados/servidor.json. O LabFlow nunca escuta na rede: outro PC que tente abrir
  enquanto ele está aberto recebe o aviso "está aberto no PC X: use Encerrar lá" e não se conecta a nada.
- A cada minuto (se algo mudou) e ao fechar, o servidor grava uma cópia do banco no G:. Backup diário, 30 dias.
- Só biblioteca padrão do Python (as dependências do app ficam no pacote).

Uso (o atalho "LabFlow" da área de trabalho chama, com pythonw):
  pythonw lite.py --raiz <pasta de rede> --oculto [--sem-navegador] [--porta 8000] [--local <pasta>]
O "Abrir LabFlow.exe" (autoextraível, spec 12) extrai o programa em %LOCALAPPDATA%\\LabFlowLite\\p-<hash curto da versão> e chama
  pythonw lite.py --instalado-por <caminho do .exe>   (a pasta de rede é a pasta do .exe)
Isso grava instalado.json, cria o atalho e apaga programas antigos; depois abre o LabFlow. Ao abrir pelo atalho, se o .exe da
rede mudou (outro tamanho ou data), o atalho roda o .exe novo, que atualiza sozinho.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
import webbrowser
from pathlib import Path

EH_WINDOWS = os.name == "nt"
EXE = ".exe" if EH_WINDOWS else ""
SEM_JANELA = 0x08000000 if EH_WINDOWS else 0  # CREATE_NO_WINDOW: psql, pg_dump etc. sem piscar janela preta
BATIMENTO_S = 10  # o servidor "diz que está vivo" a cada 10 s
VENCE_S = 45  # sem sinal há 45 s = servidor caiu
SALVAR_S = 60  # cópia no G: a cada minuto, se mudou
SALVAR_FORCADO_S = 600  # e mesmo sem mudança a cada 10 min
PORTA_PADRAO = 8000
MANTER_BACKUPS = 30
SUPER = "lfadmin"
BANCO = "labflow"
ENDERECO_LOCAL = "127.0.0.1"  # a Lite só escuta neste endereço (app e banco): nunca na rede
REGISTRO_INICIAL_TELEFONE = "5500000000001"  # registro inicial ("Administrador"): o primeiro nome digitado assume ele (migration 088)


SELO_ICONE_GERADO = "icone.ico.gerado"  # sha256 do icone.ico gerado pelo programa: sem ele, o icone.ico é da empresa
CARIMBO_ICONE = "icone.carimbo"  # impressão digital da logo da última geração dos icones (evita regravar no G: a cada abertura)
ICONES_DA_LOGO = ("icone.ico", "icone.png", "icone-180.png", "icone-192.png", "icone-512.png")

LEIA_ME_MARCA = """MARCA DESTA INSTALAÇÃO (opcional)
Coloque aqui os arquivos e reabra o LabFlow (feche no PC servidor e abra de novo):

  marca.json   o nome e as cores, por exemplo:
               {"nome": "Meu Laboratório", "cor_principal": "#1f3bb3", "cor_secundaria": "#1e283d"}
               cor principal = botões, links e abas; cor secundária = menu lateral e topo (formato #rrggbb)
  logo.png     a logo (PNG, até 2 MB; aparece no menu e na tela de entrar). Ao abrir, o programa gera dela,
               sozinho, icone.ico e icone.png (o símbolo da logo num quadrado): o ícone da janela e da aba.
  logo-branco.svg  a logo toda branca (SVG até 1 MB, ou logo-branco.png), para o menu lateral azul; sem ela o menu usa a logo.png numa pastilha branca
  estilo.css   ajustes de visual (CSS, até 200 KB), aplicados por último
  icone.ico    o ícone do atalho da área de trabalho (.ico de verdade, até 2 MB); vale no próximo abrir
  nome-atalho.txt  o nome do atalho (UTF-8, uma linha, até 60 letras, sem \\ / : * ? " < > |); vazio ou inválido: "LabFlow"
  nome-exportacao.txt  o início do nome dos arquivos baixados (Excel e PDF), mesmas regras: "Empresa X" gera "Empresa X - Leituras.xlsx"
  nome-janela.txt  o nome na barra de título da janela e na dica do ícone perto do relógio (mesmas regras); vazio ou inválido: "LabFlow"

MODELOS DOS LAUDOS (opcional): a pasta "modelos", ao lado de "marca", em "dados"
  Os PDFs em branco da empresa, um por laudo, com o nome do modelo + .pdf (PDF de até 8 MB). Ao abrir, o programa
  guarda cada um que ainda não foi enviado pela tela (nunca troca um modelo já enviado; PDF inválido é ignorado):
    laudo-esterilizacao  material-asseptico  meios-cultura  fluxo-laminar  incubacao  agua-processo
    limpeza-superficies  agua-consumo-mensal  agua-consumo-fq-Santos  agua-consumo-fq-TMG
    agua-consumo-micro-Santos  agua-consumo-micro-TMG  tab  coliformes  howard  nfc-tanques
    embarque-fcoj  contra-embarque  contra-recebimento  recebimento-fcoj  laudo-desvio
  Ex.: dados\\modelos\\laudo-esterilizacao.pdf. Nome fora desta lista é ignorado.

Tudo é opcional: sem estes arquivos fica o visual do LabFlow. Arquivo com erro é ignorado (o resto vale).
Esta pasta fica em "dados": a troca da pasta "instalacao" numa atualização não mexe nela.
"""


_RESERVADOS_WINDOWS = re.compile(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?")


def _reservado_windows(nome: str) -> bool:
    """CON, PRN, AUX, NUL, COM1-9, LPT1-9, com ou sem extensão (CON.txt também é reservado)."""
    return bool(_RESERVADOS_WINDOWS.fullmatch(nome.strip()))


RESERVADOS_WINDOWS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def nome_valido_de_atalho(texto: str | None) -> str | None:
    """Nome do atalho já limpo, ou None se não serve (vazio, longo, caractere proibido em nome de arquivo, '..', nome reservado)."""
    nome = (texto or "").strip().lstrip("\ufeff").strip()
    if not nome or len(nome) > 60 or ".." in nome or nome.endswith("."):
        return None
    if any(c in nome for c in '\\/:*?"<>|') or any(ord(c) < 32 or ord(c) == 127 or unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in nome):
        return None
    if nome.split(".")[0].strip().upper() in RESERVADOS_WINDOWS:
        return None
    return nome


def _nome_pasta_valido(texto: object) -> str | None:
    t = texto.strip() if isinstance(texto, str) and "\n" not in texto and "\r" not in texto else ""
    ok = re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}", t) and ".." not in t and not t.endswith((".", " ")) and not _reservado_windows(t)
    return t if ok else None


def versao_texto_valida(texto: object) -> str | None:
    t = texto.strip() if isinstance(texto, str) and "\n" not in texto and "\r" not in texto else ""
    return t if re.fullmatch(r"[0-9A-Za-z .()/-]{1,40}", t) else None


def carregar_produto(pasta_programa: Path) -> dict:
    """produto.json do pacote (posto na montagem, fora do Git): nome_exibicao, nome_pasta, nome_exe, versao_texto. Campo ruim é ignorado."""
    try:
        bruto = json.loads((pasta_programa / "produto.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if not isinstance(bruto, dict):
        return {}
    produto = {}
    if nome_valido_de_atalho(bruto.get("nome_exibicao")):
        produto["nome_exibicao"] = nome_valido_de_atalho(bruto.get("nome_exibicao"))
    if _nome_pasta_valido(bruto.get("nome_pasta")):
        produto["nome_pasta"] = _nome_pasta_valido(bruto.get("nome_pasta"))
    exe = nome_valido_de_atalho(bruto.get("nome_exe"))
    if exe and exe.lower().endswith(".exe") and len(exe) > 4 and not _reservado_windows(exe[:-4]):
        produto["nome_exe"] = exe
    if versao_texto_valida(bruto.get("versao_texto")):
        produto["versao_texto"] = versao_texto_valida(bruto.get("versao_texto"))
    return produto


PRODUTO: dict = {}
NOME = "LabFlow"  # o nome que o usuário lê: com marca/produto, nenhum texto diz "LabFlow"
PASTA_PADRAO = "LabFlowLite"
PREFIXO_DADOS = "labflow"  # nome dos arquivos em dados\ (só os backups novos; o dump principal mantém o nome)


def prefixo_de(nome_pasta: str | None) -> str:
    """'Produto Y' -> 'produto-y' (só letras minúsculas, números e traço); sem produto, 'labflow'."""
    p = re.sub(r"[^a-z0-9]+", "-", (nome_pasta or "").lower()).strip("-")
    return p or "labflow"


def m(texto: str) -> str:
    """Troca "LabFlow" pelo nome do produto/da empresa nos textos que o usuário vê. Sem marca, igual."""
    if NOME == "LabFlow":
        return texto
    # nome de empresa/produto vai sem artigo: "Abrir o LabFlow" -> "Abrir Produto Y"; "do LabFlow" -> "de Produto Y"
    texto = re.sub(r"\b(o|O) LabFlow(?![A-Za-z])", lambda x: NOME, texto)
    texto = re.sub(r"\b(do|Do|ao|Ao|no|No|pelo|Pelo) LabFlow(?![A-Za-z])",
                   lambda x: (lambda w: (w.capitalize() if x.group(1)[0].isupper() else w))(
                       {"do": "de", "ao": "a", "no": "em", "pelo": "por"}[x.group(1).lower()]) + " " + NOME, texto)
    return texto.replace("LabFlow", NOME)


LIMITE_LOG = 2 * 1024 * 1024  # lite.log e api.log giram ao passar de 2 MB; ficam o atual e mais 2 antigos (.1 e .2)
MANTER_LOGS = 3
_TRAVA_LOG = threading.RLock()  # várias threads chamam log()/girar_log(): conferir o tamanho, girar e escrever é uma coisa só


def girar_log(caminho: Path, limite: int = LIMITE_LOG, manter: int = MANTER_LOGS) -> bool:
    """Passou do limite: lite.log -> lite.log.1 -> lite.log.2 (o mais antigo sai). True se girou. Nunca levanta erro."""
    try:
        with _TRAVA_LOG:
            return _girar_log_travado(caminho, limite, manter)
    except OSError:
        return False


def _girar_log_travado(caminho: Path, limite: int, manter: int) -> bool:
    try:
        if not caminho.is_file() or caminho.stat().st_size <= limite:
            return False
        for n in range(manter - 1, 0, -1):
            antigo = caminho.with_name(f"{caminho.name}.{n}")
            if n == manter - 1:
                antigo.unlink(missing_ok=True)
            if n == 1:
                os.replace(caminho, antigo)
            else:
                anterior = caminho.with_name(f"{caminho.name}.{n - 1}")
                if anterior.exists():
                    os.replace(anterior, antigo)
        return True
    except OSError:
        return False


def log(msg: str) -> None:
    """Na janela (quando há) e no registro (lite.log)."""
    msg = m(msg)
    print(msg, flush=True)
    with contextlib.suppress(Exception):
        if LOCAL is not None:
            with _TRAVA_LOG:
                girar_log(LOCAL / "lite.log")
                with open(LOCAL / "lite.log", "a", encoding="utf-8") as f:
                    f.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}\n")


LOCAL: Path | None = None
OCULTO = False  # sem a janela preta (da segunda vez em diante em cada PC): avisos em janelinha e o ícone no canto
MARCADOR = "ja-abriu.txt"  # no LOCAL: este PC já abriu o LabFlow uma vez (o .bat abre oculto daí em diante)


def avisar(titulo: str, texto: str, erro: bool = False, esperar: bool = False) -> None:
    """Janelinha do Windows com o aviso, quando o LabFlow roda oculto (na janela preta, o log já mostra)."""
    if not (OCULTO and EH_WINDOWS):
        return
    import ctypes

    titulo, texto = m(titulo), m(texto)
    estilo = (0x10 if erro else 0x40) | 0x40000 | 0x10000  # ícone de erro/informação, por cima de tudo, em primeiro plano
    mostrar = lambda: ctypes.windll.user32.MessageBoxW(0, texto, titulo, estilo)  # noqa: E731
    mostrar() if esperar else threading.Thread(target=mostrar, daemon=True).start()


def confirmar(titulo: str, texto: str) -> bool:
    if not EH_WINDOWS:
        return True
    import ctypes

    return ctypes.windll.user32.MessageBoxW(0, m(texto), m(titulo), 0x4 | 0x20 | 0x40000 | 0x10000) == 6  # Sim/Não; 6 = Sim
INST = Path(__file__).resolve().parents[1]  # <programa>/lite/lite.py -> <programa>
PRODUTO = carregar_produto(INST)
NOME = PRODUTO.get("nome_exibicao", "LabFlow")
PREFIXO_DADOS = prefixo_de(PRODUTO.get("nome_pasta"))
PROGRAMA_VERSAO = (INST / "VERSAO.txt").read_text(encoding="utf-8").strip() if (INST / "VERSAO.txt").exists() else "dev"


# ---------------------------------------------------------------- arquivos do G: -------------------------------------
class Dados:
    """Tudo o que fica na pasta de rede."""

    def __init__(self, raiz: Path) -> None:
        self.dir = raiz / "dados"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.dump = self.dir / "labflow.dump"  # estes 4 mantêm o nome de sempre: um PC em versão antiga não pode achar o banco "sumido"
        self.novo = self.dir / "labflow.dump.novo"
        self.anterior = self.dir / "labflow.anterior.dump"
        self.info = self.dir / "labflow.info.json"
        self.servidor = self.dir / "servidor.json"
        self.backup = self.dir / "backup"
        self.recuperacao = self.dir / "recuperacao"

    def relogio(self) -> float:
        """Hora do próprio servidor de arquivos (evita diferença de relógio entre os PCs): a data do arquivo que acabo de gravar."""
        p = self.dir / ".relogio"
        try:
            p.write_text(str(time.time()))
            return p.stat().st_mtime
        except OSError:
            return time.time()

    def ler_json(self, caminho: Path) -> dict | None:
        for _ in range(4):
            try:
                return json.loads(caminho.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return None
            except (json.JSONDecodeError, PermissionError, OSError):
                time.sleep(0.3)
        return None

    def escrever_json(self, caminho: Path, dados: dict) -> None:
        for _ in range(5):
            try:
                caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
                return
            except OSError:
                time.sleep(0.3)

    def idade_do_servidor(self) -> float | None:
        try:
            return self.relogio() - self.servidor.stat().st_mtime
        except OSError:
            return None


# ---------------------------------------------------------------- rede ----------------------------------------------
def porta_livre(inicio: int) -> int:
    """Primeira porta livre a partir de `inicio`, SEMPRE em 127.0.0.1 (a Lite não escuta na rede)."""
    for porta in range(inicio, inicio + 50):
        # no Windows o bind em 127.0.0.1 passa mesmo com outro programa escutando em todas as interfaces na mesma porta (ex.: outro app
        # aberto no PC): a conexão iria para o outro. Se algo já responde nessa porta, pula.
        if conecta("127.0.0.1", porta, 0.5):
            continue
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if not EH_WINDOWS:  # como o uvicorn faz; no Windows essa opção deixaria duas escutando na mesma porta
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", porta))
            return porta
        except OSError:
            continue
        finally:
            s.close()
    raise RuntimeError("Nenhuma porta livre perto da 8000.")


def conecta(host: str, porta: int, espera: float = 3.0) -> bool:
    try:
        with socket.create_connection((host, porta), timeout=espera):
            return True
    except OSError:
        return False


def identidade_da_instancia(dono: str) -> str:
    """O que a API desta instância mostra em /saude: um resumo do token do servidor (o "dono" do servidor.json), sem expor o token."""
    return hashlib.sha256(("labflow-instancia:" + dono).encode("utf-8")).hexdigest()[:16]


def instancia_na_porta(porta: int, dono: str | None) -> str:
    """O que há na porta, de forma CONSERVADORA (derrubar um servidor vivo perde dados): "livre" (a porta não abre) ou "outra"
    (/saude responde 200 com um resumo de instância DIFERENTE do esperado: é outra instalação neste PC) ou "viva". Sem resposta,
    lenta, estranha ou de versão antiga sem o campo "instancia" = "viva": a regra do batimento recente continua valendo."""
    if not conecta("127.0.0.1", porta, 1):
        return "livre"
    if not dono:
        return "viva"
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/saude", timeout=3) as r:
            corpo = json.loads(r.read(4096).decode("utf-8"))
            if r.status == 200 and isinstance(corpo, dict) and corpo.get("instancia") and corpo["instancia"] != identidade_da_instancia(dono):
                return "outra"
    except Exception:
        pass
    return "viva"


def api_viva(porta: int) -> bool:
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{porta}/saude", timeout=3).status == 200
    except Exception:
        return False


def major_do_banco(data: Path) -> int | None:
    """Versão principal do PostgreSQL que criou a pasta de dados (arquivo PG_VERSION, ex.: 17). None se não existe/ilegível."""
    try:
        return int((data / "PG_VERSION").read_text(encoding="utf-8").strip().split(".")[0])
    except (OSError, ValueError):
        return None


def major_do_pacote(pg_bin: Path) -> int | None:
    """Versão principal do postgres.exe do pacote (VERSAO.txt ao lado, gravado na montagem; senão `postgres --version`)."""
    texto = ""
    with contextlib.suppress(OSError):
        texto = (pg_bin.parent / "VERSAO.txt").read_text(encoding="utf-8", errors="replace")
    if not texto:
        with contextlib.suppress(Exception):
            texto = subprocess.run([str(pg_bin / ("postgres" + EXE)), "--version"], capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL, creationflags=SEM_JANELA).stdout
    achou = re.search(r"(\d+)(?:\.\d+)?", texto.split(")")[-1] if ")" in texto else texto)
    return int(achou.group(1)) if achou else None


def mensagem_versao_diferente(do_banco: int, do_pacote: int) -> str:
    return (f"Este pacote traz o PostgreSQL {do_pacote}, mas o banco deste PC é do PostgreSQL {do_banco}: use o pacote certo "
            f"(o da mesma versão do PostgreSQL). Nada foi alterado nem apagado.")


def checar_versao_banco(data: Path, pg_bin: Path) -> None:
    """Trava (27/11): banco criado por outra versão principal do PostgreSQL não abre, e o programa NÃO pode recriar a pasta
    de dados por cima (apagaria o banco). Levanta RuntimeError com a mensagem clara antes de ligar qualquer coisa."""
    do_banco, do_pacote = major_do_banco(data), major_do_pacote(pg_bin)
    if do_banco is not None and do_pacote is not None and do_banco != do_pacote:
        raise RuntimeError(mensagem_versao_diferente(do_banco, do_pacote))


# ---------------------------------------------------------------- filhos morrem junto / API órfã -------------------------
_JOB = None  # Job Object do Windows: quando o lite.py morre, o Windows mata tudo o que está nele


def prender_ao_job(proc: subprocess.Popen) -> bool:
    """Windows: coloca o processo num Job Object com KILL_ON_JOB_CLOSE (morre junto com o lite.py, mesmo se ele for morto à força).
    Fora do Windows, ou se falhar, devolve False (o vigia do próprio filho cobre)."""
    global _JOB
    if not EH_WINDOWS:
        return False
    try:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.OpenProcess.restype = wintypes.HANDLE
        if _JOB is None:
            job = k.CreateJobObjectW(None, None)
            if not job:
                return False

            class _Basico(ctypes.Structure):
                _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", wintypes.DWORD), ("c", ctypes.c_size_t),
                            ("d", ctypes.c_size_t), ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD),
                            ("h", wintypes.DWORD)]

            class _Io(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in "abcdef"]

            class _Estendido(ctypes.Structure):
                _fields_ = [("Basic", _Basico), ("Io", _Io), ("m1", ctypes.c_size_t), ("m2", ctypes.c_size_t),
                            ("m3", ctypes.c_size_t), ("m4", ctypes.c_size_t)]

            info = _Estendido()
            info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):  # 9 = ExtendedLimitInformation
                return False
            _JOB = job
        h = k.OpenProcess(0x0100 | 0x0001, False, proc.pid)  # PROCESS_SET_QUOTA | PROCESS_TERMINATE
        if not h:
            return False
        try:
            return bool(k.AssignProcessToJobObject(_JOB, h))
        finally:
            k.CloseHandle(h)
    except Exception:
        return False


# Roda no filho (a API): sai sozinho se o lite.py (pai) sumir, e então executa o uvicorn normalmente.
VIGIA_DO_PAI = """
import os, sys, threading, time, runpy
pai = int(os.environ.get("LABFLOW_PAI_PID") or 0)
def vigiar():
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x100000, False, pai)  # SYNCHRONIZE
        if not h:
            os._exit(0)
        k.WaitForSingleObject(ctypes.c_void_p(h), 0xFFFFFFFF)
        os._exit(0)
    while os.getppid() == pai:
        time.sleep(2)
    os._exit(0)
if pai:
    threading.Thread(target=vigiar, daemon=True).start()
sys.argv = ["uvicorn"] + sys.argv[1:]
runpy.run_module("uvicorn", run_name="__main__")
"""


def _sistema32(nome: str) -> str:
    """Programa do Windows pelo caminho completo (nunca pelo PATH)."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", nome)


def pid_que_escuta(porta: int) -> int | None:
    """PID do processo que escuta EXATAMENTE em 127.0.0.1:porta (netstat/ss); escuta em todas as interfaces não conta."""
    exato = f"127.0.0.1:{porta}"
    try:
        if EH_WINDOWS:
            saida = subprocess.run([_sistema32("netstat.exe"), "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=15,
                                   stdin=subprocess.DEVNULL, creationflags=SEM_JANELA).stdout
        else:
            ss = next((c for c in ("/usr/bin/ss", "/bin/ss") if os.path.exists(c)), None)
            if ss is None:
                return None
            saida = subprocess.run([ss, "-ltnp"], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL).stdout
    except Exception:
        return None
    for linha in saida.splitlines():
        partes = linha.split()
        if EH_WINDOWS and len(partes) >= 5 and partes[3].upper() == "LISTENING" and partes[1] == exato:
            with contextlib.suppress(ValueError):
                return int(partes[4])
        if not EH_WINDOWS and len(partes) >= 4 and partes[3] == exato and "pid=" in linha:
            with contextlib.suppress(ValueError, IndexError):
                return int(linha.split("pid=")[1].split(",")[0].rstrip(")"))
    return None


def info_do_processo(pid: int) -> tuple[str, int] | None:
    """(linha de comando, PID do pai) do processo vivo; None se não der para saber."""
    try:
        if EH_WINDOWS:
            ps = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
            cmd = (f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={int(pid)}'; "
                   "if ($p) { ConvertTo-Json @{c=[string]$p.CommandLine; pai=[int]$p.ParentProcessId} -Compress }")
            saida = subprocess.run([ps, "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True, timeout=30,
                                   stdin=subprocess.DEVNULL, creationflags=SEM_JANELA).stdout.strip()
            dados = json.loads(saida)
            return str(dados["c"]), int(dados["pai"])
        linha = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        pai = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        return linha, pai
    except Exception:
        return None


def pai_morto(pai: int, inicio_do_filho: float | None) -> bool:
    """O processo pai não existe mais (ou o PID dele foi reaproveitado por um processo mais novo que o filho)?"""
    if imagem_do_processo(pai) is None:
        return True
    inicio = inicio_do_processo(pai)
    return inicio is not None and inicio_do_filho is not None and inicio > inicio_do_filho + 1


def terminar_processo_conferido(pid: int, local: Path, inicio_esperado: float | None) -> bool:
    """Encerra o processo SÓ depois de conferir, no MESMO handle que vai encerrar, que ele é python de dentro de `local` e que
    começou na hora esperada (PID reaproveitado entre o netstat e o kill não é morto). Devolve True se encerrou."""
    if inicio_esperado is None:
        return False
    if not EH_WINDOWS:
        imagem, inicio = imagem_do_processo(pid), inicio_do_processo(pid)
        if imagem is None or inicio is None or abs(inicio - inicio_esperado) > 1 or not _dentro(imagem, local):
            return False
        if not imagem.stem.lower().startswith("python"):
            return False
        os.kill(pid, signal.SIGTERM)
        return True
    import ctypes
    from ctypes import wintypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000 | 0x0001, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE
    if not h:
        return False
    try:
        buf = ctypes.create_unicode_buffer(1024)
        tam = wintypes.DWORD(1024)
        if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(tam)):
            return False
        imagem = Path(buf.value)
        criado, saiu, nucleo, usuario = (wintypes.FILETIME() for _ in range(4))
        if not k.GetProcessTimes(h, ctypes.byref(criado), ctypes.byref(saiu), ctypes.byref(nucleo), ctypes.byref(usuario)):
            return False
        inicio = ((criado.dwHighDateTime << 32) | criado.dwLowDateTime) / 10_000_000 - 11644473600
        if abs(inicio - inicio_esperado) > 1 or not imagem.stem.lower().startswith("python") or not _dentro(imagem, local):
            return False
        return bool(k.TerminateProcess(h, 1))
    finally:
        k.CloseHandle(h)


def encerrar_api_orfa(local: Path, inicio: int) -> list[int]:
    """Uma API ÓRFÃ desta instalação ficou escutando perto da porta da Lite: encerra. Só mata se TUDO bater: escuta exatamente em
    127.0.0.1, é python de dentro de `local`, a linha de comando é da API (labflow_api.main:app) e o pai dela está morto.
    Qualquer outra coisa (inclusive a API de uma Lite viva) não é tocada: a porta é devolvida só para avisar."""
    de_outros: list[int] = []
    for porta in range(inicio, inicio + 10):
        if not conecta("127.0.0.1", porta, 0.5):
            continue
        pid = pid_que_escuta(porta)
        if not pid:
            continue
        inicio_do_pid = inicio_do_processo(pid)
        imagem = imagem_do_processo(pid)
        info = info_do_processo(pid)
        nosso = (
            imagem is not None and imagem.stem.lower().startswith("python") and _dentro(imagem, local)
            and info is not None and "labflow_api.main:app" in info[0] and pai_morto(info[1], inicio_do_pid)
        )
        if not nosso:
            de_outros.append(porta)
            continue
        log(f"Sobrou um app (API) órfão de uma abertura anterior na porta {porta} (PID {pid}). Encerrando antes de abrir...")
        with contextlib.suppress(Exception):
            terminar_processo_conferido(pid, local, inicio_do_pid)
        for _ in range(20):
            if not conecta("127.0.0.1", porta, 0.3):
                break
            time.sleep(0.25)
    return de_outros


# ---------------------------------------------------------------- PostgreSQL esquecido de outra abertura --------------
def imagem_do_processo(pid: int) -> Path | None:
    """Caminho do .exe do processo vivo com esse PID; None se não existe (ou não dá para ler)."""
    if pid <= 0:
        return None
    if EH_WINDOWS:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            tam = wintypes.DWORD(1024)
            if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(tam)):
                return None
            return Path(buf.value)
        finally:
            k.CloseHandle(h)
    with contextlib.suppress(OSError):
        return Path(os.readlink(f"/proc/{pid}/exe"))
    return None


def inicio_do_processo(pid: int) -> float | None:
    """Hora (epoch, s) em que o processo vivo começou; None se não dá para saber."""
    if EH_WINDOWS:
        import ctypes
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = wintypes.HANDLE
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return None
        try:
            criado, saiu, nucleo, usuario = (wintypes.FILETIME() for _ in range(4))
            if not k.GetProcessTimes(h, ctypes.byref(criado), ctypes.byref(saiu), ctypes.byref(nucleo), ctypes.byref(usuario)):
                return None
            cem_ns = (criado.dwHighDateTime << 32) | criado.dwLowDateTime
            return cem_ns / 10_000_000 - 11644473600  # 1601 -> 1970
        finally:
            k.CloseHandle(h)
    with contextlib.suppress(OSError, ValueError, IndexError):
        ticks = int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
        boot = next(int(l.split()[1]) for l in Path("/proc/stat").read_text().splitlines() if l.startswith("btime"))
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    return None


def _dentro(filho: Path, pai: Path) -> bool:
    try:
        filho.resolve().relative_to(pai.resolve())
        return True
    except (ValueError, OSError):
        return False


def _pid_do_arquivo(data: Path) -> tuple[int, list[str]] | None:
    try:
        linhas = (data / "postmaster.pid").read_text(encoding="utf-8", errors="replace").splitlines()
        return int(linhas[0].strip()), linhas
    except (OSError, ValueError, IndexError):
        return None


def postgres_vivo_do_data(data: Path) -> tuple[int, Path] | None:
    """(PID, caminho do postgres) só se TUDO bater: o postmaster.pid tem a pasta data (linha 2, igual à nossa) e a hora de início
    (linha 3); o processo vivo com esse PID é um postgres cujo .exe está DENTRO da pasta da Lite (data.parent); e ele começou na
    hora gravada (folga de poucos segundos). Qualquer dúvida: None, e nada é parado (o arquivo é só texto, não prova nada)."""
    lido = _pid_do_arquivo(data)
    if lido is None:
        return None
    pid, linhas = lido
    if len(linhas) < 3 or not linhas[1].strip():
        return None
    try:
        if os.path.normcase(os.path.realpath(linhas[1].strip())) != os.path.normcase(os.path.realpath(str(data))):
            return None
        gravado = float(linhas[2].strip())
    except (OSError, ValueError):
        return None
    imagem = imagem_do_processo(pid)
    if imagem is None or imagem.stem.lower() != "postgres" or not _dentro(imagem, data.parent):
        return None
    inicio = inicio_do_processo(pid)
    if inicio is None or abs(inicio - gravado) > 5:
        return None
    return pid, imagem


def postgres_vivo_duvidoso(data: Path) -> bool:
    """Há um postgres vivo no PID do postmaster.pid, mas sem prova de que é desta Lite (então não paramos)?"""
    lido = _pid_do_arquivo(data)
    if lido is None or postgres_vivo_do_data(data) is not None:
        return False
    imagem = imagem_do_processo(lido[0])
    return imagem is not None and imagem.stem.lower() == "postgres"


def _esperar_sair(data: Path, segundos: float) -> bool:
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        if postgres_vivo_do_data(data) is None:
            return True
        time.sleep(0.5)
    return postgres_vivo_do_data(data) is None


def parar_postgres_esquecido(data: Path, pg_ctl_padrao: str, espera: int = 20) -> bool:
    """Se sobrou um PostgreSQL vivo de uma abertura anterior usando esta pasta data, para com pg_ctl (primeiro -m fast, e -m immediate
    só se o fast não resolver em `espera` s). Usa o pg_ctl da mesma pasta do processo que está rodando (os mesmos binários).
    Devolve True se não resta nenhum vivo."""
    vivo = postgres_vivo_do_data(data)
    if vivo is None:
        return True
    pid, imagem = vivo
    pg_ctl = imagem.with_name("pg_ctl" + EXE)
    exe = str(pg_ctl) if pg_ctl.is_file() and _dentro(pg_ctl, data.parent) else pg_ctl_padrao  # nunca um pg_ctl de fora da pasta da Lite
    log(f"Sobrou um PostgreSQL de uma abertura anterior (PID {pid}, {imagem.parent}). Parando antes de abrir...")
    for modo in ("fast", "immediate"):
        with contextlib.suppress(Exception):
            subprocess.run([exe, "-D", str(data), "-m", modo, "-w", "-t", str(espera), "stop"], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=espera + 15, creationflags=SEM_JANELA)
        if _esperar_sair(data, 3):
            log(f"PostgreSQL antigo parado (-m {modo}).")
            return True
        log(f"O PostgreSQL antigo não saiu com -m {modo}.")
    return False


# ---------------------------------------------------------------- PostgreSQL local -----------------------------------
class Postgres:
    def __init__(self, local: Path) -> None:
        pasta = os.environ.get("LABFLOW_PG_BIN") or str(INST / "postgres" / "bin")
        self.bin = Path(pasta)
        self.data = local / "data"
        self.local = local
        self.porta = 0
        self.senha_super = ""
        self.senha_web = ""

    def exe(self, nome: str) -> str:
        return str(self.bin / (nome + EXE))

    def env(self) -> dict:
        e = dict(os.environ)
        e.update(PGPASSWORD=self.senha_super, PGHOST="127.0.0.1", PGPORT=str(self.porta), PGUSER=SUPER, PGCLIENTENCODING="UTF8")
        return e

    def run(self, nome: str, *args: str, check: bool = True, banco: str | None = None) -> subprocess.CompletedProcess:
        cmd = [self.exe(nome), *args]
        r = subprocess.run(cmd, env=self.env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, creationflags=SEM_JANELA)
        if check and r.returncode != 0:
            raise RuntimeError(f"{nome} falhou: {(r.stderr or r.stdout).strip()[-800:]}")
        return r

    def sql(self, texto: str, banco: str = BANCO) -> str:
        return self.run("psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", banco, "-c", texto).stdout.strip()

    def arquivo(self, caminho: Path, banco: str = BANCO) -> None:
        self.run("psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", banco, "-f", str(caminho))

    def iniciado(self) -> bool:
        return self.run("pg_ctl", "-D", str(self.data), "status", check=False).returncode == 0

    def iniciar(self) -> None:
        conf = self.data / "lite.conf"
        linhas = [
            f"port = {self.porta}",
            "listen_addresses = '127.0.0.1'",
            "timezone = 'America/Sao_Paulo'",
            "max_connections = 60",
            "shared_buffers = 128MB",
            "log_min_messages = warning",
        ]
        if not EH_WINDOWS:
            linhas.append(f"unix_socket_directories = '{self.local}'")
        conf.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        principal = self.data / "postgresql.conf"
        if "lite.conf" not in principal.read_text(encoding="utf-8", errors="replace"):
            with open(principal, "a", encoding="utf-8") as f:
                f.write("\ninclude_if_exists = 'lite.conf'\n")
        # sem capturar a saída: no Windows o PostgreSQL herda o "cano" e o Python esperaria para sempre (a saída vai pro log)
        r = subprocess.run(
            [self.exe("pg_ctl"), "-D", str(self.data), "-l", str(self.local / "postgres.log"), "-w", "-t", "90", "start"],
            env=self.env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000 if EH_WINDOWS else 0,  # CREATE_NO_WINDOW: o PostgreSQL não recebe o "fechar" da janela
        )
        if r.returncode != 0:
            raise RuntimeError(f"O PostgreSQL não ligou (código {r.returncode}). Veja postgres.log em {self.local}")

    def liberar_data(self) -> None:
        """Antes de ligar: um PostgreSQL esquecido de outra abertura (postmaster.pid com processo vivo) é parado de forma limpa."""
        if postgres_vivo_duvidoso(self.data):
            raise RuntimeError("O banco do LabFlow neste PC está ocupado por um programa que não foi possível confirmar como sendo do LabFlow, "
                               "então ele não foi parado. Reinicie o computador e abra o LabFlow de novo. Se continuar, chame o suporte.")
        if not parar_postgres_esquecido(self.data, self.exe("pg_ctl")):
            raise RuntimeError("Sobrou um PostgreSQL de uma abertura anterior e ele não quis parar. Reinicie o computador e abra o LabFlow de novo.")

    def parar(self) -> bool:
        """Para o PostgreSQL e ESPERA ele sair de verdade (fast; se não sair, immediate). True se não sobrou processo."""
        with contextlib.suppress(Exception):
            self.run("pg_ctl", "-D", str(self.data), "-m", "fast", "-w", "-t", "60", "stop", check=False)
        if _esperar_sair(self.data, 5):
            return True
        log("O PostgreSQL não saiu com o encerramento normal; forçando um encerramento imediato.")
        return parar_postgres_esquecido(self.data, self.exe("pg_ctl"), espera=20)

    def criar_cluster(self) -> None:
        if self.data.exists():
            shutil.rmtree(self.data, ignore_errors=True)
        pw = self.local / "pw.tmp"
        pw.write_text(self.senha_super, encoding="utf-8")
        base = [self.exe("initdb"), "-D", str(self.data), "-U", SUPER, "-E", "UTF8", "-A", "scram-sha-256", f"--pwfile={pw}"]
        try:
            for extra in (["--locale=C", "--locale-provider=icu", "--icu-locale=pt-BR"], ["--locale=C"]):
                r = subprocess.run(base + extra, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   stdin=subprocess.DEVNULL, creationflags=SEM_JANELA)
                if r.returncode == 0:
                    return
                shutil.rmtree(self.data, ignore_errors=True)
            raise RuntimeError(f"initdb falhou (código {r.returncode:#x}): {(r.stderr or r.stdout).strip()[-800:]}")
        finally:
            with contextlib.suppress(OSError):
                pw.unlink()

    def preparar_papeis(self) -> None:
        """Papéis que as migrations do bot e do app esperam (como no servidor) e a senha do usuário de rede do app."""
        self.sql(
            """
            DO $$
            BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'labflow_app') THEN CREATE ROLE labflow_app NOLOGIN; END IF;
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'labflow_leitura') THEN CREATE ROLE labflow_leitura NOLOGIN; END IF;
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'labflow_app_web') THEN CREATE ROLE labflow_app_web NOLOGIN; END IF;
            END $$;
            """,
            banco="postgres",
        )

    def fechar_acessos(self) -> None:
        self.sql(f"REVOKE ALL ON DATABASE {BANCO} FROM PUBLIC", banco="postgres")
        self.sql(f"GRANT CONNECT ON DATABASE {BANCO} TO labflow_app_web", banco="postgres")
        self.sql(f"ALTER ROLE labflow_app_web LOGIN PASSWORD '{self.senha_web}'", banco="postgres")

    def url_web(self) -> str:
        return f"postgresql://labflow_app_web:{self.senha_web}@127.0.0.1:{self.porta}/{BANCO}"

    def url_super(self) -> str:
        return f"postgresql://{SUPER}:{self.senha_super}@127.0.0.1:{self.porta}/{BANCO}"

    def dump_valido(self, caminho: Path) -> bool:
        return caminho.exists() and caminho.stat().st_size > 0 and self.run("pg_restore", "-l", str(caminho), check=False).returncode == 0

    # Escritas que não contam para o "mudou?" do salvar: a renovação da sessão (vem de qualquer tela aberta) não é dado do laboratório.
    SQL_CONTADOR = (
        "SELECT coalesce(sum(n_tup_ins + n_tup_upd + n_tup_del), 0)::bigint FROM pg_stat_user_tables "
        "WHERE NOT (schemaname = 'app' AND relname = 'sessoes')"
    )

    def contador_de_escritas(self) -> int:
        return int(self.sql(self.SQL_CONTADOR, banco=BANCO) or 0)


# ---------------------------------------------------------------- o servidor -----------------------------------------
class Servidor:
    def __init__(self, args: argparse.Namespace, dados: Dados, local: Path) -> None:
        self.args = args
        self.dados = dados
        self.local = local
        self.pg = Postgres(local)
        self.token = secrets.token_hex(8)
        self.api: subprocess.Popen | None = None
        self.porta_api = 0
        self.quedas: list[float] = []  # quando a API caiu (monotonic): limite de 3 religações em 10 minutos
        self.encerrando = threading.Lock()
        self.encerrado = False
        self.parar = threading.Event()
        self.ultimo_contador = -1
        self.ultimo_salvo = 0.0
        self.salvando = threading.Lock()
        self.reaproveitou_limpo = False  # abriu o banco local que já estava em dia com o G: e fechado direito
        self.estado = self._ler_estado()
        self.mudou_desde_inicio = False
        self.falha_avisada = False
        self.icone = None

    # --- estado local (senhas e marcadores; fica só no PC do servidor)
    def _ler_estado(self) -> dict:
        try:
            return json.loads((self.local / "estado.json").read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _gravar_estado(self, **novos) -> None:
        self.estado.update(novos)
        (self.local / "estado.json").write_text(json.dumps(self.estado, indent=1), encoding="utf-8")

    # --- escolha do dump no G:
    def dump_do_g(self) -> Path | None:
        for c in (self.dados.dump, self.dados.novo, self.dados.anterior):
            if self.pg.dump_valido(c):
                return c
        return None

    def dump_ilegivel(self) -> str | None:
        """Há cópia na pasta de rede, mas o pg_restore deste pacote não consegue ler (gravada por um PostgreSQL mais novo, ou
        danificada). Devolve a mensagem em português, ou None se não há esse problema."""
        achou = [c for c in (self.dados.dump, self.dados.novo, self.dados.anterior) if c.exists() and c.stat().st_size > 0]
        if not achou or self.dump_do_g() is not None:
            return None
        return (f"A cópia do banco na pasta de rede ({achou[0].name}) não pôde ser lida por este pacote (PostgreSQL "
                f"{major_do_pacote(self.pg.bin) or '?'}). Ela provavelmente foi gravada por um PostgreSQL mais novo: use o pacote "
                f"mais recente do LabFlow. Nada foi alterado nem apagado; se o problema continuar, procure em dados\\backup e chame o suporte.")

    def perguntar_restaurar(self, do_banco: int, do_pacote: int) -> bool:
        return confirmar(
            "LabFlow: banco de outra versão",
            f"O banco guardado neste PC é do PostgreSQL {do_banco}, e este pacote traz o PostgreSQL {do_pacote}.\n\n"
            "Posso restaurar a última cópia gravada na pasta de rede (nenhum dado é apagado: o banco antigo deste PC fica guardado "
            "em uma pasta ao lado).\n\nRestaurar a cópia da pasta de rede agora?",
        )

    def tratar_versao_do_banco(self) -> None:
        """Banco local de outra versão principal do PostgreSQL: nunca liga nem recria por cima. Se o pacote é mais NOVO e há cópia
        legível na pasta de rede, oferece restaurar dela; o banco antigo é só RENOMEADO (data-pgNN-...), nunca apagado."""
        pg = self.pg
        do_banco, do_pacote = major_do_banco(pg.data), major_do_pacote(pg.bin)
        if do_banco is None or do_pacote is None or do_banco == do_pacote:
            return
        if do_pacote < do_banco or self.dump_do_g() is None:
            raise RuntimeError(mensagem_versao_diferente(do_banco, do_pacote))
        if not self.perguntar_restaurar(do_banco, do_pacote):
            raise RuntimeError(mensagem_versao_diferente(do_banco, do_pacote))
        guardado = self.local / f"data-pg{do_banco}-{dt.datetime.now():%Y%m%d-%H%M%S}"
        os.replace(pg.data, guardado)
        log(f"Banco antigo deste PC (PostgreSQL {do_banco}) guardado em {guardado.name}. Restaurando a cópia da pasta de rede...")
        self._gravar_estado(ultimo_gravado_em=None, origem="g")

    def subir_banco(self) -> bool:
        """Liga o PostgreSQL local com os dados certos. Devolve True se o banco acabou de ser criado do zero."""
        pg = self.pg
        pg.liberar_data()  # um PostgreSQL esquecido da abertura anterior (ainda vivo na mesma pasta data) sai antes de qualquer coisa
        self.tratar_versao_do_banco()  # antes de qualquer coisa: versão diferente não liga nem recria por cima
        pg.senha_super = self.estado.get("senha_super") or secrets.token_urlsafe(18)
        pg.senha_web = self.estado.get("senha_web") or secrets.token_urlsafe(18)
        pg.porta = porta_livre(54329)
        info = self.dados.ler_json(self.dados.info)
        tem_local = (pg.data / "PG_VERSION").exists()
        grav = self.estado.get("ultimo_gravado_em")
        fechou_limpo = self.estado.get("limpo", True)
        reaproveitar = tem_local and (
            (info is not None and grav == info.get("gravado_em")) or (info is None and self.estado.get("origem") == "zero")
        )
        if not reaproveitar:  # vai recriar o banco local: antes, confere que a cópia da pasta pode ser lida (senão, nada é mexido)
            problema = self.dump_ilegivel()
            if problema:
                raise RuntimeError(problema)
        self._gravar_estado(senha_super=pg.senha_super, senha_web=pg.senha_web, limpo=False)
        if reaproveitar:
            self.reaproveitou_limpo = bool(fechou_limpo)
            log("Banco deste PC está em dia com o G:. Ligando o PostgreSQL...")
            if not fechou_limpo:
                log("A última sessão não fechou direito: o PostgreSQL local vai se recuperar sozinho (nada se perde).")
            pg.iniciar()
            return False
        if tem_local and not fechou_limpo:
            self._guardar_local_antigo()
        log("Preparando o banco neste PC (primeira vez ou troca de servidor)...")
        pg.criar_cluster()
        pg.iniciar()
        pg.preparar_papeis()
        pg.sql(f"CREATE DATABASE {BANCO}", banco="postgres")
        dump = self.dump_do_g()
        if dump is not None:
            log(f"Restaurando os dados do G: ({dump.name})...")
            self.restaurar_dump(dump)
            # Se o dump restaurado é o do registro atual do G:, o banco local já está em dia com ele: marca, para que uma queda antes
            # da 1ª cópia (que roda em segundo plano) não faça a próxima abertura descartar os lançamentos feitos neste intervalo.
            # Dump de backup (novo/anterior) não bate com o registro: não marca.
            if info is not None and dump == self.dados.dump and info.get("gravado_em"):
                self._gravar_estado(origem="g", ultimo_gravado_em=info["gravado_em"])
            else:
                self._gravar_estado(origem="g")
            return False
        if info is not None:
            raise RuntimeError("Existe um registro de dados no G: mas nenhuma cópia válida. Procure em dados\\backup e chame o suporte.")
        self._gravar_estado(origem="zero", ultimo_gravado_em=None)
        return True

    def restaurar_dump(self, dump: Path) -> None:
        """Rápido: copia a cópia do G: para o disco deste PC, restaura em paralelo (-j 4, só vale no formato custom 'PGDMP') e
        roda ANALYZE (o banco restaurado vem sem estatísticas). Qualquer erro no caminho rápido: volta ao jeito antigo (direto do G:)."""
        pg = self.pg
        copia = self.local / "restaurar.dump"
        try:
            shutil.copyfile(dump, copia)
            with open(copia, "rb") as f:
                custom = f.read(5) == b"PGDMP"
            paralelo = ["-j", "4"] if custom else []
            pg.run("pg_restore", "-d", BANCO, "--clean", "--if-exists", *paralelo, str(copia))
        except Exception as erro:
            log(f"Restauração rápida não deu certo ({erro}); refazendo pelo caminho antigo.")
            pg.run("pg_restore", "-d", BANCO, "--clean", "--if-exists", str(dump))
        finally:
            with contextlib.suppress(OSError):
                copia.unlink()
        try:
            pg.sql("ANALYZE")
        except Exception as erro:  # só desempenho: nunca impede de abrir
            log(f"(ANALYZE não rodou: {erro})")

    def _guardar_local_antigo(self) -> None:
        """Outra sessão gravou no G: depois deste PC cair: guarda o que sobrou aqui, só por segurança."""
        try:
            self.pg.porta = porta_livre(54329)
            self.pg.iniciar()
            self.dados.recuperacao.mkdir(parents=True, exist_ok=True)
            destino = self.dados.recuperacao / f"local-{socket.gethostname()}-{dt.datetime.now():%Y%m%d-%H%M%S}.dump"
            self.pg.run("pg_dump", "-Fc", "-f", str(destino), "-d", BANCO)
            log(f"Guardei uma cópia do banco antigo deste PC em {destino.name}.")
        except Exception as erro:  # nunca impede de abrir
            log(f"Não consegui guardar o banco antigo deste PC ({erro}).")
        finally:
            self.pg.parar()

    # --- migrations
    def aplicar_migracoes(self, do_zero: bool) -> None:
        pg = self.pg
        pg.sql("CREATE TABLE IF NOT EXISTS public.lite_migracoes (arquivo text PRIMARY KEY, aplicada_em timestamptz NOT NULL DEFAULT now())")
        feitas = set(pg.sql("SELECT arquivo FROM public.lite_migracoes").splitlines())
        pasta = INST / "migrations"
        pendentes = [f for f in sorted(pasta.glob("[0-9][0-9][0-9]_*.sql")) if not f.name.endswith("_desfazer.sql") and f.name not in feitas]
        if not pendentes:
            return
        if not do_zero:
            log(f"Atualização do programa: {len(pendentes)} mudança(s) no banco. Fazendo uma cópia de segurança antes...")
            self.dados.backup.mkdir(parents=True, exist_ok=True)
            seguro = self.dados.backup / f"antes-de-atualizar-{dt.datetime.now():%Y%m%d-%H%M%S}.dump"
            pg.run("pg_dump", "-Fc", "-f", str(seguro), "-d", BANCO)
        for f in pendentes:
            pg.arquivo(f)
            pg.sql(f"INSERT INTO public.lite_migracoes (arquivo) VALUES ('{f.name}')")
        log(f"Banco atualizado ({len(pendentes)} migration(s)).")

    # --- registro inicial (sem senha, sem Admin)
    def garantir_registro_inicial(self) -> None:
        """Banco novo: deixa pronto o registro que a primeira pessoa vai assumir ao digitar o nome (a API troca o nome dele, mesmo
        id). Banco que já tem esse registro (instalação antiga, com o Admin e as pessoas) não muda nada. Não há senha."""
        if str(INST / "app") not in sys.path:
            sys.path.insert(0, str(INST / "app"))
        import psycopg

        with psycopg.connect(self.pg.url_super()) as con:
            if con.execute("SELECT 1 FROM usuarios WHERE cargo = 'Admin' LIMIT 1").fetchone():
                return
            uid = con.execute(
                "INSERT INTO usuarios (telefone, nome, cargo) VALUES (%s, 'Administrador', 'Admin') RETURNING id",
                (REGISTRO_INICIAL_TELEFONE,),
            ).fetchone()[0]
            con.execute("INSERT INTO app.credenciais (usuario_id, usuario, trocar_senha) VALUES (%s, 'admin', false)", (uid,))
            con.commit()
        log("Banco novo: na primeira abertura, quem digitar o nome vira a primeira pessoa do LabFlow.")

    # --- marca da instalação (dados\marca: nome, logo e cores; fica no G:, então passa intacta pelas atualizações)
    def preparar_marca(self) -> Path:
        origem = self.dados.dir / "marca"
        destino = self.local / "marca"
        if not origem.exists():
            with contextlib.suppress(OSError):
                origem.mkdir(parents=True)
                (origem / "LEIA-ME.txt").write_text(m(LEIA_ME_MARCA), encoding="utf-8-sig")
        gerou_icone = gerar_icone_da_logo(origem) if origem.exists() else False
        shutil.rmtree(destino, ignore_errors=True)
        destino.mkdir(parents=True, exist_ok=True)
        achados = []
        for nome in ("marca.json", "logo.png", "logo-branco.svg", "logo-branco.png", "estilo.css", "nome-exportacao.txt", "nome-janela.txt", *(ICONES_DA_LOGO if gerou_icone else (("icone.ico",) if icone_do_usuario(origem) else ()))):
            with contextlib.suppress(OSError):
                if (origem / nome).is_file() and not (nome.endswith(".txt") and (origem / nome).stat().st_size > 4096):
                    shutil.copyfile(origem / nome, destino / nome)
                    achados.append(nome)
        if achados:
            log(f"Marca da instalação: {', '.join(achados)}.")
        definir_nome(self.dados.dir / "marca")
        atualizar_atalho(INST, self.dados.dir.parent, self.local)  # nome-atalho.txt / icone.ico mudaram? refaz o atalho
        return destino

    # --- API
    def subir_api(self, porta: int | None = None) -> None:
        if porta and not conecta("127.0.0.1", porta, 0.5):
            self.porta_api = porta  # religando: mantém o endereço que já está aberto no navegador
        else:
            outras = encerrar_api_orfa(self.local, self.args.porta)
            if self.args.porta in outras:
                log(f"A porta {self.args.porta} está ocupada por outro programa (não é do LabFlow); o LabFlow vai usar outra porta.")
                avisar("LabFlow", f"A porta {self.args.porta} está ocupada por outro programa. O LabFlow vai usar outra porta, sem problema.")
            self.porta_api = porta_livre(self.args.porta)
        env = dict(os.environ)
        env.update(
            LABFLOW_DB_URL=self.pg.url_web(),
            LABFLOW_WEB_DIR=str(INST / "web"),
            LABFLOW_MARCA_DIR=str(self.preparar_marca()),
            LABFLOW_MODELOS_DIR=str(self.dados.dir / "modelos"),  # PDFs dos laudos que vêm no pacote (só entram os que faltam)
            LABFLOW_NOME_PRODUTO=NOME,  # o nome que o usuário lê (textos e metadados gerados pela API)
            LABFLOW_COOKIE_SEGURO="0",  # a rede interna é HTTP (decisão da Lite)
            LABFLOW_DEMONSTRACAO="0",
            LABFLOW_LITE="1",  # sem bot: o telefone em Nova pessoa é opcional (01/11)
            LABFLOW_BIND_HOST=ENDERECO_LOCAL,  # a API recusa subir no modo Lite se não for loopback; confere Host e Origin
            PYTHONPATH=str(INST / "app"),
            PYTHONUNBUFFERED="1",
            PYTHONUTF8="1",
            TZ="America/Sao_Paulo",
            LABFLOW_PAI_PID=str(os.getpid()),  # a API vigia o lite.py e sai junto se ele sumir
            LABFLOW_INSTANCIA=identidade_da_instancia(self.token),  # /saude mostra, para confirmar que a porta é desta instalação
        )
        girar_log(self.local / "api.log")  # a API (filho) é quem escreve; gira aqui, antes de abrir (religar também passa por aqui)
        saida = open(self.local / "api.log", "a", encoding="utf-8")
        flags = 0x08000000 if EH_WINDOWS else 0  # CREATE_NO_WINDOW
        self.api = subprocess.Popen(
            [sys.executable, "-c", VIGIA_DO_PAI, "labflow_api.main:app", "--host", ENDERECO_LOCAL, "--port", str(self.porta_api), "--no-proxy-headers", "--no-server-header", "--no-access-log"],
            cwd=str(INST / "app"),
            env=env,
            stdout=saida,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        prender_ao_job(self.api)
        for _ in range(60):
            if self.api.poll() is not None:
                raise RuntimeError("O app não subiu. Veja o arquivo api.log em " + str(self.local))
            if api_viva(self.porta_api) and self.api.poll() is None:  # quem responde precisa ser o processo que esta Lite abriu
                return
            time.sleep(1)
        raise RuntimeError("O app demorou demais para subir.")

    # --- aviso "servidor" no G:
    def conteudo_servidor(self) -> dict:
        return {
            "dono": self.token,
            "pc": socket.gethostname(),
            "porta": self.porta_api,
            "usuario_windows": getpass.getuser(),
            "inicio": dt.datetime.now().isoformat(timespec="seconds"),
            "versao": PROGRAMA_VERSAO,
        }

    def batimento(self) -> None:
        while not self.parar.wait(BATIMENTO_S):
            atual = self.dados.ler_json(self.dados.servidor)
            if atual is not None and atual.get("dono") != self.token:
                log("Outro PC assumiu o servidor. Encerrando este.")
                avisar("LabFlow", "Outro PC assumiu o LabFlow. Este PC deixou de ser o servidor; abra o LabFlow de novo para entrar.")
                self.parar.set()
                return
            self.dados.escrever_json(self.dados.servidor, self.conteudo_servidor())

    # --- cópia no G:
    def salvar(self, forcar: bool = False) -> bool:
        with self.salvando:
            try:
                contador = self.pg.contador_de_escritas()
                agora = time.time()
                mudou = contador != self.ultimo_contador
                if not forcar and not mudou and agora - self.ultimo_salvo < SALVAR_FORCADO_S:
                    return True
                tmp = self.local / "saida.dump"
                self.pg.run("pg_dump", "-Fc", "-f", str(tmp), "-d", BANCO)
                shutil.copyfile(tmp, self.dados.novo)
                if self.dados.dump.exists():
                    os.replace(self.dados.dump, self.dados.anterior)
                os.replace(self.dados.novo, self.dados.dump)
                gravado_em = dt.datetime.now().isoformat(timespec="seconds") + f"-{secrets.token_hex(3)}"
                self.dados.escrever_json(
                    self.dados.info, {"gravado_em": gravado_em, "por": socket.gethostname(), "versao": PROGRAMA_VERSAO}
                )
                self._gravar_estado(ultimo_gravado_em=gravado_em, contador_salvo=contador)
                self.ultimo_contador = contador
                self.ultimo_salvo = agora
                self.backup_do_dia()
                self.falha_avisada = False
                return True
            except Exception as erro:
                log(f"ATENÇÃO: não consegui gravar no G: ({erro}). Tento de novo em instantes; o app continua funcionando.")
                if not self.falha_avisada:  # uma janelinha por sequência de falhas, não a cada minuto
                    self.falha_avisada = True
                    avisar("LabFlow: não consegui gravar no G:", f"{erro}\n\nO LabFlow continua funcionando e tenta de novo a cada minuto. "
                           "Confira o acesso à pasta de rede.", erro=True)
                return False

    def backup_do_dia(self) -> None:
        self.dados.backup.mkdir(parents=True, exist_ok=True)
        hoje = self.dados.backup / f"{PREFIXO_DADOS}-{dt.date.today():%Y-%m-%d}.dump"
        if not hoje.exists():
            shutil.copyfile(self.dados.dump, hoje)
        unicos = {os.path.normcase(str(c.resolve())).casefold(): c for c in [*self.dados.backup.glob("labflow-*.dump"), *self.dados.backup.glob(f"{PREFIXO_DADOS}-*.dump")]}
        antigos = sorted(unicos.values(), key=lambda c: ((re.search(r"\d{4}-\d{2}-\d{2}", c.name) or re.search(".*", c.name)).group(), c.name))
        for velho in antigos[:-MANTER_BACKUPS]:
            with contextlib.suppress(OSError):
                velho.unlink()

    def ja_salvo_ao_abrir(self) -> bool:
        """Banco local reaproveitado, fechado direito, e as escritas contadas são as mesmas do último salvamento: o G: já tem
        tudo (migrations e registro inicial entram na conta). Na dúvida (sem número guardado, erro), devolve False e salva."""
        if not self.reaproveitou_limpo:
            return False
        try:
            guardado = self.estado.get("contador_salvo")
            return guardado is not None and int(guardado) == self.pg.contador_de_escritas()
        except Exception:
            return False

    def salvar_ao_abrir_e_laco(self) -> None:
        try:
            if self.ja_salvo_ao_abrir():
                self.ultimo_contador = int(self.estado["contador_salvo"])
                self.ultimo_salvo = time.time()
                log("Nada mudou desde a última cópia no G:; a cópia de abertura foi dispensada.")
            else:
                self.salvar(forcar=True)  # (já trata os próprios erros)
        except Exception as erro:
            log(f"ATENÇÃO: erro na cópia de abertura ({erro}).")
        self.laco_de_salvar()

    def laco_de_salvar(self) -> None:
        while not self.parar.wait(SALVAR_S):
            self.salvar()

    # --- encerrar
    def copia_conferida(self) -> bool:
        """A cópia que acabou de ir para a pasta de rede existe, o pg_restore consegue lê-la e o registro dela é o desta saída."""
        info = self.dados.ler_json(self.dados.info) or {}
        gravado = self.estado.get("ultimo_gravado_em")
        return bool(gravado) and info.get("gravado_em") == gravado and self.pg.dump_valido(self.dados.dump)

    def encerrar(self) -> None:
        """Grava a cópia do banco na pasta de rede, CONFERE que ela vale e só então libera o outro PC (apaga o aviso de servidor).
        Se a cópia não foi conferida, o aviso fica: ninguém abre em outro PC e perde o trabalho deste (ver o aviso na tela)."""
        with self.encerrando:
            if self.encerrado:
                return
            self.encerrado = True
        self.parar.set()
        log("Encerrando: gravando tudo no G:...")
        salvou = False
        try:
            if self.api and self.api.poll() is None:
                with contextlib.suppress(Exception):
                    self.api.terminate()
                    self.api.wait(timeout=15)
            salvou = self.salvar(forcar=True) if self.pg.iniciado() else False
            salvou = salvou and self.copia_conferida()
        except Exception as erro:  # o que falhar aqui não pode deixar o app e o banco vivos
            log(f"ATENÇÃO: erro ao gravar na saída ({erro}).")
        finally:
            if self.api and self.api.poll() is None:
                with contextlib.suppress(Exception):
                    self.api.kill()
            if not self.pg.parar():  # só dá o encerramento por terminado com o postgres realmente fora
                log("ATENÇÃO: o PostgreSQL não saiu ao encerrar; a próxima abertura vai pará-lo antes de ligar.")
        if salvou:
            atual = self.dados.ler_json(self.dados.servidor)
            if atual is not None and atual.get("dono") == self.token:
                with contextlib.suppress(OSError):
                    self.dados.servidor.unlink()
        self._gravar_estado(limpo=bool(salvou))
        if salvou:
            log("Tudo gravado e conferido. Pode fechar; outro PC já pode abrir.")
        else:
            log("ATENÇÃO: a cópia na pasta de rede não foi conferida; o banco deste PC foi mantido e o LabFlow continua marcado "
                "como aberto aqui. Não abra em outro PC: confira o acesso à pasta de rede e abra o LabFlow neste PC de novo.")
            avisar("LabFlow: a cópia não foi conferida",
                   "Os dados deste PC NÃO foram copiados com segurança para a pasta de rede. Não abra o LabFlow em outro PC. "
                   "Confira o acesso à pasta de rede e abra o LabFlow neste PC de novo.", erro=True)

    # --- ciclo completo
    def rodar(self) -> int:
        dados = self.dados
        # reserva o papel de servidor
        try:
            fd = os.open(dados.servidor, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            idade = dados.idade_do_servidor()
            anterior = dados.ler_json(dados.servidor) or {}
            meu_e_morto = not anterior.get("iniciando") and anterior.get("pc") == socket.gethostname() and instancia_na_porta(int(anterior.get("porta") or 0) or 1, anterior.get("dono")) in ("livre", "outra")
            if idade is not None and idade < VENCE_S and not meu_e_morto:
                return -1  # já existe servidor vivo: o chamador vira cliente
            log("O servidor anterior não respondeu mais (caiu ou foi desligado). Este PC assume.")
        dados.escrever_json(dados.servidor, {"dono": self.token, "pc": socket.gethostname(), "iniciando": True})
        time.sleep(2)
        atual = dados.ler_json(dados.servidor)
        if atual is None or atual.get("dono") != self.token:
            return -1
        try:
            (self.local / "parar.txt").unlink(missing_ok=True)  # pedido de Encerrar velho, de antes desta abertura
            do_zero = self.subir_banco()
            self.aplicar_migracoes(do_zero)
            self.pg.preparar_papeis()
            self.pg.fechar_acessos()
            self.garantir_registro_inicial()
            self.subir_api()
        except Exception as erro:
            log(f"NÃO FOI POSSÍVEL ABRIR: {erro}")
            avisar("LabFlow: não foi possível abrir", f"{erro}\n\nDetalhes em {self.local / 'lite.log'}", erro=True, esperar=True)
            self.parar.set()
            with contextlib.suppress(Exception):
                self.pg.parar()
            with contextlib.suppress(OSError):
                dados.servidor.unlink()
            return 1
        dados.escrever_json(dados.servidor, self.conteudo_servidor())
        threading.Thread(target=self.batimento, daemon=True).start()
        threading.Thread(target=self.salvar_ao_abrir_e_laco, daemon=True).start()  # a janela abre já; a 1ª cópia vai ao G: em segundo plano
        endereco = f"http://127.0.0.1:{self.porta_api}/app/"
        log("")
        log("=" * 60)
        log("LabFlow no ar neste PC (SERVIDOR).")
        log(f"  Aqui:  {endereco}")
        log("  Só este PC usa o LabFlow agora (ele não aceita conexões da rede). Para usar em outro PC, encerre aqui antes.")
        if OCULTO:
            log("  Rodando oculto: o ícone do LabFlow fica perto do relógio (Abrir, Endereço, Encerrar).")
        else:
            log("  Deixe esta janela ABERTA. Para encerrar: tecle ENTER aqui.")
            log("  Da próxima vez neste PC, o LabFlow abre oculto, com o ícone perto do relógio.")
        log("=" * 60)
        marcar_que_abriu()
        if LOCAL is not None and LOCAL.name.casefold() != PASTA_PADRAO.casefold() and not self.args.local:
            limpar_pasta_antiga(LOCAL.parent / PASTA_PADRAO)  # abriu bem: a pasta antiga (se havia) já não faz falta
        if OCULTO:
            self.icone = iniciar_bandeja(self, endereco)
        if not self.args.sem_navegador:
            abrir_janela(endereco)
        self._esperar_fim()
        self.encerrar()
        if self.icone is not None:
            with contextlib.suppress(Exception):
                self.icone.stop()
        return 0

    def _esperar_fim(self) -> None:
        def ler_enter() -> None:
            try:
                while not self.parar.is_set():
                    linha = sys.stdin.readline()
                    if linha == "":
                        return
                    log("Encerrar o LabFlow? Tudo será gravado no G:. Digite S e Enter para confirmar.")
                    if sys.stdin.readline().strip().lower() in ("s", "sim", "y"):
                        self.parar.set()
                        return
            except Exception:
                return

        if sys.stdin is not None and sys.stdin.isatty():
            threading.Thread(target=ler_enter, daemon=True).start()
        sinal = self.local / "parar.txt"
        # (nao apagar o parar.txt aqui: um pedido de Encerrar feito enquanto o app ainda terminava de abrir se perderia)
        while not self.parar.is_set():
            if sinal.exists():
                sinal.unlink(missing_ok=True)
                break
            if self.api is not None and self.api.poll() is not None:
                if not self.religar_api():
                    break
            time.sleep(1)

    def religar_api(self) -> bool:
        """A API caiu sozinha: religa (até 3 vezes em 10 minutos). False = desistiu (o chamador encerra tudo, gravando no G:)."""
        log(f"O app parou sozinho (código de saída {self.api.returncode}). Veja o api.log.")
        agora = time.monotonic()
        self.quedas = [t for t in self.quedas if agora - t < 600]
        if len(self.quedas) >= 3:
            log("O app caiu 3 vezes em 10 minutos: desistindo e encerrando (os dados são gravados no G:).")
            return False
        self.quedas.append(agora)
        log(f"Religando o app (tentativa {len(self.quedas)} de 3)...")
        try:
            self.subir_api(self.porta_api)
            self.dados.escrever_json(self.dados.servidor, self.conteudo_servidor())
            log(f"App religado na porta {self.porta_api}.")
        except Exception as erro:
            log(f"Não consegui religar o app ({erro}).")
        return True


# ---------------------------------------------------------------- modo cliente -------------------------------------
def modo_cliente(dados: Dados, args: argparse.Namespace) -> int:
    """O aviso em dados/servidor.json diz que o LabFlow já está aberto em algum PC. Um PC por vez: o LabFlow só escuta em 127.0.0.1,
    então este PC nunca tenta conectar em outro (e a API recusaria um Host que não fosse localhost/127.0.0.1)."""
    info = dados.ler_json(dados.servidor) or {}
    for _ in range(60):  # o PC que abriu ainda está ligando (alguém abriu segundos antes): espera até 2 minutos
        if not info.get("iniciando"):
            break
        if _ == 0:
            log(f"O LabFlow está sendo aberto no PC {info.get('pc')}. Aguardando...")
        time.sleep(2)
        info = dados.ler_json(dados.servidor) or {}
    porta = int(info.get("porta") or PORTA_PADRAO)
    if info.get("pc") == socket.gethostname() and instancia_na_porta(porta, info.get("dono")) == "viva":  # já aberto NESTE PC (não é outra instalação): só traz a janela
        endereco = f"http://127.0.0.1:{porta}/app/"
        log(f"O LabFlow já está aberto neste PC. Abrindo {endereco}")
        marcar_que_abriu()
        if not args.sem_navegador:
            abrir_janela(endereco)
        return 0
    pc = info.get("pc") or "outro PC"
    log("")
    log(f"O LabFlow está aberto no PC {pc} (desde {info.get('inicio')}): use Encerrar lá (ícone perto do relógio > Encerrar, ou ENTER na")
    log("janela dele) e abra aqui. O LabFlow funciona em um PC por vez e não aceita conexões da rede.")
    log("Se aquele PC caiu ou foi desligado, espere 1 minuto e abra de novo: este PC assume, com os dados gravados.")
    avisar("LabFlow: está aberto em outro PC", f"O LabFlow está aberto no PC {pc}.\n\nUse Encerrar lá (ícone do LabFlow perto do relógio) "
           "e abra aqui. Ele funciona em um PC por vez.\n\nSe aquele PC caiu ou foi desligado, espere 1 minuto e abra de novo: "
           "este PC assume, com os dados gravados.", erro=True, esperar=True)
    return 2


def abrir_janela(endereco: str) -> None:
    """Abre o LabFlow como um programa, em janela normal (1280x800, não maximizada): sem barra de endereço nem abas
    (modo aplicativo do Edge, que vem no Windows 10 e 11; senão o do Chrome). Sem nenhum dos dois, abre no navegador."""
    if EH_WINDOWS:
        pastas = [os.environ.get(v, "") for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        candidatos = [Path(p) / "Microsoft" / "Edge" / "Application" / "msedge.exe" for p in pastas if p]
        candidatos += [Path(p) / "Google" / "Chrome" / "Application" / "chrome.exe" for p in pastas if p]
        for exe in candidatos:
            if exe.is_file():
                with contextlib.suppress(OSError):
                    subprocess.Popen([str(exe), f"--app={endereco}", "--lang=pt-BR", "--window-size=1280,800", "--window-position=80,40", "--new-window"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     creationflags=SEM_JANELA)
                    return
    webbrowser.open(endereco)


def marcar_que_abriu() -> None:
    with contextlib.suppress(OSError):
        if LOCAL is not None:
            (LOCAL / MARCADOR).write_text(dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")


def _recortar_simbolo(imagem):
    """Devolve so o simbolo da logo (sem o nome), sem redesenhar. Acha os "blocos" de tinta (fundo branco ou transparente conta como
    vazio): o simbolo e o bloco que contem o ponto mais alto, mais os pedacos pequenos logo abaixo dele e dentro da sua largura (a
    gota, mesmo solta). O resto (as letras) fica transparente. Devolve a imagem quadrada e centralizada, com margem pequena.
    Qualquer tamanho. Sem tinta, devolve a logo inteira."""
    from PIL import Image, ImageFilter

    largura, altura = imagem.size
    fator = min(1.0, 400 / max(largura, altura))
    w, h = max(1, round(largura * fator)), max(1, round(altura * fator))
    px = imagem.resize((w, h)).load()
    tinta = [[px[x, y][3] > 40 and min(px[x, y][:3]) < 235 for x in range(w)] for y in range(h)]
    visto = [[0] * w for _ in range(h)]
    blocos = []  # (area, x0, y0, x1, y1, pontos)
    for y0 in range(h):
        for x0 in range(w):
            if not tinta[y0][x0] or visto[y0][x0]:
                continue
            pilha, pontos = [(x0, y0)], []
            visto[y0][x0] = 1
            while pilha:
                x, y = pilha.pop()
                pontos.append((x, y))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < w and 0 <= ny < h and tinta[ny][nx] and not visto[ny][nx]:
                            visto[ny][nx] = 1
                            pilha.append((nx, ny))
            xs, ys = [q[0] for q in pontos], [q[1] for q in pontos]
            blocos.append((len(pontos), min(xs), min(ys), max(xs), max(ys), pontos))
    blocos = [b for b in blocos if b[0] >= 4]  # poeira
    if not blocos:
        return imagem
    principal = min(blocos, key=lambda b: (b[2], -b[0]))  # o que tem o ponto mais alto
    area, px0, py0, px1, py1, _ = principal
    escolhidos = [principal]
    for b in blocos:
        if b is principal:
            continue
        if b[0] < area * 0.2 and b[2] <= py1 + (py1 - py0) * 0.06 and b[1] >= px0 and b[3] <= px1:
            escolhidos.append(b)
    x0, y0 = min(b[1] for b in escolhidos), min(b[2] for b in escolhidos)
    x1, y1 = max(b[3] for b in escolhidos) + 1, max(b[4] for b in escolhidos) + 1
    mascara = Image.new("L", (w, h), 0)
    mp = mascara.load()
    for b in escolhidos:
        for x, y in b[5]:
            mp[x, y] = 255
    mascara = mascara.filter(ImageFilter.MaxFilter(5)).resize((largura, altura), Image.BILINEAR)  # folga para a borda suave
    lado = max(x1 - x0, y1 - y0)
    meio = lado / 2 * 1.08
    cx, cy = (x0 + x1) / 2 / fator, (y0 + y1) / 2 / fator
    meio /= fator
    caixa = (round(cx - meio), round(cy - meio))
    tam = round(2 * meio)
    quadro = Image.new("RGBA", (tam, tam), (0, 0, 0, 0))
    quadro.paste(imagem, (-caixa[0], -caixa[1]), mascara)
    return quadro


def _lado_real_do_png_no_ico(ico: Path, aberto) -> int:
    """Quadro de .ico guardado como PNG: o diretório do .ico diz até 256, mas o PNG de dentro pode ser bem maior. Lê só o IHDR
    (largura e altura) de cada quadro PNG, sem decodificar nada. Devolve o maior lado achado (0 se nenhum quadro é PNG)."""
    import struct

    maior = 0
    with open(ico, "rb") as f:
        for e in getattr(getattr(aberto, "ico", None), "entry", []) or []:
            f.seek(getattr(e, "offset", 0))
            cabeca = f.read(24)
            if cabeca[:8] == b"\x89PNG\r\n\x1a\n" and len(cabeca) == 24:
                maior = max(maior, *struct.unpack(">II", cabeca[16:24]))
    return maior


def _maior_quadro_do_ico(ico: Path):
    """O maior quadro do icone.ico da empresa (até 2 MB), em RGBA. Serve para gerar icone.png e icone-180/192/512 sem tocar no .ico."""
    from PIL import Image

    if not ico.is_file() or ico.stat().st_size > 2 * 1024 * 1024:
        raise OSError("sem icone.ico ou grande demais")
    with Image.open(ico) as aberto:
        tamanhos = aberto.info.get("sizes") or {aberto.size}
        maior = max(tamanhos, key=lambda t: t[0] * t[1])
        if max(maior) > 1024 or _lado_real_do_png_no_ico(ico, aberto) > 1024:  # quadro enorme: recusa antes de decodificar (memória)
            raise OSError("quadro do icone.ico grande demais")
        aberto.size = maior
        aberto.load()
        return aberto.convert("RGBA")


def carimbo_do_icone(pasta: Path, do_usuario: bool) -> str | None:
    """Impressão digital do que entra nos icones (logo.png e, se for da empresa, o icone.ico), mais a versão do desenho. None = não
    dá para conferir (sempre gera). O hash vale mais que a data do arquivo, que na pasta de rede muda sem o conteúdo mudar."""
    try:
        partes = ["v1", "u" if do_usuario else "g"]
        for nome in ("logo.png", "icone.ico") if do_usuario else ("logo.png",):
            arq = pasta / nome
            if arq.is_file() and arq.stat().st_size <= 2 * 1024 * 1024:
                partes.append(hashlib.sha256(arq.read_bytes()).hexdigest())
            else:
                partes.append("-" if not arq.is_file() else "grande")
        return "|".join(partes)
    except OSError:
        return None


def _icones_em_dia(pasta: Path, do_usuario: bool, carimbo: str) -> bool:
    try:
        if (pasta / CARIMBO_ICONE).read_text(encoding="ascii").strip() != carimbo:
            return False
    except (OSError, UnicodeDecodeError):
        return False
    return all((pasta / n).is_file() for n in ICONES_DA_LOGO if not (n == "icone.ico" and do_usuario))


def gerar_icone_da_logo(pasta: Path) -> bool:
    """Gera, da `logo.png` da pasta da marca, os icones da janela, da aba e da bandeja: so o SIMBOLO da logo (sem o nome), quadrado
    e centralizado, sem redesenhar. Saidas na mesma pasta (fora do Git): icone.ico (16, 32, 48, 256), icone.png (512) e
    icone-180/192/512.png. Com icone.ico da empresa e sem logo aproveitável, os PNG saem do maior quadro dele. Sem logo, ou com erro, apaga os antigos e devolve False: valem os icones neutros do programa.
    Um icone.ico posto pela empresa (sem o selo do programa) nunca e apagado nem sobrescrito."""
    do_usuario = icone_do_usuario(pasta)
    carimbo = carimbo_do_icone(pasta, do_usuario)
    if carimbo is not None and _icones_em_dia(pasta, do_usuario, carimbo):
        return True  # logo (e icone.ico da empresa, se houver) iguais aos da última geração: não regrava nada no G:
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = 40_000_000
        try:
            logo = pasta / "logo.png"
            if not logo.is_file() or logo.stat().st_size > 2 * 1024 * 1024:  # o mesmo teto de 2 MB do LEIA-ME da marca
                raise OSError("sem logo ou grande demais")
            with Image.open(logo) as aberta:
                if aberta.width > 4000 or aberta.height > 4000:
                    raise OSError("logo grande demais")
                aberta.load()
                origem = aberta.convert("RGBA")
            origem = _recortar_simbolo(origem)
        except Exception:
            if not do_usuario:
                raise
            origem = _maior_quadro_do_ico(pasta / "icone.ico")  # logo ausente ou ruim, mas a empresa pôs o icone.ico: vale ele
        largura, altura = origem.size
        fator = 512 / max(largura, altura)
        miolo = origem.resize((max(1, round(largura * fator)), max(1, round(altura * fator))), Image.LANCZOS)
        base = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        base.paste(miolo, ((512 - miolo.width) // 2, (512 - miolo.height) // 2))
        base.save(pasta / "icone.png")
        base.save(pasta / "icone-512.png")
        for t in (180, 192):
            base.resize((t, t), Image.LANCZOS).save(pasta / f"icone-{t}.png")
        if not do_usuario:  # icone.ico posto pela empresa vale mais que o gerado: não sobrescreve
            base.save(pasta / "icone.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
            (pasta / SELO_ICONE_GERADO).write_text(hashlib.sha256((pasta / "icone.ico").read_bytes()).hexdigest(), encoding="ascii")
        if carimbo is not None:
            with contextlib.suppress(OSError):
                (pasta / CARIMBO_ICONE).write_text(carimbo, encoding="ascii")
        return True
    except Exception:
        for nome in ICONES_DA_LOGO:
            if nome == "icone.ico" and do_usuario:
                continue
            with contextlib.suppress(OSError):
                (pasta / nome).unlink()
        with contextlib.suppress(OSError):
            (pasta / SELO_ICONE_GERADO).unlink()
        with contextlib.suppress(OSError):
            (pasta / CARIMBO_ICONE).unlink()
        return False


def iniciar_bandeja(srv: "Servidor", endereco: str):
    """O ícone do LabFlow perto do relógio (modo oculto). Sem ele (biblioteca ausente, sessão sem área de trabalho), o
    LabFlow segue funcionando e fecha pelo 'Fechar LabFlow'."""
    try:
        import pystray
        from PIL import Image, ImageDraw

        imagem = None
        png = srv.local / "marca" / "icone.png"  # com marca (logo ou icone.ico da empresa), a bandeja usa o mesmo ícone da janela
        if png.is_file() and png.stat().st_size <= 1024 * 1024:
            with contextlib.suppress(Exception):
                with Image.open(png) as aberta:
                    imagem = aberta.convert("RGBA").resize((64, 64), Image.LANCZOS)
        if imagem is None:
            imagem = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            desenho = ImageDraw.Draw(imagem)
            desenho.ellipse((2, 2, 62, 62), fill=(31, 59, 179))
            desenho.polygon([(26, 13), (38, 13), (38, 28), (50, 50), (14, 50), (26, 28)], fill=(255, 255, 255))

        def encerrar(icone, _item) -> None:
            # a pergunta roda em outra thread: dentro do menu do ícone a janelinha podia não responder ao "Sim" (27/11)
            def perguntar() -> None:
                if confirmar("Encerrar o LabFlow?", "Tudo será gravado no G: e o LabFlow fecha neste PC. Outro PC só poderá "
                                                   "abrir depois disso.\n\nEncerrar agora?"):
                    log("Encerrar pedido pelo ícone perto do relógio.")
                    srv.parar.set()

            threading.Thread(target=perguntar, daemon=True).start()

        menu = pystray.Menu(
            pystray.MenuItem(m("Abrir o LabFlow"), lambda _i, _it: abrir_janela(endereco), default=True),
            pystray.MenuItem("Endereço neste PC", lambda _i, _it: avisar(
                "LabFlow: endereço", f"Neste PC: {endereco}\n\nO LabFlow só abre neste PC (não aceita conexões da rede).")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(m("Encerrar o LabFlow"), encerrar),
        )
        titulo = nome_da_janela(srv.local / "marca")
        icone = pystray.Icon(titulo, imagem, titulo + " (aberto neste PC)", menu)
        threading.Thread(target=icone.run, daemon=True).start()
        return icone
    except Exception as erro:
        log(f"(sem o ícone perto do relógio: {erro}; para encerrar, use o Fechar LabFlow)")
        return None


# ---------------------------------------------------------------- instalação pelo .exe (spec 12) ----------------------
EXE_REDE = PRODUTO.get("nome_exe", "Abrir LabFlow.exe")  # fica na pasta de rede, ao lado de "dados"
REGISTRO = "instalado.json"  # no LOCAL: qual programa está instalado e como era o .exe da rede quando instalou


NOME_PROGRAMA = re.compile(r"^p-[0-9a-f]{7}$")  # pasta do programa extraído pelo .exe (hash curto da versão)
LIMITE_CAMINHO = 240  # o Windows limita ~260 caracteres por caminho (DLL do libpq falhou com 250)


def caminho_mais_longo(programa: Path) -> tuple[int, Path | None]:
    """(tamanho, arquivo) do caminho mais comprido dentro do programa extraído."""
    maior, quem = 0, None
    for pasta, _dirs, arquivos in os.walk(programa):
        for nome in arquivos:
            tamanho = len(pasta) + 1 + len(nome)
            if tamanho > maior:
                maior, quem = tamanho, Path(pasta) / nome
    return maior, quem


def mensagem_caminho_longo(tamanho: int, programa: Path) -> str:
    return (f"O LabFlow não pode abrir neste usuário do Windows: o caminho da pasta onde ele é instalado é longo demais "
            f"({tamanho} caracteres; o Windows aceita até cerca de 260).\n\nPasta: {programa}\n\n"
            "Peça à TI para encurtar o perfil do usuário ou liberar caminhos longos. Nada foi alterado na pasta de rede.")


def assinatura_do_exe(exe: Path) -> str | None:
    """Tamanho e data do .exe da rede: se mudou, há versão nova (ou voltou uma antiga). Uma única leitura de metadados."""
    try:
        st = exe.stat()
    except OSError:
        return None
    return f"{st.st_size}-{int(st.st_mtime)}"


def ler_registro(local: Path) -> dict:
    try:
        return json.loads((local / REGISTRO).read_text(encoding="utf-8"))
    except Exception:
        return {}


def definir_nome(marca: Path) -> None:
    """Fixa o nome que o usuário lê (nome-janela/nome-atalho da empresa, senão o do produto, senão LabFlow)."""
    global NOME
    NOME = nome_da_janela(marca)


NAO_MIGRA = {"instalado.json", "atalho.json", "atalho"}  # recriados pela instalação nova (têm caminhos da pasta antiga)


def migrar_pasta_antiga(antiga: Path, nova: Path) -> bool:
    """Instalação com nome de pasta do produto: traz do %LOCALAPPDATA%\\LabFlowLite antigo o banco local e o estado (data, estado.json,
    marca, registros), SE o PostgreSQL de lá não estiver rodando. Os programas p-* antigos ficam; saem em limpar_pasta_antiga, depois
    de abrir bem. Só mexe no LOCAL deste PC: nunca em dados\\ da rede. Devolve True se moveu algo."""
    try:
        if not antiga.is_dir() or antiga.resolve() == nova.resolve() or (nova / "data").exists() or not (antiga / "data").exists():
            return False
        if postgres_vivo_do_data(antiga / "data") is not None or postgres_vivo_duvidoso(antiga / "data"):
            log("(a pasta antiga do LabFlow ainda está em uso neste PC; a migração fica para a próxima abertura)")
            return False
        moveu = False
        for item in sorted(antiga.iterdir(), key=lambda i: i.name != "data"):  # o banco primeiro
            if item.name in NAO_MIGRA or NOME_PROGRAMA.match(item.name) or item.name.startswith(("programa", "apagar-")):
                continue
            if not (nova / item.name).exists():
                os.replace(item, nova / item.name)
                moveu = True
        return moveu
    except OSError as erro:
        log(f"(não consegui trazer a pasta antiga do LabFlow: {erro}; o banco volta da cópia da pasta de rede)")
        return False


def limpar_pasta_antiga(antiga: Path) -> None:
    """Depois de abrir bem: apaga os programas e arquivos que sobraram na pasta antiga (só o que não está em uso: cada pasta é
    primeiro renomeada) e remove a pasta se ficou vazia (rmdir; nunca recursivo)."""
    try:
        if not antiga.is_dir() or (LOCAL is not None and os.path.normcase(str(antiga.resolve())).casefold() == os.path.normcase(str(LOCAL.resolve())).casefold()):
            return  # a "antiga" é a própria pasta em uso (só muda maiúscula/minúscula): nunca limpar
        for pasta in antiga.iterdir():
            if pasta.is_dir() and (NOME_PROGRAMA.match(pasta.name) or pasta.name.startswith(("programa", "apagar-")) or pasta.name == "atalho"):
                alvo = pasta.with_name(f"apagar-{pasta.name}-{os.getpid()}")
                try:
                    os.rename(pasta, alvo)
                except OSError:
                    continue  # em uso: fica para a próxima vez
                shutil.rmtree(alvo, ignore_errors=True)
            elif pasta.is_file() and pasta.name in NAO_MIGRA | {"lite.log", "api.log", "postgres.log"}:
                with contextlib.suppress(OSError):
                    pasta.unlink()
        with contextlib.suppress(OSError):
            antiga.rmdir()
    except OSError:
        pass


def aviso_rapido(titulo: str, texto: str, segundos: int = 20) -> None:
    """Janelinha que fecha sozinha (MessageBoxTimeout do Windows) e não segura o programa: 'Atualizando LabFlow...'."""
    if not (OCULTO and EH_WINDOWS):
        return

    def mostrar() -> None:
        import ctypes

        with contextlib.suppress(Exception):
            ctypes.windll.user32.MessageBoxTimeoutW(0, m(texto), m(titulo), 0x40 | 0x40000, 0, segundos * 1000)

    threading.Thread(target=mostrar, daemon=True).start()


def argumentos_do_atalho(script: Path, raiz: Path) -> str:
    """Argumentos do atalho. Raiz de unidade (letra, dois-pontos, barra) termina em barra, que escaparia a aspa final: ganha um ponto."""
    pasta = str(raiz)
    if pasta.endswith("\\"):
        pasta += "."
    return f'"{script}" --raiz "{pasta}" --oculto'


NOME_ATALHO_PADRAO = NOME  # o nome do produto da montagem; sem produto.json, "LabFlow"
NOME_ATALHO_ARQUIVO = "nome-atalho.txt"
ESTADO_ATALHO = "atalho.json"  # no LOCAL: o nome e o ícone com que o atalho foi feito (para só refazer quando mudar)
def nome_do_atalho(marca: Path, arquivo: str = NOME_ATALHO_ARQUIVO, padrao: str | None = NOME_ATALHO_PADRAO) -> str | None:
    """Lê dados\\marca\\nome-atalho.txt (UTF-8, uma linha). Sem arquivo ou nome inválido: 'LabFlow'."""
    try:
        arq = marca / arquivo
        if arq.is_file() and arq.stat().st_size <= 4096:
            linhas = [arq.read_text(encoding="utf-8-sig").partition(chr(10))[0].rstrip(chr(13))]  # sem splitlines: U+2028 fica no nome e o recusa
            return nome_valido_de_atalho(linhas[0] if linhas else "") or padrao
    except (OSError, UnicodeDecodeError):
        pass
    return padrao


def nome_da_janela(marca: Path) -> str:
    """O nome da empresa para o usuário: nome-janela.txt, senão nome-atalho.txt, senão o do produto da montagem, senão 'LabFlow'."""
    for arquivo in ("nome-janela.txt", NOME_ATALHO_ARQUIVO):
        nome = nome_do_atalho(marca, arquivo, None)
        if nome:
            return nome
    return NOME_ATALHO_PADRAO


def icone_do_usuario(marca: Path) -> bool:
    """O icone.ico da pasta da marca foi posto pela empresa (e não gerado da logo pelo próprio programa)?"""
    ico, selo = marca / "icone.ico", marca / SELO_ICONE_GERADO
    if not ico.is_file():
        return False
    try:
        if ico.stat().st_size > 2 * 1024 * 1024:
            return True  # grande demais: é da empresa; não lê nada (a cópia para o atalho também recusa)
        return hashlib.sha256(ico.read_bytes()).hexdigest() != selo.read_text(encoding="ascii").strip()
    except OSError:
        return True  # sem selo (ou ilegível): a empresa pôs; nunca apagar nem sobrescrever


def copiar_icone_do_atalho(marca: Path, local: Path) -> Path | None:
    """Copia dados\\marca\\icone.ico (até 2 MB, cabeçalho de .ico) para o PC, para o atalho não depender da rede. Sem ele: None."""
    ico = marca / "icone.ico"
    destino = local / "atalho" / "icone.ico"
    try:
        if not ico.is_file() or ico.stat().st_size > 2 * 1024 * 1024:
            raise OSError("sem icone")
        dados = ico.read_bytes()
        if dados[:4] != b"\x00\x00\x01\x00":
            raise OSError("não é .ico")
        if not destino.is_file() or destino.read_bytes() != dados:
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(dados)
        return destino
    except OSError:
        with contextlib.suppress(OSError):
            destino.unlink()
        return None


def criar_atalho(programa: Path, raiz: Path, nome: str = NOME_ATALHO_PADRAO, icone_marca: Path | None = None,
                 antigos: tuple[str, ...] = (), local: Path | None = None) -> bool:
    """Atalho (nome 'LabFlow' ou o da marca) na área de trabalho do usuário (pythonw: sem janela preta). Um PowerShell escondido só
    para criar o .lnk; os valores vão por variáveis de ambiente (nada de montar comando com texto de caminho). Sem administrador.
    `antigos`: nomes de atalhos que o próprio LabFlow criou antes; cada um só é apagado se apontar para um pythonw.exe do LOCAL
    (nosso alvo) com o lite.py nos argumentos."""
    if not EH_WINDOWS:
        return False
    pythonw = programa / "python" / "pythonw.exe"
    script = programa / "lite" / "lite.py"
    icone = icone_marca if icone_marca is not None and icone_marca.exists() else programa / "lite" / ("icone.ico" if PRODUTO else "labflow.ico")
    comando = (
        "$d=$env:LABFLOW_DESKTOP; if(-not $d){$d=[Environment]::GetFolderPath('Desktop')};"
        "$sh=New-Object -ComObject WScript.Shell;"
        "foreach($n in ($env:LF_ANTIGOS -split '\\|')){ if($n){ $f=Join-Path $d ($n+'.lnk'); if(Test-Path -LiteralPath $f){"
        "$o=$sh.CreateShortcut($f); if(($o.TargetPath -like ($env:LF_LOCAL+'\\*pythonw.exe') -or $o.TargetPath -like ($env:LF_LOCAL2+'\\*pythonw.exe')) -and $o.Arguments -like '*lite.py*'){"
        "Remove-Item -LiteralPath $f -Force}}}};"
        "$s=$sh.CreateShortcut((Join-Path $d ($env:LF_NOME+'.lnk')));"
        "$s.TargetPath=$env:LF_PY;$s.Arguments=$env:LF_ARGS;$s.WorkingDirectory=$env:LF_DIR;"
        "$s.IconLocation=$env:LF_ICO;$s.Description=$env:LF_NOME;$s.Save()"
    )
    env = dict(os.environ, LF_PY=str(pythonw), LF_ARGS=argumentos_do_atalho(script, raiz), LF_DIR=str(programa),
               LF_ICO=str(icone) if icone.exists() else str(pythonw), LF_NOME=nome,
               LF_ANTIGOS="|".join(n for n in antigos if n != nome and nome_valido_de_atalho(n)),
               LF_LOCAL=str(local if local is not None else programa.parent),
               LF_LOCAL2=str((local if local is not None else programa.parent).parent / PASTA_PADRAO))  # a pasta antiga (versões sem produto)
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", comando],
                           env=env, capture_output=True, text=True, timeout=60, creationflags=SEM_JANELA, stdin=subprocess.DEVNULL)
        return r.returncode == 0
    except Exception as erro:
        log(f"(não consegui criar o atalho na área de trabalho: {erro})")
        return False


def atualizar_atalho(programa: Path, raiz: Path, local: Path, forcar: bool = False) -> bool:
    """Põe o atalho de acordo com dados\\marca (nome-atalho.txt e icone.ico). Só refaz se o nome ou o ícone mudaram (ou `forcar`).
    Nome novo: tira o atalho antigo que o próprio LabFlow fez. Nunca levanta erro: o atalho é só conforto."""
    try:
        marca = raiz / "dados" / "marca"
        nome = nome_do_atalho(marca)
        icone = copiar_icone_do_atalho(marca, local)
        icone_id = hashlib.sha256(icone.read_bytes()).hexdigest() if icone else ""
        arq = local / ESTADO_ATALHO
        try:
            antes = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            antes = {}
        if not isinstance(antes, dict):
            antes = {}
        novo = {"nome": nome, "icone": icone_id, "programa": str(programa)}
        if not forcar and antes == novo:
            return False
        antigos = tuple({NOME_ATALHO_PADRAO, str(antes.get("nome") or "")} - {nome, ""})
        ok = criar_atalho(programa, raiz, nome, icone, antigos, local)
        if ok:
            arq.write_text(json.dumps(novo), encoding="utf-8")
        return ok
    except Exception as erro:
        log(f"(atalho da marca: {erro})")
        return False


def postgres_em_uso_na_pasta(local: Path, pasta: Path) -> bool:
    """O postgres vivo deste PC (data de `local`) roda com binários de dentro de `pasta`? Tenta parar primeiro; True só se ele continua vivo."""
    data = local / "data"
    vivo = postgres_vivo_do_data(data)
    if vivo is None:
        if postgres_vivo_duvidoso(data):  # vivo, mas sem prova de quem é: não arrisca apagar a pasta antiga
            log(f"Não apaguei {pasta.name}: há um PostgreSQL vivo que não consegui confirmar. Fica para a próxima abertura.")
            return True
        return False
    try:
        vivo[1].resolve().relative_to(pasta.resolve())
    except ValueError:
        return False
    if parar_postgres_esquecido(data, str(vivo[1].with_name("pg_ctl" + EXE))):  # (já dentro da pasta da Lite, pois vivo passou na conferência)
        return False
    log(f"Não apaguei {pasta.name}: o PostgreSQL dele ainda está rodando. Fica para a próxima abertura.")
    return True


def limpar_programas_antigos(local: Path, atual: Path) -> None:
    """Apaga os programas de versões anteriores deste PC (programa-*, e o programa\\ do jeito antigo). Só o que não está em uso:
    a pasta primeiro é RENOMEADA (o Windows recusa se algum arquivo dela estiver aberto) e então apagada. Nunca mexe em dados."""
    for pasta in [*(d for d in local.glob("p-*") if NOME_PROGRAMA.match(d.name)), *local.glob("programa-*"), local / "programa"]:
        if not pasta.is_dir() or pasta.resolve() == atual.resolve():
            continue
        if postgres_em_uso_na_pasta(local, pasta):
            continue  # um postgres desta pasta ainda roda (e não parou): não renomeia nem apaga agora, fica para a próxima abertura
        alvo = pasta.with_name(f"apagar-{pasta.name}-{os.getpid()}")
        try:
            os.rename(pasta, alvo)
        except OSError:
            continue  # em uso (LabFlow antigo ainda aberto): fica para a próxima vez
        shutil.rmtree(alvo, ignore_errors=True)


def checar_caminho(programa: Path) -> str | None:
    """Mensagem em português se algum arquivo do programa passa do limite de caminho; senão None."""
    tamanho, _quem = caminho_mais_longo(programa)
    return mensagem_caminho_longo(tamanho, programa) if tamanho > LIMITE_CAMINHO else None


def registrar_instalacao(exe: Path, local: Path) -> None:
    """Chamado pelo .exe logo depois de extrair: guarda a assinatura do .exe, cria o atalho e limpa o que ficou velho."""
    antes = ler_registro(local)
    programa = INST
    aviso_rapido("LabFlow", "Atualizando LabFlow..." if antes else "Preparando o LabFlow neste computador...\nEle abre sozinho em instantes.")
    atualizar_atalho(programa, exe.parent, local, forcar=True)
    limpar_programas_antigos(local, programa)
    registro = {"programa": str(programa), "versao": PROGRAMA_VERSAO, "exe": str(exe), "assinatura": assinatura_do_exe(exe)}
    (local / REGISTRO).write_text(json.dumps(registro, indent=1), encoding="utf-8")
    (programa / "pronto.txt").write_text(PROGRAMA_VERSAO, encoding="utf-8")  # extração completa (o .exe confere antes de reaproveitar)
    log(f"Instalado em {programa} (versão {PROGRAMA_VERSAO}).")


def instancia_local_viva(dados: Dados) -> bool:
    """Este PC já está com o LabFlow aberto (servidor.json é daqui e a porta responde)? Então não atualiza por cima."""
    info = dados.ler_json(dados.servidor) or {}
    return info.get("pc") == socket.gethostname() and bool(info.get("porta")) and conecta("127.0.0.1", int(info["porta"]), 1)


def exe_da_rede_mais_novo(local: Path, raiz: Path) -> Path | None:
    """O .exe da pasta de rede mudou desde a instalação deste PC? Devolve o caminho dele; senão None (inclui rede fora do ar)."""
    registro = ler_registro(local)
    exe = raiz / EXE_REDE
    if not registro.get("assinatura") or Path(registro.get("exe", "")).resolve() != exe.resolve():
        return None
    atual = assinatura_do_exe(exe)
    return exe if atual and atual != registro["assinatura"] else None


def atualizar_pelo_exe(exe: Path) -> None:
    """Roda o .exe novo (ele mostra o progresso, extrai, abre o LabFlow novo) e devolve o controle."""
    flags = (0x00000008 | 0x00000200) if EH_WINDOWS else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe)], cwd=str(exe.parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags)


# ---------------------------------------------------------------- principal ----------------------------------------
def main() -> int:
    global LOCAL, OCULTO
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", help="pasta de rede do LabFlow (a que tem a pasta dados)")
    ap.add_argument("--instalado-por", help="o 'Abrir LabFlow.exe' que acabou de extrair este programa (a pasta dele é a raiz)")
    ap.add_argument("--local", help="pasta de trabalho deste PC")
    ap.add_argument("--porta", type=int, default=int(os.environ.get("LABFLOW_PORTA") or PORTA_PADRAO))  # LABFLOW_PORTA: só para testes
    ap.add_argument("--sem-navegador", action="store_true", default=bool(os.environ.get("LABFLOW_SEM_NAVEGADOR")))  # a variável: só para testes
    ap.add_argument("--oculto", action="store_true", help="sem a janela preta: ícone perto do relógio e avisos em janelinha")
    args = ap.parse_args()
    exe_instalador = Path(args.instalado_por) if args.instalado_por else None
    if exe_instalador is not None:
        args.raiz = str(exe_instalador.parent)
        args.oculto = True
    if not args.raiz:
        ap.error("falta --raiz (ou --instalado-por)")
    OCULTO = args.oculto

    if EH_WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / PRODUTO.get("nome_pasta", PASTA_PADRAO)
    else:
        base = Path.home() / ".labflow-lite"
    LOCAL = Path(args.local) if args.local else base
    LOCAL.mkdir(parents=True, exist_ok=True)
    antiga = LOCAL.parent / PASTA_PADRAO if (EH_WINDOWS and not args.local and LOCAL.name.casefold() != PASTA_PADRAO.casefold()) else None
    if antiga is not None:
        migrar_pasta_antiga(antiga, LOCAL)
    dados = Dados(Path(args.raiz).resolve())
    definir_nome(dados.dir / "marca")

    print(m(f"LabFlow Lite {PROGRAMA_VERSAO}") if NOME != "LabFlow" else f"LabFlow Lite {PROGRAMA_VERSAO}")
    if exe_instalador is not None:
        problema = checar_caminho(INST)
        if problema:
            log(problema)
            avisar("LabFlow: não foi possível abrir", problema, erro=True, esperar=True)
            return 1
        registrar_instalacao(exe_instalador, LOCAL)
    else:
        novo_exe = exe_da_rede_mais_novo(LOCAL, Path(args.raiz))
        if novo_exe is not None and not instancia_local_viva(dados):
            log(f"Há uma versão nova do LabFlow na pasta de rede ({novo_exe.name}): atualizando.")
            aviso_rapido("LabFlow", "Atualizando LabFlow...")
            atualizar_pelo_exe(novo_exe)
            time.sleep(1)
            return 0
    if EH_WINDOWS and exe_instalador is None:
        atualizar_atalho(INST, Path(args.raiz).resolve(), LOCAL)  # a cada abertura: nome/ícone da marca mudaram? refaz o atalho
    srv = Servidor(args, dados, LOCAL)
    if EH_WINDOWS:
        import ctypes

        tipo = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_uint)

        def tratar(evento: int) -> int:
            if evento in (0, 1):  # Ctrl+C / Ctrl+Break: encerra pelo caminho normal
                srv.parar.set()
                return 1
            srv.encerrar()  # fechou a janela, saiu do Windows ou desligou: o Windows dá poucos segundos
            os._exit(0)

        manter = tipo(tratar)
        ctypes.windll.kernel32.SetConsoleCtrlHandler(manter, 1)
    else:
        signal.signal(signal.SIGTERM, lambda *_: srv.parar.set())
        signal.signal(signal.SIGINT, lambda *_: srv.parar.set())

    codigo = srv.rodar()
    if codigo == -1:
        return modo_cliente(dados, args)
    return codigo


if __name__ == "__main__":
    sys.exit(main())
