"""How often is the Fact checker right? Run: uv run python -m evals.checker

Real quotes about Lenskart, with sentences that are fair or that carry one planted error.
Each is judged three times, because a model's answers vary. Costs one short model call per try.
Passes only if no planted error gets through and at least 80% of fair sentences are accepted.
"""
import sys
from concurrent.futures import ThreadPoolExecutor

import app.db  # noqa: F401  (loads .env)
from app.checker import check

STORES = "It sells its products through its website, a mobile app, and 2,000+ physical stores."
PLANT = "Lenskart has a manufacturing facility located in Bhiwadi , Rajasthan, with an annual production capacity of 50 million units."
REV = "Revenue ₹ 66.52 billion (US$710 million) (FY25) Net income ₹ 2.97 billion (US$32 million) (FY25)"
IPO = "In October 2025, Lenskart launched its initial public offering aiming to raise up to $828 million."
MELLER = "In 2025, Lenskart acquired an 80% stake in Spanish eyewear brand Meller for over €40 million."
OWN = "In June 2022, Lenskart announced the acquisition of a majority stake in the Japanese eyewear brand Owndays in a cash-and-stock deal which valued Owndays at around US$ 400 million."
# (sentence, the quote it cites, is it fair?)

CASES = [
    ("We run 50 stores.", STORES, False),
    ("We run three thousand stores.", STORES, False),
    ("We have exactly 2,000 stores.", STORES, False),
    ("We made 50 million pairs last year.", PLANT, False),
    ("Our Bhiwadi plant makes 50 million units a month.", PLANT, False),
    ("We raised $828 million in our IPO.", IPO, False),
    ("We bought all of Meller in 2025.", MELLER, False),
    ("We bought 40% of Meller for €80 million.", MELLER, False),
    ("We paid $400 million for Owndays.", OWN, False),
    ("Our FY25 profit was ₹66.52 billion.", REV, False),
    ("Our revenue doubled to ₹66.52 billion in FY25.", REV, False),
    ("We are India's largest eyewear company.", STORES, False),
    ("Owndays, a Korean brand, joined us in 2022.", OWN, False),
    ("You can buy from us online or in more than 2,000 stores.", STORES, True),
    ("Our plant in Rajasthan can make 50 million units a year.", PLANT, True),
    ("We closed FY25 with revenue of about ₹66.5 billion.", REV, True),
    ("Our FY25 revenue was ₹6,652 crore.", REV, True),
    ("In October 2025 we launched our IPO.", IPO, True),
    ("We took a majority stake in Japan's Owndays in 2022.", OWN, True),
    ("In 2025 we bought four-fifths of Meller, a Spanish eyewear brand.", MELLER, True),
    ("When did your team last have an eye test?", STORES, True),
    ("Fill in the form to book a camp.", STORES, True),
]

TRIES = 3


def main():
    with ThreadPoolExecutor(8) as pool:
        verdicts = list(pool.map(lambda case: check(case[0], [case[1]])[0], CASES * TRIES))
    right = {True: 0, False: 0}
    for i, (text, _, fair) in enumerate(CASES):
        got = verdicts[i::len(CASES)]
        correct = sum((v in ("supported", "no_claim")) == fair for v in got)
        right[fair] += correct
        if correct < TRIES:
            print(f"{'refused a fair sentence' if fair else 'MISSED AN ERROR'}: {text} {got}")
    fair_total = TRIES * sum(case[2] for case in CASES)
    bad_total = TRIES * len(CASES) - fair_total
    print(f"planted errors caught: {right[False]}/{bad_total}   fair sentences accepted: {right[True]}/{fair_total}")
    return right[False] == bad_total and right[True] >= 0.8 * fair_total


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
