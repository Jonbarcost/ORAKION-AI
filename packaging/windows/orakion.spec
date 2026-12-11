# PyInstaller — ORAKION AI Professional (Windows x64, onedir).
# Gera dist/ORAKION/ com OrakionAI.exe (interface) e orakion.exe (CLI/diagnóstico); o motor vai em engine/.
# Os nomes PRECISAM diferir além de maiúsculas: no Windows "ORAKION.exe" e "orakion.exe" são o mesmo arquivo
# (o segundo sobrescrevia o primeiro e o atalho da interface abria a CLI — encontrado na CI, M-0003).
# Uso (na raiz do repositório): pyinstaller packaging/windows/orakion.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent.parent  # noqa: F821 (SPECPATH é injetado pelo PyInstaller)
ICON = str(ROOT / "packaging" / "windows" / "art" / "orakion.ico")

datas = collect_data_files("orakion", includes=["**/*.sql", "**/*.png", "**/*.svg", "**/*.json", "**/*.jsonl"])
hidden = (collect_submodules("orakion") + ["gguf", "pypdf", "docx", "openpyxl"]
          + collect_submodules("pygments.lexers") + collect_submodules("pygments.styles"))
excludes = ["tkinter", "fastapi", "uvicorn", "starlette", "pytest", "PySide6.QtWebEngineCore",
            "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml",
            "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization"]

def analysis(script):
    return Analysis([str(ROOT / "packaging" / "windows" / script)], pathex=[str(ROOT / "src")],  # noqa: F821
                    datas=datas, hiddenimports=hidden, excludes=excludes, noarchive=False)

a_gui = analysis("entry_gui.py")
a_cli = analysis("entry_cli.py")
pyz_gui = PYZ(a_gui.pure)  # noqa: F821
pyz_cli = PYZ(a_cli.pure)  # noqa: F821
exe_gui = EXE(pyz_gui, a_gui.scripts, [], exclude_binaries=True, name="OrakionAI", icon=ICON,  # noqa: F821
              console=False, version=str(ROOT / "packaging" / "windows" / "version_info.txt"))
exe_cli = EXE(pyz_cli, a_cli.scripts, [], exclude_binaries=True, name="orakion", icon=ICON,  # noqa: F821
              console=True, version=str(ROOT / "packaging" / "windows" / "version_info.txt"))
coll = COLLECT(exe_gui, a_gui.binaries, a_gui.datas, exe_cli, a_cli.binaries, a_cli.datas,  # noqa: F821
               name="ORAKION")
# O motor (llama-server.exe + DLLs das variantes de CPU) é copiado depois para dist/ORAKION/engine/.
