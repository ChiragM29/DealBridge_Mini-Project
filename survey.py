"""The classmate survey: after watching or trying DealBridge, people rate it in one minute, on the website (/survey).

Five statements on a 1-to-5 scale (1 = strongly disagree, 5 = strongly agree), which part made the negotiation feel most human,
and an optional comment. No names, e-mails or phone numbers are asked or stored. results() gives the counts and averages exactly
as answered, for the report (honest numbers: no answer is dropped or changed).
"""
import json

QUESTIONS = [
    ("human", "The two AIs' negotiation read like two people bargaining."),
    ("order", "The steps (Prepare, Negotiate, Approve, Close) were easy to follow."),
    ("rules", "When the rules stopped a move, I could see which rule and why."),
    ("easy", "The website was easy to use."),
    ("trust", "I would let it negotiate a small company order, with a manager approving risky deals."),
]
MOST_HUMAN = {"moods": "the moods (hopeful, worried, relieved...)", "steps": "giving ground step by step",
              "trades": "trading one term for another", "extra": "asking for one more round when close",
              "words": "the natural wording", "none": "nothing felt human"}
WHO = {"student": "student", "faculty": "faculty", "industry": "someone from industry", "other": "other"}
COMMENT_MAX = 500


def check(answers: dict, most_human: str = "", who: str = "", comment: str = "") -> dict:
    """The response as it will be saved, or ValueError with a reason a person can act on."""
    clean = {}
    for key, _ in QUESTIONS:
        value = answers.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            raise ValueError(f"Please rate every statement from 1 to 5 ({key} is missing).")
        clean[key] = value
    if most_human and most_human not in MOST_HUMAN:
        raise ValueError("Unknown choice for what felt most human.")
    if who and who not in WHO:
        raise ValueError("Unknown choice for who you are.")
    return {"answers": clean, "most_human": most_human, "who": who, "comment": " ".join(str(comment).split())[:COMMENT_MAX]}


def save(con, answers: dict, most_human: str = "", who: str = "", comment: str = "") -> int:
    r = check(answers, most_human, who, comment)
    cur = con.execute("INSERT INTO survey_responses (who, answers, most_human, comment) VALUES (?, ?, ?, ?)",
                      (r["who"], json.dumps(r["answers"]), r["most_human"], r["comment"]))
    con.commit()
    return cur.lastrowid


def results(con) -> dict:
    """Per statement: how many gave each score, the average and the share who agreed (4 or 5). Plus the choices and comments."""
    rows = con.execute("SELECT ts, who, answers, most_human, comment FROM survey_responses ORDER BY response_id").fetchall()
    n = len(rows)
    per = []
    for key, text in QUESTIONS:
        scores = [json.loads(r["answers"])[key] for r in rows]
        dist = [scores.count(v) for v in range(1, 6)]
        per.append({"key": key, "text": text, "counts": dist, "n": len(scores),
                    "average": round(sum(scores) / len(scores), 2) if scores else None,
                    "agree_share": round(sum(1 for s in scores if s >= 4) / len(scores), 3) if scores else None})
    liked = {k: sum(1 for r in rows if r["most_human"] == k) for k in MOST_HUMAN}
    who = {k: sum(1 for r in rows if r["who"] == k) for k in WHO}
    comments = [{"ts": r["ts"], "who": r["who"], "text": r["comment"]} for r in rows if r["comment"]]
    return {"responses": n, "questions": per, "most_human": liked, "who": who, "comments": comments,
            "labels": {"most_human": MOST_HUMAN, "who": WHO}}


def to_csv(con) -> str:
    """Every response as a row, for a spreadsheet or the report's appendix."""
    keys = [k for k, _ in QUESTIONS]
    lines = ["response_id,time_utc,who," + ",".join(keys) + ",most_human,comment"]
    for r in con.execute("SELECT response_id, ts, who, answers, most_human, comment FROM survey_responses ORDER BY response_id"):
        a = json.loads(r["answers"])
        text = r["comment"]
        if text[:1] in ("=", "+", "-", "@"):
            text = "'" + text  # a spreadsheet must not run a comment as a formula
        comment = '"' + text.replace('"', '""') + '"'
        lines.append(",".join([str(r["response_id"]), r["ts"], r["who"], *[str(a[k]) for k in keys], r["most_human"], comment]))
    return "\n".join(lines) + "\n"
