"""官网校准的关键边界：精度、双页冲突、缺项必须保留旧数据。"""

import pytest

from app.deadlines.icml import NODES, parse_icml


def official_pages():
    values = ["Dec 31 '26 (Anywhere on Earth)", "Jan 08 '27", "Jan 14 '27 (Anywhere on Earth)",
              "Jan 22 '27 (Anywhere on Earth)", "Feb 23 '27", "May 03 '27"]
    nodes = "".join(f"<tr><td></td><td><span>{node[0]}</span></td><td>{value}</td></tr>" for node, value in zip(NODES, values))
    meetings = "".join(f"<tr><td>{label}</td><td>{date}</td></tr>" for label, date in [
        ("Expo Day", "Sat Jul 31st"), ("Tutorials", "Sun Aug 1st"),
        ("Main Conference", "Mon Aug 2nd through Wed the 4th"), ("Workshops", "Thu Aug 5th through Fri the 6th")])
    html = f"<h3>ICML 2027 Meeting Dates</h3><table>{meetings}</table><table>{nodes}</table>"
    cfp = "<p>Abstract submission deadline: January 14, 2027 11:59 PM AOE</p><p>Full paper submission deadline: January 22, 2027 11:59 PM AOE</p>"
    return html, cfp


def test_all_official_milestones_preserve_uncertain_time_and_suggested_account_date():
    result = parse_icml(*official_pages(), checked_at="2026-12-09T00:00:00Z")
    events = {event["type"]: event for event in result["events"]}
    assert len(events) == 6
    assert events["account_creation"]["date"] == "2026-12-31"
    assert events["account_creation"]["time"] is None
    assert "建议" in events["account_creation"]["label_zh"]
    assert events["submission_open"]["timezone"] is None
    assert events["notification"]["timezone"] is None
    assert events["notification"]["date"] == "2027-05-03"
    assert events["full"]["utc"] == "2027-01-23T11:59:00+00:00"
    assert all(event["source_kind"] == "official" for event in events.values())
    assert (result["start_date"], result["end_date"]) == ("2027-07-31", "2027-08-06")
    assert result["main_start_date"] == "2027-08-02"


def test_conflicting_official_pages_are_rejected():
    html, cfp = official_pages()
    with pytest.raises(ValueError, match="disagree"):
        parse_icml(html, cfp.replace("January 22", "January 23"))


def test_missing_or_duplicate_milestone_is_rejected():
    html, cfp = official_pages()
    with pytest.raises(ValueError, match="Missing or ambiguous"):
        parse_icml(html.replace("First-Stage Rejection Notification", "Removed node"), cfp)
    with pytest.raises(ValueError, match="Missing or ambiguous"):
        parse_icml(html + "<table><tr><td>Full Paper Submission Deadline</td><td>Jan 22 '27</td></tr></table>", cfp)


def test_missing_official_clock_time_is_not_guessed():
    html, cfp = official_pages()
    with pytest.raises(ValueError, match="clock time missing"):
        parse_icml(html, cfp.replace("11:59 PM AOE", "time to be announced"))
