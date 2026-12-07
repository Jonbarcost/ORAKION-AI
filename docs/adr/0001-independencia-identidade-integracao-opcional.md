# ADR-0001 — Independência do Produto, Identidade Visual e Integração Opcional

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto
A ORAKION AI deve ser um produto independente do ORAKION VISION, funcionar em máquina limpa sem o VISION e
preservar a identidade ORAKION COMMAND. A integração com o VISION é opcional.

## Decisão
1. Repositório, código, banco, processos, instaladores, versões e roadmap próprios (`ORAKION-AI`).
2. O Core não importa nenhum código de integração. Conectores (F8) viverão em `src/orakion/connect/` e
   `integrations/orakion_vision/`, carregados por registro explícito, **desabilitados por padrão**.
3. Sem conector habilitado, **nenhuma** chamada ao VISION ocorre. Contrato apenas por API versionada,
   nunca acesso direto ao banco de outro produto.
4. O repositório VISION não foi acessado nem alterado para iniciar este projeto.
5. Ativos oficiais de marca: **ausentes**. Usa-se marcador provisório identificado (`assets/branding/README.md`)
   até a entrega por cópia versionada. Nenhuma logo nova foi criada.

## Consequências
- Instalar/remover/desligar o VISION não afeta a IA (verificável: não há dependência no código nem no pacote).
- Testes de integração do conector exigirão mocks de contrato **e** homologação real separada (F8).
