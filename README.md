# delegate-skill

A Claude Code skill (`SKILL.md`) with the commands for each delegate lane: Gemini and Claude via `agy` (tiered model routing backed by DispatchBench Rounds 2-3), Codex, Devin, Grok, plus `gemini-api` for media/text models and Colab for GPU/TPU jobs.

## Quickstart

Clone the repo, create Claude Code's skills directory if needed, link the skill into it, and run the contract tests:

```sh
git clone https://github.com/chimera-defi/delegate-skill.git
mkdir -p ~/.claude/skills
ln -sfn "$(pwd)/delegate-skill" ~/.claude/skills/delegate-skill
python3 delegate-skill/tests/test_skill_md.py
cd delegate-skill
mkdir -p ~/.claude/skills
ln -sfn "$(pwd)" ~/.claude/skills/delegate-skill
python3 tests/test_skill_md.py
```

Contributor and public-repo rules live in `AGENTS.md`.
