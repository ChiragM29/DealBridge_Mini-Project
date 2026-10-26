"""Made-up supply contracts with risky clauses planted in them, and an answer key for each.

Real contracts are confidential, so the contract checker (B5) is tested on contracts we make ourselves. A contract is put
together from numbered clauses. Each clause is either a safe wording, a risky wording of one of the risks in
data/contract_playbook.txt (K1 to K12), or left out (K4 late-payment interest and K11 liability cap can be planted by
leaving the clause out). The answer key says which risks were planted, in which clause, and who they expose; every other
clause is known to be safe, so false alarms can be counted exactly.

  - wordings: each clause has several wordings. Those in SEEN are the ones the checker was built around; those in UNSEEN
              were written afterwards, to see how the checker copes with other words for the same thing.
  - traps   : some safe clauses are written with the same words as risky ones ("does not renew automatically", "nothing here
              limits liability for fraud, but ... shall not exceed") so a checker that only looks for keywords raises a false alarm.

Run:  python generate_contracts.py <folder> [first_seed] [how_many]      (writes contract_<seed>.txt and .json files)
"""
import json
import sys
from pathlib import Path

import numpy as np

RISKS = ("K1", "K2", "K3", "K4", "K5", "K6", "K7", "K8", "K9", "K10", "K11", "K12")
SECTION_OF = {"K1": "liability", "K11": "liability", "K2": "indemnity", "K3": "term", "K4": "late_payment", "K5": "termination",
              "K6": "price", "K7": "payment", "K8": "exclusivity", "K9": "charges", "K10": "warranty", "K12": "law"}
ORDER = ["parties", "supply", "price", "charges", "payment", "late_payment", "term", "termination", "warranty", "liability",
         "indemnity", "exclusivity", "confidentiality", "force_majeure", "law", "general"]
HEADINGS = {"parties": "Parties and Purpose", "supply": "Supply and Delivery", "price": "Price", "charges": "Charges and Taxes",
            "payment": "Payment", "late_payment": "Late Payment", "term": "Term and Renewal", "termination": "Termination",
            "warranty": "Warranty", "liability": "Limitation of Liability", "indemnity": "Indemnity", "exclusivity": "Exclusivity",
            "confidentiality": "Confidentiality", "force_majeure": "Force Majeure", "law": "Governing Law and Disputes", "general": "General"}
EXPOSES = {"K1": "both", "K2": "both", "K3": "buyer", "K4": "seller", "K5": "both", "K6": "buyer", "K7": None, "K8": "buyer",
           "K9": "buyer", "K10": "buyer", "K11": "both", "K12": "both"}
SUPPLIERS = ["Hoysala Tech Supplies", "Cauvery Business Systems", "Malnad Infotech", "Chamundi Electronics", "Kabini Networks", "Nandi Computers"]
CUSTOMERS = ["Sahyadri Retail Pvt Ltd", "Brindavan Traders", "Gokula Foods Ltd", "Tunga Engineering Works", "Vijaya Hospitals", "Kaveri Stationers"]
CITIES = ["Mysuru", "Bengaluru", "Hubballi", "Mangaluru", "Belagavi"]
FOREIGN = [("England", "London"), ("Singapore", "Singapore"), ("New York", "New York"), ("Delaware", "Wilmington"), ("Dubai", "Dubai")]

