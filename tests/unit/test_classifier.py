import pytest

from orakion.core.classifier import classify


@pytest.mark.parametrize("text,expected", [
    ("Escreva uma função Python que ordena uma lista", "code"),
    ("Corrija este bug:\n```\nx = 1/0\n```", "code"),
    ("Quanto é 17 × 23 − 4?", "reasoning"),
    ("Monte um cronograma de manutenção preventiva", "planning"),
    ("Qual a capital da Austrália?", "general"),
])
def test_task_type(text, expected):
    assert classify(text).task_type == expected


def test_images_mean_vision():
    assert classify("o que há nesta foto?", has_images=True).task_type == "vision"


def test_thinking_policy_by_mode():
    hard = "Analise e compare as arquiteturas A e B. Quais os trade-offs? Qual escolher e por quê?"
    assert classify(hard, "equilibrado").needs_thinking
    assert not classify(hard, "instantaneo").needs_thinking
    assert classify("oi", "profundo").needs_thinking
    assert not classify("Qual a capital da França?", "equilibrado").needs_thinking


def test_document_needs_length():
    assert classify("Resuma o documento: " + "texto " * 200).task_type == "document"
    assert classify("Resuma o documento").task_type != "document"
