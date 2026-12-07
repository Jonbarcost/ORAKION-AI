"""Ponto de entrada da linha de comando (orakion.exe: setup, diagnose, models, pack…) no executável congelado."""
import sys

from orakion.cli.main import main

if __name__ == "__main__":
    sys.exit(main())
