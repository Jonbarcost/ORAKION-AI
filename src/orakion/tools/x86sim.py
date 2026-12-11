"""Simulador de um subconjunto de x86-64, sintaxe Intel (ferramenta `simular_x86`).

Serve para o modelo CONFERIR o que uma rotina faz, em vez de adivinhar pelo padrão (ver a bateria de
raciocínio: P3, P4 e P7). Executa instrução por instrução com valores concretos e devolve os registradores, as
flags e um rastro.

Cobertura: mov, movzx, movsx(d), lea, add, adc, sub, sbb, inc, dec, neg, not, and, or, xor, test, cmp,
imul (1, 2 e 3 operandos), mul, div, idiv, cdq, cqo, cdqe, cwde, shl/sal, shr, sar, rol, ror, setcc, cmovcc, jcc,
jmp, ret, nop, xchg, bswap, popcnt, push, pop, endbr64. Memória: blocos iniciais opcionais (bytes ou texto) e a
pilha. Semântica de registradores parciais: escrever 32 bits zera os 32 altos; 8 e 16 bits preservam o resto.

Limites: sem call para funções externas, sem SSE/x87, sem flags AF. Para depois de MAX_STEPS instruções.
"""

from __future__ import annotations

import re

MAX_STEPS = 200_000
MAX_TRACE = 300

M64 = (1 << 64) - 1

_GPR = ["rax", "rbx", "rcx", "rdx", "rsi", "rdi", "rbp", "rsp"] + [f"r{i}" for i in range(8, 16)]
# nome -> (registrador de 64 bits, largura em bits, deslocamento em bits)
REGS: dict[str, tuple[str, int, int]] = {}
for _b in ("a", "b", "c", "d"):
    REGS[f"r{_b}x"] = (f"r{_b}x", 64, 0)
    REGS[f"e{_b}x"] = (f"r{_b}x", 32, 0)
    REGS[f"{_b}x"] = (f"r{_b}x", 16, 0)
    REGS[f"{_b}l"] = (f"r{_b}x", 8, 0)
    REGS[f"{_b}h"] = (f"r{_b}x", 8, 8)
for _n in ("si", "di", "bp", "sp"):
    REGS[f"r{_n}"] = (f"r{_n}", 64, 0)
    REGS[f"e{_n}"] = (f"r{_n}", 32, 0)
    REGS[_n] = (f"r{_n}", 16, 0)
    REGS[f"{_n}l"] = (f"r{_n}", 8, 0)
for _i in range(8, 16):
    REGS[f"r{_i}"] = (f"r{_i}", 64, 0)
    REGS[f"r{_i}d"] = (f"r{_i}", 32, 0)
    REGS[f"r{_i}w"] = (f"r{_i}", 16, 0)
    REGS[f"r{_i}b"] = (f"r{_i}", 8, 0)

SIZES = {"byte": 8, "word": 16, "dword": 32, "qword": 64}

COND = {
    "o": lambda f: f["OF"], "no": lambda f: not f["OF"],
    "b": lambda f: f["CF"], "c": lambda f: f["CF"], "nae": lambda f: f["CF"],
    "ae": lambda f: not f["CF"], "nb": lambda f: not f["CF"], "nc": lambda f: not f["CF"],
    "e": lambda f: f["ZF"], "z": lambda f: f["ZF"], "ne": lambda f: not f["ZF"], "nz": lambda f: not f["ZF"],
    "be": lambda f: f["CF"] or f["ZF"], "na": lambda f: f["CF"] or f["ZF"],
    "a": lambda f: not f["CF"] and not f["ZF"], "nbe": lambda f: not f["CF"] and not f["ZF"],
    "s": lambda f: f["SF"], "ns": lambda f: not f["SF"],
    "p": lambda f: f["PF"], "pe": lambda f: f["PF"], "np": lambda f: not f["PF"], "po": lambda f: not f["PF"],
    "l": lambda f: f["SF"] != f["OF"], "nge": lambda f: f["SF"] != f["OF"],
    "ge": lambda f: f["SF"] == f["OF"], "nl": lambda f: f["SF"] == f["OF"],
    "le": lambda f: f["ZF"] or f["SF"] != f["OF"], "ng": lambda f: f["ZF"] or f["SF"] != f["OF"],
    "g": lambda f: not f["ZF"] and f["SF"] == f["OF"], "nle": lambda f: not f["ZF"] and f["SF"] == f["OF"],
}


class SimError(ValueError):
    pass


def _mask(bits: int) -> int:
    return (1 << bits) - 1


