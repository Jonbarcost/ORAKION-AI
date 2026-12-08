param([string]$Src, [string]$Dst, [string]$Url, [string]$ExpectedSha, [string]$Log)
# Repara trechos zerados de uma cópia de GGUF baixando só esses bytes (HTTP Range) da revisão fixada.
# Não altera $Src. Faixas exatas: blocos de 1 MiB só com zeros, estendidos byte a byte nas bordas.
$ErrorActionPreference = 'Stop'
function W($m) { $l = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; $l; Add-Content -Path $Log -Value $l -Encoding UTF8 }
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Collections.Generic;
public static class ZRuns {
  static bool AllZero(byte[] b, int n) { for (int i = 0; i < n; i++) if (b[i] != 0) return false; return true; }
  public static List<long[]> Find(string path) {
    const int B = 1 << 20; var buf = new byte[B]; var runs = new List<long[]>();
    using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read, 1 << 22)) {
      long len = fs.Length, idx = 0, start = -1; int n;
      while ((n = fs.Read(buf, 0, B)) > 0) {
        bool z = AllZero(buf, n);
        if (z && start < 0) start = idx;
        if (!z && start >= 0) { runs.Add(new long[] { start * B, idx * B - 1 }); start = -1; }
        idx++;
      }
      if (start >= 0) runs.Add(new long[] { start * B, len - 1 });
      // Bordas: lê até 1 MiB antes e depois de cada faixa de uma vez e procura o último/primeiro byte não zero.
      foreach (var r in runs) {
        long a = r[0];
        if (a > 0) {
          int m = (int)Math.Min((long)B, a); fs.Position = a - m; int got = 0; while (got < m) got += fs.Read(buf, got, m - got);
          int i = m - 1; while (i >= 0 && buf[i] == 0) i--; a = a - m + i + 1;
        }
        long e = r[1];
        if (e < len - 1) {
          int m = (int)Math.Min((long)B, len - 1 - e); fs.Position = e + 1; int got = 0; while (got < m) got += fs.Read(buf, got, m - got);
          int i = 0; while (i < m && buf[i] == 0) i++; e = e + i;
        }
        r[0] = a; r[1] = e;
      }
    }
    return runs;
  }
  public static bool FileAllZero(string p) { var d = File.ReadAllBytes(p); return AllZero(d, d.Length); }
  public static void Patch(string path, long offset, string part) {
    var data = File.ReadAllBytes(part);
    using (var fs = new FileStream(path, FileMode.Open, FileAccess.Write, FileShare.None)) { fs.Position = offset; fs.Write(data, 0, data.Length); }
  }
}
'@
$name = Split-Path $Src -Leaf
$target = Join-Path $Dst $name
$parts = Join-Path $Dst "trechos-$name"
New-Item -ItemType Directory -Force $parts | Out-Null
W "== $name"
$srcHash = $null
if ((Test-Path $target) -and (Get-Item $target).Length -eq (Get-Item $Src).Length -and -not (Get-ChildItem $parts -File)) {
  W "cópia existente sem nenhum trecho aplicado; conferindo se é idêntica ao original (SHA-256)"
  $srcHash = (Get-FileHash $Src -Algorithm SHA256).Hash; $cpHash = (Get-FileHash $target -Algorithm SHA256).Hash
  if ($srcHash -ne $cpHash) { W "cópia difere do original; copiando de novo"; Copy-Item $Src $target -Force } else { W "cópia idêntica ao original; reaproveitada" }
} else {
  W "copiando original para $target"
  Copy-Item $Src $target -Force
}
W "copia: $((Get-Item $target).Length) bytes"
$runs = [ZRuns]::Find($target)
W "faixas zeradas (bytes, inclusivas): $($runs.Count)"
$total = 0
foreach ($r in $runs) {
  $a = $r[0]; $e = $r[1]; $len = $e - $a + 1; $total += $len
  $p = Join-Path $parts ("{0}-{1}.bin" -f $a, $e)
  $code = & curl.exe -sS -L -f -A 'orakion-validacao' -r "$a-$e" --max-filesize ($len + 1) -o $p -w '%{http_code}' $Url
  $got = if (Test-Path $p) { (Get-Item $p).Length } else { 0 }
  $zeros = if ($got -gt 0) { [ZRuns]::FileAllZero($p) } else { $true }
  W ("faixa {0}-{1} ({2} bytes): curl={3} http={4} recebido={5} bytes; trecho recebido todo zero={6}" -f $a, $e, $len, $LASTEXITCODE, $code, $got, $zeros)
  if ($LASTEXITCODE -ne 0 -or $code -ne '206' -or $got -ne $len) { throw "faixa $a-$e : download parcial inválido" }
  [ZRuns]::Patch($target, $a, $p)
}
W "total substituído: $total bytes"
$h = (Get-FileHash $target -Algorithm SHA256).Hash.ToLower()
W "SHA-256 da cópia reparada: $h"
W "SHA-256 esperado (manifesto): $ExpectedSha"
W ("RESULTADO: " + $(if ($h -eq $ExpectedSha) { 'CONFERE' } else { 'DIVERGE' }))
