#!/usr/bin/env python3
"""Contract tests for SKILL.md.

SKILL.md is the repo's only shipped artifact, so the tests pin the things
other repos and the host rely on: the skill frontmatter, the cited routing
heading, the public-repo hygiene rules in AGENTS.md (no billing, prices,
balances or host paths), and sanity of the embedded lane commands.

Run: python3 tests/test_skill_md.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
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
    r"(?i)(?<![A-Za-z0-9_-])[A-Za-z0-9_-]*"
    r"(?:api[_-]?key|private[_-]?key|access[_-]?key|token|password|passwd|secret)"
    r"s?(?![A-Za-z])[A-Za-z0-9_-]*\s*[:=]\s*\S"
)
HOST_PATH = re.compile(
    r"/home/|/Users/|/root/|~/|~[A-Za-z0-9_-]+/|\$(?:HOME\b|\{HOME\})"
    r"|%USERPROFILE%|(?<![A-Za-z0-9])[A-Za-z]:[\\/]",
    re.IGNORECASE,
)


def frontmatter(text: str = SKILL) -> str:
    text = text.lstrip("\ufeff")
    match = re.match(
        r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", text, re.DOTALL
    )
    if not match:
        raise AssertionError("SKILL.md has no YAML frontmatter block")
    return match.group(1)


_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE = re.compile(r"^(`+|~+)[ \t]*$")


def command_spans(text: str = SKILL) -> list[str]:
    """Command snippets: fenced code lines plus inline backtick spans with whitespace."""
    spans: list[str] = []
    fence = None
    for line in text.splitlines():
        if fence is not None:
            indent = len(line) - len(line.lstrip(" "))
            close = _FENCE_CLOSE.match(line.lstrip(" ")) if indent <= 3 else None
            if (
                close
                and close.group(1)[0] == fence[0]
                and len(close.group(1)) >= len(fence)
            ):
                fence = None
                continue
            stripped = line.strip()
            if stripped:
                spans.append(stripped)
            continue
        opener = _FENCE_OPEN.match(line)
        if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
            fence = opener.group(1)
            continue
        spans.extend(
            s for s in re.findall(r"`([^`\n]+)`", line) if re.search(r"\s", s)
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
        for bad in ("", "---\n", "---\n---\n", "no frontmatter", "---\nname: x\n"):
            with self.assertRaises(AssertionError):
                frontmatter(bad)

    def test_frontmatter_accepts_eof_closer_and_delimiter_whitespace(self):
        for text in (
            "---\nname: delegate-skill\n---",
            "---\r\nname: delegate-skill\r\n---",
            "--- \nname: delegate-skill\n---\t\nbody",
            "---\nname: delegate-skill\n---  \r\nbody",
        ):
            self.assertIn("name: delegate-skill", frontmatter(text), repr(text))

    def test_frontmatter_rejects_bad_closer_text(self):
        for bad in ("---\nname: x\n--- x\nbody", "---\nname: x\n----\nbody"):
            with self.assertRaises(AssertionError):
                frontmatter(bad)

    def test_parse_huge_input_is_linear_enough(self):
        huge = "---\nname: delegate-skill\n---\n" + ("x " * 100000)
        self.assertIn("name: delegate-skill", frontmatter(huge))
        self.assertFalse(command_spans(huge))

    def test_frontmatter_rejects_huge_unclosed_input(self):
        huge = "---\n" + ("x " * 100000)
        with self.assertRaises(AssertionError):
            frontmatter(huge)


class EdgeCaseTest(unittest.TestCase):
    def test_fenced_code_commands_are_scanned(self):
        text = "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n```\n"
        spans = command_spans(text)
        self.assertTrue(any("--effort" in s for s in spans))
        self.assertTrue(any(s.startswith("codex-slot exec") for s in spans))

    def test_empty_input_has_no_commands(self):
        self.assertEqual(command_spans(""), [])

    def test_tilde_and_indented_fences_are_scanned(self):
        self.assertIn(
            "codex --effort high",
            command_spans("~~~sh\ncodex --effort high\n~~~\n"),
        )
        self.assertIn(
            "cmd --effort high",
            command_spans("  ```sh\ncmd --effort high\n  ```\n"),
        )

    def test_longer_fence_keeps_inner_fences_as_content(self):
        spans = command_spans("````md\n```sh\ncmd one\n```\ncmd two\n````\n")
        for expected in ("```sh", "cmd one", "```", "cmd two"):
            self.assertIn(expected, spans)

    def test_unclosed_fence_content_is_still_scanned(self):
        spans = command_spans("```sh\ncodex-slot exec --effort high\n")
        self.assertIn("codex-slot exec --effort high", spans)

    def test_unclosed_fence_huge_input_is_linear(self):
        malformed = "```sh\ncodex-slot exec --effort high\n" * 4000
        start = time.monotonic()
        spans = command_spans(malformed)
        elapsed = time.monotonic() - start
        self.assertTrue(any("--effort" in s for s in spans))
        self.assertLess(elapsed, 2.0, f"command_spans took {elapsed:.2f}s")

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

    def test_secret_scanner_catches_compound_and_private_keys(self):
        for sample in (
            "AWS_SECRET_ACCESS_KEY=abc123",
            "export AWS_SECRET_ACCESS_KEY=abc123",
            "AWS_ACCESS_KEY_ID=abc123",
            "SECRET_KEY=s3cr3t",
            "MY_TOKENS=xyz",
            "DB_PASSWORD_HASH=abc",
            "PRIVATE_KEY=abc",
        ):
            self.assertIsNotNone(
                find_secret_material(sample), f"missed secret in {sample!r}"
            )

    def test_secret_scanner_ignores_plain_words(self):
        for sample in ("tokenizer=bert", "monkey=banana", "secret store: ok"):
            self.assertIsNone(find_secret_material(sample), repr(sample))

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

    def test_host_path_scanner_catches_braced_home_and_windows_paths(self):
        for sample in (
            "${HOME}/.config/x",
            "D:/work/repo",
            "%USERPROFILE%\\x",
            "~root/secret",
        ):
            self.assertIsNotNone(
                find_host_path(sample), f"missed host path {sample!r}"
            )

    def test_host_path_scanner_ignores_urls(self):
        self.assertIsNone(
            find_host_path("https://chimericlabs.xyz/dispatchbench/")
        )

    def test_missing_frontmatter_is_rejected(self):
        with self.assertRaises(AssertionError):
            frontmatter("# no frontmatter here\n")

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

    def test_no_account_balances(self):
        self.assertIsNone(
            re.search(r"(?i)\bbalances?\b", SKILL),
            "account balance wording found (AGENTS.md bans it)",
        )

    def test_no_host_specific_paths(self):
        self.assertIsNone(find_host_path(SKILL), "host-specific path found")

    def test_no_secret_material(self):
        self.assertIsNone(find_secret_material(SKILL), "secret material found")

    def test_no_plan_prices_or_credit_balances(self):
        self.assertIsNone(
            re.search(r"(?i)\bplan prices?\b|\bprice list\b|\bcredit balance\b", SKILL),
            "plan price or credit balance wording found",
        )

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

    def test_lane_entry_points_documented(self):
        self.assertIn("agy models", SKILL)
        self.assertIn("/usage", SKILL)
        self.assertIn("devin-delegate --check", SKILL)
        self.assertIn("grok -p", SKILL)
        self.assertIn("--dry-run", SKILL)

    def test_concurrency_cap_documented(self):
        self.assertRegex(SKILL, r"(?i)max\s+6\s+concurrent")

    def test_review_lane_guards(self):
        review_row = next(
            (line for line in SKILL.splitlines() if line.startswith("| Review |")),
            None,
        )
        self.assertIsNotNone(review_row, "no Review row in the routing table")
        self.assertIn("gpt-6.3-astra", review_row)
        self.assertIn("Fable", review_row)
        self.assertRegex(review_row, r"never `?gpt-6\.1-sol`? or Grok")
        self.assertIn("Gemini output is advisory, never a review signature", SKILL)
        self.assertRegex(SKILL, r"(?i)Small mechanical work, never review")

    def test_agy_stop_rules(self):
        self.assertRegex(SKILL, r"(?i)Hard stop on the first.*429.*503")
        self.assertIn("RESOURCE_EXHAUSTED", SKILL)
        self.assertIn("UNAVAILABLE", SKILL)
        self.assertRegex(SKILL, r"no retry loops")
        self.assertRegex(SKILL, r"Gemini 5-hour remaining >= 15% and weekly remaining >= 15%")
        self.assertIn("Two separate agy quota pools", SKILL)

    def test_devin_exit_codes(self):
        self.assertRegex(SKILL, r"Exit 126:.*Do not retry")
        self.assertRegex(SKILL, r"Exit 124: timed out")
        self.assertIn("DEVIN_DELEGATE_TIMEOUT", SKILL)
        self.assertIn("default 600 s", SKILL)

    def test_colab_meter_and_purchase_rules(self):
        self.assertRegex(SKILL, r"every session you start ends in `colab stop`")
        self.assertRegex(SKILL, r"colab sessions` and `colab usage` must show none and 0\.00/hr")
        self.assertIn("No purchases", SKILL)
        self.assertRegex(SKILL, r"run `colab usage` before and after each job")


CHILD_ENV = "DELEGATE_SKILL_TEST_CHILD"


class ConcurrencyTest(unittest.TestCase):
    def test_helpers_are_thread_safe_on_mixed_inputs(self):
        skill = (
            "---\nname: delegate-skill\n---\n"
            "```sh\ncmd --effort high\n```\nTOKEN=abc ~/x\n"
        )

        def work(_):
            return (
                frontmatter(skill),
                tuple(command_spans(skill)),
                bool(find_secret_material("AWS_SECRET_ACCESS_KEY=abc")),
                bool(find_host_path("${HOME}/x")),
            )

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(work, range(64)))
        expected = results[0]
        self.assertEqual(set(results), {expected})
        self.assertIn("cmd --effort high", expected[1])
        self.assertTrue(expected[2])
        self.assertTrue(expected[3])

    def test_helpers_are_thread_safe_on_malformed_input(self):
        malformed = "```sh\ncodex --effort high\n" * 200

        def work(_):
            return tuple(command_spans(malformed))

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(work, range(32)))
        self.assertEqual(len(set(results)), 1)
        self.assertTrue(any("--effort" in span for span in results[0]))


class EntryPointTest(unittest.TestCase):
    def run_suite(self, root: Path):
        env = os.environ.copy()
        env[CHILD_ENV] = "1"
        return subprocess.run(
            [sys.executable, str(root / "tests" / "test_skill_md.py")],
            cwd=str(root.parent),
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def make_temp_repo(self, directory: Path, skill_text):
        root = directory / "repo"
        (root / "tests").mkdir(parents=True)
        shutil.copy2(
            ROOT / "tests" / "test_skill_md.py",
            root / "tests" / "test_skill_md.py",
        )
        (root / "AGENTS.md").write_text(AGENTS, encoding="utf-8")
        if skill_text is not None:
            (root / "SKILL.md").write_text(skill_text, encoding="utf-8")
        return root

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_suite_exits_zero_from_unrelated_cwd(self):
        result = self.run_suite(ROOT)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("OK", result.stderr + result.stdout)

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_empty_malformed_and_missing_skill_exit_nonzero(self):
        cases = (
            ("empty", ""),
            ("unclosed-frontmatter", "---\nname: delegate-skill\n"),
            ("missing-file", None),
        )
        for label, skill_text in cases:
            with self.subTest(label):
                with tempfile.TemporaryDirectory() as directory:
                    root = self.make_temp_repo(Path(directory), skill_text)
                    result = self.run_suite(root)
                    self.assertNotEqual(
                        result.returncode, 0, f"{label} SKILL.md was accepted"
                    )
                    self.assertTrue(result.stderr or result.stdout)

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_concurrent_runs_succeed(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.run_suite(ROOT), range(4)))
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr[-1000:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
