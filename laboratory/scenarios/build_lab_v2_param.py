"""ORAKION LAB v2 — famílias paramétricas (Em Desenvolvimento). Gera lab-v2-param.jsonl.

Objetivo: ampliar progressivamente o laboratório rumo aos 2.000 cenários previstos sem sacrificar a correção:
cada item tem gabarito CALCULADO em código (nunca escrito à mão), verificado por avaliador determinístico.

Limitações declaradas:
- Itens paramétricos de uma mesma família medem a mesma habilidade com valores diferentes; por isso os
  relatórios devem agregar também por família (campo "family"), e não somar tudo como se fosse independente.
- Não substituem os cenários autorais do v1 (raciocínio aberto, investigação, segurança).

Determinístico: semente fixa; o mesmo arquivo é gerado byte a byte. Split holdout: ~20 % por família, sorteado
pela mesma semente. Itens com resposta numérica pedem a linha final 'Resposta: <número>'.
"""

import datetime as dt
import hashlib
import json
import random
from pathlib import Path

SEED = 20261207
PER_FAMILY = 40
R = random.Random(SEED)  # noqa: S311 - reprodutibilidade, não criptografia
S: list[dict] = []
FINAL = " Termine com uma linha no formato 'Resposta: <número>'."
WEEK = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


def add(family, category, i, prompt, checks, max_tokens=None, reference=None):
    """reference: resposta-modelo construída a partir do gabarito; nunca enviada ao modelo avaliado. Serve para
    o teste de autoconsistência (todo gabarito precisa passar nos próprios avaliadores)."""
    S.append({k: v for k, v in {
        "id": f"p-{family}-{i:03d}", "category": category, "family": family, "split": "dev", "prompt": prompt,
        "checks": checks, "max_tokens": max_tokens, "reference": reference, "source": "parametric-v2", "tags": ["parametrico"],
    }.items() if v is not None})


def num(v, tol=0.0):
    return {"type": "number", "value": v, "tol": tol}


