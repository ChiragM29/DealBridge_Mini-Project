"""Contract clause checker (B5): finds risky clauses, and clauses that should be there but are missing, in a supply contract.

The checker reads a contract the way a careful person would: it splits the text into numbered clauses, and for each of the
risks in data/contract_playbook.txt (K1 to K12) it looks for the words that make a clause risky and for the words that make
a similar-looking clause safe ("liability is unlimited" against "liability shall not exceed ..."; "renews automatically"
against "does not renew automatically"). Two risks are about what is *not* in the contract: no late-payment interest (K4)
and no limit on liability (K11).

Payment terms (K7) are checked against the handbooks themselves: paying sooner than 45 days or giving more than 20% in
advance breaks B3 or B4 (the buyer is exposed); payment later than 60 days breaks S4 (the seller is exposed).

The checker only advises. A finding says what is risky, who it exposes, why, and what safer wording looks like; the people
decide whether to sign.

The keyword checks need no language model and give the same findings every time, but they only know the wordings they were
built around. A language model can read the contract as well (check_contract(..., llm=...)): it understands other wordings, but
it is never trusted. It must quote the sentence it flags, a finding whose words are not in that clause is dropped, the severity,
the side exposed and the advice come from the playbook, and the payment limits are applied here to the numbers it read.
"""
import re
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from pathlib import Path

PLAYBOOK_PATH = Path(__file__).parent / "data" / "contract_playbook.txt"
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
BUYER_MIN_PAYMENT_DAYS, BUYER_MAX_ADVANCE_PERCENT, SELLER_MAX_PAYMENT_DAYS = 45, 20.0, 60  # B3, B4, S4


# ------------------------------------------------------------------------------------------------ the playbook

@dataclass(frozen=True)
class Entry:
    risk: str  # "K3"
    title: str
    severity: str
    exposes: str
    why: str
    fix: str


def load_playbook(path: Path = PLAYBOOK_PATH) -> dict[str, Entry]:
    """Read the K1 to K12 entries of the playbook file."""
    entries = {}
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf8")):
        lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]
        head = re.match(r"^(K\d+)\.\s+(.+?)\.?$", lines[0]) if lines else None
        if not head:
            continue
        body = " ".join(lines[1:])
        severity = re.search(r"Severity:\s*(\w+)", body).group(1).lower()
        exposed = re.search(r"Exposes:\s*([^.]*)", body).group(1).lower()
        exposes = "both" if "both" in exposed or ("buyer" in exposed and "seller" in exposed) else "buyer" if "buyer" in exposed else "seller"
        why = re.search(r"Why:\s*(.*?)\s*(?:Safer wording:|$)", body).group(1)
        fix = re.search(r"Safer wording:\s*(.*)$", body).group(1)
        entries[head.group(1)] = Entry(head.group(1), head.group(2), severity, exposes, why, fix)
    return entries


# ------------------------------------------------------------------------------------------------ clauses

@dataclass(frozen=True)
class Clause:
    number: int
    heading: str
    text: str


@dataclass(frozen=True)
class Finding:
    risk: str  # K1 to K12
    title: str
    severity: str  # high, medium or low
    exposes: str  # buyer, seller or both
    clause: int | None  # clause number; None when the clause is missing
    heading: str
    excerpt: str  # the sentence that raised it, or what is missing
    why: str
    fix: str
    rule: str = ""  # handbook rule the clause conflicts with, for example "B3"
    missing: bool = False
    source: str = "rules"  # "rules", "language model" or "both"


FLAT_LINE = 1200  # a line this long is a whole page or more: text taken from a PDF that lost its line breaks
PASSAGE_CHARS = 900  # the size of the passages a flattened contract without clause numbers is cut into
INLINE_NUMBER = re.compile(r"(?:^|(?<=[.:;)\]\"'”]) )(\d{1,2})\.\s+(?=[A-Z(\"“])")


