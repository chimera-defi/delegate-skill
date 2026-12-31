# delegate-skill

A Claude Code skill (`SKILL.md`) with the commands for each delegate lane: Codex, Devin, Grok and Haiku, plus `gemini-api` for media/text models and Colab for GPU/TPU jobs.

Write-up: [What happened when we gave our AI agents a job queue](https://chimericlabs.xyz/research/agent-swarm-map/)

## Quickstart

Clone the repo, create Claude Code's skills directory if needed, link the skill into it, and run the contract tests:

```sh
git clone https://github.com/chimera-defi/delegate-skill.git
mkdir -p ~/.claude/skills
ln -sfn "$(pwd)/delegate-skill" ~/.claude/skills/delegate-skill
python3 -m unittest discover -s delegate-skill/tests
```

Contributor and public-repo rules live in `AGENTS.md`.
