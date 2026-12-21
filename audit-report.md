# lp-11-1220-cont survey: delegate-skill

Verdict: small, healthy docs-only skill; main risk is staleness/host-erosion of SKILL.md, not code.

## Architecture (250 words)
Repo is one shipped artifact: `SKILL.md` (84 lines), a Claude Code skill whose YAML frontmatter declares name, description, triggers and allowed-tools (`SKILL.md:1-20`), and whose body is a routing table plus per-lane command reference. It routes tasks by evidence (DispatchBench Rounds 2-3) across Codex, Gemini/Claude via `agy`, Devin, Grok, `gemini-api` media models, Colab GPU/TPU jobs, and Claude/Haiku fallbacks (`SKILL.md:26-44`). Detailed sections give exact CLI invocations, quota-pool semantics, stop rules (429/503 hard stop), and operational hazards (`SKILL.md:46-84`). Host config owns ladders/quotas per `AGENTS.md:3`; README only covers symlink install and the contract-test command (`README.md:7-16`). The companion `tests/test_skill_md.py` (694 lines) is the sole enforcement layer: stdlib `unittest`, parsing SKILL.md text via regex without YAML libs. It tests frontmatter edge cases, fence-aware command extraction, secret/host-path/currency hygiene for the public repo, command sanity (codex flags, known agy model ids, banned flags), thread safety, and subprocess entry-point behavior (`tests/test_skill_md.py:169-691`). Test fixtures synthesize temp repos by copying the test and `AGENTS.md` (`tests/test_skill_md.py:642-652`). There is no executable runtime code.

## Findings
- `SKILL.md:36-37,57-59,63-64,70-73`: embeds host-specific quota points, floors, account limits and dated smoke-test results despite `AGENTS.md:3` ("do not copy host specifics here") — tests only gate paths/secrets/currency, not these.
- `SKILL.md:3,34-42`: hardcodes model ids and bench scores; `tests/test_skill_md.py:34-42` duplicates the id allowlist, so a lane change silently requires test edits and table evidence still cites "small n, rough" (`SKILL.md:28`).
- `tests/test_skill_md.py:70-87,164-166`: path scanner strips URLs before matching, so host paths embedded in a URL/query escape hygiene; it also scans only SKILL.md, not README/AGENTS/commit bodies.
- Concrete risk: SKILL.md is both public doc and host runbook; rotating CLI names, model ids or quota floors will drift from the duplicated allowlist and stale account numbers, and updating one without the other breaks the contract test.