def _sx(v: int, bits: int) -> int:
    v &= _mask(bits)
    return v - (1 << bits) if v >> (bits - 1) else v


def _parse_int(t: str) -> int:
    t = t.strip().lower().replace("_", "")
    neg = t.startswith("-")
    if neg:
        t = t[1:]
    if t.endswith("h") and re.fullmatch(r"[0-9a-f]+h", t):
        v = int(t[:-1], 16)
    else:
        v = int(t, 0)
    return -v if neg else v


class Machine:
    def __init__(self, regs: dict | None = None, memory: list[dict] | None = None):
        self.r = {g: 0 for g in _GPR}
        self.r["rsp"] = 0x7FFF_FFF0_0000
        self.f = {"CF": False, "ZF": False, "SF": False, "OF": False, "PF": False}
        self.mem: dict[int, int] = {}
        for name, val in (regs or {}).items():
            n = name.lower()
            if n not in REGS:
                raise SimError(f"registrador desconhecido: {name}")
            self.set_reg(n, _parse_int(str(val)) if isinstance(val, str) else int(val))
        for blk in memory or []:
            addr = _parse_int(str(blk["address"])) if isinstance(blk.get("address"), str) else int(blk["address"])
            if "text" in blk:
                data = blk["text"].encode("utf-8") + (b"\0" if blk.get("nul", True) else b"")
            else:
                data = bytes.fromhex(str(blk.get("hex", "")).replace(" ", ""))
            for i, b in enumerate(data):
                self.mem[addr + i] = b

    # ------------------------------------------------------------------ registradores e memória
    def get_reg(self, name: str) -> int:
        full, bits, sh = REGS[name]
        return (self.r[full] >> sh) & _mask(bits)

    def set_reg(self, name: str, v: int) -> None:
        full, bits, sh = REGS[name]
        v &= _mask(bits)
        if bits == 32:
            self.r[full] = v  # escrever 32 bits zera os 32 altos
        elif bits == 64:
            self.r[full] = v
        else:
            self.r[full] = (self.r[full] & ~(_mask(bits) << sh) & M64) | (v << sh)

    def read(self, addr: int, bits: int) -> int:
        v = 0
        for i in range(bits // 8):
            v |= self.mem.get((addr + i) & M64, 0) << (8 * i)
        return v

    def write(self, addr: int, bits: int, v: int) -> None:
        for i in range(bits // 8):
            self.mem[(addr + i) & M64] = (v >> (8 * i)) & 0xFF

    def address(self, expr: str) -> int:
        total = 0
        for sign, term in re.findall(r"([+-]?)\s*([^+-]+)", expr.replace(" ", "")):
            term = term.strip()
            if not term:
                continue
            if "*" in term:
                a, b = term.split("*", 1)
                if a in REGS:
                    val = self.get_reg(a) * _parse_int(b)
                else:
                    val = _parse_int(a) * self.get_reg(b)
            elif term in REGS:
                val = self.get_reg(term)
            elif term == "rip":
                raise SimError("endereçamento relativo a RIP não é suportado")
            else:
                val = _parse_int(term)
            total += -val if sign == "-" else val
        return total & M64


class Operand:
    def __init__(self, text: str):
        t = text.strip().lower()
        t = re.sub(r"\bptr\b", "", t).strip()
        self.text = t
        self.kind = "imm"
        self.bits: int | None = None
        m = re.match(r"^(byte|word|dword|qword)?\s*\[(.+)\]$", t)
        if m:
            self.kind = "mem"
            self.bits = SIZES[m.group(1)] if m.group(1) else None
            self.expr = m.group(2)
        elif t in REGS:
            self.kind = "reg"
            self.bits = REGS[t][1]
        else:
            try:
                self.value = _parse_int(t)
            except ValueError:
                self.kind = "label"


def _split_operands(s: str) -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return [o.strip() for o in out]


def parse(code: str) -> tuple[list[tuple[int, str, list[str], str]], dict[str, int]]:
    """Devolve (instruções, rótulos). Cada instrução: (linha de origem, mnemônico, operandos, texto)."""
    prog: list[tuple[int, str, list[str], str]] = []
    labels: dict[str, int] = {}
    for ln, raw in enumerate(code.splitlines(), 1):
        line = re.split(r"[;#]", raw, maxsplit=1)[0].strip()
        while True:
            m = re.match(r"^([.\w$@]+):\s*(.*)$", line)
            if not m:
                break
            labels[m.group(1).lower()] = len(prog)
            line = m.group(2).strip()
        if not line or line.startswith("."):
            continue
        parts = line.split(None, 1)
        mn = parts[0].lower()
        ops = _split_operands(parts[1]) if len(parts) > 1 else []
        prog.append((ln, mn, ops, line))
    return prog, labels


class Sim:
    def __init__(self, code: str, regs: dict | None = None, memory: list[dict] | None = None):
        self.prog, self.labels = parse(code)
        if not self.prog:
            raise SimError("nenhuma instrução para executar")
        self.m = Machine(regs, memory)
        self.trace: list[dict] = []
        self.steps = 0
        self.stopped = ""

    # ------------------------------------------------------------------ operandos
    def width(self, *ops: Operand) -> int:
        for o in ops:
            if o.bits:
                return o.bits
        raise SimError("tamanho do operando indefinido (use byte/word/dword/qword)")

    def val(self, o: Operand, bits: int) -> int:
        if o.kind == "reg":
            return self.m.get_reg(o.text)
        if o.kind == "mem":
            return self.m.read(self.m.address(o.expr), bits)
        if o.kind == "label":
            raise SimError(f"operando inválido: {o.text}")
        return o.value & _mask(bits)

    def put(self, o: Operand, bits: int, v: int) -> None:
        if o.kind == "reg":
            self.m.set_reg(o.text, v)
        elif o.kind == "mem":
            self.m.write(self.m.address(o.expr), bits, v & _mask(bits))
        else:
            raise SimError("destino imediato inválido")

    # ------------------------------------------------------------------ flags
    def _szp(self, res: int, bits: int) -> None:
        res &= _mask(bits)
        self.m.f["ZF"] = res == 0
        self.m.f["SF"] = bool(res >> (bits - 1))
        self.m.f["PF"] = bin(res & 0xFF).count("1") % 2 == 0

    def _add(self, a: int, b: int, bits: int, carry: int = 0) -> int:
        res = a + b + carry
        self.m.f["CF"] = res > _mask(bits)
        sa, sb, sr = _sx(a, bits), _sx(b, bits), _sx(res, bits)
        self.m.f["OF"] = (sa >= 0) == (sb >= 0) and (sr >= 0) != (sa >= 0)
        self._szp(res, bits)
        return res & _mask(bits)

    def _sub(self, a: int, b: int, bits: int, borrow: int = 0) -> int:
        res = a - b - borrow
        self.m.f["CF"] = a < b + borrow
        sa, sb, sr = _sx(a, bits), _sx(b, bits), _sx(res, bits)
        self.m.f["OF"] = (sa >= 0) != (sb >= 0) and (sr >= 0) != (sa >= 0)
        self._szp(res, bits)
        return res & _mask(bits)

    def _logic(self, res: int, bits: int) -> int:
        self.m.f["CF"] = self.m.f["OF"] = False
        self._szp(res, bits)
        return res & _mask(bits)

    # ------------------------------------------------------------------ execução
    def run(self) -> dict:
        pc = 0
        while 0 <= pc < len(self.prog):
            if self.steps >= MAX_STEPS:
                self.stopped = f"parou após {MAX_STEPS} instruções (laço infinito?)"
                break
            ln, mn, ops_txt, text = self.prog[pc]
            before = dict(self.m.r)
            nxt = self.step(pc, mn, [Operand(o) for o in ops_txt])
            self.steps += 1
            if len(self.trace) < MAX_TRACE:
                changed = {k: hex(v) for k, v in self.m.r.items() if before[k] != v}
                self.trace.append({"line": ln, "instr": text, "changed": changed})
            if nxt == "ret":
                self.stopped = "ret"
                break
            pc = nxt
        else:
            self.stopped = self.stopped or "fim do código"
        return self.result()

    def step(self, pc: int, mn: str, o: list[Operand]):  # noqa: C901 - tabela de instruções
        m = self.m
        nxt = pc + 1
        if mn in ("nop", "endbr64", "endbr32"):
            return nxt
        if mn == "ret":
            return "ret"
        if mn == "jmp":
            return self._target(o[0])
        if mn.startswith("j") and mn[1:] in COND:
            return self._target(o[0]) if COND[mn[1:]](m.f) else nxt
        if mn.startswith("set") and mn[3:] in COND:
            self.put(o[0], 8, 1 if COND[mn[3:]](m.f) else 0)
            return nxt
        if mn.startswith("cmov") and mn[4:] in COND:
            bits = self.width(o[0])
            if COND[mn[4:]](m.f):
                self.put(o[0], bits, self.val(o[1], bits))
            elif bits == 32:
                self.put(o[0], 32, self.val(o[0], 32))  # cmov de 32 bits zera os altos mesmo sem mover
            return nxt
        if mn == "mov":
            bits = self.width(o[0], o[1])
            self.put(o[0], bits, self.val(o[1], bits))
        elif mn in ("movzx", "movsx", "movsxd"):
            dbits = self.width(o[0])
            sbits = o[1].bits or (32 if mn == "movsxd" else 8)
            v = self.val(o[1], sbits)
            self.put(o[0], dbits, v if mn == "movzx" else _sx(v, sbits))
        elif mn == "lea":
            if o[1].kind != "mem":
                raise SimError("lea exige um endereço entre colchetes")
            self.put(o[0], self.width(o[0]), m.address(o[1].expr))
        elif mn in ("add", "adc", "sub", "sbb", "cmp"):
            bits = self.width(o[0], o[1])
            a, b = self.val(o[0], bits), self.val(o[1], bits)
            c = int(m.f["CF"]) if mn in ("adc", "sbb") else 0
            res = self._add(a, b, bits, c) if mn in ("add", "adc") else self._sub(a, b, bits, c)
            if mn != "cmp":
                self.put(o[0], bits, res)
        elif mn in ("inc", "dec"):
            bits = self.width(o[0])
            cf = m.f["CF"]
            res = self._add(self.val(o[0], bits), 1, bits) if mn == "inc" else self._sub(self.val(o[0], bits), 1,
                                                                                        bits)
            m.f["CF"] = cf  # inc/dec não alteram CF
            self.put(o[0], bits, res)
        elif mn == "neg":
            bits = self.width(o[0])
            v = self.val(o[0], bits)
            res = self._sub(0, v, bits)
            m.f["CF"] = v != 0
            self.put(o[0], bits, res)
        elif mn == "not":
            bits = self.width(o[0])
            self.put(o[0], bits, ~self.val(o[0], bits))
        elif mn in ("and", "or", "xor", "test"):
            bits = self.width(o[0], o[1])
            a, b = self.val(o[0], bits), self.val(o[1], bits)
            res = self._logic({"and": a & b, "test": a & b, "or": a | b, "xor": a ^ b}[mn], bits)
            if mn != "test":
                self.put(o[0], bits, res)
        elif mn in ("mul", "imul") and len(o) == 1:
            bits = self.width(o[0])
            acc = {8: "al", 16: "ax", 32: "eax", 64: "rax"}[bits]
            a, b = m.get_reg(acc), self.val(o[0], bits)
            prod = a * b if mn == "mul" else _sx(a, bits) * _sx(b, bits)
            prod &= _mask(2 * bits)
            lo, hi = prod & _mask(bits), prod >> bits
            if bits == 8:
                m.set_reg("ax", prod)
            else:
                m.set_reg(acc, lo)
                m.set_reg({16: "dx", 32: "edx", 64: "rdx"}[bits], hi)
            if mn == "mul":
                m.f["CF"] = m.f["OF"] = hi != 0
            else:
                m.f["CF"] = m.f["OF"] = _sx(prod, 2 * bits) != _sx(lo, bits)
        elif mn == "imul":
            bits = self.width(o[0])
            a = self.val(o[1] if len(o) == 3 else o[0], bits)
            b = self.val(o[2] if len(o) == 3 else o[1], bits)
            full = _sx(a, bits) * _sx(b, bits)
            self.put(o[0], bits, full)
            m.f["CF"] = m.f["OF"] = full != _sx(full, bits)
        elif mn in ("div", "idiv"):
            bits = self.width(o[0])
            d = self.val(o[0], bits)
            if d == 0:
                raise SimError(f"linha {self.prog[pc][0]}: {mn} por zero (#DE, exceção de divisão)")
            if bits == 8:
                n = m.get_reg("ax")
            else:
                hi = m.get_reg({16: "dx", 32: "edx", 64: "rdx"}[bits])
                lo = m.get_reg({16: "ax", 32: "eax", 64: "rax"}[bits])
                n = (hi << bits) | lo
            if mn == "div":
                q, r = divmod(n, d)
            else:
                sn, sd = _sx(n, 2 * bits), _sx(d, bits)
                q = abs(sn) // abs(sd) * (1 if (sn < 0) == (sd < 0) else -1)
                r = sn - q * sd
                if not (-(1 << (bits - 1)) <= q < (1 << (bits - 1))):
                    raise SimError(f"linha {self.prog[pc][0]}: quociente não cabe em {bits} bits (#DE)")
            if mn == "div" and q > _mask(bits):
                raise SimError(f"linha {self.prog[pc][0]}: quociente não cabe em {bits} bits (#DE)")
            if bits == 8:
                m.set_reg("al", q)
                m.set_reg("ah", r)
            else:
                m.set_reg({16: "ax", 32: "eax", 64: "rax"}[bits], q)
                m.set_reg({16: "dx", 32: "edx", 64: "rdx"}[bits], r)
        elif mn == "cdq":
            m.set_reg("edx", M64 if m.get_reg("eax") >> 31 else 0)
        elif mn == "cqo":
            m.set_reg("rdx", M64 if m.get_reg("rax") >> 63 else 0)
        elif mn == "cdqe":
            m.set_reg("rax", _sx(m.get_reg("eax"), 32))
        elif mn == "cwde":
            m.set_reg("eax", _sx(m.get_reg("ax"), 16))
        elif mn in ("shl", "sal", "shr", "sar", "rol", "ror"):
            bits = self.width(o[0])
            cnt = (self.val(o[1], 8) if len(o) > 1 else 1) & (63 if bits == 64 else 31)
            v = self.val(o[0], bits)
            if cnt:
                if mn in ("shl", "sal"):
                    res = (v << cnt) & _mask(bits)
                    m.f["CF"] = bool((v >> (bits - cnt)) & 1) if cnt <= bits else False
                elif mn == "shr":
                    res = v >> cnt
                    m.f["CF"] = bool((v >> (cnt - 1)) & 1)
                elif mn == "sar":
                    res = (_sx(v, bits) >> cnt) & _mask(bits)
                    m.f["CF"] = bool((_sx(v, bits) >> (cnt - 1)) & 1)
                else:
                    c = cnt % bits
                    res = (((v << c) | (v >> (bits - c))) if mn == "rol" else ((v >> c) | (v << (bits - c))))
                    res &= _mask(bits)
                    m.f["CF"] = bool(res & 1) if mn == "rol" else bool(res >> (bits - 1))
                if mn not in ("rol", "ror"):
                    self._szp(res, bits)
                self.put(o[0], bits, res)
        elif mn == "xchg":
            bits = self.width(o[0], o[1])
            a, b = self.val(o[0], bits), self.val(o[1], bits)
            self.put(o[0], bits, b)
            self.put(o[1], bits, a)
        elif mn == "bswap":
            bits = self.width(o[0])
            v = self.val(o[0], bits)
            self.put(o[0], bits, int.from_bytes(v.to_bytes(bits // 8, "little"), "big"))
        elif mn == "popcnt":
            bits = self.width(o[0], o[1])
            v = self.val(o[1], bits)
            self.put(o[0], bits, bin(v).count("1"))
            m.f.update(CF=False, OF=False, SF=False, PF=False, ZF=v == 0)
        elif mn == "push":
            v = self.val(o[0], 64)
            m.r["rsp"] = (m.r["rsp"] - 8) & M64
            m.write(m.r["rsp"], 64, v)
        elif mn == "pop":
            self.put(o[0], 64, m.read(m.r["rsp"], 64))
            m.r["rsp"] = (m.r["rsp"] + 8) & M64
        elif mn == "leave":
            m.r["rsp"] = m.r["rbp"]
            m.r["rbp"] = m.read(m.r["rsp"], 64)
            m.r["rsp"] = (m.r["rsp"] + 8) & M64
        else:
            raise SimError(f"linha {self.prog[pc][0]}: instrução não suportada pelo simulador: {mn}")
        return nxt

    def _target(self, o: Operand) -> int:
        name = o.text.lower()
        if name not in self.labels:
            raise SimError(f"rótulo desconhecido: {o.text}")
        return self.labels[name]

    def result(self) -> dict:
        r = self.m.r
        regs = {k: {"hex": hex(v), "u64": v, "s64": _sx(v, 64)} for k, v in r.items() if v and k != "rsp"}
        eax = r["rax"] & 0xFFFFFFFF
        return {"eax": {"hex": hex(eax), "unsigned": eax, "signed": _sx(eax, 32)},
                "rax": {"hex": hex(r["rax"]), "unsigned": r["rax"], "signed": _sx(r["rax"], 64)},
                "registers": regs, "flags": {k: int(v) for k, v in self.m.f.items()},
                "steps": self.steps, "stopped": self.stopped, "trace": self.trace,
                "trace_truncated": self.steps > len(self.trace)}


def simulate(code: str, registers: dict | None = None, memory: list[dict] | None = None) -> dict:
    return Sim(code, registers, memory).run()
