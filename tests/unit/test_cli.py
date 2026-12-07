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
