"""Isolated matched parser and follow-up probes. Zero model or network calls."""

import json
from fractions import Fraction
from statistics import median
from time import perf_counter_ns

from safe_entrypoint import enable_isolation

enable_isolation()

from friday.cognition.reasoning import Reasoner  # noqa: E402
from friday.cognition.reasoning_contracts import CalculationContext  # noqa: E402
from friday.network.search import DuckDuckGoSearchProvider  # noqa: E402

PAGE = """<div class="result"><a class="result__a" href="https://journal.example/a">Aster</a>
<time itemprop="datePublished" datetime="2026-04-14"></time>
<a class="result__snippet">Mira Vale is the <b>CEO</b> of <b>Aster</b>.</a></div>"""


def sample(operation):
    elapsed = []
    correct = 0
    for index in range(501):
        start = perf_counter_ns()
        ok = operation()
        duration = perf_counter_ns() - start
        if index:
            elapsed.append(duration / 1e6)
            correct += int(ok)
    return [round(median(elapsed), 5), round(sorted(elapsed)[474], 5), correct]


def run():
    reasoner = Reasoner()
    context = CalculationContext(Fraction(280), None, 60)

    def follow(text):
        result = reasoner.reason_explicit(text, context=context, now=3)
        return result is not None and result.value == 287

    def parse():
        rows = DuckDuckGoSearchProvider.parse_html_results(PAGE)
        return len(rows) == 1 and rows[0].snippet == "Mira Vale is the CEO of Aster."

    print(json.dumps({"context": sample(lambda: follow("Ab isme 7 add karo")),
                      "phonetic": sample(lambda: follow("अब इसमें सात एड़ करो")),
                      "html": sample(parse)}))


if __name__ == "__main__":
    run()