def split_clauses(text: str) -> list[Clause]:
    """Split a contract into numbered clauses. A line such as "7. Term and Renewal" starts one; so does "7. Term. The text ...".
    Text taken from a PDF often comes as one long line per page with the clause numbers inside it ("... agree as follows: 1. All
    capitalized terms ... 2. The supply terms ..."), as in the real contracts of CUAD (eval_cuad.py). Then the numbers are found
    inside the text, in order; if there are none, the text is cut into short passages, so every part of it is still checked."""
    clauses = _split_lines(text)
    if sum(1 for c in clauses if c.number) >= 3 or max((len(line) for line in text.splitlines()), default=0) < FLAT_LINE:
        return clauses
    inline = _split_inline(text)
    return inline if sum(1 for c in inline if c.number) >= 3 else _split_passages(text)


def _heading(s: str) -> str:
    m = re.match(r"([A-Z][A-Za-z ,&'/-]{2,60}?)\.\s", s)  # "Term and Renewal. " or "DEFINITIONS. "
    return m.group(1) if m else " ".join(s.split()[:6])


def _split_inline(text: str) -> list[Clause]:
    """Clauses of a flattened contract: "1. ", "2. ", "3. " ... in order, found inside the text."""
    flat = " ".join(text.split())
    out, number, start, heading = [], 0, 0, "Preamble"
    for m in INLINE_NUMBER.finditer(flat):
        if int(m.group(1)) != number + 1:
            continue  # "Section 3. above" or a stray number: only the next clause number in order starts a clause
        out.append(Clause(number, heading, flat[start:m.start()].strip()))
        number, start = int(m.group(1)), m.end()
        heading = _heading(flat[start:start + 120])
    out.append(Clause(number, heading, flat[start:].strip()))
    return [c for c in out if c.text or c.number]


def _split_passages(text: str, size: int = PASSAGE_CHARS) -> list[Clause]:
    """A flattened contract with no clause numbers at all, cut into numbered passages of about `size` characters at sentence ends."""
    out, buf = [], []
    for s in sentences(" ".join(text.split())):
        buf.append(s)
        if sum(len(x) for x in buf) >= size:
            out.append(Clause(len(out) + 1, f"Part {len(out) + 1}", " ".join(buf)))
            buf = []
    if buf:
        out.append(Clause(len(out) + 1, f"Part {len(out) + 1}", " ".join(buf)))
    return out


def _split_lines(text: str) -> list[Clause]:
    """Clauses that start on their own line: "7. Term and Renewal" or "7. Term. The text ..."."""
    clauses: list[Clause] = []
    number, heading, body = 0, "Preamble", []
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^(\d{1,2})[.)]\s+(\S.*)$", line)
        if m and int(m.group(1)) == number + 1:
            if body or number:
                clauses.append(Clause(number, heading, " ".join(body).strip()))
            number, rest = int(m.group(1)), m.group(2).strip()
            inline = re.match(r"^([A-Z][^.]{2,60})\.\s+(\S.*)$", rest)
            if len(rest.split()) > 9 and inline:  # "7. Term and Renewal. This Agreement ..."
                heading, body = inline.group(1), [inline.group(2)]
            else:
                heading, body = rest, []
        elif line:
            body.append(line)
    clauses.append(Clause(number, heading, " ".join(body).strip()))
    return [c for c in clauses if c.text or c.number]


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z\"(])", text) if s.strip()]


def _first(text: str, pattern: str) -> str:
    """The sentence of a clause in which the pattern is found."""
    for s in sentences(text):
        if re.search(pattern, s, re.I):
            return s
    return text[:200]


# ------------------------------------------------------------------------------------------------ the detectors

