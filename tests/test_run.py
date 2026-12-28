import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "claude"))
import run  # noqa: E402


@pytest.fixture
def env(monkeypatch, tmp_path):
    values = {
        "INPUT_PROMPT": "p", "INPUT_TOOLS": "Read,Edit", "INPUT_ALLOWED_TOOLS": "Edit(/a/**)\n\nmcp__port\n",
        "INPUT_DISALLOWED_TOOLS": "", "INPUT_MCP_SERVERS": "{}", "INPUT_JSON_SCHEMA": '{"type":"object"}',
        "INPUT_MODEL": "opus", "INPUT_EFFORT": "", "INPUT_MAX_TURNS": "3", "GITHUB_WORKSPACE": str(tmp_path),
        "GITHUB_OUTPUT": str(tmp_path / "out"), "RUNNER_TEMP": str(tmp_path),
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://x/?a=b", "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "bearer", "GH_TOKEN": "gh",
    }
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(run, "write_identity_token", lambda url, bearer, path: path.write_text("jwt"))
    return values


def result(**kwargs):
    base = dict(subtype="success", num_turns=1, duration_ms=1000, total_cost_usd=0.1, permission_denials=[],
                is_error=False, structured_output={"status": "ported"}, result="model text")
    return SimpleNamespace(**(base | kwargs))


def test_claude_never_sees_the_runner_tokens(env, monkeypatch):
    """They mint identity tokens or write to the repository; the prompt may carry untrusted text."""
    seen = {}

    async def ask(prompt, opts):
        seen.update(run.os.environ)
        return result()

    monkeypatch.setattr(run, "ask", ask)
    assert asyncio.run(run.main()) == 0
    assert not set(run.RUNNER_ONLY) & set(seen)
    assert not Path(seen["ANTHROPIC_IDENTITY_TOKEN_FILE"]).exists(), "the token must not outlive the step"


def test_restrictions_are_always_set(env):
    opts = run.options(env)
    assert opts.permission_mode == "dontAsk" and opts.setting_sources == [] and opts.strict_mcp_config
    assert {"Bash", "WebFetch", "Read(//proc/**)", "Read(//home/runner/work/_temp/**)", "Read(**/.git/**)"} <= set(opts.disallowed_tools)
    assert opts.allowed_tools == ["Edit(/a/**)", "mcp__port"]


def test_answer_is_handed_on(tmp_path):
    out = tmp_path / "out"
    assert run.report(result(), out) == 0
    assert json.loads(out.read_text().splitlines()[1]) == {"status": "ported"}


@pytest.mark.parametrize("bad", [None, result(is_error=True), result(structured_output=None)])
def test_a_run_without_an_answer_fails(bad, tmp_path):
    assert run.report(bad, tmp_path / "out") == 1
    assert not (tmp_path / "out").exists()


def test_error_text_is_shown_only_when_no_model_answered(tmp_path, capsys):
    """The log is public: the API's own error helps, model text could quote anything it read."""
    run.report(result(is_error=True), tmp_path / "out")
    assert "model text" not in capsys.readouterr().out
    run.report(result(is_error=True, total_cost_usd=0, result="Credit balance is too low"), tmp_path / "out")
    assert "Credit balance is too low" in capsys.readouterr().out


def test_error_result_survives_the_exception_that_follows_it(env, monkeypatch):
    """The SDK raises after an error result; the API's message must still reach the log."""
    failed = object.__new__(run.ResultMessage)

    async def query(prompt, options):
        yield failed
        raise run.ClaudeSDKError("exit code 1")

    monkeypatch.setattr(run, "query", query)
    assert asyncio.run(run.ask("p", None)) is failed
