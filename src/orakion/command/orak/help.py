"""Catálogo LOCAL de ajuda verificada (funciona sem modelo carregado e sem rede).

Regras: só descreve o que existe nesta versão; recursos futuros aparecem como "Planejado" e nunca são
prometidos como disponíveis. Um tópico pode indicar um controle-alvo (objectName) para destaque e uma página
para navegação — ambos só acontecem por clique explícito do usuário. O ORAK não executa ações operacionais:
qualquer operação continua passando pelos controles normais e pelo Guardian.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HelpTopic:
    id: str
    title: str
    text: str
    status: str = "Implementada"  # Implementada | Planejada
    target: str | None = None  # objectName do controle a destacar
    page: str | None = None  # página para navegar ("chat", "models"…)


T = HelpTopic
TOPICS: dict[str, HelpTopic] = {t.id: t for t in [
    T("conversa", "Conversar", "Escreva no campo de mensagem e pressione Enter ou Enviar (Shift+Enter quebra a linha). "
      "A resposta chega em "
      "tempo real e fica salva no histórico local. Esc cancela só a resposta em curso.", target="input", page="chat"),
    T("modos", "Modos cognitivos", "Instantâneo: respostas curtas com o menor modelo viável. Equilibrado: padrão. "
      "Profundo: análise em etapas e mais tempo. Especialista, Operacional e Auditoria estão Planejados (dependem "
      "de agentes e ferramentas).", target="mode", page="chat"),
    T("roteamento", "Qual modelo responde", "Cada pedido é classificado (tipo e complexidade) e o roteador escolhe, "
      "entre os modelos prontos que cabem na memória, o de melhor desempenho medido no ORAKION LAB. O motivo aparece "
      "ao passar o mouse sobre a linha de status da resposta.", target="meta", page="chat"),
    T("cancelar", "Cancelar uma resposta", "Use Cancelar ou Esc. O texto parcial é guardado como 'cancelada' e o "
      "modelo fica livre para o próximo pedido.", target="cancel", page="chat"),
    T("historico", "Histórico", "Todas as sessões ficam neste computador. Pesquise por palavras e abra uma sessão "
      "com duplo clique para continuar a conversa.", target="history_search", page="history"),
    T("modelos", "Modelos", "Lista os modelos importados, com SHA-256 verificável. Selecione um para o roteamento "
      "manual ou verifique a integridade. A importação é feita pelo comando 'orakion models import' (nunca há "
      "download automático). Nenhum modelo é aprovado sem avaliação real no LAB.", target="models_table",
      page="models"),
    T("memoria", "Memória", "Guarde preferências, instruções e fatos que o ORAKION deve considerar. Nada é "
      "memorizado sem você pedir; senhas e chaves são recusadas. Esquecer apaga o conteúdo de verdade.",
      target="memory_input", page="memory"),
    T("conhecimento", "Documentos locais", "Adicione arquivos de texto ou Markdown. Ao perguntar, trechos relevantes "
      "são usados como fonte e citados como [D1], [D2]; a citação é conferida automaticamente. PDF e Word estão "
      "Planejados.", target="knowledge_add", page="knowledge"),
    T("infra", "Infraestrutura", "Mostra hardware, perfil proposto e saúde do sistema (banco, auditoria, motor, "
      "modelo, disco, memória e política offline).", target="infra_refresh", page="infra"),
    T("offline", "Privacidade e modo offline", "O ORAKION AI não envia dados para fora: só conexões locais são "
      "permitidas e tentativas externas são bloqueadas e auditadas. O indicador fica na barra inferior.",
      target="status_net"),
    T("orak", "Sobre o ORAK", "Sou o guia visual do ORAKION. Minhas expressões mostram o estado real do sistema "
      "(analisando, gerando, concluído, atenção) — não são emoções. Quando a ajuda está aberta, aponto com a manga "
      "o painel ou o controle que você pediu para mostrar; nunca clico nem altero nada. Você pode me recolher, "
      "ocultar ou reduzir o movimento em Configurações.", target="settings_orak", page="settings"),
    T("planejado", "Ainda não disponível", "Agentes, ferramentas, automações, projetos, voz, anexos, OCR e criação "
      "estão Planejados e aparecem desabilitados no menu. Nada disso é simulado.", status="Planejada"),
]}

PAGE_TOPICS: dict[str, list[str]] = {
    "chat": ["conversa", "modos", "roteamento", "cancelar", "offline", "orak"],
    "history": ["historico", "conversa"],
    "models": ["modelos", "roteamento"],
    "memory": ["memoria", "conhecimento"],
    "knowledge": ["conhecimento", "memoria"],
    "infra": ["infra", "offline"],
    "settings": ["orak", "offline"],
}

# Sugestão única para erros reais (exibida só como indicador discreto; nunca como balão automático)
ERROR_TOPICS = {
    "ORK_NO_MODEL": "modelos",
    "ORK_ENGINE_UNAVAILABLE": "infra",
    "ORK_INSUFFICIENT_RESOURCES": "infra",
    "ORK_BUDGET_EXCEEDED": "modos",
}


def topics_for(page: str, focus: str | None = None) -> list[HelpTopic]:
    ids = PAGE_TOPICS.get(page, ["conversa"]) + [i for i in ("planejado",) if i not in PAGE_TOPICS.get(page, [])]
    if focus in TOPICS and focus not in ids:  # sugestão ligada a um erro real aparece primeiro
        ids = [focus, *ids]
    return [TOPICS[i] for i in ids]


def suggestion_for_error(code: str | None) -> HelpTopic | None:
    tid = ERROR_TOPICS.get(code or "")
    return TOPICS[tid] if tid else None