# "including, without limitation, ..." and "including but not limited to ..." only introduce a list: they say nothing about liability
# (found on the real CUAD contracts, where they caused nearly every false alarm of K1)
UNLIMITED = r"\bunlimited\b|without (?:any )?limit(?!ation)|no (?:limit|cap|ceiling|maximum)\b|not (?:be )?(?:limited|capped)(?! to\b)|uncapped"
LIABILITY_CONTEXT = r"liab|loss|damage|costs?\b|expense|responsib"
CAP_WORDS = r"(?:shall|will|does|do|can|may) not exceed|(?:is|are|be) (?:limited|capped) to|\blimited to\b|capped at|\bcap of\b|maximum liability|aggregate liability"
MUTUAL = r"either party|each party|both parties|any party|a party (?:may|shall|that)|the parties"
RENEWAL = (r"renew(?:s|ed)?\s+automatically|automatic(?:ally)?\s+(?:renew|extend|continu)|automatically\s+(?:renew|extend|continu)"
           r"|auto-?renew|deemed\s+(?:to be\s+)?renewed|is\s+automatically\s+extended"
           # the evergreen wordings of real contracts, with no "automatically": the term goes on unless someone gives notice
           r"|(?:renew|extend|continue)(?:s|ed)?\s+(?:in (?:full )?(?:force and )?effect\s+)?(?:thereafter\s+)?for\s+(?:an?\s+)?"
           r"(?:additional|successive|further|subsequent)\s+(?:\w+[- ])?(?:\w+\s+)?(?:terms?|periods?|years?)"
           r"|notice of (?:its )?(?:intention )?(?:not to renew|non-?renewal)")
PRICE_VERBS = r"revis|chang|increas|vary|varies|adjust|modif|amend"
PRICE_FREEDOM = r"at any time|sole discretion|from time to time|without (?:prior )?(?:notice|consent)|unilateral|whenever|as it (?:sees fit|decides|determines)"
PRICE_PROTECTION = r"stay fixed|remain fixed|fixed for|only by (?:a )?written (?:amendment|agreement)|unless the customer has agreed|with the customer's (?:prior )?(?:written )?consent|firm for"
EXCLUSIVE = r"exclusiv\w*\b(?!\s+jurisdiction)|sole supplier|all (?:its|of its) requirements|minimum (?:annual |yearly )?(?:purchase|order|quantity|commitment)|take-or-pay|whether or not it orders"
NOT_EXCLUSIVE = r"non-exclusive|not exclusive|free to source|no minimum|not bound to a minimum"
OPEN_CHARGES = (r"(?:additional|other|further|extra)\s+(?:charges|fees|costs)|add\s+(?:charges|fees|costs)|at actuals|"
                r"(?:charges|fees|costs)\s+(?:that|which)\s+the\s+supplier\s+(?:notifies|decides|determines)|as (?:it|the supplier) (?:decides|determines|notifies)")
NO_EXTRA = r"no other charges?|all-inclusive|only the prices|inclusive of|include[sd]? delivery"
DISCLAIMER = r"\bas[- ]is\b|no warranty|disclaims? all warranties|without (?:any )?warrant|warranties[^.]{0,30}(?:excluded|disclaimed)"
WARRANTY_GIVEN = r"warrants? that|carry a warranty|warranty of \d+"
INDIAN_LAW = {"india", "karnataka", "indian"}
LATE_WORDS = r"interest|late[- ]payment|late fee|overdue|penalt|delayed payment|late charge"
LATE_WAIVER = r"(?:shall|will) not charge (?:any )?(?:interest|penalt|late)|no (?:late fee|interest|penalty|late[- ]payment)|without (?:any )?(?:interest|penalty)"


def _finding(playbook, risk, clause, excerpt, severity=None, exposes=None, rule="", missing=False, why=None, source="rules") -> Finding:
    e = playbook[risk]
    return Finding(risk, e.title, severity or e.severity, exposes or e.exposes, None if missing else clause.number,
                   "" if missing else clause.heading, excerpt, why or e.why, e.fix, rule, missing, source)


def _renewal_severity(months: int, notice_days: int) -> str:
    """K3 is high when the renewal term is 24 months or more or the notice needed is 90 days or more."""
    return "high" if notice_days >= 90 or months >= 24 else "medium"


