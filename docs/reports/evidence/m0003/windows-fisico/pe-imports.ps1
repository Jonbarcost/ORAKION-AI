param([string]$Dir)
# Lista as DLLs importadas (tabela de importação normal e delay-load) por cada .exe/.dll de $Dir
# e marca as que não existem nem em $Dir nem em System32.
function Get-PeImports([string]$Path) {
  $b = [IO.File]::ReadAllBytes($Path)
  $pe = [BitConverter]::ToInt32($b, 0x3C)
  $nsec = [BitConverter]::ToUInt16($b, $pe + 6)
  $optSize = [BitConverter]::ToUInt16($b, $pe + 20)
  $opt = $pe + 24
  $magic = [BitConverter]::ToUInt16($b, $opt)
  $ddBase = if ($magic -eq 0x20b) { $opt + 112 } else { $opt + 96 }
  $secs = @()
  $s0 = $opt + $optSize
  for ($i = 0; $i -lt $nsec; $i++) {
    $o = $s0 + 40 * $i
    $secs += [pscustomobject]@{ VA = [BitConverter]::ToUInt32($b, $o + 12); VS = [BitConverter]::ToUInt32($b, $o + 8); Raw = [BitConverter]::ToUInt32($b, $o + 20); RS = [BitConverter]::ToUInt32($b, $o + 16) }
  }
  function R2O($rva) { foreach ($s in $secs) { $sz = [Math]::Max($s.VS, $s.RS); if ($rva -ge $s.VA -and $rva -lt $s.VA + $sz) { return $rva - $s.VA + $s.Raw } }; return -1 }
  function CStr($off) { $e = $off; while ($b[$e] -ne 0) { $e++ }; [Text.Encoding]::ASCII.GetString($b, $off, $e - $off) }
  $names = @()
  foreach ($idx in 1, 13) {  # 1 = import, 13 = delay import
    $rva = [BitConverter]::ToUInt32($b, $ddBase + 8 * $idx)
    if ($rva -eq 0) { continue }
    $off = R2O $rva
    $step = if ($idx -eq 1) { 20 } else { 32 }
    $nameField = if ($idx -eq 1) { 12 } else { 4 }
    while ($true) {
      $nrva = [BitConverter]::ToUInt32($b, $off + $nameField)
      if ($nrva -eq 0) { break }
      $tag = if ($idx -eq 13) { ' (delay)' } else { '' }
      $names += (CStr (R2O $nrva)) + $tag
      $off += $step
    }
  }
  $names
}
$sys = "$env:WINDIR\System32"
foreach ($f in Get-ChildItem $Dir -File | Where-Object { $_.Extension -in '.exe', '.dll' }) {
  $imps = Get-PeImports $f.FullName
  $missing = $imps | Where-Object { $n = ($_ -replace ' \(delay\)$', ''); -not (Test-Path (Join-Path $Dir $n)) -and -not (Test-Path (Join-Path $sys $n)) -and $n -notmatch '^(api|ext)-ms-' }
  "{0}: {1}" -f $f.Name, ($imps -join ', ')
  if ($missing) { "   FALTANDO: " + ($missing -join ', ') }
}
