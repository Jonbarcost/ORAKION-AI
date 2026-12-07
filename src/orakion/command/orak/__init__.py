"""ORAK — assistente visual contextual do ORAKION COMMAND.

Camadas (separadas para teste sem interface gráfica):
- state.py  máquina de estados ligada a eventos REAIS do Core (sem Qt)
- gaze.py   matemática do olhar: vetor, zona morta, limite elíptico, amortecimento por delta de tempo (sem Qt)
- help.py   catálogo local de ajuda verificada por tela (sem Qt)
- widget.py renderização QPainter + rastreamento por eventos Qt da própria janela
- panel.py  painel de ajuda e destaque de controles
"""
