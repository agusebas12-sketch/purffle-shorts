# Automated pull-request security review

Purffle runs a free, repository-owned security workflow on every pull request targeting
`main` or `feature/animated-series-studio`, and on pushes to
`feature/animated-series-studio`.

## What runs

- **CodeQL (security-extended):** analyzes Python source and publishes findings to
  GitHub code scanning.
- **Bandit:** scans `purffle_shorts/` and `tests/`; high-severity, high-confidence
  findings fail the gate and are uploaded as SARIF when available.
- **pip-audit:** checks the installed project environment for known vulnerable
  dependencies. Any vulnerability or audit execution failure fails the gate.
- **PR security gate:** the single check intended to be required by branch protection.

The workflow uses read-only repository contents permissions plus the permission
needed to publish SARIF. It does not use secrets, paid AI services, external
LLM APIs, deployment credentials, or publishing credentials.

## Important limits

This is automated static and dependency analysis, not an AI reviewer or a guarantee
that code is safe. CodeQL findings are published in the Security tab; the required
gate currently fails on analyzer execution errors and on Bandit/pip-audit findings.
Review CodeQL alerts before merging even when the gate is green. CI tests, lint,
manual review, and visual/product acceptance remain separate requirements.

A green security gate does not prove a generated video is realistic or approved.
It does not authorize a cloud video provider, payment, publishing, or changes to
approved voice assets.

## Make the gate mandatory

After this workflow has run successfully at least once on the target branch:

1. Open **Settings → Rules → Rulesets** in the repository.
2. Create or edit a ruleset targeting `feature/animated-series-studio`
   (and `main` if that branch is used for releases).
3. Enable **Require status checks to pass**.
4. Add the exact check **PR security gate**.
5. Also require the existing CI checks before merging.
6. Save the ruleset.

The branch currently has no protection enabled. Until the ruleset is saved,
the workflow reports failures but GitHub does not technically prevent a merge.

GitHub Free supports required status checks for public repositories. See
[GitHub status checks](https://docs.github.com/en/pull-requests/reference/status-checks)
and [protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
