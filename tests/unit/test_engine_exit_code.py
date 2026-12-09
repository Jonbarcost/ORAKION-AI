"""O motor que não executa (ex.: DLL ausente no Windows) não pode aparecer como OK no diagnóstico."""
import re
import stat
import sys
from pathlib import Path

import pytest

from orakion.inference.llamacpp import LlamaServerEngine, describe_exit_code


def test_describe_windows_dll_missing():
    assert "DLL não encontrada" in describe_exit_code(0xC0000135)
    assert "0xC0000135" in describe_exit_code(-1073741515)  # mesmo código, com sinal
    assert describe_exit_code(3) == "o motor encerrou com código 3"


@pytest.mark.skipif(sys.platform == "win32", reason="usa um script de shell como motor falso")
def test_version_reports_engine_that_does_not_run(tmp_path: Path):
    fake = tmp_path / "llama-server"
    fake.write_text("#!/bin/sh\necho 'version: 1 (abc)'\nexit 3\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    v = LlamaServerEngine(fake, threads=1).version()
    assert v.startswith("indisponível"), v
    assert "código 3" in v


@pytest.mark.skipif(sys.platform == "win32", reason="usa um script de shell como motor falso")
def test_version_ok_when_engine_runs(tmp_path: Path):
    fake = tmp_path / "llama-server"
    fake.write_text("#!/bin/sh\necho 'version: 1 (abc)'\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    assert LlamaServerEngine(fake, threads=1).version() == "version: 1 (abc)"


def test_installer_script_is_utf8_with_bom():
    """Sem BOM, o NSIS lê o .nsi como ANSI e os acentos saem errados ("DiagnÃ³stico")."""
    raw = (Path(__file__).resolve().parents[2] / "packaging" / "windows" / "installer.nsi").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    raw[3:].decode("utf-8")


def test_installer_messageboxes_do_not_block_silent_install():
    """Em /S nenhuma MessageBox pode esperar clique: todas precisam de /SD (achado do Windows físico)."""
    src = (Path(__file__).resolve().parents[2] / "packaging" / "windows" / "installer.nsi").read_text("utf-8-sig")
    boxes = [ln for ln in src.splitlines() if ln.strip().startswith("MessageBox")]
    assert boxes
    # Sintaxe do NSIS: MessageBox <opções> "<texto>" /SD <retorno>. Antes do texto, /SD vira um rótulo inválido.
    ok = re.compile(r'^\s*MessageBox\s+[\w|]+\s+"[^"]*"\s+/SD\s+ID\w+')
    assert all(ok.match(ln) for ln in boxes), [ln for ln in boxes if not ok.match(ln)]
