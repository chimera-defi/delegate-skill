#!/usr/bin/env python3
"""Contract tests for SKILL.md.

SKILL.md is the repo's only shipped artifact, so the tests pin the things
other repos and the host rely on: the skill frontmatter, the cited routing
heading, the public-repo hygiene rules in AGENTS.md (no billing, prices,
balances or host paths), and sanity of the embedded lane commands.

Run: python3 tests/test_skill_md.py
"""

import concurrent.futures
import os
import re
import shutil
import subprocess
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
AGENTS = (ROOT / "AGENTS.md").read_text(encoding="utf-8")

REQUIRED_HEADING = "Picking the right delegate and model"

# agy model ids the routing table and command examples are allowed to use.
# Adding a lane means adding its id here on purpose.
AGY_MODEL_IDS = {
    "gemini-4-hydrogen-low",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-high",
    "gemini-4-neon-low",
    "gemini-4-neon-medium",
    "claude-sonnet-5-5-medium",
    "claude-opus-5-5-medium",
}

# Flags the doc itself bans; they may appear in prose ("never `--effort`")
# but never inside an actual command snippet.
BANNED_COMMAND_FLAGS = ("--effort", "xhigh", "/swarm")

SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?:^|[^A-Za-z0-9])(api[\s_-]?key|token|password|secret)\s*[:=]\s*\S"
)
HOST_PATH = re.compile(
    r"/home/|/Users/|/root/|~/|~[A-Za-z0-9_-]+/|\$HOME\b|[A-Za-z]:\\"
)


def frontmatter(text: str = SKILL) -> str:
    text = text.lstrip("\ufeff")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---(?:\r?\n|\Z)", text, re.DOTALL)
    if not match:
        raise AssertionError("SKILL.md has no YAML frontmatter block")
    return match.group(1)


def command_spans(text: str = SKILL) -> list[str]:
    """Command snippets: fenced code lines plus inline backtick spans with whitespace."""
    spans = []
    outside_lines = []
    fence_len = 0
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r")
        if fence_len:
            close = re.match(r"^ {0,3}(`{3,})[ \t]*$", line)
            if close and len(close.group(1)) >= fence_len:
                fence_len = 0
            elif line.strip():
                spans.append(line.strip())
        elif re.match(r"^ {0,3}`{3,}", line):
            fence_len = len(re.match(r"^ {0,3}(`+)", line).group(1))
        else:
            outside_lines.append(line)
    outside = "\n".join(outside_lines)
    spans.extend(
        s for s in re.findall(r"`([^`\n]+)`", outside) if re.search(r"\s", s)
    )
    return spans


def find_secret_material(text: str = SKILL):
    checks = (
        re.search(r"AIza[0-9A-Za-z_-]{10,}", text),
        re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", text),
        SECRET_ASSIGNMENT.search(text),
    )
    return next((m for m in checks if m), None)


def find_host_path(text: str = SKILL):
    return HOST_PATH.search(text)


class FrontmatterTest(unittest.TestCase):
    def test_name_is_delegate_skill(self):
        self.assertIn("name: delegate-skill", frontmatter())

    def test_required_fields(self):
        fm = frontmatter()
        self.assertRegex(fm, r"(?m)^description:\s*\S")
        self.assertIn("triggers:", fm)
        self.assertIn("allowed-tools:", fm)

    def test_triggers_and_tools_are_lists(self):
        fm = frontmatter()
        self.assertIn("allowed-tools:", fm, "missing allowed-tools list")
        triggers = re.findall(r"(?m)^\s+-\s+\S", fm.split("allowed-tools:")[0])
        self.assertGreaterEqual(len(triggers), 5, "expected a trigger list")
        tools = fm.split("allowed-tools:", 1)[1]
        self.assertIn("- Bash", tools)
        self.assertIn("- Read", tools)

    def test_frontmatter_accepts_crlf_and_bom(self):
        text = "\ufeff---\r\nname: delegate-skill\r\n---\r\nbody"
        self.assertIn("name: delegate-skill", frontmatter(text))

    def test_frontmatter_rejects_empty_input_cleanly(self):
        for bad in ("", "---\n", "no frontmatter", "---\nname: x\n"):
            with self.assertRaises(AssertionError):
                frontmatter(bad)

    def test_parse_huge_input_is_linear_enough(self):
        huge = "---\nname: delegate-skill\n---\n" + ("x " * 100000)
        self.assertIn("name: delegate-skill", frontmatter(huge))
        self.assertFalse(command_spans(huge))


