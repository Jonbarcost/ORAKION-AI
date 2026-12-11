"""Renderização da conversa (M-0003): Markdown seguro, blocos de código com destaque e ações por mensagem.

- O Markdown do modelo é convertido pelo próprio Qt sem HTML embutido (MarkdownNoHTML): nada que o modelo escreva
  vira marcação ativa.
- Blocos de código são separados antes e destacados com Pygments (offline, estilos inline), com link "Copiar".
- Ações (copiar resposta, copiar código, regenerar, editar) são links internos `orak:` tratados pela página —
  nunca abrem nada externo.
"""

from __future__ import annotations

import html
import re

from PySide6.QtGui import QTextDocument

from orakion.command import theme

_FENCE = re.compile(r"^```[ \t]*([\w+#.-]*)[^\n]*\n(.*?)(?:^```[ \t]*$|\Z)", re.S | re.M)
_BODY = re.compile(r"<body[^>]*>(.*)</body>", re.S)
_PLACEHOLDER = "ORKCODEBLOCK{}X"
_CITE = re.compile(r"\[(D\d+)\]")

# paleta de destaque harmonizada com o tema (sem cores saturadas demais)
_TOKEN_COLORS = {
    "Keyword": "#FF8A75", "Name.Builtin": "#F5C48B", "Name.Function": "#9CC9FF", "Name.Class": "#9CC9FF",
    "String": "#A8D8A8", "Number": "#F5C48B", "Comment": "#6F7F9C", "Operator": "#C9D3E6",
    "Name.Decorator": "#F5C48B", "Literal": "#F5C48B",
}


def _color_for(ttype) -> str | None:
    t = ttype
    while t is not None:
        name = str(t).replace("Token.", "")
        if name in _TOKEN_COLORS:
            return _TOKEN_COLORS[name]
        t = t.parent
    return None


def highlight(code: str, lang: str) -> str:
    """HTML de um bloco de código com cores inline (Pygments, se disponível; senão texto escapado)."""
    try:
        from pygments.lexers import TextLexer, get_lexer_by_name, guess_lexer

        try:
            lexer = get_lexer_by_name(lang) if lang else guess_lexer(code)
        except Exception:  # noqa: BLE001
            lexer = TextLexer()
        out = []
        for ttype, value in lexer.get_tokens(code):
            esc = html.escape(value)
            c = _color_for(ttype)
            out.append(f'<span style="color:{c}">{esc}</span>' if c else esc)
        body = "".join(out)
    except ImportError:
        body = html.escape(code)
    return body.rstrip("\n").replace("\n", "<br>").replace("  ", "&nbsp; ")


def markdown_html(md: str, code_store: list[str], msg_index: int) -> str:
    """Markdown → fragmento HTML. Os blocos de código vão para `code_store` (para o botão Copiar)."""
    blocks: list[tuple[str, str]] = []

    def take(m: re.Match) -> str:
        blocks.append((m.group(1), m.group(2)))
        return "\n\n" + _PLACEHOLDER.format(len(blocks) - 1) + "\n\n"

    text = _FENCE.sub(take, md or "")
    doc = QTextDocument()
    doc.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub
                    | QTextDocument.MarkdownFeature.MarkdownNoHTML)
    m = _BODY.search(doc.toHtml())
    frag = m.group(1) if m else html.escape(text)
    frag = frag.replace('<table border="1"', f'<table border="1" style="border-color:{theme.BORDER}"')
    for i, (lang, code) in enumerate(blocks):
        idx = len(code_store)
        code_store.append(code)
        label = html.escape(lang or "código")
        block = (f'<table width="100%" cellspacing="0" cellpadding="10" style="background:#0A1222; '
                 f'margin-top:6px; margin-bottom:6px;"><tr><td>'
                 f'<span style="color:{theme.MUTED}; font-size:11px;">{label}</span>'
                 f'&nbsp;&nbsp;<a href="orak:copycode:{idx}" style="color:{theme.MUTED}; font-size:11px; '
                 f'text-decoration:none;">Copiar</a><br>'
                 f'<span style="font-family:Consolas,\'DejaVu Sans Mono\',monospace; font-size:12.5px;">'
                 f'{highlight(code, lang)}</span></td></tr></table>')
        frag = re.sub(r"<p[^>]*>\s*" + _PLACEHOLDER.format(i) + r"\s*</p>", lambda _m, b=block: b, frag)
    return frag


def conversation_html(messages: list[dict], code_store: list[str]) -> str:
    """Conversa inteira: mensagens do usuário discretas à direita; respostas em largura total, sem cartões."""
    parts = [f'<body style="color:{theme.TEXT}; font-size:14px;">']
    last_assistant = max((i for i, m in enumerate(messages) if m["role"] == "assistant"), default=-1)
    for i, m in enumerate(messages):
        if m["role"] == "user":
            parts.append(
                f'<table width="100%" cellspacing="0" cellpadding="0" style="margin-top:14px;"><tr>'
                f'<td width="18%"></td><td style="background:{theme.PANEL_2}; padding:10px 14px;">'
                f'{html.escape(m["content"]).replace(chr(10), "<br>")}'
                f'<div align="right"><a href="orak:edit:{i}" style="color:{theme.MUTED}; font-size:11px; '
                f'text-decoration:none;">Editar</a></div></td></tr></table>')
            continue
        status = m.get("status")
        badge = {"cancelled": "cancelada", "failed": "falhou", "streaming": "gerando…"}.get(status, "")
        loading = status == "streaming" and not m.get("content") and m.get("loading")
        if loading:
            badge = "carregando o modelo"
        if m.get("answer_mode") == "resumida":
            badge = (badge + " · " if badge else "") + "resumida"
        if m.get("incomplete"):
            badge = (badge + " · " if badge else "") + "incompleta"
        head = (f'<p style="margin-top:16px; margin-bottom:2px; color:{theme.MUTED}; font-size:11px; '
                f'letter-spacing:1px;"><span style="color:{theme.ACCENT}">●</span>&nbsp; ORAKION'
                + (f' &nbsp;·&nbsp; {html.escape(badge)}' if badge else "") + "</p>")
        body = markdown_html(m["content"] or (m.get("loading") if loading else "") or "…", code_store, i)
        src = ""
        # só as fontes que a resposta realmente cita ([D1]…); trechos consultados e não usados não viram "fonte"
        cited = set(_CITE.findall(m.get("content") or ""))
        shown = [c for c in (m.get("citations") or []) if str(c.get("label", "")).strip("[]") in cited]
        if shown:
            flag = {"fail": " · ⚠ citação inválida"}.get(m.get("verification"), "")
            items = "; ".join(html.escape(f"[{c['label']}] {c['title']}" + (f" › {c['heading']}" if c.get(
                "heading") else "")) for c in shown)
            src = (f'<p style="color:{theme.MUTED}; font-size:12px; margin-top:4px;">Fontes: {items}'
                   f'{html.escape(flag)}</p>')
        acts = ""
        if status not in ("streaming",):
            links = [f'<a href="orak:copy:{i}" style="color:{theme.MUTED}; text-decoration:none;">Copiar</a>']
            if i == last_assistant:
                links.append(f'<a href="orak:regen:{i}" style="color:{theme.MUTED}; text-decoration:none;">'
                             "Regenerar</a>")
            acts = f'<p style="font-size:11px; margin-top:2px;">{" &nbsp;·&nbsp; ".join(links)}</p>'
        parts.append(head + body + src + acts)
    parts.append("</body>")
    return "".join(parts)