def _payment_findings(pb, clause, excerpt, days, advance, source="rules") -> list[Finding]:
    """Check a payment clause's numbers against the handbooks: B3 (no sooner than 45 days), S4 (no later than 60), B4 (advance at most 20%)."""
    found = []
    if days is not None and days < BUYER_MIN_PAYMENT_DAYS:
        found.append(_finding(pb, "K7", clause, excerpt, exposes="buyer", rule="B3", source=source,
                              why=f"Payment within {days:g} days is sooner than the 45 days the buyer handbook allows (B3)."))
    elif days is not None and days > SELLER_MAX_PAYMENT_DAYS:
        found.append(_finding(pb, "K7", clause, excerpt, exposes="seller", rule="S4", source=source,
                              why=f"Payment {days:g} days after delivery is later than the 60 days the seller handbook allows (S4)."))
    if advance is not None and advance > BUYER_MAX_ADVANCE_PERCENT:
        found.append(_finding(pb, "K7", clause, excerpt, exposes="buyer", rule="B4", source=source,
                              why=f"An advance of {advance:g}% is more than the 20% the buyer handbook allows (B4)."))
    return found


def _unlimited_liability(c, pb):
    t = c.text.lower()
    if re.search(LIABILITY_CONTEXT, t) and re.search(UNLIMITED, t) and not re.search(CAP_WORDS, t):
        return [_finding(pb, "K1", c, _first(c.text, UNLIMITED))]
    return []


def _broad_indemnity(c, pb):
    t = c.text.lower()
    if re.search(r"indemnif|hold harmless", t) and re.search(r"any and all|all claims|all losses|whatsoever|of any kind|every claim", t) \
            and not re.search(MUTUAL, t):
        return [_finding(pb, "K2", c, _first(c.text, r"indemnif|hold harmless"))]
    return []


def _auto_renewal(c, pb):
    t = c.text.lower()
    for m in re.finditer(RENEWAL, t):
        if re.search(r"\b(?:not|no|never|cannot)\b[^.]{0,25}$", t[:m.start()]):  # "does not renew automatically"
            continue
        renew = re.search(r"(?:periods? of|further|another|additional)\s+(\d+)\s*months?", t[m.start():])
        notice = re.search(r"(\d+)\s*days'?\s*(?:prior\s+|written\s+)*(?:written\s+)?(?:notice|before)|(?:notice|before)[^.]{0,40}?(\d+)\s*days", t)
        months = int(renew.group(1)) if renew else 0
        days = int(next(g for g in notice.groups() if g)) if notice else 0
        return [_finding(pb, "K3", c, _first(c.text, RENEWAL), severity=_renewal_severity(months, days))]
    return []


def _one_sided_termination(c, pb):
    t = c.text.lower()
    if not re.search(r"terminat|cancel", t) or re.search(MUTUAL, t):
        return []
    if re.search(r"only the \w+ may terminate|the \w+ may terminate [^.]{0,60}(?:at any time|without (?:cause|notice|reason))|"
                 r"no right to terminate|not (?:be )?entitled to terminate|bound for the (?:whole|entire) term|(?:shall|may) not terminate", t):
        return [_finding(pb, "K5", c, _first(c.text, r"terminat"))]
    return []


def _price_change(c, pb):
    t = c.text.lower()
    if re.search(r"\b(?:prices?|rates?|fees?)\b", t) and re.search(PRICE_VERBS, t) and re.search(PRICE_FREEDOM, t) and not re.search(PRICE_PROTECTION, t):
        return [_finding(pb, "K6", c, _first(c.text, PRICE_FREEDOM))]
    return []


def _payment_terms(c, pb):
    t = c.text.lower()
    if not re.search(r"\binvoice|\bpayment|\bpay\b", t):
        return []
    days = re.search(r"(?:within|after|in)\s+(\d+)\s*(?:calendar\s*)?days|\bnet\s+(\d+)|(\d+)\s*days\s+(?:after|from|of)", t)
    adv = re.search(r"advance of (\d+(?:\.\d+)?)\s*%|(\d+(?:\.\d+)?)\s*%[^.]{0,40}?(?:in advance|upfront|advance)", t)
    return _payment_findings(pb, c, _first(c.text, r"\d+\s*days|net \d+|advance|upfront"),
                             int(next(g for g in days.groups() if g)) if days else None,
                             float(next(g for g in adv.groups() if g)) if adv else None)


def _exclusivity(c, pb):
    t = c.text.lower()
    if re.search(EXCLUSIVE, t) and not re.search(NOT_EXCLUSIVE, t):
        return [_finding(pb, "K8", c, _first(c.text, EXCLUSIVE))]
    return []


