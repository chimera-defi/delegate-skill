#!/usr/bin/env python3
"""Contract tests for SKILL.md: frontmatter, routing heading, hygiene and commands.

Run: python3 tests/test_skill_md.py
"""

from __future__ import annotations

import bisect
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "SKILL.md").read_text(encoding="utf-8")
AGENTS = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")

# README's `~/.claude/skills` is Claude Code's standard per-user install
# directory: a portable setup instruction, not a machine-specific host path.
PORTABLE_README_HOST_PATH = "~/.claude/skills"

REQUIRED_HEADING = "Picking the right delegate and model"

# agy model ids allowed in the routing table and command examples.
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
    r"(?i)(?<![A-Za-z0-9_.-])[\"'`]?[A-Za-z0-9_.-]*"
    r"(?:api[ \t_.-]*key|private[ \t_.-]*key|access[ \t_.-]*key(?:[ \t_.-]*id)?|"
    r"secret(?:[ \t_.-]*key)?|client[ \t_.-]*secret|token|pass(?:word|wd|phrase|code)?|pwd|"
    r"credentials?|(?<![A-Za-z0-9])cred|(?<![A-Za-z])auth(?:orization)?(?:[ \t_.-]*key)?|bearer|priv(?:ate)?[ \t_.-]*key|(?<![A-Za-z0-9])key)"
    r"s?(?:(?![A-Za-z])|(?-i:(?<=[a-z])(?=[A-Z])))[A-Za-z0-9_.-]*(?:\\*[\"'`])?\]?[ \t]*"
    r"(?:(?<![=!<>])=(?!=)|:|(?:\*\*|//|\.\.?|<<<|>>>|<<|>>|\|\||&&|\?\?|[-+*/%@&^|?])=)[ \t]*(?:\S|(?:\r?\n[ \t]*)*\r?\n[ \t]+\S|\r?\n[ \t]*\S+[ \t]*(?=\r?\n|$))"
)
SECRET_VALUE_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z_-]{10,}"),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY[A-Z ]*-----", re.IGNORECASE),
    re.compile(
        r"\b(?:sk|rk)[-_](?:(?:proj|live|test)[-_])?[A-Za-z0-9_-]{16,}"
    ),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bwhsec_[A-Za-z0-9]{16,}"),
    re.compile(r"\bxapp-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bgl(?:pat|dt|rt|cbt)-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\b(?:hf|npm)_[A-Za-z0-9]{20,}"),
    re.compile(r"\bpypi-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bya29\.[A-Za-z0-9_-]{20,}"),
    re.compile(r"https://hooks\.slack\.com/services/[A-Za-z0-9/_-]{20,}"),
    re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{16,}"),
    re.compile(r"(?i)\bBearer(?:\s+|:\s*)[A-Za-z0-9._~+/-]{16,}=*"),
    re.compile(
        r"(?:[A-Za-z][A-Za-z0-9+.-]*:)?//(?:[^\s/:@]*):[^\s/@]+@[^\s]+"
    ),
    re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
    ),
)
HOST_PATH = re.compile(
    r"(?<![A-Za-z0-9./\\])[/\\]+(?:\.{1,2}[/\\]+)*(?:home|Users|root|etc|opt|var|srv|mnt|private)\b|"
    r"(?<![A-Za-z0-9./])[/\\]+(?:\.{1,2}[/\\]+)*usr[/\\]+(?:\.{1,2}[/\\]+)*local\b|"
    r"(?<![A-Za-z0-9./~])~/|"
    r"(?<![A-Za-z0-9./~])~[0-9][A-Za-z0-9_.+-]*/|"
    r"(?<![A-Za-z0-9./~])~[A-Za-z_.+-][A-Za-z0-9_.+-]*(?![A-Za-z0-9_.+~-])|"
    r"(?<![A-Za-z0-9./~])~(?:$|(?=[^A-Za-z0-9_.+~-]))|"
    r"(?<![^\s\"'`(=])\\\\[A-Za-z0-9_.$?-]+\\|"
    r"\$\{(?:env:)?(?:HOME|USERPROFILE|LOCALAPPDATA|APPDATA|HOMEPATH|HOMEDRIVE)(?![A-Za-z0-9_])[^}\n]*\}|"
    r"\$(?:env:)?(?:HOME|USERPROFILE|LOCALAPPDATA|APPDATA|HOMEPATH|HOMEDRIVE)\b|"
    r"%(?:USERPROFILE|LOCALAPPDATA|APPDATA|HOMEPATH|HOMEDRIVE)%|"
    r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]",
    re.IGNORECASE,
)
# Userinfo and host never take raw $ { } % \ so a host path cannot hide
# there; percent-encoded octets are still valid URL characters. Paths are
# masked separately with balanced bracket handling (see _mask_urls).
URL_PCT = r"%[0-9A-Fa-f]{2}"
URL_USERINFO = (
    r"(?:(?:[A-Za-z0-9._~!&*+,;=:-]|" + URL_PCT + r")*@)?"
)
URL_HOST = (
    r"(?:\[(?:[0-9A-Za-z:.]|" + URL_PCT + r")+\](?::\d+)?|"
    r"(?:[A-Za-z0-9._~!&*+,;=-]|" + URL_PCT + r")*(?::\d+)?)"
)
URL = re.compile(
    r"(?i)(?<![A-Za-z0-9_.-])(?!(?:file://|[A-Za-z]:[\\/]))"
    r"[A-Za-z][A-Za-z0-9+.-]*://"
    + URL_USERINFO
    + URL_HOST
)
PROTOCOL_RELATIVE_URL = re.compile(
    r"(?i)(?<![A-Za-z0-9_.:/-])//"
    + URL_USERINFO
    + r"(?:\[(?:[0-9A-Za-z:.]|" + URL_PCT + r")+\]|"
    r"(?:[A-Za-z0-9_-]+\.)+[A-Za-z]{2,}|localhost|"
    r"(?:\d{1,3}\.){3}\d{1,3})\.?"
    r"(?::\d+)?"
    r"(?![A-Za-z0-9.-])"
)
FILE_URL_AUTHORITY = re.compile(r"(?i)(?<![A-Za-z0-9_.-])file://[^\s/]*[/\\]+")


_URL_STOP = frozenset(" \t\r\n<>\"'`")


def _url_end(text: str, end: int) -> int:
    """Extend a URL match over path characters, balancing nested brackets."""
    if end >= len(text) or text[end] not in "/?#":
        return end
    depth = 0
    squares = 0
    swallow = False
    balanced = end
    index = end
    while index < len(text) and text[index] not in _URL_STOP:
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            if depth == 0:
                break
            depth -= 1
        elif char == "[":
            squares += 1
        elif char == "]":
            if squares == 0:
                swallow = True
            else:
                squares -= 1
        if depth == 0:
            balanced = index + 1
        index += 1
    if swallow:
        return index
    return balanced


def _mask_urls(text: str) -> str:
    matches = []
    for pattern in (URL, PROTOCOL_RELATIVE_URL):
        for match in pattern.finditer(text):
            matches.append((match.start(), match.end()))
    spans = []
    covered = 0
    for start, end in sorted(matches, key=lambda span: (span[0], -span[1])):
        if start < covered:
            continue
        end = _url_end(text, end)
        spans.append((start, end))
        covered = end
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + " " * (end - start) + text[end:]
    return text


_FRONTMATTER_OPEN = re.compile(r"\A---[ \t]*(?:\r\n|\r|\n)")


def _frontmatter_close(text: str, start: int):
    # Start one character back: the newline that ended the opening fence can
    # also be the newline before an immediately following closing fence.
    pos = start - 1
    while True:
        candidates = [
            index
            for index in (text.find("\n---", pos), text.find("\r---", pos))
            if index != -1
        ]
        if not candidates:
            return None
        index = min(candidates)
        end = index + 4
        while end < len(text) and text[end] in " \t":
            end += 1
        if end == len(text) or text[end] in "\r\n":
            return index - 1 if index > 0 and text[index - 1] == "\r" else index
        pos = index + 1


def frontmatter(text: str = SKILL) -> str:
    text = text.lstrip("\ufeff")
    opening = _FRONTMATTER_OPEN.match(text)
    closing = _frontmatter_close(text, opening.end()) if opening else None
    if not opening or closing is None:
        raise AssertionError("SKILL.md has no YAML frontmatter block")
    body = text[opening.end() : closing]
    if not body.strip():
        raise AssertionError("SKILL.md has an empty YAML frontmatter block")
    return body


_FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE = re.compile(r"^(`+|~+)[ \t]*$")
_LEAF_BLOCK = re.compile(
    r"^(?:#{1,6}(?:[ \t]|$)|(?:=+|-+)[ \t]*$|"
    r"(?:(?:\*[ \t]*){3,}|(?:-[ \t]*){3,}|(?:_[ \t]*){3,})$)"
)


def _inline_code_spans(line: str) -> list[str]:
    """Inline code spans, honouring matching backtick-run lengths.

    A backslash escapes the first backtick of an opening run (CommonMark);
    inside a span backslashes are literal, so closing runs are never escaped.
    """
    runs = [(m.start(), m.end() - m.start()) for m in re.finditer(r"`+", line)]
    if not runs:
        return []
    by_length: dict[int, list[int]] = {}
    for index, (_, length) in enumerate(runs):
        by_length.setdefault(length, []).append(index)
    spans: list[str] = []
    index = 0
    while index < len(runs):
        start, length = runs[index]
        slash = start
        while slash and line[slash - 1] == "\\":
            slash -= 1
        if (start - slash) % 2:
            start, length = start + 1, length - 1
        same = by_length.get(length, ())
        pos = bisect.bisect_right(same, index)
        if not length or pos == len(same):
            index += 1
            continue
        close = same[pos]
        content = line[start + length : runs[close][0]]
        if content and (
            re.search(r"\s", content)
            or "$" in content
            or re.search(r"\{[^{}\s]*,", content)
        ):
            spans.append(content)
        index = close + 1
    return spans


_QUOTE_MARKER = re.compile(r" {0,3}>[ \t]?")
_CONTAINER_PART = re.compile(
    rf"{_QUOTE_MARKER.pattern}| {{0,3}}(?:[-*+]|\d{{1,9}}[.)])(?:[ \t]+|(?=$))"
)
_CONTAINER_PREFIX = re.compile(rf"^(?:{_CONTAINER_PART.pattern})+")
_LIST_MARKER_PART = re.compile(r"^([ \t]*)((?:[-*+]|\d{1,9}[.)]))([ \t]+)$")


