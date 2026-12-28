"""Post Claude's review: one inline comment per finding, the summary into the status comment."""

import json
import os
import re
import subprocess
import sys

# The Claude API token, GitHub tokens, GitHub's identity token (a JWT).
TOKEN = re.compile(r"sk-ant-|gh[pousr]_[A-Za-z0-9]{20}|github_pat_|eyJ[A-Za-z0-9_-]{20,}\.")


def gh(*args, body):
    return subprocess.run(["gh", "api", *args, "--input", "-"], input=json.dumps(body), text=True, capture_output=True)


def summary(review, inline):
    """The summary comment. A finding GitHub took as inline comment is only named here."""
    out = ["## Claude review", "", review["verdict"], ""]
    for finding, posted in zip(review["findings"], inline):
        place = f"`{finding['path']}:{finding['line']}`"
        out.append(f"- {finding['title']} ({place})" if posted else f"- **{finding['title']}** ({place}): {finding['body']}")
    if review["questions"]:
        out += ["", "### Questions for the author", ""] + [f"- {question}" for question in review["questions"]]
    out += ["", f"Checked: {review['checked']}"]
    return "\n".join(out)


def main():
    repo, pr = os.environ["GITHUB_REPOSITORY"], os.environ["PR"]
    raw = os.environ["OUTPUT"]
    review = json.loads(raw)
    # Defence in depth: Claude's tools cannot reach a token. Checked before anything is public.
    if TOKEN.search(raw):
        print("::error::The review contains something shaped like a token; not posted")
        return 1
    inline = []
    for finding in review["findings"]:
        body = {
            "commit_id": os.environ["HEAD_SHA"],
            "path": finding["path"],
            "line": finding["line"],
            "side": "RIGHT",
            "body": f"**{finding['title']}**\n\n{finding['body']}",
        }
        # GitHub refuses lines outside the diff; those findings go into the summary in full.
        inline.append(gh("-X", "POST", f"repos/{repo}/pulls/{pr}/comments", body=body).returncode == 0)
    done = gh("-X", "PATCH", f"repos/{repo}/issues/comments/{os.environ['COMMENT']}", body={"body": summary(review, inline)})
    if done.returncode:
        print(f"::error::Summary not posted: {done.stderr[:300]}")
    return done.returncode


if __name__ == "__main__":
    sys.exit(main())
