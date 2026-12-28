import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "review"))
import post  # noqa: E402

FINDING = {"path": "a.py", "line": 3, "title": "Off by one", "body": "The last row is lost."}
REVIEW = {"verdict": "One bug.", "findings": [FINDING], "questions": [], "checked": "a.py"}


@pytest.fixture
def calls(monkeypatch):
    made = []

    def start(review, inline_ok=True):
        for name, value in {"GITHUB_REPOSITORY": "o/r", "PR": "1", "COMMENT": "9", "HEAD_SHA": "abc", "OUTPUT": json.dumps(review)}.items():
            monkeypatch.setenv(name, value)

        def gh(*args, body):
            made.append((args[2], body))
            return SimpleNamespace(returncode=0 if inline_ok or "pulls" not in args[2] else 1, stderr="")

        monkeypatch.setattr(post, "gh", gh)
        return post.main(), made

    return start


def test_finding_is_posted_inline_and_named_in_the_summary(calls):
    code, made = calls(REVIEW)
    assert code == 0 and made[0][0].endswith("pulls/1/comments") and made[0][1]["line"] == 3
    assert "Off by one" in made[1][1]["body"] and FINDING["body"] not in made[1][1]["body"]


def test_finding_outside_the_diff_is_not_lost(calls):
    """GitHub refuses such inline comments; the author must still get the explanation."""
    _, made = calls(REVIEW, inline_ok=False)
    assert FINDING["body"] in made[1][1]["body"]


@pytest.mark.parametrize("secret", ["sk-ant-oat01-x", "ghs_" + "a" * 36, "eyJ" + "a" * 30 + ".b"])
def test_nothing_is_posted_when_a_token_shows_up(calls, secret):
    code, made = calls(REVIEW | {"questions": [secret]})
    assert code == 1 and made == []