def _visual_column(text: str) -> int:
    col = 0
    for char in text:
        if char == "\t":
            col = (col // 4 + 1) * 4
        else:
            col += 1
    return col


def _list_code_indent(line: str, matched: str):
    for part in _CONTAINER_PART.finditer(matched):
        if ">" in part.group():
            continue
        marker_match = _LIST_MARKER_PART.match(part.group())
        if marker_match is None:
            continue
        leading, marker, whitespace = marker_match.groups()
        marker_end = part.start() + len(leading) + len(marker)
        ws_end = part.end()
        # Tab stops count from the line start, not from this container part.
        width = _visual_column(line[:ws_end]) - _visual_column(line[:marker_end])
        if width > 4:
            return (
                line[:marker_end] + " ",
                " " * (width - 1) + line[ws_end:],
            )
    return None


def _container_start(line: str, matched: str):
    adjusted = (
        _list_code_indent(line, matched)
        if matched and _has_list_marker(matched)
        else None
    )
    if adjusted is not None:
        prefix, plain = adjusted
    else:
        prefix = matched
        plain = line.removeprefix(prefix)
    active = (
        _normalize_list_prefix(prefix)
        if prefix and _has_list_marker(prefix)
        else None
    )
    return prefix, active, plain


def _quoted_content(line: str, prefix: str) -> str | None:
    """Quote spacing may vary, but each enclosing list needs its indent."""
    offset = 0
    # Markdown tab stops are four columns apart. Preserve tabs in the command.
    if "\t" in line:
        line = re.sub(r"^[ >\t]+", lambda m: m.group().expandtabs(4), line)
    for part in _CONTAINER_PART.finditer(prefix.expandtabs(4)):
        if ">" in part.group():
            marker = _QUOTE_MARKER.match(line, offset)
            if marker is None:
                return None
            offset = marker.end()
        else:
            indent = re.sub(r"[^ \t]", " ", part.group())
            if not line.startswith(indent, offset):
                return "" if not line[offset:].strip() else None
            offset += len(indent)
    return line[offset:]


def _indent_columns(line: str) -> int:
    """Visual width of leading spaces and tabs at 4-column Markdown tab stops."""
    stripped = line.lstrip(" \t")
    return len(line[: len(line) - len(stripped)].expandtabs(4))


def _has_list_marker(prefix: str) -> bool:
    return any(">" not in part.group() for part in _CONTAINER_PART.finditer(prefix))


def _normalize_list_prefix(prefix: str) -> str:
    return prefix if ">" in prefix else " " * len(prefix.expandtabs(4))


def _within_list_container(line: str, prefix: str) -> bool:
    if ">" in prefix:
        return _quoted_content(line, prefix) is not None
    if not line.strip():
        return True
    return _indent_columns(line) >= len(prefix.expandtabs(4))


def _strip_leading_columns(line: str, columns: int) -> str:
    index = 0
    col = 0
    while index < len(line) and line[index] in " \t" and col < columns:
        if line[index] == "\t":
            next_col = (col // 4 + 1) * 4
            if next_col <= columns:
                col = next_col
                index += 1
            else:
                return " " * (next_col - columns) + line[index + 1 :]
        else:
            col += 1
            index += 1
    return line[index:]


def _fenced_lines(text: str):
    """Yield (lineno, line, in_fence) for lines that are not fence delimiters."""
    text = text.lstrip("\ufeff")
    fence = None
    prefix = ""
    active_list_prefix = None
    list_prefix_stack = []
    in_code = False
    prev_blankish = True
    prev_quote_depth = 0
    for lineno, line in enumerate(text.splitlines(), 1):
        if fence is not None and ">" not in prefix and prefix:
            plain = _strip_leading_columns(line, len(prefix.expandtabs(4)))
        else:
            plain = line.removeprefix(prefix)
        if fence is not None and ">" in prefix:
            plain = _quoted_content(line, prefix)
            if plain is None:
                # A dedented delimiter can open a new fence outside the list.
                fence = None
                prev_blankish = True
        if fence is None:
            match = _CONTAINER_PREFIX.match(line)
            matched = match.group() if match else ""
            if matched and _has_list_marker(matched):
                prefix, active_list_prefix, plain = _container_start(line, matched)
                list_prefix_stack = []
            elif active_list_prefix is not None and _within_list_container(
                line, active_list_prefix
            ):
                prefix = active_list_prefix
                if ">" in prefix:
                    plain = _quoted_content(line, prefix)
                else:
                    plain = _strip_leading_columns(
                        line, len(prefix.expandtabs(4))
                    )
                    nested = _CONTAINER_PREFIX.match(plain)
                    nested_matched = nested.group() if nested else ""
                    if nested_matched and _has_list_marker(nested_matched):
                        nested_prefix, _, plain = _container_start(
                            plain, nested_matched
                        )
                        if ">" not in nested_prefix:
                            if ">" not in active_list_prefix:
                                list_prefix_stack.append(active_list_prefix)
                            prefix = prefix + nested_prefix
                            active_list_prefix = " " * len(prefix.expandtabs(4))
                            matched = nested_matched
            else:
                fallback = None
                while list_prefix_stack:
                    candidate = list_prefix_stack.pop()
                    if _within_list_container(line, candidate):
                        fallback = candidate
                        break
                if fallback is not None:
                    prefix = active_list_prefix = fallback
                    plain = _strip_leading_columns(
                        line, len(prefix.expandtabs(4))
                    )
                    nested = _CONTAINER_PREFIX.match(plain)
                    nested_matched = nested.group() if nested else ""
                    if nested_matched and _has_list_marker(nested_matched):
                        nested_prefix, _, plain = _container_start(
                            plain, nested_matched
                        )
                        if ">" not in nested_prefix:
                            list_prefix_stack.append(active_list_prefix)
                            prefix = prefix + nested_prefix
                            active_list_prefix = " " * len(prefix.expandtabs(4))
                            matched = nested_matched
                else:
                    prefix = matched
                    active_list_prefix = None
                    plain = line.removeprefix(prefix)
        left = plain.lstrip(" \t")
        indent = _indent_columns(plain)
        blankish = not line.strip() or not plain.strip() or (
            _CONTAINER_PREFIX.fullmatch(line) is not None
        )
        if fence is not None and ">" not in prefix and prefix:
            container_col = len(prefix.expandtabs(4))
            if line.strip() and _indent_columns(line) < container_col:
                fence = None
                prev_blankish = True
                match = _CONTAINER_PREFIX.match(line)
                matched = match.group() if match else ""
                prefix, active_list_prefix, plain = _container_start(line, matched)
                list_prefix_stack = []
                left = plain.lstrip(" \t")
                indent = _indent_columns(plain)
        if fence is None:
            quote_depth = prefix.count(">")
            if quote_depth > prev_quote_depth or (
                matched and _has_list_marker(matched)
            ):
                prev_blankish = True
            prev_quote_depth = quote_depth
        if fence is None and not in_code and prev_blankish and indent >= 4:
            in_code = True
        if fence is not None:
            container_col = (
                len(prefix.expandtabs(4)) if prefix and ">" not in prefix else 0
            )
            # Measure tabs before removing the list indent so tab stops stay absolute.
            close_indent = _indent_columns(line) - container_col if container_col else indent
            raw_indent = line[: len(line) - len(line.lstrip(" \t"))]
            # A tab can expand a closer to visual indent 4; accept tab-indented
            # closers defensively so a malformed fence cannot swallow the doc.
            tab_close = (
                close_indent <= 4
                and "\t" in raw_indent
                and (not container_col or close_indent >= 0)
            )
            close = (
                _FENCE_CLOSE.match(left)
                if (close_indent <= 3 or tab_close) and left[:1] == fence[0]
                else None
            )
            if (
                close
                and close.group(1)[0] == fence[0]
                and len(close.group(1)) >= len(fence)
            ):
                fence = None
                # A closed fence can be followed immediately by indented code.
                prev_blankish = True
                if ">" in prefix:
                    inside = _quoted_content(line, prefix) is not None
                else:
                    inside = close_indent >= 0
                if inside or not prefix:
                    continue
                match = _CONTAINER_PREFIX.match(line)
                matched = match.group() if match else ""
                prefix, active_list_prefix, plain = _container_start(line, matched)
                list_prefix_stack = []
                left = plain.lstrip(" \t")
                indent = _indent_columns(plain)
            else:
                yield lineno, plain, True
                continue
        if in_code and not blankish and indent < 4:
            in_code = False
        if in_code:
            yield lineno, plain, True
            prev_blankish = blankish
            continue
        opener = _FENCE_OPEN.match(plain) if left[:1] in ("`", "~") else None
        if opener and not (opener.group(1)[0] == "`" and "`" in opener.group(2)):
            fence = opener.group(1)
            # List markers become indentation on continuation lines. Keep quotes.
            if ">" not in prefix:
                prefix = re.sub(r"[^ \t]", " ", prefix)
            prev_blankish = False
            continue
        yield lineno, line, False
        leaf = indent < 4 and _LEAF_BLOCK.match(left) is not None
        prev_blankish = blankish or leaf


@lru_cache(maxsize=8)
def _command_spans(text: str) -> tuple[str, ...]:
    """Command snippets: fenced code lines and command-like inline backtick spans."""
    spans: list[str] = []
    pending: str | None = None
    prev_lineno: int | None = None
    prose_lines: list[str] = []

    def flush():
        nonlocal pending
        if pending is not None:
            stripped = pending.strip()
            if stripped:
                spans.append(stripped)
            pending = None

    def flush_prose():
        nonlocal prose_lines
        if prose_lines:
            seen = set()
            for line in prose_lines:
                for span in _inline_code_spans(line):
                    if span not in seen:
                        seen.add(span)
                        spans.append(span)
            for span in _inline_code_spans("\n".join(prose_lines)):
                if span not in seen:
                    seen.add(span)
                    spans.append(span)
            prose_lines = []

    for lineno, line, in_fence in _fenced_lines(text):
        if not in_fence:
            flush()
            prev_lineno = None
            if line.strip():
                prose_lines.append(line)
            else:
                flush_prose()
            continue
        flush_prose()
        if pending is not None and prev_lineno is not None and lineno != prev_lineno + 1:
            flush()
        prev_lineno = lineno
        combined = line.strip() if pending is None else pending + line
        if not combined.strip():
            flush()
            continue
        if (len(line) - len(line.rstrip("\\"))) % 2:
            pending = combined[:-1]
        else:
            stripped = combined.strip()
            if stripped:
                spans.append(stripped)
            pending = None
    flush_prose()
    flush()
    return tuple(spans)


def command_spans(text: str = SKILL) -> list[str]:
    return list(_command_spans(text))


def outside_fence_lines(text: str):
    for lineno, line, in_fence in _fenced_lines(text):
        if not in_fence:
            yield lineno, line


_SECRET_VALUE_LITERALS = (
    (("AIza",),),
    (("-----begin ",),),
    (("sk-", "sk_", "rk-", "rk_"),),
    (("ghp_", "gho_", "ghu_", "ghs_", "ghr_"),),
    (("github_pat_",),),
    (("AKIA", "ASIA"),),
    (("xox",),),
    (("whsec_",),),
    (("xapp-",),),
    (("glpat-", "gldt-", "glrt-", "glcbt-"),),
    (("hf_", "npm_"),),
    (("pypi-",),),
    (("ya29.",),),
    (("hooks.slack.com/services/",),),
    (("GOCSPX-",),),
    (("bearer",),),
    (("//",), ("@",)),
    (("eyJ",),),
)

_TILDE_OR_DRIVE = re.compile(
    r"~|(?<![A-Za-z0-9])[A-Za-z]:[\\/]", re.IGNORECASE
)
_HOST_PATH_LITERALS = (
    "/home",
    "/users",
    "/root",
    "/etc",
    "/opt",
    "/var",
    "/srv",
    "/mnt",
    "/private",
    "/usr/local",
    "\\usr\\local",
    "\\usr/local",
    "/usr\\local",
    "/~",
    "${home",
    "${userprofile",
    "${localappdata",
    "${appdata",
    "${homepath",
    "${homedrive",
    "$home",
    "$userprofile",
    "$localappdata",
    "$appdata",
    "$homepath",
    "$homedrive",
    "%userprofile",
    "%localappdata",
    "%appdata",
    "%homepath",
    "%homedrive",
    "\\\\",
    "\\home",
    "\\users",
    "\\root",
    "\\etc",
    "$env:",
    "${env:",
    "\\opt",
    "\\var",
    "\\srv",
    "\\mnt",
    "\\private",
)


_SECRET_KEYWORD_HINTS = (
    "api",
    "private",
    "access",
    "secret",
    "client",
    "token",
    "password",
    "passwd",
    "passphrase",
    "credential",
    "cred",
    "auth",
    "bearer",
    "key",
    "pass",
    "pwd",
)


def _find_secret_assignment(text: str):
    lines = text.splitlines(keepends=True)
    offset = 0
    for index, line in enumerate(lines):
        if (":" in line or "=" in line) and any(
            hint in line.lower() for hint in _SECRET_KEYWORD_HINTS
        ):
            end = offset + len(line)
            # A YAML-style "key:" or wrapped assignment may carry its value on the next line.
            if line.rstrip().endswith((":", "=")) and index + 1 < len(lines):
                end += len(lines[index + 1])
                j = index + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines) and lines[j][:1] in (" ", "\t"):
                    end += sum(len(lines[k]) for k in range(index + 2, j + 1))
            match = SECRET_ASSIGNMENT.search(text, offset, end)
            if match:
                return match
        offset += len(line)
    return None


_FLAG_SECRET_WORDS = (
    "token",
    "password",
    "passwd",
    "passphrase",
    "passcode",
    "secret",
    "credential",
    "credentials",
    "cred",
    "creds",
    "auth",
    "bearer",
    "key",
    "pass",
    "pwd",
    "apikey",
    "api_key",
    "api-key",
    "privatekey",
    "private_key",
    "private-key",
    "accesskey",
    "access_key",
    "access-key",
    "clientsecret",
    "client_secret",
    "client-secret",
)


def _find_flag_space_secret(text: str):
    """A hint flag followed by its value as the next word, not `--flag=value`."""
    for match in re.finditer(r"(?<![\w-])(-{1,2}[\w.-]+)[ \t]+(\S+)", text):
        flag, value = match.group(1), match.group(2)
        if value.startswith("-") or value.startswith("="):
            continue
        bare = value.strip("'\"")
        if not bare or bare[:1] in "<$[{":
            continue
        normalized = flag.lstrip("-").lower()
        components = re.split(r"[-_.]", normalized)
        hit = any(
            re.search(rf"(?<![a-z0-9]){word}s?(?![a-z0-9])", component)
            for component in components
            for word in _FLAG_SECRET_WORDS
        )
        if hit:
            return match
    return None


@lru_cache(maxsize=128)
def find_secret_material(text: str = SKILL):
    lowered = text.lower()
    for pattern, groups in zip(SECRET_VALUE_PATTERNS, _SECRET_VALUE_LITERALS):
        haystack = lowered if pattern.flags & re.IGNORECASE else text
        if all(any(literal in haystack for literal in group) for group in groups):
            match = pattern.search(text)
            if match:
                return match
    return _find_secret_assignment(text) or _find_flag_space_secret(text)


def _search_host_path(text: str):
    lowered = text.lower()
    if not any(literal in lowered for literal in _HOST_PATH_LITERALS):
        if not (_TILDE_OR_DRIVE.search(text) or re.search(r"[/\\]", text)):
            return None
    return HOST_PATH.search(text)


@lru_cache(maxsize=128)
def find_host_path(text: str = SKILL):
    text = _mask_urls(text)
    found = _search_host_path(text)
    if found is not None or "://" not in text:
        return found
    return _search_host_path(FILE_URL_AUTHORITY.sub("/", text))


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
        for bad in (
            "",
            "---\n",
            "---\n---\n",
            "---\n\n---\n",
            "---\n   \n---\n",
            "---\n\n---",
            "---\r\n\t\r\n---\r\n",
            "---\n---\nname: delegate-skill\n---\n",
            "---\r\n---\r\nname: delegate-skill\r\n---\r\n",
            "no frontmatter",
            "# no frontmatter here\n",
            "---\nname: x\n",
        ):
            with self.assertRaises(AssertionError):
                frontmatter(bad)

    def test_frontmatter_accepts_eof_closer_and_delimiter_whitespace(self):
        for text in (
            "---\nname: delegate-skill\n---",
            "---\r\nname: delegate-skill\r\n---",
            "---\rname: delegate-skill\r---\rbody",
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

    def test_frontmatter_accepts_closing_fence_at_eof(self):
        fm = frontmatter("---\nname: delegate-skill\n---")
        self.assertIn("name: delegate-skill", fm)


class EdgeCaseTest(unittest.TestCase):
    def assertSecretCaught(self, *samples):
        for sample in samples:
            self.assertIsNotNone(
                find_secret_material(sample), f"missed secret in {sample!r}"
            )


    def assertHostPathCaught(self, *samples):
        for sample in samples:
            self.assertIsNotNone(find_host_path(sample), f"missed host path {sample!r}")


    def assertHostPathIgnored(self, *samples):
        for sample in samples:
            self.assertIsNone(find_host_path(sample), f"false host path in {sample!r}")


    def test_fenced_code_variants_are_scanned(self):
        for text in (
            "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n```\n",
            "````sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n````\n",
            "~~~sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n~~~\n",
            "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n",
        ):
            spans = command_spans(text)
            self.assertTrue(
                any("--effort" in s for s in spans),
                f"missed fenced command in {text!r}",
            )
            self.assertTrue(any(s.startswith("codex-slot exec") for s in spans))
            self.assertIn(
                "codex-slot exec --model gpt-6.1-sol --effort high", spans
            )

    def test_fenced_lines_preserve_markers_inside_containers(self):
        for opener, prefix, code in (
            ("> ", "> ", "> nested"),
            ("- ", "  ", "- item"),
            ("> 10. ", ">     ", "  - item"),
            ("> ", "> ", "> ```"),
            (">> ", ">> ", ">> ```"),
        ):
            with self.subTest(opener=opener, code=code):
                text = f"{opener}```\n{prefix}{code}\n{prefix}```\nafter"
                self.assertEqual(
                    list(_fenced_lines(text)), [(2, code, True), (4, "after", False)]
                )

    def test_empty_input_has_no_commands(self):
        self.assertEqual(command_spans(""), [])

    def test_bom_before_fenced_code_is_handled(self):
        text = "\ufeff```sh\ncodex --effort high\n```\nbody `x y`\n"
        self.assertIn("codex --effort high", command_spans(text))
        self.assertEqual(list(outside_fence_lines(text)), [(4, "body `x y`")])

    def test_returned_spans_do_not_pollute_cache(self):
        first = command_spans()
        first.append("POLLUTED")
        self.assertNotIn("POLLUTED", command_spans())
        text = "run `cmd --flag value` now"
        first = command_spans(text)
        first.append("POLLUTED")
        self.assertEqual(command_spans(text), ["cmd --flag value"])

    def test_tilde_and_indented_fences_are_scanned(self):
        self.assertIn(
            "codex --effort high",
            command_spans("~~~sh\ncodex --effort high\n~~~\n"),
        )
        self.assertIn(
            "cmd --effort high",
            command_spans("  ```sh\ncmd --effort high\n  ```\n"),
        )

    def test_outside_fence_lines_skip_fenced_blocks(self):
        text = "before `a b`\n```sh\necho `\n```\nafter `c d`\n"
        lines = [line for _, line in outside_fence_lines(text)]
        self.assertEqual(lines, ["before `a b`", "after `c d`"])

    def test_longer_fence_keeps_inner_fences_as_content(self):
        spans = command_spans("````md\n```sh\ncmd one\n```\ncmd two\n````\n")
        for expected in ("```sh", "cmd one", "```", "cmd two"):
            self.assertIn(expected, spans)

    def test_longer_fence_is_not_closed_by_shorter_run(self):
        text = "````sh\na b\n```\nc d\n````\nafter `x y`"
        self.assertEqual(command_spans(text), ["a b", "```", "c d", "x y"])

    def test_indented_fences_are_scanned(self):
        text = "  ```sh\n  codex-slot exec --model gpt-6.3-astra\n\n  ```\n"
        spans = command_spans(text)
        self.assertIn("codex-slot exec --model gpt-6.3-astra", spans)

    def test_inline_commands_across_lines_and_shell_expansions(self):
        text = "run `codex-slot exec --model gpt-6.3-astra` then `grok -p x` now"
        spans = command_spans(text)
        self.assertIn("codex-slot exec --model gpt-6.3-astra", spans)
        self.assertIn("grok -p x", spans)
        self.assertIn(
            "codex-slot exec --effort high\nmore",
            command_spans("before `codex-slot exec --effort high\nmore` after"),
        )
        self.assertIn(
            "codex-slot${IFS}exec${IFS}--effort${IFS}high",
            command_spans("run `codex-slot${IFS}exec${IFS}--effort${IFS}high` now"),
        )
        self.assertIn(
            "{codex-slot,exec,--effort,high}",
            command_spans("run `{codex-slot,exec,--effort,high}` now"),
        )
        self.assertIn(
            "codex --effort high",
            command_spans("`\n`codex --effort high`"),
            "a stray backtick on the previous line hid an inline command",
        )

    def test_dedented_close_reopens_fence_outside_its_container(self):
        for text in (
            "- ```sh\n```\ncmd --effort high\n",
            "- ```sh\n ```\ncmd --effort high\n",
            "1. ```sh\n```\ncmd --effort high\n",
            "> ```sh\n```\ncmd --effort high\n",
        ):
            spans = command_spans(text)
            self.assertTrue(
                any("--effort" in s for s in spans), f"missed fence in {text!r}"
            )
        self.assertEqual(command_spans("- ```sh\n  ```\ncmd --effort high\n"), [])

    def test_indented_code_block_commands_are_scanned(self):
        text = "para\n\n    codex-slot exec -p \"do it\" --effort high\n\nafter\n"
        spans = command_spans(text)
        self.assertIn('codex-slot exec -p "do it" --effort high', spans)
        self.assertIn(
            "cmd --effort high",
            command_spans("para\n>     cmd --effort high\n"),
            "blockquote indented code after an outer paragraph was hidden",
        )

    def test_tab_indented_code_block_commands_are_scanned(self):
        command = "codex-slot exec --dangerously-bypass-approvals-and-sandbox"
        for text in (
            f"para\n\n\t{command}\n\nafter\n",
            f"- para\n\n  \t{command}\n",
            f"> para\n>\n>\t\t{command}\n",
        ):
            self.assertIn(command, command_spans(text), repr(text))

    def test_multi_backtick_inline_spans_preserve_content(self):
        self.assertEqual(
            command_spans("run ``cmd `a b` --effort high`` now"),
            ["cmd `a b` --effort high"],
        )

    def test_multi_backtick_inline_code_keeps_inner_backticks(self):
        text = "run ``echo `date` && codex --effort high`` now"
        spans = command_spans(text)
        self.assertIn("echo `date` && codex --effort high", spans)
        hidden = "``echo `date && codex --effort high``"
        self.assertTrue(
            any("--effort" in s for s in command_spans(hidden)),
            "multi-backtick span hid a banned flag from the scanner",
        )

    def test_multi_backtick_and_escaped_inline_spans(self):
        text = "Use ``run `--effort` high`` and `cmd --effort high` now"
        spans = command_spans(text)
        self.assertIn("run `--effort` high", spans)
        self.assertIn("cmd --effort high", spans)
        self.assertEqual(command_spans(r"not code: \`codex --effort high\`"), [])
        self.assertEqual(
            command_spans(r"\\`codex --effort high`"), ["codex --effort high"]
        )
        self.assertEqual(command_spans(r"\```a b``"), ["a b"])

    def test_longer_inline_backtick_run_keeps_inner_backticks(self):
        text = "run ``a ` --effort high`` then `grok -p x` now"
        spans = command_spans(text)
        self.assertIn("a ` --effort high", spans)
        self.assertIn("grok -p x", spans)

    def test_unclosed_fence_huge_input_is_linear(self):
        malformed = "```sh\ncodex-slot exec --effort high\n" * 4000
        start = time.monotonic()
        spans = command_spans(malformed)
        elapsed = time.monotonic() - start
        self.assertTrue(any("--effort" in s for s in spans))
        self.assertLess(elapsed, 2.0, f"command_spans took {elapsed:.2f}s")

    def test_unmatched_varying_backtick_runs_are_linear(self):
        malformed = "".join("`" * i + "x" for i in range(1, 1001))
        start = time.monotonic()
        spans = command_spans(malformed)
        elapsed = time.monotonic() - start
        self.assertFalse(spans)
        self.assertLess(elapsed, 2.0, f"command_spans took {elapsed:.2f}s")

    def test_repeated_urls_are_masked_linearly(self):
        text = "https://a.b/" * 4000
        start = time.monotonic()
        self.assertIsNone(find_host_path(text))
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 2.0, f"find_host_path took {elapsed:.2f}s")

    def test_secret_scanner_catches_prefixed_env_assignments(self):
        self.assertSecretCaught(
            "GEMINI_API_KEY=abc123",
            "MY_TOKEN=xyz",
            "GITHUB_SECRET: s3cr3t",
            "password=abc",
        )

    def test_secret_scanner_catches_compound_and_private_keys(self):
        self.assertSecretCaught(
            "AWS_SECRET_ACCESS_KEY=abc123",
            "export AWS_SECRET_ACCESS_KEY=abc123",
            "AWS_ACCESS_KEY_ID=abc123",
            "SECRET_KEY=s3cr3t",
            "MY_TOKENS=xyz",
            "DB_PASSWORD_HASH=abc",
            "PRIVATE_KEY=abc",
        )

    def test_secret_scanner_catches_compound_keys_and_common_tokens(self):
        self.assertSecretCaught(
            "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            "AWS_ACCESS_KEY_ID=AKIAIOSFODNN7EXAMPLE",
            "SECRET_KEY=abc123",
            "DB_PASSWD=hunter2",
            "OPENAI_API_KEY=sk-proj-abcdefghijklmnop1234",
            "credential: ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz",
            "DATABASE_URL=postgres://user:pass@example.com/db",
        )

    def test_secret_scanner_catches_spaced_key_names(self):
        self.assertSecretCaught(
            "API key: abc123",
            "API  key: abc123",
            "Secret\tkey: xyz",
            "access key = foo",
            "access  key  id = foo",
        )

    def test_secret_scanner_catches_bearer_equals_assignments(self):
        self.assertSecretCaught(
            "Bearer=abcdefghijklmnop1234",
            "bearer=abcdefghijklmnop1234",
            "bearer:hunter2",
        )

    def test_secret_scanner_catches_bare_token_formats(self):
        self.assertSecretCaught(
            "sk-proj-abcdefghijklmnop1234",
            "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuv",
            "AKIAIOSFODNN7EXAMPLE",
            "xoxb-1234567890-abcdefghij",
            "glpat-abcdefghijklmnopqrstuv",
            "Bearer abcdefghijklmnopqrstuvwxyz",
            "postgres://user:pass@example.com/db",
            "redis://:s3cr3t@example.com:6379/0",
            "//user:pass@example.com/x",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijklmnop",
            "-----begin rsa private key-----",
            "-----BEGIN PGP PRIVATE KEY BLOCK-----",
            "-----BEGIN SSH2 ENCRYPTED PRIVATE KEY-----",
            "-----BEGIN EC PRIVATE KEY-----",
            "sk_live_abcdefghijklmnop1234",
            "rk_live_abcdefghijklmnop1234",
            "ASIA" + "IOSFODNN7EXAMPLE",
            "whsec_abcdefghijklmnop1234",
            "xapp-1-A1234567890-abcdefghijklmnop",
            "gldt-abcdefghijklmnopqrstuvwx",
            "hf_abcdefghijklmnopqrstuvwx",
            "npm_abcdefghijklmnopqrstuvwx",
            "GOCSPX-abcdefghijklmnop1234",
        )

    def test_secret_scanner_catches_extended_token_formats(self):
        self.assertSecretCaught(
            "sk_live_" + "51Nabcdefghijklmnopqrstuvwx",
            "rk_live_" + "51Nabcdefghijklmnopqrstuvwx",
            "npm_" + "abcdefghijklmnopqrstuvwxyz0123456789",
            "pypi-" + "AgEIcHlwaS5vcmcabcdefghijklmnop",
            "hf_" + "abcdefghijklmnopqrstuvwxyz012345",
            "ASIA" + "IOSFODNN7EXAMPLE",
            "ya29." + "a0AfH6SMBabcdefghijklmnopqrstuv",
            "https://hooks.slack.com/" + "services/T00000000/B00000000/abcdefghijklmnopqrstuvwx",
        )

    def test_secret_scanner_catches_camelcase_compound_keys(self):
        self.assertSecretCaught(
            "passwordHash=abc123",
            "tokenId=abc123",
            "secretValue=abc123",
            "apiKeyHash=abc123",
        )

    def test_secret_scanner_catches_camel_and_next_line_assignments(self):
        self.assertSecretCaught(
            "tokenValue=abc123",
            "clientSecretId=abc",
            "token:\n  abc123",
            "token =\n  abc123",
        )

    def test_secret_scanner_catches_password_family_and_key_joins(self):
        self.assertSecretCaught(
            "pass: hunter2",
            "pwd=abc123",
            "PASS=hunter2",
            "passcode: hunter2",
            "authkey=abc123",
            "privkey=abc123",
            "Bearer: abcdefghijklmnop1234",
        )

    def test_secret_scanner_catches_bare_key_and_cred_assignments(self):
        self.assertSecretCaught(
            "KEY=abc123",
            "GEMINI_KEY=hunter2",
            "key: abc123",
            "the key = abc123",
            "cred=abc123",
            "Creds=abc123",
            "KEY:\n  abc123",
        )
        for sample in (
            "monkey=banana",
            "credit=1",
            "keyboard=1",
            "discredit=1",
            "export COLAB_PUB='<key>.pub'",
        ):
            self.assertIsNone(find_secret_material(sample), repr(sample))

    def test_secret_scanner_ignores_plain_words(self):
        for sample in (
            "tokenizer=bert",
            "TOKENIZERS_PARALLELISM=false",
            "AUTHOR=jo",
            "PASSWORDLESS=1",
            "monkey=banana",
            "secret store: ok",
            "oauth=true",
            "token\n=abc",
        ):
            self.assertIsNone(find_secret_material(sample), repr(sample))
        self.assertIsNotNone(find_secret_material("oauth_token=abc123"))

    def test_secret_scanner_catches_flag_space_separated_secrets(self):
        self.assertSecretCaught(
            "--token abc123",
            "--api-key abc123",
            "--password hunter2",
            "--access-token xyz",
            "--client-secret s3cr3t",
            "--private-key k",
            "codex --token abc123 run",
            "--effort high --token abc",
        )
        for sample in (
            "--model gpt-6",
            "--effort high",
            "--sandbox workspace-write",
            "--session NAME",
            "--cwd /tmp",
        ):
            self.assertIsNone(find_secret_material(sample), repr(sample))

    def test_secret_scanner_catches_quoted_and_dotted_keys(self):
        self.assertSecretCaught(
            '{"api_key": "abc123"}',
            '{\\"api_key\\": \\"abc123\\"}',
            "'password': 'hunter2'",
            "aws.secret.access.key=abc123",
            "token.value=abc",
            "api.key=abc123",
            "private.key=abc",
            "access.key.id=abc123",
            "client.secret=abc",
            "`api_key`: abc123",
            "os.environ['API_KEY']='abc'",
            'os.environ["API_KEY"] = "abc"',
            'os.environ["API_KEY"]="abc"',
            "[API_KEY] = abc123",
            "api.key=abc123",
            "private.key=abc",
            "access.key.id=abc123",
            "client.secret=abc",
            "API_KEY:\n  abc123",
            "password :\r\n\t hunter2",
            '"api_key":\n    "abc123"',
        )

    def test_host_path_scanner_catches_tilde_and_home(self):
        self.assertHostPathCaught(
            "~/secrets/key",
            "~/.claude/skills",
            "~/.ssh/id_ed25519",
            "~123/notes",
            "/etc/",
            "~user+tag/dir",
            "$HOME/.config/x",
            "/home/user/x",
            "C:\\Users\\x",
        )

    def test_host_path_scanner_catches_braced_home_and_windows_paths(self):
        self.assertHostPathCaught(
            "${HOME}/.config/x",
            "${HOME:-/tmp}/x",
            "${HOME:-/fallback}",
            "${HOME%/*}/x",
            "${HOME##*/}/x",
            "${HOMEPATH}\\x",
            "D:/work/repo",
            "D:/secrets",
            "C://Users/x",
            "D://secrets",
            "%USERPROFILE%\\x",
            "%HOMEDRIVE%\\x",
            "ls ~root",
            "cat ~alice",
            "ls ~john.doe",
            "ls ~john+tag/project",
            "ls ~+/project",
            "ls ~",
            "ls ~john+tag/project",
            "ls ~+/project",
            "//home/user",
            "\\\\server\\share\\file",
            "\\\\?\\UNC\\server\\share",
            "%USERPROFILE%\\secrets",
            "%appdata%\\token",
            "C:/Users/x",
            "\\\\fileserver\\share\\secret",
            "\\Users\\alice\\secret",
            "/etc/passwd",
            "~root/secret",
        )

    def test_host_path_scanner_catches_bare_system_dirs(self):
        self.assertHostPathCaught(
            "ls /root", "cd /home", "cat /etc", "ls /Users", "cat //etc/passwd"
        )

    def test_host_path_scanner_catches_common_system_dirs_and_bare_user_tilde(self):
        self.assertHostPathCaught(
            "/opt/secret",
            "/var/lib/secret",
            "/srv/secret",
            "/mnt/secret",
            "/usr/local/secret",
            "/private/secret",
            "\\opt\\secret",
            "\\var\\lib\\secret",
            "\\srv\\secret",
            "\\mnt\\secret",
            "\\private\\secret",
            "~root",
        )

    def test_host_path_scanner_catches_multislash_usr_local(self):
        self.assertHostPathCaught(
            "//usr/local/secret",
            "///usr/local/secret",
            "/\\usr/local/secret",
            "//usr\\local\\secret",
        )

    def test_host_path_scanner_catches_internal_multislash_and_dot_segments(self):
        self.assertHostPathCaught(
            "/usr//local/secret",
            "/usr/./local/secret",
            "//usr/./local",
            "\\usr\\.\\local",
            "/./home/u",
            "file:///./home/u",
            "file://localhost/./etc/p",
        )

    def test_host_path_scanner_ignores_url_paths(self):
        self.assertHostPathIgnored(
            "sed 's/\\\\n\\\\t/x/'",
            "https://chimericlabs.xyz/dispatchbench/",
            "https://example.com/home/page",
            "https://example.com/root/page",
            "https://example.com/etc/page",
            "https://example.com/Users/page",
            "https://example.com:8080/home/page",
            "https://home.example.com/x",
            "https://example.com/a?x=~/y",
            "https://example.com/~user/page",
            "https://example.com/a?next=/etc/passwd",
            "https://example.com/home?next=/etc/passwd",
            "https://example.com/~user/page",
            "https://example.com/path?drive=C:/Users",
            "https://example.com/a(b)/home",
            "https://[::1]/home/x",
        )

    def test_host_path_scanner_ignores_relative_paths(self):
        self.assertHostPathIgnored(
            "./home/project",
            "../etc/passwd",
            "backup~2024/file",
            "foo~bar/",
            "~~strike~~",
            "~~~sh",
            "~~2024/01~~",
            "${HOME_DIR}/x",
        )

    def test_host_path_scanner_still_catches_prefixed_and_file_paths(self):
        self.assertHostPathCaught(
            "path=/home/user",
            "(--/root/secret)",
            "dir=~/project",
            "ls ~user/dir",
            "ls ~john.doe/project",
            "ls ~.user/project",
            "cat /etc/passwd",
            '"C:/Users/x"',
        )

    def test_host_path_scanner_catches_file_urls_and_colon_paths(self):
        self.assertHostPathCaught(
            "file:///home/user",
            "file:////home/user",
            "file://localhost/etc/passwd",
            "file://localhost//etc/passwd",
            "FILE:///HOME/user",
            "file:///home.example.com/etc/passwd",
            "path:/home/user",
        )

    def test_host_path_scanner_ignores_protocol_relative_urls(self):
        self.assertHostPathIgnored(
            "//home.example.com/page",
            "//example.com/a?next=/home",
            "//example.com:8080/a?x=~/y",
            "//example.com?next=/home",
            "//example.com:8080?next=/etc/passwd",
            "//example.com#/home",
            "//example.com:8080/a?next=/etc/passwd",
            "//example.com?next=/etc/passwd",
            "//example.com#x=~/y",
            "//[2001:db8::1]/home/page",
            "//user:pass@example.com?x=/home",
            "//user@example.com/home/page",
            "//10.0.0.1/etc/passwd",
            "//[::1]/etc/passwd",
            "//[::1]:8080/a?x=~/y",
            "//[::1]?next=/etc/passwd",
            "//localhost?next=/home",
            "//127.0.0.1:8080?next=/etc/passwd",
            "//[::1]?next=/home",
            "//user:pass@example.com/a?next=/home",
            "//example.com./a?next=/home",
            "//example.com:8080/a?next=/etc/passwd",
            "//example.com?next=/etc/passwd",
            "//example.com#x=~/y",
            "//[::1]/home",
            "//[::1]?x=/home",
            "//localhost?x=/home",
            "//my_host.example.com?x=/home",
            "//[fe80::1%25eth0]/home",
            "//[fe80::1%25eth0]?x=/home",
            "//localhost./a?next=/home",
            "//localhost.example.com/a?next=/home",
            "//127.0.0.1.example.com/a?next=/home",
        )

    def test_host_path_scanner_ignores_ipv6_and_parenthesized_url_paths(self):
        self.assertHostPathIgnored(
            "https://[2001:db8::1]/home/page",
            "https://[::1]/home/x",
            "https://example.com/a(b)/home",
            "http://[::1]/etc/passwd",
            "https://user@[2001:db8::1]:8080/Users/x",
            "https://en.wikipedia.org/wiki/Python_(programming_language)/home",
            "https://example.com/foo(bar)/etc/page",
            "https://example.com/a[b]/home/x",
            "https://example.com/foo[0]/etc",
            "http://[2001:db8::1]/root/page",
            "https://en.wikipedia.org/wiki/Foo_(bar_(baz))/home",
            "https://[fe80::1%25eth0]/home/page",
            "https://user@[fe80::1%25eth0]:8080/Users/x",
        )

    def test_host_path_scanner_ignores_three_level_parenthesized_url_paths(self):
        self.assertHostPathIgnored(
            "https://docs.example.test/wiki/Module_(sub_(inner_(leaf)))/home",
            "https://docs.example.test/wiki/Module_(sub_(inner_(leaf)))/etc/passwd",
            "https://docs.example.test/wiki/Thing_(a_(b_(c_(d))))/Users/x",
            "//docs.example.test/wiki/Module_(sub_(inner_(leaf)))/home",
        )

    def test_host_path_inside_url_with_mismatched_brackets_is_ignored(self):
        self.assertHostPathIgnored(
            "https://x.com/a(b]/home/user",
            "https://x.com/a(b(c]/etc/passwd",
        )

    def test_host_path_after_unmatched_open_paren_is_still_caught(self):
        self.assertHostPathCaught(
            "https://x.com/a((b)/home/user",
            "https://x.com/a((b):/etc/passwd",
        )

    def test_host_path_after_parenthesized_url_is_still_caught(self):
        self.assertIsNotNone(find_host_path("(https://example.com)/home/user"))

    def test_host_path_inside_url_userinfo_or_host_is_still_caught(self):
        self.assertHostPathCaught(
            "//$HOME@example.com",
            "//${HOME}@example.com",
            "//%USERPROFILE%@example.com",
            "//C:\\Users\\bob@example.com/x",
            "https://$HOME@example.com",
            "https://${HOME}/x",
            "https://x.com[a]/etc/passwd",
            "https://x.com(a)/home/u",
            "https://x.com:/home/u",
            "https://user@x.com:/etc/passwd",
        )

    def test_agent_tool_allowed_when_skill_uses_it(self):
        if "Agent tool" not in SKILL:
            self.skipTest("SKILL.md does not reference the Agent tool")
        tools = frontmatter().split("allowed-tools:", 1)[1]
        listed = set(re.findall(r"(?m)^\s+-\s+(\S+)\s*$", tools))
        self.assertIn(
            "Agent", listed, "SKILL.md routes to the Agent tool but does not allow it"
        )

    def test_write_tool_allowed_when_skill_writes_brief_file(self):
        if "Write a brief directly to a file" not in SKILL:
            self.skipTest("SKILL.md does not write a brief file directly")
        tools = frontmatter().split("allowed-tools:", 1)[1]
        listed = set(re.findall(r"(?m)^\s+-\s+(\S+)\s*$", tools))
        self.assertIn(
            "Write",
            listed,
            "SKILL.md writes a brief file directly but does not allow the Write tool",
        )

    def test_fenced_code_commands_are_scanned(self):
        text = "```sh\ncodex-slot exec --model gpt-6.1-sol --effort high\n```\n"
        spans = command_spans(text)
        self.assertTrue(any("--effort" in s for s in spans))
        self.assertTrue(any(s.startswith("codex-slot exec") for s in spans))

    def test_unclosed_fence_content_is_still_scanned(self):
        spans = command_spans("```sh\ncodex-slot exec --effort high\n")
        self.assertIn("codex-slot exec --effort high", spans)

    def test_unclosed_fence_is_still_scanned(self):
        spans = command_spans("```sh\ncodex-slot exec --effort high\n")
        self.assertTrue(any("--effort" in s for s in spans))

    def test_secret_scanner_catches_spaced_api_key(self):
        self.assertIsNotNone(find_secret_material("API key: abc123"))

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

    def test_host_path_scanner_ignores_urls(self):
        self.assertIsNone(find_host_path("https://chimericlabs.xyz/dispatchbench/"))

    def test_missing_frontmatter_is_rejected(self):
        with self.assertRaises(AssertionError):
            frontmatter("# no frontmatter here\n")


class ContractTest(unittest.TestCase):
    def test_routing_heading_present_once(self):
        self.assertEqual(SKILL.count(f"## {REQUIRED_HEADING}"), 1)

    def test_agents_md_still_cites_heading(self):
        self.assertIn(REQUIRED_HEADING, AGENTS)

    def test_backticks_balanced_per_line(self):
        for i, line in outside_fence_lines(SKILL):
            self.assertEqual(
                line.count("`") % 2, 0, f"line {i} has unbalanced backticks"
            )

    def test_no_generated_lane_table(self):
        """Lanes differ per host; a committed copy goes stale and leaks host setup."""
        self.assertNotIn("routing:begin", SKILL)

    def test_task_routing_points_to_routing_json(self):
        self.assertIn("$CRSS_HOME/routing.json", SKILL)
        for stale in (
            "Codex first for builds",
            "Max 6 concurrent calls",
            "default 600 s",
            "gemini-4-neon-medium",
        ):
            self.assertNotIn(stale, SKILL)


class PublicRepoHygieneTest(unittest.TestCase):
    """AGENTS.md: public repo — no billing, plan prices, balances or host paths."""

    def test_no_currency_or_prices(self):
        self.assertIsNone(
            re.search(r"US\$|\$\d|€\d|£\d", SKILL), "currency amount found"
        )
        self.assertNotRegex(SKILL, r"(?i)\blist price\b|\bbilling\b")
        self.assertNotRegex(SKILL, r"(?i)\bplan prices?\b|\bprice list\b|\bcredit balance\b")

    def test_no_account_balances(self):
        self.assertIsNone(
            re.search(r"(?i)\bbalances?\b", SKILL),
            "account balance wording found (AGENTS.md bans it)",
        )

    def test_no_host_specific_paths(self):
        for name, text in (
            ("SKILL.md", SKILL),
            ("README.md", README.replace(PORTABLE_README_HOST_PATH, "")),
            ("AGENTS.md", AGENTS),
        ):
            with self.subTest(name):
                self.assertIsNone(
                    find_host_path(text), f"host-specific path found in {name}"
                )

    def test_no_secret_material(self):
        for name, text in (
            ("SKILL.md", SKILL),
            ("README.md", README),
            ("AGENTS.md", AGENTS),
        ):
            with self.subTest(name):
                self.assertIsNone(
                    find_secret_material(text), f"secret material found in {name}"
                )
        self.assertIsNone(re.search(r"AIza[0-9A-Za-z_-]{10,}", SKILL))
        self.assertIsNone(re.search(r"-----BEGIN [A-Z ]*PRIVATE KEY-----", SKILL))
        self.assertIsNone(re.search(r"(?i)\b(api[_-]?key|token|password)\s*[:=]\s*\S", SKILL))

    def test_no_plan_prices_or_credit_balances(self):
        self.assertIsNone(
            re.search(r"(?i)\bplan prices?\b|\bprice list\b|\bcredit balances?\b", SKILL),
            "plan price or credit balance wording found",
        )


def _shell_plain(span: str) -> str:
    plain = span.replace("'", "").replace('"', "")
    plain = re.sub(r"\\\r?\n", "", plain)
    return re.sub(r"\\(.)", r"\1", plain)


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
                if model.startswith("<"):
                    continue
                self.assertIn(model, AGY_MODEL_IDS, f"unknown agy model id {model}")

    def test_banned_flags_never_in_commands(self):
        for span in command_spans():
            plain = _shell_plain(span)
            for flag in BANNED_COMMAND_FLAGS:
                self.assertNotIn(flag, span, f"banned flag {flag} in command: {span}")
                self.assertNotIn(
                    flag, plain, f"banned flag {flag} hidden by quoting in command: {span}"
                )


    def test_permission_bypass_flags_never_in_commands(self):
        for span in command_spans():
            plain = _shell_plain(span)
            for flag in (
                "danger-full-access",
                "--skip-git-repo-check",
                "--dangerously-skip-permissions",
                "--dangerously-bypass-approvals-and-sandbox",
                "--dangerously-bypass-hook-trust",
                "--always-approve",
                "bypassPermissions",
            ):
                self.assertNotIn(flag, span, f"unsafe flag {flag} in command: {span}")
                self.assertNotIn(
                    flag, plain, f"unsafe flag {flag} hidden by quoting in command: {span}"
                )
            # Inline commands can separate shell words with expansions.
            self.assertNotRegex(
                plain, r"""--sandbox(?:=|(?:\s|\$\{IFS\})+|,)['"]?disabled"""
            )

    def test_codex_build_runs_sandboxed_in_git_repo(self):
        spans = [s for s in command_spans() if s.startswith("codex-slot exec")]
        self.assertTrue(spans, "no `codex-slot exec` command documented")
        for span in spans:
            self.assertIn("--sandbox workspace-write", span)

    def test_prompt_arguments_are_not_double_quoted(self):
        prompt_arg = re.compile(r'(?:^|\s|\$\{IFS\}|[,{])(?:-p|--task|--single)(?:\s*=\s*|\s+|\$\{IFS\}|,)?"')
        for span in command_spans():
            self.assertIsNone(
                prompt_arg.search(span),
                f"prompt argument can expand shell substitutions: {span}",
            )

    def test_prompt_arguments_cannot_be_reparsed_as_options(self):
        spans = command_spans()
        codex = [s for s in spans if s.startswith("codex-slot exec")]
        self.assertTrue(
            any("--cd='<worktree>'" in s for s in codex),
            "codex worktree needs to be attached to --cd with equals",
        )
        self.assertTrue(
            any("--sandbox workspace-write -- '<task>'" in s for s in codex),
            "codex prompt needs the end-of-options delimiter",
        )
        self.assertIn(
            "grok --single='<task>' --cwd='<worktree>' --no-subagents </dev/null",
            spans,
            "grok prompt and worktree need attached option values",
        )
        self.assertIn(
            "Put positional prompt/question text after `--`",
            SKILL,
            "gemini prompt delimiter rule missing",
        )
        for command in (
            "tts --out x.wav -- 'text'",
            "generate -m gemini-3.1-flash-lite -- '...'",
            "video --async -- '...'",
        ):
            self.assertIn(command, spans)

    def test_colab_path_placeholders_are_quoted(self):
        spans = command_spans()
        for command in (
            "colab run --gpu L4 -- 'script.py' '[args]'",
            "colab upload --session='NAME' -- '<LOCAL>' '<REMOTE>'",
            "colab download --session='NAME' -- '<REMOTE>' '<LOCAL>'",
            "colab exec --session='NAME' --file='job.py'",
        ):
            self.assertIn(command, spans)

    def test_ssh_tunnel_values_passed_by_variables(self):
        spans = command_spans()
        for assignment in (
            "export COLAB_SESSION='S'",
            "export COLAB_PUB='<key>.pub'",
        ):
            self.assertTrue(
                any(s.startswith(assignment) for s in spans),
                f"no {assignment} before the tunnel",
            )
        tunnel = [s for s in spans if s.startswith("ssh -N -i '<key>'")]
        self.assertTrue(tunnel, "no ssh tunnel command")
        for span in tunnel:
            self.assertIn('--session="$COLAB_SESSION"', span)
            self.assertIn('--identity="$COLAB_PUB"', span)
            self.assertNotIn("\\'<key>.pub", span)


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
        (root / "README.md").write_text(README, encoding="utf-8")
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
        def run_case(case):
            label, skill_text = case
            with tempfile.TemporaryDirectory() as directory:
                root = self.make_temp_repo(Path(directory), skill_text)
                return label, self.run_suite(root)

        with ThreadPoolExecutor(max_workers=len(cases)) as pool:
            results = list(pool.map(run_case, cases))
        for label, result in results:
            with self.subTest(label):
                self.assertNotEqual(
                    result.returncode, 0, f"{label} SKILL.md was accepted"
                )
                self.assertTrue(result.stderr or result.stdout)

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_scanner_rejects_hidden_command_and_secret_bypasses(self):
        cases = (
            (
                "list-code",
                "\n-     echo --dangerously-bypass-approvals-and-sandbox\n",
            ),
            (
                "backslash-flag",
                "\n```sh\necho --dang\\erously-skip-permissions\n```\n",
            ),
            ("conditional-assignment", "\nAPI_KEY ?= abc123\n"),
            ("append-assignment", "\nTOKEN+=abc123\n"),
            (
                "tab-list-code",
                "\n- \t\techo --dangerously-bypass-approvals-and-sandbox\n",
            ),
            ("compound-assignment", "\nTOKEN ||= abc123\n"),
            (
                "inline-continuation",
                "\nRun ``codex exec --dang\\\nerously-skip-permissions`` here.\n",
            ),
        )
        for label, snippet in cases:
            with self.subTest(label), tempfile.TemporaryDirectory() as directory:
                root = self.make_temp_repo(Path(directory), SKILL + snippet)
                result = self.run_suite(root)
                self.assertNotEqual(
                    result.returncode, 0, f"{label} bypassed the suite"
                )

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_valid_fenced_commands_are_accepted(self):
        skill_text = SKILL + "\n```sh\necho example command\n```\n"
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_temp_repo(Path(directory), skill_text)
            result = self.run_suite(root)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    @unittest.skipIf(os.environ.get(CHILD_ENV), "nested entry-point run")
    def test_concurrent_runs_succeed(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: self.run_suite(ROOT), range(4)))
        for result in results:
            self.assertEqual(result.returncode, 0, result.stderr[-1000:])