# Wordings. {X} is the party the clause favours or binds, {Y} the other one; the rest are numbers drawn for each contract.
SEEN = {
    "price": {
        "safe": ["The prices for the goods are set out in Schedule A. The prices stay fixed for the whole term of this Agreement and can be changed only by a written amendment signed by both parties.",
                 "The price of each item is the price listed in Schedule A. No increase in price takes effect unless the Customer has agreed to it in writing."],
        "risky": ["The prices for the goods are set out in Schedule A. The Supplier may revise the prices at any time at its sole discretion by giving the Customer notice, and the revised prices apply to all later orders.",
                  "Prices are those in Schedule A, but the Supplier may change them from time to time without notice and the Customer shall pay the price in force on the date of delivery."]},
    "charges": {
        "safe": ["The prices in Schedule A include delivery and installation. GST is added at the rate in force. No other charge is payable by the Customer.",
                 "Apart from GST, the Customer pays only the prices in Schedule A, which are all-inclusive."],
        "risky": ["The prices in Schedule A cover the goods only. The Supplier may add charges for delivery, handling, installation and any other services at the rates it decides from time to time.",
                  "The Customer shall pay, in addition to the price, any other fees and costs that the Supplier notifies, charged at actuals."]},
    "late_payment": {
        "safe": ["If the Customer does not pay an invoice by its due date, interest at {rate}% per month is payable on the overdue amount from the due date until the date of payment.",
                 "Overdue invoices carry a late-payment charge of {rate}% per month, calculated from the due date."],
        "risky": ["The Supplier shall not charge interest or any penalty on late payments.",
                  "No late fee, interest or other penalty applies if the Customer pays after the due date."]},
    "term": {
        "safe": ["This Agreement starts on the effective date and runs for {term} months. It may be renewed only by a written agreement signed by both parties.",
                 "The initial term is {term} months. After that the Agreement ends, unless both parties agree in writing to extend it.",
                 "This Agreement runs for {term} months and does not renew automatically at the end of that term."],
        "risky": ["This Agreement runs for {term} months and shall then renew automatically for successive periods of {renew} months, unless a party gives {notice} days' written notice before the end of the current term.",
                  "The initial term is {term} months. At its end the Agreement is automatically extended for a further {renew} months, and again at the end of each extension, unless terminated by {notice} days' prior written notice."]},
    "termination": {
        "safe": ["Either party may terminate this Agreement for convenience by giving {tn} days' written notice to the other party. Either party may terminate it at once if the other commits a material breach and does not remedy it within 30 days of written notice.",
                 "Each party may end this Agreement at any time, without giving a reason, by {tn} days' written notice to the other."],
        "risky": ["The {X} may terminate this Agreement at any time without cause or notice. The {Y} has no right to terminate before the end of the term.",
                  "Only the {X} may terminate this Agreement for convenience; the {Y} may terminate only with the {X}'s written consent."]},
    "warranty": {
        "safe": ["The Supplier warrants that the goods will be free from defects for {wm} months from delivery and will repair or replace any defective goods free of charge.",
                 "Goods carry a warranty of {wm} months against defects in materials and workmanship; defective goods are repaired or replaced at the Supplier's cost."],
        "risky": ["The goods are supplied as is, and the Supplier gives no warranty of any kind.",
                  "The Supplier disclaims all warranties, express or implied, including any warranty of quality or fitness for a particular purpose."]},
    "liability": {
        "safe": ["The total liability of either party under this Agreement shall not exceed the total fees paid or payable under it in the twelve months before the claim arose.",
                 "Each party's aggregate liability for all claims is limited to the value of the purchase order to which the claim relates.",
                 "Nothing in this Agreement limits liability for fraud or for death caused by negligence, but all other liability of either party shall not exceed the value of the order concerned."],
        "risky": ["The {X} shall be liable for all losses, damages and costs of the other party arising from this Agreement, without any limit.",
                  "The liability of the {X} under this Agreement is unlimited."]},
    "indemnity": {
        "safe": ["Each party shall indemnify the other against third-party claims caused by its own negligence.",
                 "A party that is sued by a third party because of the other party's negligence shall be reimbursed by that other party for the damages awarded."],
        "risky": ["The {Y} shall indemnify and hold harmless the {X} against any and all claims, losses and expenses of any kind arising out of the goods or this Agreement.",
                  "The {Y} agrees to indemnify the {X} against all claims whatsoever relating to this Agreement."]},
    "exclusivity": {
        "safe": ["This Agreement is non-exclusive. The Customer may buy similar goods from other suppliers, and no minimum quantity is required.",
                 "The Customer is free to source the goods from any supplier and is not bound to a minimum order."],
        "risky": ["The Customer shall buy all its requirements of the goods exclusively from the Supplier during the term of this Agreement.",
                  "The Supplier shall be the Customer's sole supplier of the goods, and the Customer commits to a minimum purchase of {qty} units each year whether or not it orders them."]},
    "law": {
        "safe": ["This Agreement is governed by the laws of India. Any dispute shall be settled by arbitration in {law_city}.",
                 "Indian law applies to this Agreement and the courts at {law_city} have exclusive jurisdiction."],
        "risky": ["This Agreement is governed by the laws of {country}, and the courts of {foreign_city} shall have exclusive jurisdiction.",
                  "Any dispute shall be resolved by arbitration in {foreign_city} under the laws of {country}."]},
}
UNSEEN = {  # written after the checker was finished (the same author wrote both, so these are not truly independent)
    "price": {
        "safe": ["The Supplier shall invoice at the rates in Schedule A throughout the term. Any revision of rates must be accepted by the Customer in writing before it applies.",
                 "The Schedule A price list is binding on the Supplier for the full duration of this Agreement unless the parties sign an addendum."],
        "risky": ["The Supplier reserves the right to alter the rates in Schedule A whenever it considers it necessary, and the new rates bind the Customer once communicated.",
                  "Fees quoted in Schedule A are indicative only; the Supplier may raise them by notice on any date of its choosing."]},
    "charges": {
        "safe": ["The Customer is invoiced the Schedule A prices plus GST; delivery, installation and training are all covered by those prices.",
                 "No amount other than the Schedule A price and applicable GST shall be demanded from the Customer."],
        "risky": ["Services not itemised in Schedule A, including transport, packing and site visits, will be billed to the Customer on top of the price at whatever rate the Supplier then applies.",
                  "The Supplier may recover from the Customer any further expenditure it incurs in performing this Agreement, in addition to the price."]},
    "late_payment": {
        "safe": ["A sum that is not paid on the due date shall bear interest at {rate}% for each month it remains unpaid.",
                 "For each month of delay in settling an invoice the Customer shall pay {rate}% of the unpaid amount to the Supplier."],
        "risky": ["Delay in payment shall not entitle the Supplier to claim interest, damages or any other compensation.",
                  "The Supplier waives any right to interest or compensation for payments received after the due date."]},
    "term": {
        "safe": ["The Agreement comes into force on the effective date and expires after {term} months. Continuation beyond that date requires a fresh contract.",
                 "This Agreement shall lapse at the end of {term} months unless the parties sign a renewal."],
        "risky": ["Following the first {term} months the Agreement shall roll over for further {renew}-month terms unless cancelled in writing at least {notice} days beforehand.",
                  "Unless the Customer serves {notice} days' written notice of cancellation, the Agreement continues for a further {renew} months upon expiry, and this repeats each time."]},
    "termination": {
        "safe": ["Both parties have the right to cancel this Agreement on {tn} days' written notice, and to cancel immediately for the other's serious uncured breach.",
                 "This Agreement may be ended by either of the parties at any time on {tn} days' notice in writing."],
        "risky": ["The {X} alone is entitled to bring this Agreement to an end whenever it chooses, with immediate effect; the {Y} is bound to the end of the term.",
                  "The {Y} waives any right to cancel or terminate this Agreement, while the {X} may cancel it at any time on written notice."]},
    "warranty": {
        "safe": ["Any defect in the goods that appears within {wm} months of delivery will be put right by the Supplier, by repair or replacement, without charge.",
                 "The Supplier guarantees the goods against faulty materials and workmanship for {wm} months."],
        "risky": ["The Customer takes the goods in the condition in which they are delivered and waives any claim in respect of their quality or performance.",
                  "All warranties and conditions, whether statutory or otherwise, are excluded to the fullest extent the law permits."]},
    "liability": {
        "safe": ["Neither party's total liability to the other arising out of this Agreement shall be more than the contract value.",
                 "The maximum amount either party can be required to pay the other in damages under this Agreement is the total of the fees paid in the preceding year."],
        "risky": ["The {X} accepts responsibility without ceiling for every loss that the other party may suffer in connection with this Agreement.",
                  "There is no upper limit on the amount for which the {X} may be held liable under or in connection with this Agreement."]},
    "indemnity": {
        "safe": ["Each party agrees to make good any third-party claim that results from its own negligence or breach.",
                 "Where one party's negligence leads to a claim against the other by an outsider, the negligent party shall cover the resulting loss."],
        "risky": ["The {Y} shall defend, compensate and keep the {X} harmless from each and every claim, loss and cost, of whatever nature, connected with the goods.",
                  "The {Y} shall bear and reimburse all liabilities, damages and expenses incurred by the {X} in connection with this Agreement, however they arise."]},
    "exclusivity": {
        "safe": ["Nothing in this Agreement prevents the Customer from buying the same or similar goods elsewhere, and the Customer is not obliged to order any set quantity.",
                 "The Customer may place orders as and when it needs, and may use other suppliers at any time."],
        "risky": ["During the term the Customer shall not purchase the goods, or any equivalent, from anyone other than the Supplier.",
                  "The Customer shall pay for at least {qty} units a year, and shall be invoiced for any shortfall."]},
    "law": {
        "safe": ["The substantive law of India governs this Agreement; disputes go to the courts of {law_city}.",
                 "Any disagreement arising from this Agreement will be referred to a sole arbitrator in {law_city} under the Arbitration and Conciliation Act, 1996."],
        "risky": ["The parties submit to the exclusive jurisdiction of the courts of {foreign_city}, and the Agreement shall be interpreted in accordance with the laws of {country}.",
                  "{country} law shall apply to this Agreement and any proceedings must be brought in {foreign_city}."]},
}
FILLER = {
    "parties": "This Agreement is made on {date} between {supplier}, {supplier_city} (the \"Supplier\") and {customer}, {customer_city} (the \"Customer\"). The Supplier agrees to supply the goods described in Schedule A and the Customer agrees to buy them on the terms below.",
    "supply": "The Supplier shall deliver the goods listed in each purchase order to the Customer's site within {delivery_days} days of the order. Title to the goods passes to the Customer on delivery. The Customer shall inspect the goods within 7 days of delivery and report any shortage or damage in writing.",
    "confidentiality": "Each party shall keep the other's confidential information secret and use it only for this Agreement. This duty continues for {conf} years after the Agreement ends.",
    "force_majeure": "Neither party is in breach of this Agreement for a delay caused by events beyond its reasonable control, such as flood, fire, war or government order, provided it tells the other party promptly and resumes performance as soon as it can.",
    "general": "This Agreement is the entire agreement between the parties. A change to it is valid only if it is in writing and signed by both parties. Notices must be sent in writing to the address given above.",
}
PAYMENT_DAYS = {"safe": [45, 50, 60], "fast": [7, 15, 30], "slow": [75, 90, 120, 180]}
PAYMENT_SENTENCES = ["The Customer shall pay each invoice within {days} days of the invoice date.", "Payment is due {days} days after delivery of the goods."]
ADVANCE_SENTENCES = ["An advance of {adv}% of the order value is payable with the purchase order.", "The Customer shall pay {adv}% of the price in advance and the balance on the due date."]