def _open_charges(c, pb):
    t = c.text.lower()
    if re.search(OPEN_CHARGES, t) and not re.search(NO_EXTRA, t):
        return [_finding(pb, "K9", c, _first(c.text, OPEN_CHARGES))]
    return []


def _warranty(c, pb):
    t = c.text.lower()
    if re.search(DISCLAIMER, t) and not re.search(WARRANTY_GIVEN, t):
        return [_finding(pb, "K10", c, _first(c.text, DISCLAIMER))]
    return []


FOREIGN_PLACES = ("england", "united kingdom", "u.k.", "scotland", "wales", "london", "united states", "u.s.a", "usa", "new york", "california",
                  "delaware", "texas", "singapore", "dubai", "abu dhabi", "u.a.e", "uae", "hong kong", "china", "shanghai", "germany", "netherlands",
                  "switzerland", "geneva", "paris", "france", "australia", "sydney", "canada", "japan", "tokyo", "ireland", "dublin")


def _foreign_law(c, pb):
    """A governing law or a court outside India: "laws of England", or a law, court or arbitration clause naming a foreign place."""
    for m in re.finditer(r"laws? of (?:the )?([A-Z][A-Za-z]+(?: [A-Z][A-Za-z]+)*)", c.text):
        if m.group(1).lower() not in INDIAN_LAW:
            return [_finding(pb, "K12", c, _first(c.text, r"laws? of"))]
    t = c.text.lower()
    if re.search(r"\blaw|court|arbitrat|jurisdiction|proceedings|disputes?\b", t) and any(re.search(rf"\b{re.escape(p)}", t) for p in FOREIGN_PLACES):
        return [_finding(pb, "K12", c, _first(c.text, "|".join(re.escape(p) for p in FOREIGN_PLACES)))]
    return []


def _late_waiver(c, pb):
    if re.search(LATE_WAIVER, c.text.lower()):
        return [_finding(pb, "K4", c, _first(c.text, LATE_WAIVER))]
    return []


DETECTORS = (_unlimited_liability, _broad_indemnity, _auto_renewal, _one_sided_termination, _price_change, _payment_terms,
             _exclusivity, _open_charges, _warranty, _foreign_law, _late_waiver)


# ------------------------------------------------------------------------------------------------ the language model's reading

RISK_HELP = {  # what the model is asked to look for; the wording of the answer, severity and advice come from the playbook
    "K1": "a party's liability has no cap, or is said to be unlimited",
    "K2": "one party must compensate the other for any and all claims or losses of any kind, with nothing in return",
    "K3": "the agreement renews itself for a further term unless someone gives notice in time",
    "K4": "the contract says there is no interest, fee or penalty when payment is late",
    "K5": "only one party may terminate, or may do so freely, while the other is bound to the end of the term",
    "K6": "the supplier may change prices or fees on its own, without the customer's agreement",
    "K8": "the customer must buy only from this supplier, or must buy or pay for a minimum quantity",
    "K9": "extra charges that are not listed or capped can be added later by the supplier",
    "K10": "the goods carry no warranty, are sold as they are, or all warranties are excluded",
    "K12": "the contract is governed by a foreign country's law, or disputes go to a foreign court or arbitration",
}
LLM_CHUNK_CHARS = 9000  # about 2,500 tokens of contract per request
LLM_SYSTEM = ("You review supply contracts for the sales and procurement teams of a small company. You report only what the contract "
              "actually says, you never invent clauses or numbers, and you answer with JSON only.")