class UntestedEdgeTest(unittest.TestCase):
    def test_tab_indented_closing_fence_inside_list_closes(self):
        text = "- ```\n\tcode\n\t```\nafter `x`\n"
        lines = [line for _, line in outside_fence_lines(text)]
        self.assertIn("after `x`", lines)
        self.assertIn("code", command_spans(text))

    def test_tab_indented_top_level_closing_fence_closes(self):
        text = "```sh\necho ok\n\t```\nafter `x y`\n"
        self.assertEqual(list(outside_fence_lines(text)), [(4, "after `x y`")])
        self.assertEqual(command_spans(text), ["echo ok", "x y"])

    def test_ordered_list_tab_closing_fence_closes(self):
        text = "1. ```\n\tcode\n\t```\nafter\n"
        self.assertEqual([n for n, _ in outside_fence_lines(text)], [4])

    def test_tab_list_marker_fence_content_is_scanned(self):
        text = "> - ```\n>\techo --effort high\n> - \tnext item\n"
        # Five columns after the quoted marker make line 3 indented code.
        self.assertEqual(["echo --effort high", "next item"], command_spans(text))

    def test_sibling_list_item_closes_quote_list_fence(self):
        text = (
            "> - ```sh\n>   cmd --effort high\n"
            "> - next `x`\n>   later `y`\n> after `z`\n"
        )
        self.assertIsNone(_quoted_content("> - next `x`", "> - "))
        self.assertEqual(
            [line for _, line in outside_fence_lines(text)],
            ["> - next `x`", ">   later `y`", "> after `z`"],
        )

    def test_dedented_or_sibling_line_closes_list_fence(self):
        text = "- ```sh\n  cmd\n- next `x`\nafter `y`\n"
        self.assertEqual(
            [line for _, line in outside_fence_lines(text)],
            ["- next `x`", "after `y`"],
        )
        self.assertEqual(
            [line for _, line in outside_fence_lines("- ```sh\n  cmd\nafter `y`\n")],
            ["after `y`"],
        )

    def test_comparison_is_not_a_secret(self):
        for op in ("<=", ">=", "==", "!="):
            with self.subTest(op=op):
                self.assertIsNone(find_secret_material(f"if TOKEN {op} limit:"))
        for op in ("<<=", ">>=", ">>>=", "**=", "||=", "@="):
            with self.subTest(op=op):
                self.assertIsNotNone(find_secret_material(f"TOKEN {op} abc123"))

    def test_dotted_augmented_assignment_secrets(self):
        for op in (".=", "..="):
            with self.subTest(op=op):
                self.assertIsNotNone(find_secret_material(f"$token {op} abc123"))

    def test_tab_width_counts_from_line_start(self):
        self.assertEqual(command_spans("> - \techo x\n"), ["echo x"])
        self.assertEqual(command_spans("- \techo x\n"), [])

    def test_bare_list_marker_fence_is_scanned(self):
        for marker in ("-", "*", "1."):
            with self.subTest(marker=marker):
                text = f"{marker}\n    ~~~sh\n    echo --effort high\n    ~~~\n"
                self.assertEqual(command_spans(text), ["echo --effort high"])

    def test_secret_value_after_blank_line_is_caught(self):
        self.assertIsNotNone(find_secret_material("TOKEN:\n\n  abc123"))
        self.assertIsNotNone(find_secret_material("token:\n\n\n  abc123"))
        self.assertIsNotNone(find_secret_material("API key:\n\n  abc123"))

    def test_continuation_indented_fence_inside_list_is_scanned(self):
        for text in (
            "- item\n    ~~~sh\n    codex --effort high\n    ~~~\n",
            "- item\n\t~~~sh\n\tcodex --effort high\n\t~~~\n",
            "> - item\n>     ~~~sh\n>     codex --effort high\n>     ~~~\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(command_spans(text), ["codex --effort high"])

    def test_quote_blank_line_with_spaces_keeps_indented_code_scanned(self):
        for blank in (">     ", ">  ", ">\t\t"):
            with self.subTest(blank=blank):
                text = (
                    "> para\n"
                    f"{blank}\n"
                    ">     echo --dangerously-skip-permissions\n"
                )
                self.assertEqual(
                    command_spans(text),
                    ["echo --dangerously-skip-permissions"],
                )

    def test_indented_code_after_leaf_blocks_is_scanned(self):
        command = "echo --dangerously-skip-permissions"
        for prefix, cont in (("", ""), ("> ", "> "), ("- ", "  ")):
            for block in ("# Heading", "---", "***", "==="):
                with self.subTest(prefix=prefix, block=block):
                    text = f"{prefix}{block}\n{cont}    {command}\n"
                    self.assertIn(command, command_spans(text))

    def test_list_item_indented_code_after_paragraph_is_scanned(self):
        for marker in ("-     ", "1.     "):
            for command in (
                "echo --effort high",
                "echo --dangerously-skip-permissions",
            ):
                with self.subTest(marker=marker, command=command):
                    self.assertEqual(
                        command_spans(f"para\n{marker}{command}\n"), [command]
                    )

    def test_nested_list_fenced_code_is_scanned(self):
        for marker in ("```", "~~~"):
            with self.subTest(marker=marker):
                text = (
                    "- outer\n"
                    "    - inner\n"
                    f"      {marker}sh\n"
                    "      echo --dangerously-skip-permissions\n"
                    f"      {marker}\n"
                )
                self.assertEqual(
                    command_spans(text),
                    ["echo --dangerously-skip-permissions"],
                )

    def test_tab_continuation_inside_ordered_list_fence_is_joined(self):
        text = "10. ```sh\n    echo --dangerously-skip-\\\n\tpermissions\n    ```\n"
        self.assertEqual(
            command_spans(text), ["echo --dangerously-skip-permissions"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
