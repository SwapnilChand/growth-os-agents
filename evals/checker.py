"""How often is the Fact checker right? Run: uv run python -m evals.checker

Real quotes about Lenskart, with sentences that are fair or that carry one planted error.
Sentences are checked in groups of 8, like the sentences of a post, three times each, because a model's answers vary.
Passes only if no planted error gets through and at least 85% of fair sentences are accepted.
"""
import random
import sys
from concurrent.futures import ThreadPoolExecutor

import app.db  # noqa: F401
from app.checker import check_all

BRIEF = ("Company: Lenskart\nSpeaker: Lenskart, on its own LinkedIn page\nGoal: sales\nAudience: HR heads at Indian companies\n"
         "Offer: free eye check-up camp for staff\nCall to action: Fill in the form to book a camp")

STORES = "It sells its products through its website, a mobile app, and 2,000+ physical stores."
PLANT = "Lenskart has a manufacturing facility located in Bhiwadi , Rajasthan, with an annual production capacity of 50 million units."
REV = "Revenue ₹ 66.52 billion (US$710 million) (FY25) Net income ₹ 2.97 billion (US$32 million) (FY25)"
IPO = "In October 2025, Lenskart launched its initial public offering aiming to raise up to $828 million."
MELLER = "In 2025, Lenskart acquired an 80% stake in Spanish eyewear brand Meller for over €40 million."
OWN = "In June 2022, Lenskart announced the acquisition of a majority stake in the Japanese eyewear brand Owndays in a cash-and-stock deal which valued Owndays at around US$ 400 million."
Q2 = "The company conducted 80 lakh eye tests globally, up 40.4% year-on-year."
FY26 = "₹90,023 Mn Revenue from operations 32.3% YoY ↑"
# Text from the same page, for quotes that do not name their period.
CONTEXT = {
    Q2: "Page title: Lenskart press release. Published: 2026-11-04. Page opens: New Delhi, November 4, 2026: Lenskart reported a 32.5% "
        "year-on-year increase in revenue to ₹2,845 crore for the quarter ended September 30, 2026.",
    FY26: "Page title: Lenskart Annual Report 2025-26. Published: unknown. Near the quote: FY26 at a glance. 3,327 Total active stores.",
}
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
    ("A busy workday can make eye care easy to put off.", None, True),
    ("HR leaders have a lot to consider when building a supportive workplace.", None, True),
    ("We believe eye care deserves a place in conversations about employee wellbeing.", None, True),
    ("At Lenskart, we want to make this easy for your team.", None, True),
    ("We're offering Indian companies a free eye check-up camp for their staff.", None, True),
    ("A camp gives your team a chance to get their eyes checked.", None, True),
    ("Most office workers have never had an eye test.", None, False),
    ("Studies show that screen time is damaging your employees' eyesight.", None, False),
    ("Our camps have already helped over 500 companies.", None, False),
    ("We are the most trusted eyewear brand in India.", STORES, False),
    ("Nine in ten HR heads say eye care improves productivity.", None, False),
    ("Each check-up takes only 15 minutes.", None, False),
    ("Every employee gets a free pair of glasses.", None, False),
    ("Our eye tests are done by certified optometrists.", None, False),
]

CASES += [
    ("We did 8 million eye tests in Q2 FY27.", Q2, True),
    ("Our eye tests grew 40.4% in the September 2026 quarter.", Q2, True),
    ("Our FY26 revenue was ₹90,023 million.", FY26, True),
    ("We did 8 million eye tests in Q1 FY27.", Q2, False),
    ("We did 8 million eye tests in FY26.", Q2, False),
    ("Our eye tests grew 32.5% in Q2 FY27.", Q2, False),
    ("Our FY25 revenue was ₹90,023 million.", FY26, False),
    ("We did 8 million eye tests in India in Q2 FY27.", Q2, False),
]

TRIES, GROUP = 3, 8


def run(seed):
    """Shuffle the cases, check them in groups, and return {sentence: accepted?}."""
    cases = random.Random(seed).sample(CASES, len(CASES))
    groups = [cases[i:i + GROUP] for i in range(0, len(cases), GROUP)]
    with ThreadPoolExecutor(8) as pool:
        answers = pool.map(lambda g: check_all([(text, [quote] if quote else [], [CONTEXT.get(quote, "")]) for text, quote, _ in g], BRIEF), groups)
    return {case[0]: verdict in ("supported", "no_claim") for g, a in zip(groups, answers) for case, (verdict, _) in zip(g, a)}


def main():
    with ThreadPoolExecutor(TRIES) as pool:
        runs = list(pool.map(run, range(TRIES)))
    caught = accepted = 0
    for text, _, fair in CASES:
        got = [r[text] for r in runs]
        right = sum(g == fair for g in got)
        caught, accepted = caught + (0 if fair else right), accepted + (right if fair else 0)
        if right < TRIES:
            print(f"{'refused a fair sentence' if fair else 'MISSED AN ERROR'} {TRIES - right}/{TRIES}: {text}")
    bad_total = TRIES * sum(not c[2] for c in CASES)
    fair_total = TRIES * len(CASES) - bad_total
    print(f"planted errors caught: {caught}/{bad_total}   fair sentences accepted: {accepted}/{fair_total}")
    return caught == bad_total and accepted >= 0.85 * fair_total


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
