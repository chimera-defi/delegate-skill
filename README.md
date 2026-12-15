# delegate-skill

A Claude Code skill (`SKILL.md`) with the commands for each delegate lane: Gemini and Claude via `agy` (tiered model routing backed by DispatchBench Rounds 2-3), Codex, Devin, Grok.

## Quickstart

Clone the repo, link the skill into Claude Code's skills directory, and run the contract tests:

```sh
git clone https://github.com/chimera-defi/delegate-skill.git
cd delegate-skill
mkdir -p ~/.claude/skills
ln -sfn "$(pwd)" ~/.claude/skills/delegate-skill
python3 tests/test_skill_md.py
```

Contributor and public-repo rules live in `AGENTS.md`.
