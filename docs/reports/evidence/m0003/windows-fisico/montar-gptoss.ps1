param([string]$Name, [string]$Url, [string]$ExpectedSha, [long]$Size, [string]$SrcA, [string]$SrcB,
      [string]$ScanA, [string]$ScanB, [string]$OutDir, [string]$LogPath)
# Monta o gpt-oss-20b-MXFP4.gguf íntegro a partir de dois downloads independentes, num disco que perde gravações.
#  1. Bloco de 1 MiB aceito se o download do navegador e o do curl coincidem (MD5 lido sem cache) e não é todo zero.
#  2. Blocos divergentes: baixados da revisão fixada (HTTP Range), MD5 guardado no momento do download.
#  3. Montagem com write-through; cada bloco de origem local é relido sem cache e conferido antes de gravar.
#  4. Releitura completa sem cache; blocos errados são regravados; repete enquanto houver progresso.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'integridade.ps1')
$utf8 = New-Object Text.UTF8Encoding($false)
function W($msg) {
  # write-through: após uma queda do sistema, a última linha do log mostra até onde a montagem chegou
  $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg; $line
  $b = $utf8.GetBytes($line + "`r`n")
  $f = New-Object IO.FileStream($LogPath, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read, 4096, [IO.FileOptions]::WriteThrough)
  try { $f.Write($b, 0, $b.Length); $f.Flush($true) } finally { $f.Close() }
}
$BS = [Integ]::BLOCK
$nBlocks = [int][Math]::Ceiling($Size / $BS)
$srcA = $SrcA; $srcB = $SrcB
$A = Get-Content $ScanA
$B = Get-Content $ScanB
New-Item -ItemType Directory -Force $OutDir | Out-Null
if ($A.Count -ne $nBlocks -or $B.Count -ne $nBlocks) { throw "listas de blocos incompletas: $($A.Count) / $($B.Count) de $nBlocks" }

$expected = New-Object string[] $nBlocks   # MD5 esperado de cada bloco
$source = New-Object string[] $nBlocks     # 'A' (arquivo do navegador) ou caminho do trecho baixado
$need = New-Object System.Collections.Generic.List[int]
for ($i = 0; $i -lt $nBlocks; $i++) {
  if ($A[$i] -eq $B[$i] -and -not $A[$i].EndsWith(' Z') -and -not $A[$i].EndsWith(' E')) { $expected[$i] = $A[$i]; $source[$i] = 'A' } else { $need.Add($i) }
}
W "${Name}: $nBlocks blocos; $($nBlocks - $need.Count) coincidem entre os dois downloads; $($need.Count) divergem e serão baixados da origem"

$parts = Join-Path $OutDir "trechos-$Name"; New-Item -ItemType Directory -Force $parts | Out-Null
function Get-OriginBlock([int]$i) {
  $a = [long]$i * $BS; $e = [Math]::Min($a + $BS, $Size) - 1; $len = $e - $a + 1
  $p = Join-Path $parts ("bloco-{0:D5}.bin" -f $i)
  for ($try = 1; ; $try++) {
    $code = & curl.exe -sS -L -f -A 'orakion-validacao' -r "$a-$e" --max-filesize ($len + 1) -o $p -w '%{http_code}' $Url
    if ($LASTEXITCODE -eq 0 -and $code -eq '206' -and (Get-Item $p).Length -eq $len) {
      $d = [IO.File]::ReadAllBytes($p); return ,$d
    }
    W "bloco ${i}: tentativa $try falhou (curl=$LASTEXITCODE http=$code); nova chamada em 15 s"
    Start-Sleep -Seconds 15
  }
}
$originMd5 = @{}
$k = 0
foreach ($i in $need) {
  $d = Get-OriginBlock $i
  $m = [Integ]::Md5($d); $expected[$i] = $m; $source[$i] = 'O'; $originMd5[$i] = $m
  $k++; if ($k % 25 -eq 0 -or $k -eq $need.Count) { W "baixados $k de $($need.Count) blocos da origem" }
}
$agreeA = ($need | Where-Object { $A[$_] -eq $expected[$_] }).Count
$agreeB = ($need | Where-Object { $B[$_] -eq $expected[$_] }).Count
W "dos $($need.Count) blocos divergentes, a origem coincide com o navegador em $agreeA e com o curl em $agreeB"

function Get-Data([int]$i) {
  if ($source[$i] -eq 'A') {
    foreach ($src in $srcA, $srcA, $srcB) {
      try { $d = [Integ]::ReadBlock($src, $i); if ([Integ]::Md5($d) -eq $expected[$i].Split(' ')[0]) { return ,$d } } catch { }
    }
    W "bloco ${i}: as fontes locais ficaram ilegíveis ou mudaram no disco; baixando da origem"
  } else {
    $p = Join-Path $parts ("bloco-{0:D5}.bin" -f $i)
    if (Test-Path $p) { try { $d = [Integ]::ReadBlock($p, 0); if ([Integ]::Md5($d) -eq $expected[$i]) { return ,$d } } catch { } }
    W "bloco ${i}: trecho local da origem perdido ou ilegível no disco; baixando de novo"
  }
  $d = Get-OriginBlock $i; if ([Integ]::Md5($d) -ne $expected[$i].Split(' ')[0]) { throw "bloco $i : origem mudou?" }; return ,$d
}
foreach ($i in 0..($nBlocks - 1)) { $expected[$i] = $expected[$i].Split(' ')[0] }

$dst = Join-Path $OutDir $Name
W "montando $dst com write-through"
[Integ]::Create($dst, $Size)
$fs = New-Object IO.FileStream($dst, [IO.FileMode]::Open, [IO.FileAccess]::Write, [IO.FileShare]::Read, 4096, [IO.FileOptions]::WriteThrough)
for ($i = 0; $i -lt $nBlocks; $i++) {
  $d = Get-Data $i; $fs.Position = [long]$i * $BS; $fs.Write($d, 0, $d.Length)
  if ($i % 500 -eq 0) { W "gravados $i de $nBlocks blocos" }
}
$fs.Flush($true); $fs.Close()

$round = 0; $prevBad = [int]::MaxValue
while ($true) {
  $round++
  $scan = Join-Path $OutDir ("verif-{0}-{1}.blocks" -f $Name, $round)
  $h = [Integ]::Scan($dst, $scan)
  $got = Get-Content $scan
  $bad = @(); for ($i = 0; $i -lt $nBlocks; $i++) { if ($got[$i].Split(' ')[0] -ne $expected[$i]) { $bad += $i } }
  W "rodada ${round}: SHA-256 sem cache = $h; blocos diferentes do esperado: $($bad.Count)"
  if ($h -eq $ExpectedSha) { W "RESULTADO $Name montado: CONFERE"; break }
  if ($bad.Count -eq 0) { W "RESULTADO: todos os blocos iguais ao esperado, mas o SHA-256 diverge: algum bloco aceito por consenso está errado"; exit 4 }
  if ($bad.Count -ge $prevBad) { W "RESULTADO: sem progresso (de $prevBad para $($bad.Count) blocos)"; exit 5 }
  $prevBad = $bad.Count
  foreach ($i in $bad) { [Integ]::WriteAt($dst, [long]$i * $BS, (Get-Data $i)) }
  W "rodada ${round}: $($bad.Count) blocos regravados"
}
