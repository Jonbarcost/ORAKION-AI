# Retomada após a tela azul de 2026-12-08: relê as fontes sem cache e monta gpt-oss e Qwen3.5-9B.
$ErrorActionPreference = 'Stop'
$SP = $PSScriptRoot
. (Join-Path $SP 'integridade.ps1')
$M = 'C:\ORAKION-Teste\modelos-montados'
$log = Join-Path $M 'montagem.log'
$S = Join-Path $SP 'scan2'; New-Item -ItemType Directory -Force $S | Out-Null
$utf8 = New-Object Text.UTF8Encoding($false)
function W($msg) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg; $line
  $b = $utf8.GetBytes($line + "`r`n")
  $f = New-Object IO.FileStream($log, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::Read, 4096, [IO.FileOptions]::WriteThrough)
  try { $f.Write($b, 0, $b.Length); $f.Flush($true) } finally { $f.Close() }
}

W "retomada após tela azul (boot 21:06): relendo as fontes sem cache"
$fontes = [ordered]@{
  'orig-gptoss'     = 'C:\ORAKION-Teste\modelos\gpt-oss-20b-MXFP4.gguf'
  'completo-gptoss' = 'C:\ORAKION-Teste\modelos-reparo\download-completo\gpt-oss-20b-MXFP4.gguf'
  'orig-qwen9b'     = 'C:\ORAKION-Teste\modelos\Qwen3.5-9B-Q4_K_M.gguf'
  'reparo-qwen9b'   = 'C:\ORAKION-Teste\modelos-reparo\Qwen3.5-9B-Q4_K_M.gguf'
}
foreach ($k in $fontes.Keys) {
  $t = Get-Date; $out = Join-Path $S "$k.blocks"
  $h = [Integ]::Scan($fontes[$k], $out)
  $l = Get-Content $out
  W ("{0}: sha256={1} blocos={2} zerados={3} ilegiveis={4} ({5:N0} s)" -f $k, $h, $l.Count, @($l | Where-Object { $_.EndsWith(' Z') }).Count, @($l | Where-Object { $_.EndsWith(' E') }).Count, ((Get-Date) - $t).TotalSeconds)
}

& (Join-Path $SP 'montar-gptoss.ps1') -Name 'gpt-oss-20b-MXFP4.gguf' `
  -Url 'https://huggingface.co/ggml-org/gpt-oss-20b-GGUF/resolve/41e8a94d15d62070b36cf4553a0250717ecf46b8/gpt-oss-20b-MXFP4.gguf' `
  -ExpectedSha '27cd6c432c7672cb812a92f611cf3ba7bbc35928262bb1e1253ff4ee6ae35901' -Size 12109566624 `
  -SrcA $fontes['orig-gptoss'] -SrcB $fontes['completo-gptoss'] `
  -ScanA (Join-Path $S 'orig-gptoss.blocks') -ScanB (Join-Path $S 'completo-gptoss.blocks') -OutDir $M -LogPath $log
W "fim gpt-oss: código $LASTEXITCODE"

& (Join-Path $SP 'montar-gptoss.ps1') -Name 'Qwen3.5-9B-Q4_K_M.gguf' `
  -Url 'https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q4_K_M.gguf' `
  -ExpectedSha '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8' -Size 5680522464 `
  -SrcA $fontes['orig-qwen9b'] -SrcB $fontes['reparo-qwen9b'] `
  -ScanA (Join-Path $S 'orig-qwen9b.blocks') -ScanB (Join-Path $S 'reparo-qwen9b.blocks') -OutDir $M -LogPath $log
W "fim Qwen3.5-9B: código $LASTEXITCODE"
