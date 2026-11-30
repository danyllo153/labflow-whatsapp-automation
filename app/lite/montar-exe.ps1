# Gera o "Abrir LabFlow.exe": autoextraivel (SFX) do WinRAR com o programa do LabFlow Lite (a pasta instalacao\ do pacote).
# Dois cliques no .exe, na pasta de rede: extrai NO PC (%LOCALAPPDATA%\LabFlowLite\p-<hash da versao>), cria o atalho "LabFlow" na area de
# trabalho e abre o LabFlow. Nas proximas vezes o atalho abre direto; se o .exe da rede mudar, o atalho roda o .exe novo e atualiza sozinho.
# NAO pede administrador (o modulo Default.SFX do WinRAR roda como o usuario: manifesto asInvoker). A pasta dados\ nunca entra no .exe.
# Precisa do WinRAR instalado SO no PC que gera o .exe; quem abre o .exe nao precisa de nada.
# Spec: docs/specs/lims/12-versao-lite.md. Arquivo em ASCII de proposito (Windows PowerShell 5.1).
#
# Uso: powershell -ExecutionPolicy Bypass -File app\lite\montar-exe.ps1 -Pacote C:\temp\lite\LabFlow
#   -Pacote  a pasta LabFlow (com instalacao\): a do montar.ps1 ou a baixada em Artifacts, descompactada
#   -Saida   o .exe gerado (padrao: "Abrir LabFlow.exe" dentro da pasta do pacote, ao lado de dados\)
#   -Rar     caminho do Rar.exe (padrao: o da instalacao do WinRAR)
param(
  [Parameter(Mandatory = $true)][string]$Pacote,
  [string]$Saida = "",
  [string]$Rar = "",
  [string]$Produto = "",   # produto.json (fora do Git): troca nome do .exe, pasta de instalacao, titulo do SFX e texto; sem ele sai como LabFlow
  [string]$Rcedit = "",    # (opcional) rcedit.exe: poe nome, descricao e versao do produto nas propriedades do .exe
  [switch]$Silencioso   # so para teste automatico: sem a janelinha de progresso (Silent=2); o .exe de entrega NAO usa
)
$ErrorActionPreference = "Stop"

