# ORAK — Pacote de Direção Visual e Implementação

**Produto:** ORAKION AI Professional | **Identidade:** ORAKION COMMAND | **Responsável pela engenharia:** Claude

## Como usar

1. Entregar o ZIP ao Claude. Se a interface não aceitar ZIP, extrair e anexar `COMANDO_CLAUDE.md`, `referencias/ORAK_conceito_aprovado.png` e a pasta `assets/orak`.
2. Se estiver trabalhando no Git, extrair em um diretório temporário da sessão do Claude, fora do código principal, e pedir que organize os arquivos no repositório ORAKION-AI após inspeção. Não modificar ORAKION VISION.
3. Ler `COMANDO_CLAUDE.md`. A prancha aprovada é a referência visual prioritária.
4. O exemplo `implementacao/orak_widget.py` pode ser executado a partir do pacote com Python e PySide6 já instalados. A sintaxe foi verificada; a interface não foi executada neste ambiente (PySide6 indisponível).

## Conteúdo

- `referencias/ORAK_conceito_aprovado.png`: arte aprovada, íntegra.
- `referencias/ORAKION_video_identidade.mp4` e `ORAKION_identidade_frames.jpg`: referência institucional.
- `referencias/neutro.png`, `guiando.png`, `observando.png`, `expressoes.png`, `detalhes.png`: recortes da prancha para direção de arte (fundos originais).
- `assets/orak/orak_neutro_recorte.png`: recorte transparente aproximado da pose original.
- `assets/orak/orak_base_animavel.png`: recorte com região dos olhos reconstruída para a animação.
- `assets/orak/orak_olhos.png`: camada transparente de olhos luminosos extraída da arte, registrada na mesma tela de 279 × 409 pixels da base.
- `implementacao/orak_widget.py`: protótipo de rastreamento ocular e flutuação nativos Qt.

Os três PNGs transparentes são assets experimentais derivados de uma prancha 2D, não um modelo 3D, rig de produção ou logo oficial vetorial. O recorte e a reconstrução dos olhos são aproximações que devem ser refinadas visualmente. As poses adicionais são referências e não sprites prontos. O vídeo não deve ser executado como fundo permanente. A logo institucional original em SVG/PNG ainda deve ser fornecida pelo proprietário, se não estiver no repositório. Não substituir a logo oficial pela cabeça do personagem.
