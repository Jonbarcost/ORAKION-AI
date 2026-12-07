# ADR-0007 — Arquitetura multimodelos: planejador, pool, classificador e roteador

- **Status:** Aceito (Implementada e Testada em unidade; prova operacional parcial)
- **Data:** 2026-12-07

## Contexto
A determinação exige vários especialistas (raciocínio, código, visão, planejamento, documentos),
roteamento inteligente, carregamento dinâmico, gestão de RAM/VRAM, híbrido CPU/GPU e seleção automática
pela complexidade.

## Decisão
- **Manifesto v2** (`model_manager/manifest.py`): família, nível (lite/standard/professional/enterprise),
  papéis, metadados de arquitetura lidos do GGUF (camadas, cabeças KV, experts, intervalo de atenção
  completa para híbridos SSM), arquivos extras (partes, mmproj) e avaliação anexada.
- **Planejador** (`inference/planner.py`): estima memória e escolhe dispositivo — tudo na GPU, híbrido
  (`-ngl` parcial; para MoE, experts na CPU com `--n-cpu-moe`) ou CPU; reduz KV (f16→q8_0→q4_0) e contexto
  (até 4096) antes de recusar. Recusa com motivo, nunca trava a máquina.
- **Pool** (`inference/pool.py`): até N motores residentes sob orçamento (RAM total − 2,5 GiB de reserva;
  VRAM livre − 1 GiB), descarte LRU somente de motores ociosos, fila por modelo.
- **Classificador** (`core/classifier.py`): determinístico e explicável (tipo de tarefa, complexidade,
  necessidade de raciocínio). Sem modelo auxiliar — custo zero e auditável.
- **Roteador** (`inference/router.py`): filtra modelos prontos e viáveis no orçamento atual; ordena por
  qualidade **medida no LAB** na categoria correspondente (sem avaliação → abaixo dos avaliados), depois por
  nível e preferência por já residente; no modo Instantâneo prefere o menor viável. Toda decisão é
  explicada ao usuário (evento `route`) e registrada nas métricas da mensagem.
- **Raciocínio**: `reasoning_content` não é exibido nem persistido; só o progresso (caracteres).

## Alternativas rejeitadas
- Classificador por LLM: custo de carga extra e não determinístico.
- Mesclar modelos por votação em toda resposta: multiplica latência em CPU; fica para verificação
  seletiva (F5).

## Pendências
- Medir na prática troca entre 2 residentes com GPU (sem GPU nesta estação).
- Calibrar limiares de complexidade com dados do LAB.
