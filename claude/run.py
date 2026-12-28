"""One Claude run through the Agent SDK for a GitHub Actions job (see action.yml)."""

import asyncio
import json
import os
import secrets
import sys
import urllib.request
from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, ResultMessage, query

AUDIENCE = "https://api.anthropic.com"
# GitHub's identity token lives for minutes and is accepted once; the Claude API token
# made from it is renewed about hourly, from whatever the file holds at that moment.
REFRESH_SECONDS = 240

# Reads are confined to the workspace anyway. This repeats it for the places that hold
# credentials, and for .git.
DENIED = """
Bash WebFetch WebSearch NotebookEdit
Edit(**/.git/**) Write(**/.git/**) Read(/.git/**) Read(**/.git/**)
Read(//proc/**) Read(//sys/**) Read(//tmp/**) Read(//etc/**) Read(//opt/**) Read(//var/**) Read(//run/**)
Read(//home/runner/work/_temp/**) Read(//home/runner/work/_actions/**) Read(//home/runner/actions-runner/**)
Read(~/.*) Read(~/.*/**)
""".split()

# Secrets of the runner that the Claude process has no use for.
RUNNER_ONLY = ("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL", "ACTIONS_RUNTIME_TOKEN", "GITHUB_TOKEN", "GH_TOKEN")


def write_identity_token(url, bearer, path):
    request = urllib.request.Request(f"{url}&audience={AUDIENCE}", headers={"Authorization": f"Bearer {bearer}"})
    with urllib.request.urlopen(request, timeout=30) as response:
        token = json.load(response)["value"]
    print(f"::add-mask::{token}", flush=True)
    new = path.with_suffix(".new")
    new.touch(mode=0o600)
    new.write_text(token)
    new.replace(path)


async def keep_fresh(url, bearer, path):
    while True:
        await asyncio.sleep(REFRESH_SECONDS)
        try:
            await asyncio.to_thread(write_identity_token, url, bearer, path)
        except OSError as error:  # the next round tries again
            print(f"::warning::Identity token not renewed: {error}", flush=True)


def lines(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def options(env):
    return ClaudeAgentOptions(
        model=env["INPUT_MODEL"],
        effort=env["INPUT_EFFORT"] or None,
        max_turns=int(env["INPUT_MAX_TURNS"]),
        tools=env["INPUT_TOOLS"].split(","),
        allowed_tools=lines(env["INPUT_ALLOWED_TOOLS"]),
        disallowed_tools=DENIED + lines(env["INPUT_DISALLOWED_TOOLS"]),
        permission_mode="dontAsk",
        mcp_servers=json.loads(env["INPUT_MCP_SERVERS"]),
        strict_mcp_config=True,
        # Nothing from the checked-out repository configures the run.
        setting_sources=[],
        settings=json.dumps(
            {
                "permissions": {
                    "disableAutoMode": "disable",
                    "disableBypassPermissionsMode": "disable",
                    "blockReadsOutsideWorkingDirectories": True,
                }
            }
        ),
        system_prompt={"type": "preset", "preset": "claude_code"},
        output_format={"type": "json_schema", "schema": json.loads(env["INPUT_JSON_SCHEMA"])},
        cwd=env["GITHUB_WORKSPACE"],
        # Not CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: it replaces dontAsk by the default mode.
        env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"},
        stderr=lambda line: print(f"claude: {line[:500]}", flush=True),
    )


async def ask(prompt, opts):
    result = None
    try:
        async for message in query(prompt=prompt, options=opts):
            if isinstance(message, ResultMessage):
                result = message
    except ClaudeSDKError as error:
        # Raised after an error result too; report() then has the details.
        if result is None:
            print(f"claude: {type(error).__name__}", flush=True)
    return result


def report(result, output_file):
    """Print a summary without any model text (public log); return the exit code."""
    if result is None:
        print("::error::Claude returned no result")
        return 1
    print(
        f"{result.subtype}, {result.num_turns} turns, {result.duration_ms // 1000} s, "
        f"${result.total_cost_usd or 0:.2f}, {len(result.permission_denials or [])} denied tool calls"
    )
    if result.is_error or result.structured_output is None:
        # Without any cost no model answered, so the text is the API's own error.
        detail = "" if result.total_cost_usd else f": {(result.result or '')[:500]}"
        print(f"::error::Claude gave no answer ({result.subtype}){detail}")
        return 1
    end = f"end-{secrets.token_hex(16)}"
    with open(output_file, "a") as out:
        out.write(f"structured_output<<{end}\n{json.dumps(result.structured_output)}\n{end}\n")
    return 0


async def main():
    env = dict(os.environ)
    for name in RUNNER_ONLY:
        os.environ.pop(name, None)
    if "ACTIONS_ID_TOKEN_REQUEST_URL" not in env:
        print("::error::The job needs the permission id-token: write")
        return 1
    identity = env["ACTIONS_ID_TOKEN_REQUEST_URL"], env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"], Path(env["RUNNER_TEMP"]) / "claude-identity-token"
    write_identity_token(*identity)
    os.environ["ANTHROPIC_IDENTITY_TOKEN_FILE"] = str(identity[2])
    refresher = asyncio.create_task(keep_fresh(*identity))
    try:
        return report(await ask(env["INPUT_PROMPT"], options(env)), env["GITHUB_OUTPUT"])
    finally:
        refresher.cancel()
        identity[2].unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
