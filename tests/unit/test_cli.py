from orakion.cli.main import main


def test_cli_init_hardware_doctor(home, capsys):
    assert main(["init"]) == 0
    assert main(["hardware"]) == 0
    out = capsys.readouterr().out
    assert "Perfil proposto" in out
    # sem motor e sem modelo o diagnóstico deve FALHAR de forma explícita
    assert main(["doctor"]) == 1
    assert "engine" in capsys.readouterr().out


def test_cli_models_import_list(home, gguf_file, capsys):
    assert main(["models", "import", str(gguf_file), "--license", "MIT", "--source", "local"]) == 0
    assert main(["models", "list"]) == 0
    assert "tiny-test" in capsys.readouterr().out
    assert main(["models", "verify"]) == 0
    assert main(["audit", "verify"]) == 0


def test_cli_ask_without_engine_fails_clearly(home, gguf_file, capsys):
    main(["models", "import", str(gguf_file), "--license", "MIT", "--source", "local"])
    assert main(["ask", "oi"]) == 1
    assert "ORK_ENGINE_UNAVAILABLE" in capsys.readouterr().err


def test_cli_memory_and_docs(home, tmp_path, capsys):
    assert main(["memory", "add", "Prefiro respostas curtas", "--kind", "preference"]) == 0
    assert main(["memory", "list"]) == 0
    assert "Prefiro respostas curtas" in capsys.readouterr().out
    assert main(["memory", "add", "senha: abc12345"]) == 1
    assert "ORK_POLICY_DENIED" in capsys.readouterr().err
    doc = tmp_path / "guia.md"
    doc.write_text("# Guia\n\n## Backup\nO backup do NVR roda às 02:00 e retém 30 dias.\n", encoding="utf-8")
    assert main(["docs", "ingest", str(doc)]) == 0
    assert main(["docs", "search", "quantos dias o backup retém"]) == 0
    out = capsys.readouterr().out
    assert "[D1] guia.md › Backup" in out and "30 dias" in out
    assert main(["docs", "ingest", str(tmp_path / "x.pdf")]) == 1  # inexistente → erro explícito


def test_ram_override_is_used(monkeypatch):
    from orakion.inference.planner import ram_available_gib

    monkeypatch.setenv("ORAKION_RAM_AVAILABLE_GIB", "7.5")
    assert ram_available_gib() == 7.5
