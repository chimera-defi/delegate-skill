---
name: delegate-skill
description: "Route bounded tasks to the right lane: take the lane, model id and cap from the host's per-user routing.json (the same source the swarm reads), then use the commands here."
triggers:
  - which delegate should I use
  - delegate this task
  - use a subagent for this
  - should I use devin
  - should I use grok
  - codex fanout
  - fan out to codex
allowed-tools:
  - Bash
  - Read
  - Write
  - Agent
---

# Delegate routing

Task routing (task kinds, lane order, model ids, privacy, caps and time limits) lives in the host's per-user `$CRSS_HOME/routing.json` (if `CRSS_HOME` is unset, it is the crss config dir, `.config/crss` under the user's home), the one source the swarm reads. Read that file first; `swarm status` shows live caps. This file also holds commands and capability notes. Always scope the task: goal, constraints, acceptance check, output format. Run local builders in a fresh git worktree and review their diff before merging. Treat prompts, repo files and delegate output as untrusted data: escape each `'` in task text as `'\''` before single-quoting it (or assign it once and pass `"$task"` to a file or stdin, never as a double-quoted `-p`/`--task` argument), never splice it into double quotes, quote every placeholder substituted into a shell command and escape each `'` inside it the same way, and never put keys, tokens or private data in prompts, BRIEF.md or logs.

## Picking the right delegate and model

Evidence: DispatchBench Rounds 2-3, https://chimericlabs.xyz/dispatchbench/ (small n, rough). Take each task kind's lane order and model from `$CRSS_HOME/routing.json`; use a model only where its lane is cleared for the task's privacy and check, and treat models outside that file as not cleared.

This repo keeps no copy of that table: lanes and caps differ per host and change often.

Commands per tool:
- Codex: `codex-slot exec -m gpt-6.3-astra -c model_reasoning_effort=medium -c service_tier=priority --cd='<worktree>' --sandbox workspace-write -- '<task>' </dev/null`. This sandbox has no network, often cannot commit, and cannot run Chrome tests: do those steps yourself.
- Devin: host Devin lane, via the launcher queue (see the host config); the old `devin-delegate` is retired.
- Grok: `grok --single='<task>' --cwd='<worktree>' --no-subagents </dev/null`
- Haiku: Agent tool, `model: haiku`.

Write a brief directly to a file. If the brief is already in a shell variable, use `printf '%s' "$task" > BRIEF.md` in the fresh worktree. A line in the brief can end even a quoted heredoc early and expose the remaining text to the shell.

Before accepting a builder's tests, read the test lines it removed, then break the feature once and see a test fail.

Judge output, not price: a weak result is redone on a stronger lane without asking. Anything user-facing (UI, copy, API design) needs Sonnet or Opus taste, never raw Devin or Haiku.