class EdgeCaseTest(unittest.TestCase):
    def test_fenced_code_commands_are_scanned(self):
        text = "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n```\n"
        spans = command_spans(text)
        self.assertTrue(any("--effort" in s for s in spans))
        self.assertTrue(any(s.startswith("codex-slot exec") for s in spans))

    def test_empty_input_has_no_commands(self):
        self.assertEqual(command_spans(""), [])

    def test_secret_scanner_catches_prefixed_env_assignments(self):
        for sample in (
            "GEMINI_API_KEY=abc123",
            "MY_TOKEN=xyz",
            "GITHUB_SECRET: s3cr3t",
            "password=abc",
        ):
            self.assertIsNotNone(
                find_secret_material(sample), f"missed secret in {sample!r}"
            )

    def test_host_path_scanner_catches_tilde_and_home(self):
        for sample in (
            "~/secrets/key",
            "~/.claude/skills",
            "$HOME/.config/x",
            "/home/user/x",
            "C:\\Users\\x",
        ):
            self.assertIsNotNone(
                find_host_path(sample), f"missed host path {sample!r}"
            )

    def test_missing_frontmatter_is_rejected(self):
        with self.assertRaises(AssertionError):
            frontmatter("# no frontmatter here\n")

    def test_unclosed_fence_is_still_scanned(self):
        spans = command_spans("```sh\ncodex-slot exec --effort high\n")
        self.assertTrue(any("--effort" in s for s in spans))

    def test_longer_fence_is_not_closed_by_shorter_run(self):
        text = "````sh\na b\n```\nc d\n````\nafter `x y`"
        self.assertEqual(command_spans(text), ["a b", "```", "c d", "x y"])

    def test_indented_fences_are_scanned(self):
        text = "  ```sh\n  codex-slot exec --model gpt-6.3-astra\n\n  ```\n"
        spans = command_spans(text)
        self.assertIn("codex-slot exec --model gpt-6.3-astra", spans)

    def test_multiple_inline_commands_on_one_line(self):
        text = "run `codex-slot exec --model gpt-6.3-astra` then `grok -p x` now"
        spans = command_spans(text)
        self.assertIn("codex-slot exec --model gpt-6.3-astra", spans)
        self.assertIn("grok -p x", spans)

    def test_frontmatter_accepts_closing_fence_at_eof(self):
        fm = frontmatter("---\nname: delegate-skill\n---")
        self.assertIn("name: delegate-skill", fm)

    def test_secret_scanner_catches_spaced_api_key(self):
        self.assertIsNotNone(find_secret_material("API key: abc123"))

    def test_agent_tool_allowed_when_skill_uses_it(self):
        if "Agent tool" not in SKILL:
            self.skipTest("SKILL.md does not reference the Agent tool")
        tools = frontmatter().split("allowed-tools:", 1)[1]
        listed = set(re.findall(r"(?m)^\s+-\s+(\S+)\s*$", tools))
        self.assertIn("Agent", listed, "SKILL.md routes to the Agent tool but does not allow it")


class ContractTest(unittest.TestCase):
    def test_routing_heading_present_once(self):
        self.assertEqual(SKILL.count(f"## {REQUIRED_HEADING}"), 1)

    def test_agents_md_still_cites_heading(self):
        # AGENTS.md tells contributors the heading is a stable citation.
        self.assertIn(REQUIRED_HEADING, AGENTS)

    def test_backticks_balanced_per_line(self):
        for i, line in enumerate(SKILL.splitlines(), 1):
            self.assertEqual(
                line.count("`") % 2, 0, f"line {i} has unbalanced backticks"
            )


