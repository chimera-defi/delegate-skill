#!/usr/bin/env python3
"""Contract tests for SKILL.md.

SKILL.md is the repo's only shipped artifact, so the tests pin the things
other repos and the host rely on: the skill frontmatter, the cited routing
heading, the public-repo hygiene rules in AGENTS.md (no billing, prices,
balances or host paths), and sanity of the embedded lane commands.

Run: python3 tests/test_skill_md.py
"""

import re
import unittest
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
    r"(?i)(?:^|[^A-Za-z0-9])(?:"
    r"api[_-]?\s?key|access[_-]?\s?key(?:[_-]?\s?id)?|"
    r"secret(?:[_-]?\s?key)?|private[_-]?\s?key|client[_-]?\s?secret|"
    r"token|password|passwd|passphrase|"
    r"credentials?|auth(?:orization)?"
    r")\s*[:=]\s*\S"
)
SECRET_VALUE_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{16,}=*"),
    re.compile(r"://[^\s/:@]+:[^\s/@]+@[^\s]+"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
)
HOST_PATH = re.compile(
    r"/(?:home|Users|root|etc)\b|~/|~[A-Za-z0-9_-]+/|"
    r"\$\{(?:HOME|USERPROFILE|APPDATA)\}|"
    r"\$(?:HOME|USERPROFILE|APPDATA)\b|"
    r"(?i:%(?:USERPROFILE|APPDATA|HOMEPATH)%)|"
    r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]"
)


def frontmatter(text: str = SKILL) -> str:
    text = text.lstrip("\ufeff")
    match = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not match:
        raise AssertionError("SKILL.md has no YAML frontmatter block")
    return match.group(1)


FENCE_OPEN = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})(.*)$")


def command_spans(text: str = SKILL) -> list[str]:
    """Command snippets: fenced code lines plus inline backtick spans with whitespace."""
    spans = []
    outside_lines = []
    fence_char = ""
    fence_len = 0
    for line in text.splitlines():
        if fence_char:
            closer = re.match(
                r"^[ \t]{0,3}" + re.escape(fence_char) + "{%d,}[ \t]*$" % fence_len,
                line,
            )
            if closer:
                fence_char = ""
                fence_len = 0
            else:
                stripped = line.strip()
                if stripped:
                    spans.append(stripped)
            continue
        opener = FENCE_OPEN.match(line)
        if opener and not (
            opener.group(1).startswith("`") and "`" in opener.group(2)
        ):
            fence_char = opener.group(1)[0]
            fence_len = len(opener.group(1))
            continue
        outside_lines.append(line)
    outside = "\n".join(outside_lines)
    spans.extend(
        s for s in re.findall(r"`([^`\n]+)`", outside) if re.search(r"\s", s)
    )
    return spans


def find_secret_material(text: str = SKILL):
    checks = [pattern.search(text) for pattern in SECRET_VALUE_PATTERNS]
    checks.append(SECRET_ASSIGNMENT.search(text))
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
    def test_fenced_code_variants_are_scanned(self):
        for text in (
            "````sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n````\n",
            "~~~sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n~~~\n",
            "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n",
        ):
            spans = command_spans(text)
            self.assertTrue(
                any("--effort" in s for s in spans),
                f"missed fenced command in {text!r}",
            )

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

    def test_secret_scanner_catches_compound_keys_and_common_tokens(self):
        for sample in (
            "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE",
            "SECRET_KEY=abc123",
            "DB_PASSWD=hunter2",
            "OPENAI_API_KEY=sk-proj-abcdefghijklmnop1234",
            "credential: ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz",
            "DATABASE_URL=postgres://user:pass@example.com/db",
        ):
            self.assertIsNotNone(
                find_secret_material(sample), f"missed secret in {sample!r}"
            )

    def test_secret_scanner_catches_spaced_key_names(self):
        for sample in (
            "API key: abc123",
            "Secret key: xyz",
            "access key = foo",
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

    def test_host_path_scanner_catches_home_variants_and_windows_slashes(self):
        for sample in (
            "${HOME}/.config/x",
            "%USERPROFILE%\\secrets",
            "%appdata%\\token",
            "C:/Users/x",
            "/etc/passwd",
        ):
            self.assertIsNotNone(
                find_host_path(sample), f"missed host path {sample!r}"
            )

    def test_host_path_scanner_catches_bare_system_dirs(self):
        for sample in ("ls /root", "cd /home", "cat /etc", "ls /Users"):
            self.assertIsNotNone(
                find_host_path(sample), f"missed host path {sample!r}"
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