def _pick(rng, items):
    return items[int(rng.integers(len(items)))]


def _pool(section: str, kind: str, rng, unseen_share: float) -> tuple[str, bool]:
    """A wording for the clause and whether it is one of the unseen ones."""
    unseen = UNSEEN.get(section, {}).get(kind, [])
    if unseen and rng.random() < unseen_share:
        return _pick(rng, unseen), True
    return _pick(rng, SEEN[section][kind]), False


def make_contract(seed: int, risks=None, unseen_share: float = 0.0) -> tuple[str, dict]:
    """A contract and its answer key. risks: the risk ids to plant (None = a random 3 to 6; () = a clean contract)."""
    rng = np.random.default_rng(seed)
    if risks is None:
        risks = tuple(str(r) for r in rng.choice(RISKS, size=int(rng.integers(3, 7)), replace=False))
    risks = tuple(r for r in risks if not (r == "K11" and "K1" in risks))  # a cap cannot be both unlimited and missing
    supplier, customer = _pick(rng, SUPPLIERS), _pick(rng, CUSTOMERS)
    country, foreign_city = _pick(rng, FOREIGN)
    X, Y = ("Supplier", "Customer") if rng.random() < 0.5 else ("Customer", "Supplier")
    p = dict(supplier=supplier, customer=customer, supplier_city=_pick(rng, CITIES), customer_city=_pick(rng, CITIES), date=f"{int(rng.integers(1, 29))} {_pick(rng, ['March', 'June', 'September', 'December'])} 2026",
             delivery_days=int(rng.choice([7, 10, 14, 21])), conf=int(rng.choice([2, 3, 5])), rate=_pick(rng, [1, 1.5, 2]), term=int(rng.choice([12, 24, 36])),
             renew=int(rng.choice([12, 24, 36])), notice=int(rng.choice([30, 60, 90, 120, 180])), tn=int(rng.choice([30, 45, 60])), wm=int(rng.choice([12, 18, 24])),
             qty=int(rng.choice([100, 250, 500, 1000])), country=country, foreign_city=foreign_city, law_city=_pick(rng, CITIES), X=X, Y=Y)
    omit_late = "K4" in risks and rng.random() < 0.5
    omit_cap = "K11" in risks
    has_exclusivity = "K8" in risks or rng.random() < 0.4
    sections = [s for s in ORDER if not (s == "late_payment" and omit_late) and not (s == "liability" and omit_cap) and not (s == "exclusivity" and not has_exclusivity)]

    clauses, planted, lines = [], [], []
    for number, section in enumerate(sections, 1):
        risk = next((r for r in risks if SECTION_OF[r] == section and not (r in ("K11",))), None)
        unseen = False
        extra = {}
        if section in FILLER:
            text, kind = FILLER[section].format(**p), "safe"
        elif section == "payment":
            kind_p = {"K7": _pick(rng, ["fast", "slow", "advance"])}.get(risk or "", "safe")
            days = int(_pick(rng, PAYMENT_DAYS["fast" if kind_p == "fast" else "slow" if kind_p == "slow" else "safe"]))
            adv = int(_pick(rng, [30, 50, 100])) if kind_p == "advance" else _pick(rng, [None, 10, 15, 20])
            text = _pick(rng, PAYMENT_SENTENCES).format(days=days)
            if adv:
                text += " " + _pick(rng, ADVANCE_SENTENCES).format(adv=adv)
            kind = "risky" if risk else "safe"
            extra = {"days": days, "advance": adv, "exposes": "seller" if kind_p == "slow" else "buyer" if risk else None}
        else:
            kind = "risky" if risk else "safe"
            template, unseen = _pool(section, kind, rng, unseen_share)
            text = template.format(**p)
        heading = HEADINGS[section]
        lines += [f"{number}. {heading}", text, ""]
        clause = {"number": number, "section": section, "heading": heading, "kind": kind, "risk": risk, "unseen": unseen}
        clauses.append(clause)
        if risk:
            item = {"risk": risk, "clause": number, "missing": False, "exposes": extra.get("exposes") or EXPOSES[risk], "unseen": unseen}
            if risk == "K3":
                item["severity"] = "high" if p["notice"] >= 90 or p["renew"] >= 24 else "medium"
            planted.append(item)
    if omit_late:
        planted.append({"risk": "K4", "clause": None, "missing": True, "exposes": "seller", "unseen": False})
    if omit_cap:
        planted.append({"risk": "K11", "clause": None, "missing": True, "exposes": "both", "unseen": False})
    title = "SUPPLY AGREEMENT"
    text = "\n".join([title, ""] + lines).rstrip() + "\n"
    key = {"seed": seed, "supplier": supplier, "customer": customer, "risks_planted": list(risks), "planted": planted, "clauses": clauses}
    return text, key


def write_sample(folder, seed: int, risks=None, unseen_share: float = 0.0) -> dict:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    text, key = make_contract(seed, risks, unseen_share)
    (folder / f"contract_{seed}.txt").write_text(text, encoding="utf8")
    (folder / f"contract_{seed}.json").write_text(json.dumps(key, indent=1), encoding="utf8")
    return key


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "data/samples/contracts"
    first = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 5
    for s in range(first, first + count):
        k = write_sample(out, s)
        print(s, "planted:", ", ".join(f"{p['risk']}{'(missing)' if p['missing'] else ''}" for p in k["planted"]))