# Produto da montagem (OPCIONAL, fora do Git): um produto.json com nome_exibicao, nome_pasta, nome_exe e versao_texto. Sem ele, tudo sai como
# sempre (LabFlow). Com ele, o nome do produto vai no pacote (produto.json dentro de instacao\), no LEIA-ME, no .exe e na pasta de instalacao.
function Ler-Produto($caminho) {
  if (-not $caminho) { return $null }
  if (-not (Test-Path -LiteralPath $caminho)) { throw "Produto nao encontrado: $caminho" }
  $p = Get-Content -Raw -Encoding UTF8 -LiteralPath $caminho | ConvertFrom-Json
  if ($p.nome_exibicao -notmatch '^[^\\/:*?"<>|\x00-\x1f]{1,60}\z' -or $p.nome_exibicao.Contains("..") -or $p.nome_exibicao.EndsWith(".")) { throw "produto.json: nome_exibicao invalido" }
  if ($p.nome_pasta -notmatch '^[A-Za-z0-9][A-Za-z0-9 _.-]{0,39}\z' -or $p.nome_pasta.Contains("..") -or $p.nome_pasta.EndsWith(".") -or $p.nome_pasta.EndsWith(" ")) { throw "produto.json: nome_pasta invalido (letras, numeros, espaco, ponto, traco)" }
  if ($p.nome_exe -notmatch '^[^\\/:*?"<>|\x00-\x1f]{1,56}\.exe\z' -or $p.nome_exe.Contains("..")) { throw "produto.json: nome_exe invalido (termina em .exe)" }
  if ($p.nome_pasta -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?\z') { throw "produto.json: nome_pasta e nome reservado do Windows" }
  if ($p.nome_exe -match '^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?\.exe\z') { throw "produto.json: nome_exe e nome reservado do Windows" }
  if ($null -ne $p.versao_texto -and $p.versao_texto -notmatch '^[0-9A-Za-z .()/-]{1,40}\z') { throw "produto.json: versao_texto invalida (letras, numeros, espaco, ponto, parenteses, barra, traco)" }
  return $p
}

$prod = Ler-Produto $Produto
$Pacote = (Resolve-Path $Pacote).Path.TrimEnd("\")
$inst = Join-Path $Pacote "instalacao"
foreach ($item in "VERSAO.txt", "lite\lite.py", "python\pythonw.exe") {
  if (-not (Test-Path -LiteralPath (Join-Path $inst $item))) { throw "Falta instalacao\$item em ${Pacote}: e o pacote do montar.ps1?" }
}
if (-not $Rar) {
  foreach ($c in (Join-Path $env:ProgramFiles "WinRAR\Rar.exe"), (Join-Path ${env:ProgramFiles(x86)} "WinRAR\Rar.exe")) {
    if ($c -and (Test-Path -LiteralPath $c)) { $Rar = $c; break }
  }
}
if (-not $Rar -or -not (Test-Path -LiteralPath $Rar)) { throw "Rar.exe nao encontrado: instale o WinRAR ou passe -Rar <caminho>" }
$nomeExe = "Abrir LabFlow.exe"
if ($prod) { $nomeExe = $prod.nome_exe }
if (-not $Saida) { $Saida = Join-Path $Pacote $nomeExe }
if (Test-Path -LiteralPath $Saida) { Remove-Item -LiteralPath $Saida -Force }

$versao = (Get-Content -LiteralPath (Join-Path $inst "VERSAO.txt") -TotalCount 1).Trim()
if ($versao -notmatch '^[A-Za-z0-9._-]+\z') { throw "Versao com caracteres invalidos: $versao" }
$hash = ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::ASCII.GetBytes($versao))) -replace '-', '').Substring(0, 7).ToLower()
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("lite-exe-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force $tmp | Out-Null

# Icone do LabFlow (o mesmo desenho do icone perto do relogio: circulo azul com um funil branco), gerado aqui: nada de binario no Git.
Add-Type -AssemblyName System.Drawing
$bmp = New-Object System.Drawing.Bitmap 256, 256
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.SmoothingMode = "AntiAlias"
$g.Clear([System.Drawing.Color]::Transparent)
$g.FillEllipse((New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(31, 59, 179))), 8, 8, 240, 240)
$k = 4.0
$pts = @((26, 13), (38, 13), (38, 28), (50, 50), (14, 50), (26, 28)) | ForEach-Object { New-Object System.Drawing.PointF ([single]($_[0] * $k)), ([single]($_[1] * $k)) }
$g.FillPolygon([System.Drawing.Brushes]::White, [System.Drawing.PointF[]]$pts)
$g.Dispose()
$ms = New-Object IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$png = $ms.ToArray()
$bmp.Dispose()
$ico = Join-Path $tmp "labflow.ico"
$fs = [IO.File]::Create($ico)
$bw = New-Object IO.BinaryWriter $fs
$bw.Write([uint16]0); $bw.Write([uint16]1); $bw.Write([uint16]1)          # cabecalho: 1 imagem
$bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0); $bw.Write([byte]0) # 256x256, sem paleta
$bw.Write([uint16]1); $bw.Write([uint16]32); $bw.Write([uint32]$png.Length); $bw.Write([uint32]22)
$bw.Write($png)
$bw.Close()
$nomeIco = "labflow.ico"
if ($prod) { $nomeIco = "icone.ico" }
Copy-Item $ico (Join-Path $inst ("lite\" + $nomeIco)) -Force  # o atalho usa este icone (fica dentro do programa extraido)

# Comandos do SFX: sfx.txt com o hash curto da versao (7 caracteres) no lugar de {{HASH}}: caminho curto, o Windows limita ~260 (o caminho de extracao e fixo na montagem, nada vem do usuario)
$sfx = Join-Path $tmp "sfx.txt"
$texto = (Get-Content -Raw (Join-Path $PSScriptRoot "sfx.txt")) -replace '\{\{HASH\}\}', $hash
if ($prod) {
  # titulo do SFX em ASCII (sem acento); a pasta de instalacao vem do produto (validada acima)
  $titulo = ($prod.nome_exibicao.Normalize([Text.NormalizationForm]::FormD) -replace '\p{M}', '') -replace '[^\x20-\x7E]', ''
  $texto = $texto.Replace('LabFlowLite', $prod.nome_pasta).Replace('Title=LabFlow', 'Title=' + $titulo)
  [IO.File]::WriteAllText((Join-Path $inst 'produto.json'), ($prod | ConvertTo-Json), (New-Object Text.UTF8Encoding($false)))
} elseif (Test-Path -LiteralPath (Join-Path $inst 'produto.json')) { Remove-Item -LiteralPath (Join-Path $inst 'produto.json') -Force }
if ($prod) {
  # o texto do SFX (-z) e um comentario que aparece para quem abre o .exe no WinRAR: sem as linhas de comentario (;) e sem "LabFlow"
  $texto = (($texto -split "`r?`n") | Where-Object { $_.TrimStart() -notmatch '^;' }) -join "`r`n"
  if ($texto.ToLowerInvariant().Contains("labflow")) { throw "O texto do SFX ainda cita LabFlow com produto: confira sfx.txt e produto.json" }
}
if ($Silencioso) { $texto = $texto -replace '(?m)^Silent=1', 'Silent=2' }
[IO.File]::WriteAllText($sfx, $texto, [Text.Encoding]::ASCII)

# Modulo SFX: COPIA do Default.SFX do WinRAR (ao lado do Rar.exe), nunca o instalado. O rcedit regrava o PE e descarta o RAR anexado,
# entao ele roda NA COPIA do modulo, ANTES do Rar juntar o pacote; o .exe final nunca passa pelo rcedit.
$modulo = Join-Path (Split-Path -Parent $Rar) "Default.SFX"
if (-not (Test-Path -LiteralPath $modulo)) { throw "Default.SFX nao encontrado ao lado do Rar.exe: $modulo" }
$moduloCopia = Join-Path $tmp "Modulo.SFX"
Copy-Item -LiteralPath $modulo -Destination $moduloCopia -Force
if ($prod -and $Rcedit) {
  if (-not (Test-Path -LiteralPath $Rcedit)) { throw "rcedit nao encontrado: $Rcedit" }
  $numerica = "1.0.0.0"
  if ($prod.versao_texto -match '^\d+(\.\d+){0,3}') { $numerica = $Matches[0] }
  $versaoTxt = $prod.versao_texto
  if (-not $versaoTxt) { $versaoTxt = $numerica }
  & $Rcedit $moduloCopia --set-file-version $numerica --set-product-version $numerica --set-version-string "ProductName" $prod.nome_exibicao --set-version-string "FileDescription" $prod.nome_exibicao `
    --set-version-string "InternalName" $prod.nome_exibicao --set-version-string "OriginalFilename" $prod.nome_exe `
    --set-version-string "CompanyName" $prod.nome_exibicao --set-version-string "LegalCopyright" $prod.nome_exibicao --set-version-string "ProductVersion" $versaoTxt --set-version-string "FileVersion" $numerica
  if ($LASTEXITCODE -ne 0) { throw "Falhou: rcedit (codigo $LASTEXITCODE): as propriedades do .exe nao foram gravadas" }
} elseif ($prod) { Write-Host "Aviso: sem -Rcedit, as propriedades do .exe (descricao, versao) ficam as do modulo do WinRAR." }

Write-Host "Gerando $Saida (versao $versao, pasta p-$hash)..."
# -sfx<copia>: modulo padrao ja ajustado (janela de progresso, 64 bits, sem administrador); -ep1: guarda a partir de instalacao\; nunca leva dados\, logs, pgdata, dumps nem .env
Push-Location $inst
try {
  & $Rar a "-sfx$moduloCopia" -r -ep1 -m3 -idq -y "-z$sfx" "-iicon$ico" "-x*.log" "-x*.dump" "-x*\pgdata" "-x*\pgdata\*" "-x*\dados" "-x*\dados\*" "-x.env" $Saida "*"
  if ($LASTEXITCODE -ne 0) { throw "Falhou: rar (codigo $LASTEXITCODE)" }
  # conferencia: o .exe tem que listar o pacote (sem isso, e um modulo vazio de ~450 KB)
  $lista = & $Rar l $Saida
  if ($LASTEXITCODE -ne 0) { throw "Falhou: o .exe gerado nao lista o pacote (Rar l codigo $LASTEXITCODE)" }
  if (-not ($lista | Select-String -SimpleMatch "lite.py" -Quiet)) { throw "Falhou: o .exe gerado nao tem lite\lite.py dentro" }
} finally { Pop-Location; Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue }
$mb = [math]::Round((Get-Item -LiteralPath $Saida).Length / 1MB, 0)
Write-Host "Pronto: $Saida ($mb MB). Copie para a pasta de rede do LabFlow (ao lado de dados\) e de dois cliques."
