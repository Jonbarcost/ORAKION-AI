param([string]$File, [string]$Url, [long]$ExpectedSize, [string]$ExpectedSha, [string]$Log, [int]$MaxCalls = 100)
# Retoma um download interrompido: chama curl.exe -L -C - -o de novo enquanto o arquivo não tiver o tamanho final.
# Sem --retry e sem --retry-all-errors; cada chamada retoma pelo tamanho real do arquivo em disco.
# $MaxCalls só evita um laço infinito se a falha não for de rede (ex.: 404); ao atingir, para e registra.
function W($m) { $l = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; $l; [IO.File]::AppendAllText($Log, $l + "`r`n", (New-Object Text.UTF8Encoding($false))) }
$n = 0
while ($true) {
  $have = if (Test-Path $File) { (Get-Item $File).Length } else { 0 }
  if ($have -ge $ExpectedSize) { break }
  if ($n -ge $MaxCalls) { W "PARADO: $n chamadas sem concluir (tamanho $have de $ExpectedSize)"; exit 2 }
  $n++
  W "retomada #$n a partir de $have bytes: curl.exe -L -C - -o"
  $info = & curl.exe -sS -L -f -A 'orakion-validacao' -C - -o $File -w 'http=%{http_code} bytes=%{size_download}' $Url
  W "retomada #$n : curl exit=$LASTEXITCODE $info; tamanho agora $((Get-Item $File -ErrorAction SilentlyContinue).Length)"
  if ($LASTEXITCODE -ne 0) {
    # Sem resposta HTTP (http=000: rede fora do ar, DNS) não conta para o limite: espera a conexão voltar.
    if ($info -match 'http=000') { $n--; Start-Sleep -Seconds 30 } else { Start-Sleep -Seconds 10 }
  }
}
$size = (Get-Item $File).Length
W "tamanho final: $size (esperado $ExpectedSize)"
if ($size -ne $ExpectedSize) { W "RESULTADO: tamanho maior que o esperado"; exit 3 }
$h = (Get-FileHash $File -Algorithm SHA256).Hash.ToLower()
W "SHA-256: $h"
W ("RESULTADO apos retomadas: " + $(if ($h -eq $ExpectedSha) { 'CONFERE' } else { 'DIVERGE' }))
