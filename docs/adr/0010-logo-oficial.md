# ADR-0010 — Logo oficial ORAKION na interface

- Status: Aceita (Implementada e Testada em Linux)
- Data: 2026-12-07
- Fonte: PNG 1536×2730 enviado pelo proprietário como "logo oficial", preservado sem alteração em
  `docs/design/brand/original/orakion_logo_oficial.png` (SHA-256
  `dd270c73326b76c38b97e4e8485413fcf56c21a53567ea0f4995c822405e0dbf`).

## Contexto
O ADR-0009 deixava a marca institucional como Bloqueada, aguardando o logo, e proibia derivá-lo do ORAK. O
proprietário forneceu o logo em raster: símbolo (anel marfim aberto com ponto vermelho) e o wordmark
"ORAKION". O arquivo traz no canto inferior direito o selo de um gerador de imagens, que não faz parte da marca.

## Decisão
1. **Vetorizar por medição, sem redesenhar** (`scripts/brand_extract_logo.py`, reproduzível):
   - **Anel:** ajuste de círculos por mínimos quadrados nas bordas.
     - Externo: R=329,58 px, desvio de 0,39 px. Interno: R=225,48 px, desvio de 0,29 px.
     - Os centros coincidem em 0,2 px: o anel é concêntrico.
   - **Abertura:** cortes radiais a −94,11° e −38,01° (56,1°), medidos por PCA dos pixels de borda.
   - **Ponto:** centróide e área com alfa estimado (r=90,1 px), deslocado para cima e à direita do centro.
   - **Wordmark:** letras originais vetorizadas com potrace a partir do alfa ampliado 4×. Nenhuma fonte foi
     usada como substituta.
   - **Cores medidas no próprio logo:** marfim #F4F1EA e vermelho #FE4625. São próximas, mas não idênticas,
     aos tokens do pacote do ORAK (#F5EDE4 e #FF4E37). No logo, ficam as cores do logo.
2. **Verificar a fidelidade.** Cada SVG é rasterizado de volta na escala original e comparado ao original por
   IoU: anel 0,989, ponto 0,990, wordmark 0,996 (`assets/brand/extracao.json`). Há um teste que impede
   regressão.
3. **Uso na interface** (`command/brand.py`):
   - barra lateral: logo completo, na composição vertical do original (nenhuma composição nova);
   - tela inicial: o símbolo como marca d'água a 9% de opacidade;
   - ícone da janela: o símbolo sobre uma placa azul-marinho arredondada.

   Tudo é renderizado em vetor, nítido em qualquer DPI.
4. O selo do gerador e o brilho radial do fundo (apresentação, não marca) ficam fora dos arquivos de marca.

## Consequências
- O marcador tipográfico "ORAKION · logo provisório" foi removido.
- Se existir um original vetorial (SVG/AI/PDF) do logo, ele deve substituir esta vetorização. O
  procedimento e a verificação por IoU continuam válidos para comparar as duas versões.
- O ORAK continua separado da marca: o personagem não usa o logo como rosto, e o logo não deriva do personagem.