def llm_prompt(clauses: list[Clause]) -> str:
    contract = "\n\n".join(f"{c.number}. {c.heading}\n{c.text}" for c in clauses if c.number)
    risks = "\n".join(f"{k}: {v}" for k, v in RISK_HELP.items())
    return (
        "Review the numbered contract below. Report a clause only when it clearly matches one of these risks; a clause that is fair "
        "or protects the parties is NOT a risk (for example a cap on liability, or an agreement that does not renew by itself).\n\n"
        f"RISKS\n{risks}\n\n"
        "Also answer:\n"
        "- late_payment_clause: the number of the clause that charges interest or a fee when payment is late, or null if no clause does.\n"
        "- liability_cap_clause: the number of the clause that sets a maximum amount of liability, or null if no clause does.\n"
        "- payment: the clause that says when the customer must pay: {\"clause\": number, \"days\": whole days allowed or null, "
        "\"advance_percent\": percentage to be paid in advance or null}, or null if there is none.\n"
        "- renewal: if the contract renews itself: {\"clause\": number, \"term_months\": months or null, \"notice_days\": days or null}, else null.\n"
        "For every risk you report, copy ONE sentence of that clause exactly as it is written, as \"quote\".\n"
        "Reply with JSON of this shape and nothing else:\n"
        "{\"findings\": [{\"risk\": \"K6\", \"clause\": 3, \"quote\": \"...\"}], \"late_payment_clause\": 6, \"liability_cap_clause\": 10, "
        "\"payment\": {\"clause\": 5, \"days\": 45, \"advance_percent\": null}, \"renewal\": null}\n\n"
        f"CONTRACT\n{contract}\n")


