"""The classmate survey: anyone may answer without logging in, nothing personal is stored, results are exactly as answered."""
import pytest

import db
import survey
from tests.test_api import client, login  # noqa: F401
from tests.test_app import web  # noqa: F401

ALL_FOURS = {k: 4 for k, _ in survey.QUESTIONS}


def test_answers_are_checked_and_comments_trimmed():
    assert survey.check(ALL_FOURS, "moods", "student", "  good   demo  ")["comment"] == "good demo"
    with pytest.raises(ValueError):
        survey.check({**ALL_FOURS, "human": 6})
    with pytest.raises(ValueError):
        survey.check({k: v for k, v in ALL_FOURS.items() if k != "trust"})
    with pytest.raises(ValueError):
        survey.check({**ALL_FOURS, "easy": True})  # a tick box is not a score
    with pytest.raises(ValueError):
        survey.check(ALL_FOURS, most_human="magic")


def test_results_count_every_answer_as_given(web):  # noqa: F811
    con = db.init_db(web[0])
    survey.save(con, ALL_FOURS, "moods", "student", "Felt real")
    survey.save(con, {**ALL_FOURS, "human": 2}, "", "faculty", "")
    r = survey.results(con)
    human = next(q for q in r["questions"] if q["key"] == "human")
    assert r["responses"] == 2 and human["counts"] == [0, 1, 0, 1, 0] and human["average"] == 3.0 and human["agree_share"] == 0.5
    assert r["most_human"]["moods"] == 1 and [c["text"] for c in r["comments"]] == ["Felt real"]
    csv = survey.to_csv(con)
    assert csv.splitlines()[0].startswith("response_id,time_utc,who,human") and len(csv.splitlines()) == 3
    con.close()


def test_a_spreadsheet_never_runs_a_comment_as_a_formula(web):  # noqa: F811
    con = db.init_db(web[0])
    survey.save(con, ALL_FOURS, comment="=HYPERLINK(\"http://x\")")
    assert ",\"'=HYPERLINK" in survey.to_csv(con)
    con.close()


def test_the_survey_is_public_but_its_results_need_a_login(client):  # noqa: F811
    q = client.get("/api/survey/questions").json()
    assert len(q["questions"]) == 5 and "moods" in q["most_human"]
    assert client.post("/api/survey", json={"answers": ALL_FOURS, "most_human": "extra", "who": "student"}).json()["ok"]
    assert client.post("/api/survey", json={"answers": {"human": 9}}).status_code == 400
    assert client.get("/api/survey/results").status_code == 401 and client.get("/api/survey.csv").status_code == 401
    login(client, "sales")
    r = client.get("/api/survey/results").json()
    assert r["responses"] == 1 and r["share"]["here"] == "/survey"
    assert client.get("/api/survey.csv").text.count("\n") == 2
