# Ferramentas de integridade para um disco que perde gravações.
# - Leituras SEM cache do Windows (FILE_FLAG_NO_BUFFERING): o SHA-256 mede o que está no disco, não o que ficou na RAM.
# - Gravações com write-through (FILE_FLAG_WRITE_THROUGH) e FlushFileBuffers.
# Uso: . .\integridade.ps1   (carrega o tipo [Integ])
Add-Type -TypeDefinition @'
using System; using System.IO; using System.Text; using System.Runtime.InteropServices; using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;
public static class Integ {
  const uint GENERIC_READ = 0x80000000, GENERIC_WRITE = 0x40000000, OPEN_EXISTING = 3, FILE_SHARE_READ = 1, FILE_SHARE_WRITE = 2;
  const uint NO_BUFFERING = 0x20000000, WRITE_THROUGH = 0x80000000, SEQUENTIAL = 0x08000000;
  public const int BLOCK = 1 << 20;
  [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
  static extern SafeFileHandle CreateFileW(string n, uint a, uint s, IntPtr sa, uint c, uint f, IntPtr t);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool ReadFile(SafeFileHandle h, IntPtr b, int n, out int r, IntPtr o);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool WriteFile(SafeFileHandle h, IntPtr b, int n, out int w, IntPtr o);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool SetFilePointerEx(SafeFileHandle h, long d, out long np, uint m);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool FlushFileBuffers(SafeFileHandle h);
  [DllImport("kernel32.dll", SetLastError = true)] static extern IntPtr VirtualAlloc(IntPtr a, UIntPtr s, uint t, uint p);
  [DllImport("kernel32.dll", SetLastError = true)] static extern bool VirtualFree(IntPtr a, UIntPtr s, uint t);

  static SafeFileHandle OpenRaw(string p) {
    var h = CreateFileW(p, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, IntPtr.Zero, OPEN_EXISTING, NO_BUFFERING | SEQUENTIAL, IntPtr.Zero);
    if (h.IsInvalid) throw new IOException("CreateFile " + p + " erro " + Marshal.GetLastWin32Error());
    return h;
  }
  static string Hex(byte[] b) { var s = new StringBuilder(b.Length * 2); foreach (var x in b) s.Append(x.ToString("x2")); return s.ToString(); }

  // Lê o arquivo inteiro sem cache. Devolve o SHA-256 completo; grava em blocksOut um MD5 por bloco de 1 MiB
  // e marca com Z os blocos só de zeros.
  public static string Scan(string path, string blocksOut) {
    long len = new FileInfo(path).Length;
    IntPtr buf = VirtualAlloc(IntPtr.Zero, (UIntPtr)BLOCK, 0x3000, 0x04);
    var data = new byte[BLOCK];
    using (var sha = new SHA256Cng()) using (var md5 = new MD5Cng()) using (var h = OpenRaw(path))
    using (var w = blocksOut == null ? null : new StreamWriter(blocksOut, false, new UTF8Encoding(false))) {
      long off = 0; int errors = 0;
      while (off < len) {
        int want = (int)Math.Min((long)BLOCK, len - off);
        int r;
        if (!ReadFile(h, buf, BLOCK, out r, IntPtr.Zero) || r < want) {
          // Bloco ilegível (ex.: erro 483, falha de hardware): marca "E" e segue para o próximo bloco.
          int err = Marshal.GetLastWin32Error(); errors++;
          if (w != null) w.WriteLine("ERR" + err + " E");
          off += want; long np; SetFilePointerEx(h, off, out np, 0);
          continue;
        }
        int n = want;
        Marshal.Copy(buf, data, 0, n);
        if (errors == 0) sha.TransformBlock(data, 0, n, null, 0);
        if (w != null) {
          bool z = true; for (int i = 0; i < n; i++) if (data[i] != 0) { z = false; break; }
          w.WriteLine(Hex(md5.ComputeHash(data, 0, n)) + (z ? " Z" : ""));
        }
        off += n;
      }
      VirtualFree(buf, UIntPtr.Zero, 0x8000);
      if (errors > 0) return "ILEGIVEL:" + errors;
      sha.TransformFinalBlock(new byte[0], 0, 0);
      return Hex(sha.Hash);
    }
  }

  // Lê um bloco (índice de 1 MiB) sem cache.
  public static byte[] ReadBlock(string path, long idx) {
    long len = new FileInfo(path).Length; long off = idx * BLOCK; int n = (int)Math.Min((long)BLOCK, len - off);
    IntPtr buf = VirtualAlloc(IntPtr.Zero, (UIntPtr)BLOCK, 0x3000, 0x04);
    try {
      using (var h = OpenRaw(path)) {
        long np; SetFilePointerEx(h, off, out np, 0);
        int r; if (!ReadFile(h, buf, BLOCK, out r, IntPtr.Zero)) throw new IOException("ReadFile erro " + Marshal.GetLastWin32Error());
        var d = new byte[n]; Marshal.Copy(buf, d, 0, n); return d;
      }
    } finally { VirtualFree(buf, UIntPtr.Zero, 0x8000); }
  }
  public static string Md5(byte[] d) { using (var m = new MD5Cng()) return Hex(m.ComputeHash(d)); }

  // Grava dados numa posição com write-through e força a descarga para o disco.
  public static void WriteAt(string path, long off, byte[] d) {
    using (var fs = new FileStream(path, FileMode.Open, FileAccess.Write, FileShare.Read, 4096, FileOptions.WriteThrough)) {
      fs.Position = off; fs.Write(d, 0, d.Length); fs.Flush(true);
    }
  }
  // Cria um arquivo de tamanho fixo (para montar bloco a bloco).
  public static void Create(string path, long len) {
    using (var fs = new FileStream(path, FileMode.Create, FileAccess.Write)) fs.SetLength(len);
  }
}
'@
