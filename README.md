# claude-workflows

Shared GitHub Actions for running Claude in the repositories of `nofuturekid` and `hellwand`. Claude is called through the
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) and signed in with
[workload identity federation](https://platform.claude.com/docs/en/manage-claude/workload-identity-federation), so no
repository stores a key. The Agent SDK is used instead of `anthropics/claude-code-action` because the API credit included
in the Claude plan covers the first and not the second.

All runs share the monthly credit. When it is used up they fail until the next month; nothing is billed as long as the
Console organization has no payment method.

The sign-in accepts only repositories of these two owners. To use this elsewhere, copy it and use your own ids.

## Reviews

A comment `/claude review [focus]` by the owner, a member or a collaborator starts a review of a pull request
([review.yml](.github/workflows/review.yml)). A repository takes part with this file, `.github/workflows/claude-review.yml`:

```yaml
name: claude-review

on:
  issue_comment:
    types: [created]

permissions: {}

jobs:
  review:
    if: github.event.issue.pull_request && startsWith(github.event.comment.body, '/claude review')
    permissions:
      contents: read
      pull-requests: write
      issues: write
      id-token: write
    uses: nofuturekid/claude-workflows/.github/workflows/review.yml@main
```

`with: instructions:` adds what to read and look for in that repository.

## Other runs

[claude/action.yml](claude/action.yml) is one Claude run with a prompt, tools and a JSON schema for the answer. Without
further rules Claude can only read files in the workspace: no shell, no network, no GitHub token.

Update the SDK: change `claude/requirements.in`, then
`uv pip compile --generate-hashes --universal --python-version 3.12 claude/requirements.in -o claude/requirements.txt`.