def _normalise(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip(" \"'.,;:")


def _verbatim(quote: str, text: str) -> str | None:
    """The sentence a quote comes from, if the quote really is in the text (spacing, case and end punctuation may differ)."""
    q = _normalise(str(quote))
    if len(q) < 12:
        return None
    for s in sentences(text) or [text]:
        if q in _normalise(s):
            return s
    if q in _normalise(text):
        return text[:300]
    best = max(sentences(text), key=lambda s: SequenceMatcher(None, q, _normalise(s)).ratio(), default="")
    return best if SequenceMatcher(None, q, _normalise(best)).ratio() >= 0.93 else None


def _int(value):
    try:
        return int(float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


def _number(value):
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Review:
    findings: tuple
    late_payment: bool  # a clause was found that charges for late payment
    liability_cap: bool  # a clause was found that caps liability
    rejected: int  # suggestions dropped because they could not be checked against the contract


def check_llm_review(raw: dict, clauses: list[Clause], pb: dict[str, Entry]) -> Review:
    """Keep only what can be checked against the contract text: a real clause, a real risk id and words that really are in the clause.
    Severity, who is exposed and the advice come from the playbook, and payment limits are applied here, not by the model."""
    by_number = {c.number: c for c in clauses if c.number}
    findings, rejected = [], 0
    suggested = raw.get("findings") if isinstance(raw.get("findings"), list) else []
    for item in suggested:
        if not isinstance(item, dict):
            rejected += 1
            continue
        risk, number = str(item.get("risk", "")).upper(), _int(item.get("clause"))
        clause = by_number.get(number)
        sentence = _verbatim(item.get("quote", ""), clause.text) if clause else None
        if risk not in RISK_HELP or sentence is None:
            rejected += 1
            continue
        severity = None
        if risk == "K3":
            renewal = raw.get("renewal") if isinstance(raw.get("renewal"), dict) else {}
            severity = _renewal_severity(_int(renewal.get("term_months")) or 0, _int(renewal.get("notice_days")) or 0)
        findings.append(_finding(pb, risk, clause, sentence, severity=severity, source="language model"))
    payment = raw.get("payment") if isinstance(raw.get("payment"), dict) else None
    clause = by_number.get(_int(payment.get("clause"))) if payment else None
    if clause:
        findings += _payment_findings(pb, clause, _first(clause.text, r"\d+\s*days|net \d+|advance|upfront|%"),
                                      _number(payment.get("days")), _number(payment.get("advance_percent")), source="language model")
    late = by_number.get(_int(raw.get("late_payment_clause")))
    cap = by_number.get(_int(raw.get("liability_cap_clause")))
    return Review(tuple(findings),
                  bool(late and re.search(r"interest|late|overdue|delay|unpaid|penalt|%", late.text.lower())),
                  bool(cap and re.search(r"liab|damages", cap.text.lower()) and re.search(r"\d|exceed|limit|cap|maximum|more than|ceiling", cap.text.lower())),
                  rejected)


def llm_chunks(clauses: list[Clause], limit: int = LLM_CHUNK_CHARS) -> list[list[Clause]]:
    """Groups of whole clauses short enough for one request: the free plans allow only about 8,000 tokens a minute."""
    groups, current, size = [], [], 0
    for clause in (c for c in clauses if c.number):
        n = len(clause.heading) + len(clause.text) + 8
        if current and size + n > limit:
            groups.append(current)
            current, size = [], 0
        current.append(clause)
        size += n
    return groups + ([current] if current else [])


def merge_reviews(reviews: list[Review]) -> Review:
    seen, findings = set(), []
    for review in reviews:
        for f in review.findings:
            if (f.risk, f.clause, f.rule) not in seen:
                seen.add((f.risk, f.clause, f.rule))
                findings.append(f)
    return Review(tuple(findings), any(r.late_payment for r in reviews), any(r.liability_cap for r in reviews), sum(r.rejected for r in reviews))


# ------------------------------------------------------------------------------------------------ the whole contract

@dataclass(frozen=True)
class Report:
    clauses: tuple
    findings: tuple
    notes: tuple = ()  # for example "the language model could not be used"
    used_model: bool = False

    def for_side(self, side: str) -> tuple:
        """The findings that matter to one side: what exposes that side, or both."""
        return tuple(f for f in self.findings if f.exposes in (side, "both"))


def _run_rules(clauses: list[Clause], pb: dict[str, Entry]) -> list[Finding]:
    return [f for clause in clauses if clause.number for detect in DETECTORS for f in detect(clause, pb)]


def check_contract(text: str, playbook: dict[str, Entry] | None = None, llm=None, rules: bool = True) -> Report:
    """Check a contract. rules: run the keyword checks. llm: an optional (prompt, system) -> dict function; when given, the model
    also reads the contract and its answers are used only after they are checked against the text."""
    pb = playbook or load_playbook()
    clauses = split_clauses(text)
    findings: list[Finding] = _run_rules(clauses, pb) if rules else []
    notes: list[str] = []
    review = None
    if llm is not None:
        try:
            review = merge_reviews([check_llm_review(llm(llm_prompt(group), LLM_SYSTEM), clauses, pb) for group in llm_chunks(clauses)])
        except Exception as err:  # no key, no network, a daily limit or an unreadable reply: the keyword checks still stand
            notes.append(f"The language model could not be used ({type(err).__name__}); only the keyword checks ran.")
            if not rules:
                findings, rules = _run_rules(clauses, pb), True
    if review is not None:
        if review.rejected:
            notes.append(f"{review.rejected} suggestion(s) from the language model were dropped because they could not be found in the contract.")
        for f in review.findings:
            same = next((i for i, g in enumerate(findings) if g.risk == f.risk and g.clause == f.clause and g.rule == f.rule), None)
            if same is None:
                findings.append(f)
            else:
                findings[same] = replace(findings[same], source="both")
    whole = " ".join(c.text for c in clauses).lower()
    clauses_by_number = {c.number: c for c in clauses}
    keyword_late = rules and bool(re.search(LATE_WORDS, whole))
    late_known = keyword_late or bool(review and review.late_payment)
    if re.search(r"\binvoice|\bpayment|\bpay\b", whole) and not late_known:
        findings.append(_finding(pb, "K4", None, "No clause says what happens when payment is late.", missing=True,
                                 source="both" if review else "rules"))
    liability_sentences = [s for s in sentences(whole) if re.search(r"liab", s)]
    keyword_cap = rules and any(re.search(CAP_WORDS, s) for s in liability_sentences)
    unlimited_somewhere = any(f.risk == "K1" and f.clause is not None and
                              "liab" in f"{clauses_by_number[f.clause].heading} {clauses_by_number[f.clause].text}".lower() for f in findings)
    if not unlimited_somewhere and not (keyword_cap or (review and review.liability_cap)):  # an indemnity is not a liability clause
        findings.append(_finding(pb, "K11", None, "No clause limits either party's liability.", missing=True, source="both" if review else "rules"))
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.clause if f.clause is not None else 10**6, f.risk))
    return Report(tuple(clauses), tuple(findings), tuple(notes), review is not None)
