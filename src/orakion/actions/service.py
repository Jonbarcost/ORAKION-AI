"""Execução de comandos no computador do usuário (ADR-0014, emendada pela ADR-0015).

Fluxo: o modelo PROPÕE um comando → o classificador determinístico mede o risco → a política do proprietário decide
(direto, confirmar, confirmar digitando, bloquear) → se precisar, a interface pergunta ao usuário → o núcleo executa
com tempo limite e guarda a saída → tudo vai para a auditoria encadeada.

O modelo nunca é a barreira de segurança. Ele não tem ferramenta para mudar a política.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from orakion.actions import policy as pol_mod
from orakion.actions.risk import classify

ACTION_TOOL = {"type": "function", "function": {
    "name": "executar_comando",
    "description": ("Propõe UM comando para rodar no computador do usuário (PowerShell no Windows, bash no Linux). "
                    "O ORAKION classifica o risco, aplica a política do proprietário e pede confirmação quando "
                    "preciso; você recebe a saída real. Prefira comandos de leitura para diagnosticar antes de "
                    "alterar algo. Nunca diga que executou sem ter recebido o resultado."),
    "parameters": {"type": "object", "properties": {
        "comando": {"type": "string", "description": "o comando exato"},
        "motivo": {"type": "string", "description": "o que o comando faz e por quê, em uma frase simples"}},
        "required": ["comando", "motivo"]}}}

MAX_OUTPUT_CHARS = 12000
DECISION_TIMEOUT_S = 600.0


@dataclass
class Proposal:
    id: str
    command: str
    purpose: str
    level: str
    admin: bool
    reversible: bool
    decision: str  # direto | confirmar | confirmar_digitando | bloquear
    why: str
    reasons: list[str] = field(default_factory=list)
    shell: str = "powershell" if sys.platform == "win32" else "bash"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Outcome:
    status: str  # executado | recusado | bloqueado | tempo_esgotado | erro
    exit_code: int | None = None
    output: str = ""
    duration_s: float = 0.0
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class ApprovalGate:
    """Ponte entre a thread do pedido (bloqueia esperando) e a interface (decide)."""

    def __init__(self):
        self._pending: dict[str, tuple[threading.Event, dict]] = {}
        self._lock = threading.Lock()

    def wait(self, proposal_id: str, timeout: float, cancelled: Callable[[], bool] = lambda: False) -> dict:
        ev, box = threading.Event(), {}
        with self._lock:
            self._pending[proposal_id] = (ev, box)
        deadline = time.monotonic() + timeout
        try:
            while not ev.wait(0.25):
                if cancelled():
                    return {"approved": False, "reason": "cancelado"}
                if time.monotonic() > deadline:
                    return {"approved": False, "reason": "sem resposta do usuário"}
            return box
        finally:
            with self._lock:
                self._pending.pop(proposal_id, None)

    def resolve(self, proposal_id: str, approved: bool, typed: str = "") -> bool:
        with self._lock:
            item = self._pending.get(proposal_id)
        if not item:
            return False
        ev, box = item
        box.update(approved=approved, typed=typed, reason="aprovado" if approved else "recusado pelo usuário")
        ev.set()
        return True

    def pending(self) -> list[str]:
        with self._lock:
            return list(self._pending)


def run_command(command: str, timeout_s: int, cancelled: Callable[[], bool] = lambda: False) -> Outcome:
    if sys.platform == "win32":
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + command]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        args = ["bash", "-c", command]
        flags = 0
    t0 = time.monotonic()
    try:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=flags, env=dict(os.environ))
    except OSError as e:
        return Outcome("erro", detail=f"não foi possível iniciar o interpretador: {e}")
    chunks: list[bytes] = []

    def reader():
        for line in iter(proc.stdout.readline, b""):
            if sum(len(c) for c in chunks) < MAX_OUTPUT_CHARS * 4:
                chunks.append(line)

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    status = "executado"
    while proc.poll() is None:
        if cancelled():
            proc.kill()
            status = "erro"
            break
        if time.monotonic() - t0 > timeout_s:
            proc.kill()
            status = "tempo_esgotado"
            break
        time.sleep(0.1)
    proc.wait(timeout=10)
    th.join(2)
    out = b"".join(chunks).decode("utf-8", errors="replace")
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS // 2] + "\n…(saída truncada)…\n" + out[-MAX_OUTPUT_CHARS // 2:]
    return Outcome(status, proc.returncode, out, round(time.monotonic() - t0, 2),
                   "cancelado" if cancelled() and status == "erro" else "")


def is_elevated() -> bool:
    """O ORAKION já roda como administrador (Windows) ou root (Linux)?"""
    try:
        if sys.platform == "win32":
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:  # noqa: BLE001 - na dúvida, trata como não elevado
        return False


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def run_elevated(command: str, timeout_s: int, cancelled: Callable[[], bool] = lambda: False) -> Outcome:
    """Roda UM comando como administrador.

    Windows: abre o pedido do UAC (o próprio Windows pergunta ao usuário; é uma barreira a mais, fora do ORAKION).
    O comando roda num PowerShell elevado e oculto que grava a saída num arquivo temporário, lido depois.
    Linux: `sudo -n` (só funciona se o sudo não pedir senha); senão recusa e explica.
    """
    if sys.platform != "win32":
        return run_command("sudo -n bash -c " + _sh_quote(command), timeout_s, cancelled)
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="orakion-adm-"))
    script, out_f, code_f = tmp / "cmd.ps1", tmp / "saida.txt", tmp / "codigo.txt"
    script.write_text(
        "$ErrorActionPreference='Continue'\n"
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8\n"
        f"$code = 0\ntry {{ & {{ {command} }} *>&1 | "
        f"Out-File -FilePath {_ps_quote(str(out_f))} -Encoding utf8 -Width 4096\n"
        "  if ($LASTEXITCODE) { $code = $LASTEXITCODE } elseif (-not $?) { $code = 1 } }\n"
        f"catch {{ $_ | Out-File -FilePath {_ps_quote(str(out_f))} -Append -Encoding utf8; $code = 1 }}\n"
        f"Set-Content -Path {_ps_quote(str(code_f))} -Value $code\n", encoding="utf-8-sig")
    launcher = ("try { $p = Start-Process -FilePath powershell.exe -Verb RunAs -WindowStyle Hidden -PassThru "
                "-ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File'," + _ps_quote(str(script))
                + "; $p.WaitForExit(); exit 0 } catch { Write-Output 'UAC_RECUSADO'; exit 5 }")
    started = run_command(launcher, timeout_s, cancelled)
    try:
        if "UAC_RECUSADO" in started.output:
            return Outcome("recusado", detail="o pedido de administrador (UAC) foi negado no Windows",
                           duration_s=started.duration_s)
        if started.status != "executado":
            return Outcome(started.status, detail=started.detail or "falha ao elevar", duration_s=started.duration_s)
        out = out_f.read_text(encoding="utf-8-sig", errors="replace") if out_f.is_file() else ""
        code = int(code_f.read_text(encoding="utf-8-sig").strip() or "1") if code_f.is_file() else None
        if len(out) > MAX_OUTPUT_CHARS:
            out = out[:MAX_OUTPUT_CHARS // 2] + "\n…(saída truncada)…\n" + out[-MAX_OUTPUT_CHARS // 2:]
        return Outcome("executado", code, out, started.duration_s, "executado como administrador")
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _sh_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


class ActionService:
    def __init__(self, home: Path, audit, gate: ApprovalGate | None = None,
                 runner: Callable[..., Outcome] = run_command,
                 elevated_runner: Callable[..., Outcome] = run_elevated,
                 elevated: Callable[[], bool] = is_elevated):
        self.home = home
        self.audit = audit
        self.gate = gate or ApprovalGate()
        self.runner = runner
        self.elevated_runner = elevated_runner
        self.elevated = elevated

    def policy(self) -> pol_mod.Policy:
        return pol_mod.load(self.home)

    def propose(self, command: str, purpose: str = "") -> Proposal:
        pol = self.policy()
        a = classify(command)
        dec, why = pol.decide(command, a) if pol.enabled else ("bloquear", "execução de comandos desativada")
        p = Proposal(uuid.uuid4().hex[:12], command.strip(), purpose.strip(), a.level, a.admin, a.reversible, dec,
                     why, a.reasons)
        self.audit.record(actor="model", action="command.proposed", resource=p.id,
                          detail={"command": p.command, "purpose": p.purpose, "level": p.level, "decision": dec,
                                  "admin": p.admin})
        return p

    def execute(self, p: Proposal, *, ask: Callable[[Proposal], None] | None = None,
                cancelled: Callable[[], bool] = lambda: False, actor: str = "usuario") -> Outcome:
        """Decide e executa. `ask` avisa a interface que há uma confirmação pendente (o gate recebe a resposta)."""
        if p.decision == "bloquear":
            out = Outcome("bloqueado", detail=f"bloqueado pela política ({p.why})")
        else:
            if p.decision in ("confirmar", "confirmar_digitando"):
                if ask is None:
                    out = Outcome("recusado", detail="exige confirmação e não há interface para confirmar")
                    self._log(p, out, actor)
                    return out
                ask(p)
                ans = self.gate.wait(p.id, DECISION_TIMEOUT_S, cancelled)
                ok = ans.get("approved") and (p.decision != "confirmar_digitando"
                                             or ans.get("typed", "").strip().upper() == pol_mod.TYPED_WORD)
                if not ok:
                    reason = ans.get("reason", "recusado")
                    if ans.get("approved") and p.decision == "confirmar_digitando":
                        reason = f"palavra de confirmação incorreta (digite {pol_mod.TYPED_WORD})"
                    out = Outcome("recusado", detail=reason)
                    self._log(p, out, actor)
                    return out
            pol = self.policy()
            if p.admin and pol.elevate and not self.elevated():
                out = self.elevated_runner(p.command, pol.timeout_s, cancelled)
            else:
                out = self.runner(p.command, pol.timeout_s, cancelled)
        self._log(p, out, actor)
        return out

    def _log(self, p: Proposal, out: Outcome, actor: str) -> None:
        self.audit.record(actor=actor, action="command.executed" if out.status == "executado" else
                          f"command.{out.status}", resource=p.id, outcome=out.status,
                          detail={"command": p.command, "level": p.level, "decision": p.decision,
                                  "exit_code": out.exit_code, "duration_s": out.duration_s,
                                  "output_head": out.output[:2000], "detail": out.detail})