class PublicRepoHygieneTest(unittest.TestCase):
    """AGENTS.md: public repo — no billing, plan prices, balances or host paths."""

    def test_no_currency_or_prices(self):
        self.assertIsNone(re.search(r"US\$|\$\d|€\d|£\d", SKILL), "currency amount found")
        self.assertNotRegex(SKILL, r"(?i)\blist price\b|\bbilling\b")
        self.assertNotRegex(SKILL, r"(?i)\bplan prices?\b|\bprice list\b|\bcredit balance\b")

    def test_no_account_balances(self):
        self.assertIsNone(
            re.search(r"(?i)\bbalances?\b", SKILL),
            "account balance wording found (AGENTS.md bans it)",
        )

    def test_no_host_specific_paths(self):
        self.assertIsNone(find_host_path(SKILL), "host-specific path found")

    def test_no_secret_material(self):
        self.assertIsNone(find_secret_material(SKILL), "secret material found")

    def test_no_other_host_paths(self):
        for pattern in (r"~/.claude/", r"~/.ssh/", r"/etc/"):
            self.assertIsNone(re.search(pattern, SKILL), f"host path pattern {pattern}")


class CommandSanityTest(unittest.TestCase):
    def test_codex_build_row_uses_codex_slot(self):
        spans = [s for s in command_spans() if s.startswith("codex-slot exec")]
        self.assertTrue(spans, "no `codex-slot exec` command documented")
        for required in (
            "-m gpt-6.3-astra",
            "model_reasoning_effort=medium",
            "service_tier=priority",
            "</dev/null",
        ):
            self.assertTrue(any(required in s for s in spans), f"missing {required}")

    def test_agy_model_ids_are_known(self):
        for span in command_spans():
            for model in re.findall(r"--model\s+(\S+)", span):
                if model.startswith("<"):  # placeholder in a template command
                    continue
                self.assertIn(model, AGY_MODEL_IDS, f"unknown agy model id {model}")

    def test_banned_flags_never_in_commands(self):
        for span in command_spans():
            for flag in BANNED_COMMAND_FLAGS:
                self.assertNotIn(flag, span, f"banned flag {flag} in command: {span}")

    def test_documented_cli_commands_and_flags_exist_in_help(self):
        def flags(text: str) -> set[str]:
            return set(
                re.findall(
                    r"(?<![\w-])(--[A-Za-z][\w-]*|-[A-Za-z])(?=[\s,=<]|$)", text
                )
            )

        spans = command_spans()
        env = dict(os.environ, CODEX_GATE="off")

        def parts_for(command: str):
            return [
                part.strip()
                for span in spans
                for part in re.split(r"&&|\|\|", span)
                if part.strip() == command or part.strip().startswith(command + " ")
            ]

        def flags_for(command: str) -> set[str]:
            return set().union(*(flags(p) for p in parts_for(command)), set())

        jobs: dict[tuple[str, ...], dict] = {}

        def add_job(argv: tuple[str, ...], extra_env=None):
            jobs[argv] = {"argv": argv, "env": extra_env}

        add_job(("codex-slot", "exec", "--help"), env)
        add_job(("agy", "--help"))
        add_job(("devin-delegate", "--help"))
        add_job(("grok", "--help"))
        add_job(("gemini-api", "--help"))
        gemini_subs = ("tts", "transcribe", "generate", "video")
        for sub in gemini_subs:
            add_job(("gemini-api", sub, "--help"))

        colab_help = None
        colab_jobs = []
        if shutil.which("colab"):
            add_job(("colab", "--help"))
            colab_help = ("colab", "--help")
            for sub in ("run", "new", "upload", "exec", "download", "drivemount", "stop", "ssh"):
                if flags_for(f"colab {sub}"):
                    add_job(("colab", sub, "--help"))
                    colab_jobs.append(sub)

        def fetch(job):
            argv = job["argv"]
            exe = shutil.which(argv[0])
            if not exe:
                return None
            proc = subprocess.run(
                [exe, *argv[1:]],
                capture_output=True,
                text=True,
                timeout=30,
                env=job["env"],
            )
            return proc.stdout + proc.stderr

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            futures = {argv: ex.submit(fetch, job) for argv, job in jobs.items()}
            outs = {argv: fut.result() for argv, fut in futures.items()}

        def check(tool: str, help_out, documented: set[str], required=()):
            if help_out is None:
                return False
            with self.subTest(tool=tool):
                have = flags(help_out)
                missing = sorted(f for f in documented if f not in have)
                self.assertFalse(
                    missing, f"{tool}: SKILL.md flags not in --help: {missing}"
                )
                for token in required:
                    self.assertIn(
                        token, help_out, f"{tool}: documented subcommand {token!r} missing"
                    )
            return True

        tested = 0
        tested += check(
            "codex-slot exec",
            outs[("codex-slot", "exec", "--help")],
            flags_for("codex-slot exec"),
            ("exec",),
        )
        tested += check(
            "agy",
            outs[("agy", "--help")],
            set().union(*(flags(p) for p in parts_for("agy")), set()),
            ("models",),
        )
        tested += check(
            "devin-delegate",
            outs[("devin-delegate", "--help")],
            flags_for("devin-delegate"),
            ("--check",),
        )
        tested += check(
            "grok",
            outs[("grok", "--help")],
            flags_for("grok"),
            ("login",),
        )

        gemini_help = outs[("gemini-api", "--help")] or ""
        for sub in gemini_subs:
            sub_flags = set().union(
                *(flags(s) for s in spans if s.split()[:1] == [sub]), set()
            )
            tested += check(
                f"gemini-api {sub}",
                outs[("gemini-api", sub, "--help")],
                sub_flags,
            )
        if gemini_help:
            tested += 1
            with self.subTest(tool="gemini-api"):
                root_flags = flags(gemini_help)
                for flag in ("--dry-run", "--output-format"):
                    self.assertIn(flag, root_flags, f"gemini-api help lacks {flag}")
                for sub in gemini_subs:
                    self.assertIn(sub, gemini_help, f"gemini-api help lacks {sub!r}")

        if colab_help and outs.get(colab_help) is not None:
            root = outs[colab_help]
            tested += 1
            with self.subTest(tool="colab"):
                subs = sorted(
                    {
                        span.split()[1]
                        for span in spans
                        if len(span.split()) >= 2
                        and span.split()[0] == "colab"
                        and not span.split()[1].startswith("-")
                    }
                )
                for sub in subs:
                    self.assertRegex(root, rf"\b{re.escape(sub)}\b", f"colab help lacks {sub!r}")
            for sub in colab_jobs:
                tested += check(
                    f"colab {sub}",
                    outs[("colab", sub, "--help")],
                    flags_for(f"colab {sub}"),
                )

        if not tested:
            self.skipTest("no delegate CLIs installed on PATH")

    def test_documented_links_resolve(self):
        urls = sorted(set(re.findall(r"https?://[^\s)>`\]]+", SKILL)))
        self.assertTrue(urls, "SKILL.md cites no URL")
        for url in urls:
            url = url.rstrip(".,;")
            with self.subTest(url=url):
                req = urllib.request.Request(
                    url, headers={"User-Agent": "delegate-skill-tests"}
                )
                try:
                    with urllib.request.urlopen(req, timeout=15) as resp:
                        self.assertLess(resp.status, 400)
                except urllib.error.HTTPError as exc:
                    self.fail(f"{url} returned HTTP {exc.code}")
                except (urllib.error.URLError, TimeoutError) as exc:
                    self.skipTest(f"network unavailable: {exc}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
