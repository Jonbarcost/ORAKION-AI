"""Prompt de sistema (ORA-7): identidade, método de verificação e regras de honestidade não podem sumir."""

from orakion.core.modes import BASE_SYSTEM_PROMPT, get_mode, system_prompt


def test_prompt_keeps_identity_method_and_honesty():
    p = BASE_SYSTEM_PROMPT.lower()
    for must in ("orak", "offline", "simule com valores concretos", "premissa falsa", "nunca invente",
                 "não tiver certeza", "[d#]"):
        assert must in p, must


def test_prompt_is_short_for_cpu_only_pcs():
    # cada token do prompt custa tempo de processamento numa conversa nova em PC só com CPU
    assert len(BASE_SYSTEM_PROMPT.split()) <= 200


def test_every_mode_uses_the_base_prompt():
    assert system_prompt(get_mode("equilibrado")).startswith(BASE_SYSTEM_PROMPT)