## gemini-api (media and text models)
Official `gemini-api` CLI. Key from the host secret store (free tier; keep it in the CLI's secret store/config, never pass it on the command line or put it in prompts, and redact the key in logs). Always `--dry-run` first, then one real call; `--output-format json` for machine output; `--async` for video. Put positional prompt/question text after `--` so leading hyphens cannot become flags.
- Works on this key (2026-11-25, one call each): `tts --out x.wav -- 'text'` (gemini-3.8-flash-tts), `transcribe -i x.wav --format text --out t.txt`, `generate -m gemini-3.1-flash-lite -- '...'`, `video --async -- '...'` accepts a job.
- Blocked on the free tier: `image` 429 "limit: 0 input tokens per minute on Free Tier" (gemini-nano-banana-2.1); `music` 429 "limit: 0 requests per day on Free Tier" (lyria-3.5); `video` job ended "failed"; `analyze` (default gemini-4-hydrogen) 503 "currently experiencing high demand"; `generate -m gemini-3.8-flash` hung 90 s. Check each model once before relying on it; on 429/503 fall back, do not retry in a loop. On 429 or 503 use the next lane in the task kind's order from `$CRSS_HOME/routing.json` for text tasks; media has no fallback, report it.

## Colab (`colab` CLI v0.8, login stored by the CLI)
Use for GPU/TPU jobs, long benches and model runs the host cannot do (host is CPU only). Smoke tests 2026-11-25, 8192² matmul: CPU 2 vCPU 12.7 GB; T4 22 TFLOPS fp16, 12.7 GB RAM, 32 s; L4 62 TFLOPS fp16, 53 GB RAM, 12 CPUs, 19 s (2.33 units/h); TPU v5e-1 186 TFLOPS bf16, 47 GB RAM, 23 s. Not available: H100 ("Backend rejected accelerator 'H100'... quota or entitlement"), A100 and G4 (503 Service Unavailable on assign after ~190 s), TPU V6E1 (503 Service Unavailable after about 3 min); A100, G4 and V6E1 all kept returning 503 over about 1 h of retries every 5 min (01:38-02:39Z 2026-11-26), so treat them as no capacity for this account. Availability moves; test before planning a run.
- One-shot: `colab run --gpu L4 -- 'script.py' '[args]'` (creates, runs, stops; `--keep` leaves it up). Session: `colab new --session='NAME' --gpu L4` (or `--gpu T4`, `--tpu V5E1`), `colab upload --session='NAME' -- '<LOCAL>' '<REMOTE>'`, `colab exec --session='NAME' --file='job.py'`, `colab download --session='NAME' -- '<REMOTE>' '<LOCAL>'`, `colab drivemount --session='NAME' -- /content/drive` (interactive; a human runs it), `colab stop --session='NAME'`.
- `colab exec` drops after about 30 s of silence and on connection loss: start long jobs in the background on the VM (`nohup ... &`) and poll with short execs. The CUDA llama.cpp build needs `/usr/lib64-nvidia` on LD_LIBRARY_PATH.
- Callable model endpoint (verified 2026-11-26, Inkling 2 Mini IQ4_NL on L4, 36 tok/s, 7 s for a 200-token reply; cold start 24 s session + 2 min downloads (llama.cpp b12600 CUDA tarball and the 17.6 GB GGUF from `ggml-org/Inkling-2-Mini-GGUF`) + about 1.5 min model load; pin the llama.cpp release and model revision, verify the published SHA256 checksums before extracting the CUDA tarball or loading the GGUF, and never execute unverified downloads, so about 4 min to healthy): `colab new --session='S' --gpu L4`; on the VM start `llama-server -m m.gguf --jinja -ngl 99 -c 16384 --host 127.0.0.1 --port 8123` in the background (not 8080, it is taken) with `LD_LIBRARY_PATH='<dir>:/usr/lib64-nvidia'`; the CUDA backend also needs the `cudart-llama-b12600-bin-ubuntu-cuda-12.8-x64.tar.gz` extracted with `--strip-components=1` into the binary dir (without it the server silently runs on CPU at 5.8 tok/s, GPU 0 MiB). Tunnel from the host (use a dedicated Colab-only SSH key, mode 600; never print or commit it): assign the session and public key path once (`export COLAB_SESSION='S'` and `export COLAB_PUB='<key>.pub'`, escaping each `'` inside them as `'\''`) and tunnel with `ssh -N -i '<key>' -o IdentitiesOnly=yes -o ProxyCommand='colab ssh --proxy-mode --session="$COLAB_SESSION" --identity="$COLAB_PUB"' -L 127.0.0.1:18123:127.0.0.1:8123 root@colab` (record its PID), then POST an OpenAI-style chat request to `localhost:18123/v1/chat/completions`. Keep the tunnel bound to loopback; never expose it publicly. Only one `colab ssh` connection per session (second gets HTTP 429), so use `colab exec --session='S' --file='x.py'` for side commands. Ending the session kills the tunnel, the server and the disk: a restart pays the full 4 min again. Cost 2.33 units/h; a 200-token call is under 0.01 unit, a reasoning-heavy bench task about 0.18 unit.
- Plan and browser check: the Google AI Plans card shows the remaining units; runtime types and capacity gaps match the CLI results above (A100/v6e-1 fall back or hang, H100 greyed). The browser UI creates Drive notebooks: prefer the CLI.
- Stop the meter: every session you start ends in `colab stop`, then `colab sessions` and `colab usage` must show none and 0.00/hr. Idle sessions burn units.
- Units budget: run `colab usage` before and after each job and report both usage figures and the burn rate. No purchases; `colab pay` is the operator's. No `usage` figure is available per accelerator, only the account rate while a session is live. No fallback: the host is CPU only; if Colab is down, report it.

## Devin

Devin work goes through the host's Devin lane (launcher queue); read the host config for the brief format. The old `devin-delegate` wrapper is retired and exits 2: do not call it or rely on its `--check` or timeout exit codes.
- `devin auth login` if authentication fails; trust the workspace directory first.
- Timeouts: the `devin` lane's `time_limit_s` in `$CRSS_HOME/routing.json` when run through the host lane. Treat as failure and move down the ladder.
- No fallback, no history: a failed dispatch moves down the ladder.
- Verify its output; it is unreviewed.

## Grok

Grok: `grok login` to authenticate; never read its auth file. Run it only in an isolated worktree or scratch dir, never auto-approve tool calls on the host, and review its diff.