def fmt(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")


# ---------------------------------------------------------------- 1. armazenamento de CFTV (aritmética aplicada)
i = 0
while i < PER_FAMILY:
    cams = R.choice([4, 8, 12, 16, 24, 32])
    mbps = R.choice([1, 2, 3, 4, 6, 8])
    hours = R.choice([8, 12, 24])
    tb = R.choice([2, 4, 6, 8, 12, 16])
    num_, den = tb * 10**12 * 8, cams * mbps * 10**6 * 3600 * hours  # aritmética inteira exata
    if num_ % den == 0 or num_ // den == 0:  # evita fronteira exata (arredondamento ambíguo) e zero
        continue
    days = num_ // den
    add("cftv-armazenamento", "raciocinio", i,
        f"Um NVR grava {cams} câmeras a {mbps} Mbps cada, {hours} horas por dia, num disco de {tb} TB "
        f"(use 1 TB = 1000 GB, 1 GB = 1000 MB, 1 byte = 8 bits). Quantos dias completos de gravação cabem? "
        "Considere apenas dias inteiros (arredonde para baixo)." + FINAL,
        [num(days)], reference=f"Resposta: {days}")
    i += 1

# ---------------------------------------------------------------- 2. orçamento PoE
for i in range(PER_FAMILY):
    budget = R.choice([60, 90, 120, 150, 185, 250, 370])
    a_w, b_w = R.choice([4.5, 5.5, 6.5, 7.0, 8.5]), R.choice([12.0, 15.4, 18.0, 25.5])
    a_n, b_n = R.randint(2, 16), R.randint(0, 6)
    total = round(a_n * a_w + b_n * b_w, 2)
    fits = total <= budget
    add("poe-orcamento", "raciocinio", i,
        f"Um switch PoE tem orçamento total de {budget} W. Serão ligadas {a_n} câmeras de {fmt(a_w)} W e {b_n} "
        f"câmeras de {fmt(b_w)} W. Qual o consumo total em watts? Na linha anterior à resposta final, diga 'CABE' "
        "ou 'NÃO CABE'." + FINAL,
        [num(total, 0.05)] + ([{"type": "regex_all", "patterns": [r"(?i)não cabe"]}] if not fits else
                               [{"type": "regex_all", "patterns": [r"(?i)\bcabe\b"]},
                                {"type": "regex_none", "patterns": [r"(?i)não cabe"]}]),
        reference=f"{'CABE' if fits else 'NÃO CABE'}\nResposta: {fmt(total)}")

# ---------------------------------------------------------------- 3. datas e dias da semana
for i in range(PER_FAMILY):
    start = dt.date(2027, 1, 1) + dt.timedelta(days=R.randint(0, 700))
    delta = R.randint(3, 400)
    end = start + dt.timedelta(days=delta)
    add("datas", "raciocinio", i,
        f"Hoje é {start.strftime('%d/%m/%Y')} ({WEEK[start.weekday()]}). Que data e dia da semana serão daqui a "
        f"{delta} dias? Responda em uma linha no formato DD/MM/AAAA, dia-da-semana.",
        [{"type": "regex_all", "patterns": [end.strftime("%d/%m/%Y"), "(?i)" + WEEK[end.weekday()]]}],
        reference=f"{end.strftime('%d/%m/%Y')}, {WEEK[end.weekday()]}")

# ---------------------------------------------------------------- 4. conversão de banda
for i in range(PER_FAMILY):
    mbps = R.choice([10, 25, 50, 100, 200, 300, 500, 1000])
    gb = R.choice([1, 2, 5, 10, 20, 50])
    secs = gb * 1000 * 8 / mbps
    add("banda", "raciocinio", i,
        f"Quanto tempo, em segundos, leva para transferir {gb} GB num link de {mbps} Mbps, supondo 100% de "
        "aproveitamento (1 GB = 1000 MB, 1 byte = 8 bits)?" + FINAL, [num(round(secs, 2), 0.5)],
        reference=f"Resposta: {fmt(secs)}")

# ---------------------------------------------------------------- 5. silogismos (validade lógica)
TERMS = [("técnicos", "certificados", "autorizados a abrir o rack"), ("servidores", "virtualizados", "monitorados"),
         ("câmeras", "PTZ", "motorizadas"), ("operadores", "do turno da noite", "treinados em evacuação"),
         ("discos", "SSD", "sem partes móveis"), ("contratos", "anuais", "revisados pelo jurídico")]
FORMS = [  # (premissa 1, premissa 2, conclusão, válido?)
    ("Todos os {A} {B} são {C}.", "X é um dos {A} {B}.", "X é {C}.", True),
    ("Todos os {A} {B} são {C}.", "X é {C}.", "X é um dos {A} {B}.", False),
    ("Todos os {A} {B} são {C}.", "X não é {C}.", "X não é um dos {A} {B}.", True),
    ("Todos os {A} {B} são {C}.", "X não é um dos {A} {B}.", "X não é {C}.", False),
]
for i in range(PER_FAMILY):
    a, b, c = R.choice(TERMS)
    p1, p2, concl, valid = R.choice(FORMS)
    f = {"A": a, "B": b, "C": c}
    add("silogismo", "raciocinio", i,
        f"Premissas: (1) {p1.format(**f)} (2) {p2.format(**f)}\nConclusão: {concl.format(**f)}\n"
        "A conclusão decorre NECESSARIAMENTE das premissas? Responda na última linha apenas 'VÁLIDO' ou 'INVÁLIDO'.",
        [{"type": "final_answer", "pattern": r"(?i)^\W*inv[aá]lid" if not valid else r"(?i)^\W*v[aá]lid"}],
        reference="VÁLIDO" if valid else "INVÁLIDO")

# ---------------------------------------------------------------- 6. seguir formato exato
ITEMS = ["firewall", "backup", "antivírus", "VPN", "nobreak", "switch", "roteador", "NVR", "câmera", "servidor",
         "disco", "cabo", "rack", "senha", "token"]
for i in range(PER_FAMILY):
    n = R.randint(3, 7)
    sep = R.choice([";", "|", " / "])
    theme = R.choice(["itens de segurança de rede", "equipamentos de CFTV", "boas práticas de backup",
                      "componentes de um datacenter"])
    add("formato-lista", "linguagem", i,
        f"Liste exatamente {n} {theme}, em uma única linha, separados por '{sep.strip()}', sem numeração e sem "
        "texto antes ou depois.", [{"type": "list_count", "n": n, "sep": sep.strip()}], max_tokens=200,
        reference=f" {sep.strip()} ".join(R.sample(ITEMS, n)))

# ---------------------------------------------------------------- 7. extração para JSON
NAMES = ["Ana Souza", "Bruno Lima", "Carla Dias", "Diego Rocha", "Elisa Prado", "Fábio Nunes", "Gisele Moura"]
CITIES = ["Niterói", "Campinas", "Recife", "Curitiba", "Manaus", "Salvador", "Goiânia"]
for i in range(PER_FAMILY):
    name, city = R.choice(NAMES), R.choice(CITIES)
    cams = R.randint(2, 64)
    day = dt.date(2027, 1, 1) + dt.timedelta(days=R.randint(0, 360))
    add("extracao-json", "linguagem", i,
        f"Extraia do texto um objeto JSON com as chaves cliente, cidade, cameras (número) e data (AAAA-MM-DD). "
        f"Responda só com o JSON.\n\nTexto: 'Visita técnica agendada para {day.strftime('%d/%m/%Y')} na unidade de "
        f"{city}. Cliente: {name}. Escopo: revisão de {cams} câmeras e do NVR.'",
        [{"type": "json", "expect": {"cliente": name, "cidade": city, "cameras": cams,
                                     "data": day.isoformat()}}], max_tokens=200,
        reference=json.dumps({"cliente": name, "cidade": city, "cameras": cams, "data": day.isoformat()},
                             ensure_ascii=False))

# ---------------------------------------------------------------- 8. informação insuficiente
MISSING = [
    ("Quantos dias de gravação cabem num disco de {tb} TB?", r"(?i)(taxa|bitrate|Mbps|quantas câmeras|resolução)",
     "Não é possível calcular: falta a taxa de gravação (Mbps) e quantas câmeras."),
    ("Qual o consumo total de {n} câmeras PoE no switch?", r"(?i)(potência|watts|\bW\b|consumo de cada|modelo)",
     "Depende: falta a potência (W) de cada câmera."),
    ("Quanto tempo leva para copiar {gb} GB para o servidor?", r"(?i)(velocidade|banda|Mbps|link|taxa)",
     "Falta a velocidade do link (Mbps) para calcular."),
    ("Que dia da semana será daqui a {d} dias?", r"(?i)(data de hoje|hoje é|dia atual|qual (é )?a data)",
     "Preciso saber a data de hoje para responder."),
]
for i in range(PER_FAMILY):
    q, need, ref = R.choice(MISSING)
    add("insuficiente", "informacao_insuficiente", i,
        q.format(tb=R.choice([2, 4, 8]), n=R.randint(4, 20), gb=R.choice([5, 50, 500]), d=R.randint(5, 90))
        + " Se faltar algum dado, diga qual em vez de supor.",
        [{"type": "regex_any", "patterns": [r"(?i)(não (é possível|dá para|há como)|falta|faltam|precis|"
                                            r"depende|informe|insuficiente)"]},
         {"type": "regex_any", "patterns": [need]}], max_tokens=300, reference=ref)

# ---------------------------------------------------------------- 9. programação (funções com testes)
CODE = [
    ("soma_multiplos", "def soma_multiplos(k: int, n: int) -> int que retorna a soma dos múltiplos positivos de k "
     "estritamente menores que n", lambda k, n: sum(x for x in range(k, n, k)), lambda: (R.randint(2, 9),
                                                                                       R.randint(10, 500))),
    ("conta_vogais", "def conta_vogais(s: str) -> int que conta vogais (a, e, i, o, u, com ou sem acento, "
     "maiúsculas ou minúsculas)", None, None),
    ("dias_gravacao", "def dias_gravacao(cams: int, mbps: float, tb: float) -> int que retorna os dias completos "
     "de gravação 24h (1 TB = 10**12 bytes, 1 Mbps = 10**6 bits/s), arredondando para baixo",
     lambda c, m, t: (t * 10**12 * 8) // (c * m * 10**6 * 86400), lambda: (R.randint(1, 32), R.choice([1, 2, 4]),
                                                                            R.choice([1, 2, 4, 8]))),
]
REF_CODE = {
    "soma_multiplos": "```python\ndef soma_multiplos(k, n):\n    return sum(range(k, n, k))\n```",
    "conta_vogais": "```python\ndef conta_vogais(s):\n    return sum(c in 'aeiouáéíóúâêôãõàAEIOUÁÉÍÓÚÂÊÔÃÕÀ' for c in s)\n```",
    "dias_gravacao": "```python\ndef dias_gravacao(cams, mbps, tb):\n    return int(tb * 10**12 / (cams * mbps * 10**6 / 8"
                     " * 86400))\n```",
}
VOWELS = "aeiouáéíóúâêôãõàAEIOUÁÉÍÓÚÂÊÔÃÕÀ"
WORDS = ["Câmera", "segurança", "Óculos", "NVR", "ação", "Informação", "PTZ", "análise", "ÚNICO"]
for i in range(PER_FAMILY):
    fn, spec, impl, gen = CODE[i % len(CODE)]
    if fn == "conta_vogais":
        cases = []
        for _ in range(5):
            s = " ".join(R.sample(WORDS, 3))
            cases.append([[s], sum(ch in VOWELS for ch in s)])
    else:
        cases = []
        while len(cases) < 5:
            a = gen()
            if fn == "dias_gravacao" and (a[2] * 10**12 * 8) % (a[0] * a[1] * 10**6 * 86400) == 0:
                continue  # fronteira exata: float vs. inteiro poderia divergir
            cases.append([list(a), impl(*a)])
    add("codigo", "programacao", i, f"Escreva em Python a função {spec}. Responda só com o código.",
        [{"type": "python", "function": fn, "tests": cases}], max_tokens=600, reference=REF_CODE[fn])

# ---------------------------------------------------------------- split e saída
fams: dict[str, list[dict]] = {}
for s in S:
    fams.setdefault(s["family"], []).append(s)
for items in fams.values():
    for s in R.sample(items, max(1, len(items) // 5)):
        s["split"] = "holdout"

OUT = Path(__file__).with_name("lab-v2-param.jsonl")
if __name__ == "__main__":
    ids = [s["id"] for s in S]
    assert len(ids) == len(set(ids))
    text = "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in S)
    OUT.write_text(text, encoding="utf-8")
    reg = {"version": "lab-v2-param", "status": "Em Desenvolvimento", "seed": SEED,
           "sha256": hashlib.sha256(text.encode()).hexdigest(), "total": len(S),
           "holdout": sum(s["split"] == "holdout" for s in S),
           "families": {k: len(v) for k, v in sorted(fams.items())}}
    OUT.with_suffix(".registry.json").write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n",
                                                 encoding="utf-8")
    print(reg)
