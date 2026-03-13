#!/usr/bin/env python3
"""
Claude Opus 4.6 Token Optimizer CLI — v2.0
============================================
A utility for optimizing Claude Opus 4.6 API usage in Google Antigravity IDE.

Features:
  1. estimate   — Token counting & cost estimation
  2. compress   — Prompt compression / shortening
  3. chunk      — File chunking to stay under token limits
  4. analyze    — Project directory analysis for token budgeting
  5. context    — Smart context builder: pick files to fit in one prompt
  6. diff       — Compare two prompts/files side by side (tokens, cost, delta)
  7. gitcost    — Estimate cost of sending a git diff/staged changes to Claude
  8. prompt     — Generate optimized system prompts for common coding tasks
  9. session    — Track cumulative token usage & cost across multiple calls

Pricing (as of Feb 2026):
  - Standard:  $5.00 / 1M input tokens, $25.00 / 1M output tokens
  - Long ctx (>200K input): $10.00 / 1M input, $37.50 / 1M output
  - Cache write: $6.25 / 1M tokens (1.25x input)
  - Cache read:  $0.50 / 1M tokens (0.10x input)
  - Fast mode:   $30.00 / 1M input, $150.00 / 1M output
  - US-only:     1.1x multiplier on all categories
  - Batch API:   0.5x discount on input + output
"""

import argparse
import datetime
import glob
import json
import math
import os
import re
import subprocess
import sys
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

VERSION = "2.0.0"

CHARS_PER_TOKEN = 3.8

MODEL_NAME = "claude-opus-4-6"
STANDARD_CONTEXT_WINDOW = 200_000
EXTENDED_CONTEXT_WINDOW = 1_000_000
MAX_OUTPUT_TOKENS = 128_000

PRICING = {
    "standard": {
        "input":       5.00,
        "output":     25.00,
        "cache_write": 6.25,
        "cache_read":  0.50,
    },
    "long_context": {
        "input":      10.00,
        "output":     37.50,
        "cache_write": 12.50,
        "cache_read":   1.00,
    },
    "fast_mode": {
        "input":      30.00,
        "output":    150.00,
    },
    "batch": {
        "input":       2.50,
        "output":     12.50,
    },
}

US_ONLY_MULTIPLIER = 1.1

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".kt", ".kts",
    ".dart", ".swift", ".go", ".rs", ".c", ".cpp", ".h", ".hpp",
    ".cs", ".rb", ".php", ".scala", ".sh", ".bash", ".zsh",
    ".html", ".css", ".scss", ".sass", ".less", ".vue", ".svelte",
    ".xml", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".sql", ".graphql", ".proto", ".gradle", ".groovy",
    ".md", ".rst", ".txt", ".env", ".dockerfile",
}

IGNORED_DIRS = {
    "node_modules", ".git", ".svn", "__pycache__", ".gradle",
    "build", "dist", ".next", ".nuxt", "venv", ".venv", "env",
    ".idea", ".vscode", ".android", ".kotlin", "target",
    "coverage", ".cache", ".turbo", "out",
}

COMPRESSION_RULES = [
    (r'(?m)^\s*//.*$', ''),
    (r'(?m)^\s*#(?!!).*$', ''),
    (r'\n{3,}', '\n\n'),
    (r'[ \t]+$', ''),
    (r'(?<=\S)  +', ' '),
]

VERBOSE_PHRASE_MAP = {
    "in order to": "to",
    "as well as": "and",
    "due to the fact that": "because",
    "in the event that": "if",
    "at this point in time": "now",
    "for the purpose of": "to",
    "with regard to": "regarding",
    "in spite of the fact that": "although",
    "it is important to note that": "",
    "it should be noted that": "",
    "please note that": "",
    "as a matter of fact": "",
    "in conclusion": "",
    "basically": "",
    "essentially": "",
    "actually": "",
}

SESSION_FILE = os.path.join(os.path.expanduser("~"), ".claude_optimizer_session.json")

# ---------------------------------------------------------------------------
# Prompt Templates
# ---------------------------------------------------------------------------

PROMPT_TEMPLATES = {
    "code-review": {
        "name": "Code Review",
        "description": "Optimized prompt for reviewing code files",
        "template": """Review this code. Focus on:
- Bugs and logic errors
- Security vulnerabilities
- Performance issues
- Naming and readability

Be concise. Use format: [SEVERITY] file:line — issue — fix.

Code:
{code}""",
        "estimated_output": 2000,
    },
    "refactor": {
        "name": "Refactor",
        "description": "Refactor code with specific goals",
        "template": """Refactor this code for {goal}.
Keep the same external API. Return only the refactored code with brief inline comments on changes.

Code:
{code}""",
        "estimated_output": 4000,
    },
    "debug": {
        "name": "Debug",
        "description": "Debug an error or unexpected behavior",
        "template": """Debug this issue.

Error/Behavior: {error}

Code:
{code}

Identify the root cause and provide the minimal fix. Show only changed lines.""",
        "estimated_output": 1500,
    },
    "test-gen": {
        "name": "Test Generation",
        "description": "Generate unit tests for code",
        "template": """Generate unit tests for this code.
Framework: {framework}
Cover: happy path, edge cases, error handling.
Keep tests focused and independent.

Code:
{code}""",
        "estimated_output": 5000,
    },
    "document": {
        "name": "Documentation",
        "description": "Generate documentation for code",
        "template": """Document this code. Add:
- Module/class/function docstrings
- Parameter types and descriptions
- Return value descriptions
- Usage examples for public APIs

Return the documented code.

Code:
{code}""",
        "estimated_output": 4000,
    },
    "explain": {
        "name": "Explain Code",
        "description": "Explain code logic for onboarding",
        "template": """Explain this code for a developer joining the project.
Cover: purpose, architecture, data flow, key decisions.
Keep it under 500 words.

Code:
{code}""",
        "estimated_output": 2000,
    },
    "migrate": {
        "name": "Migration",
        "description": "Migrate code between languages/frameworks",
        "template": """Migrate this code from {source} to {target}.
Preserve logic and behavior. Use idiomatic {target} patterns.
Note any features that don't have direct equivalents.

Code:
{code}""",
        "estimated_output": 5000,
    },
    "optimize": {
        "name": "Performance Optimization",
        "description": "Optimize code for performance",
        "template": """Optimize this code for performance.
Profile target: {target}
Constraints: maintain readability, no external dependencies unless critical.
Show before/after for each change with expected impact.

Code:
{code}""",
        "estimated_output": 3000,
    },
    "api-design": {
        "name": "API Design",
        "description": "Design or review API endpoints",
        "template": """Design REST API endpoints for this feature.

Feature description: {description}

Include: routes, methods, request/response schemas, error codes, auth requirements.
Follow RESTful conventions. Return as OpenAPI-style spec.""",
        "estimated_output": 4000,
    },
    "commit-msg": {
        "name": "Commit Message",
        "description": "Generate conventional commit message from diff",
        "template": """Write a conventional commit message for this diff.
Format: type(scope): description

Include a body if changes are non-trivial. Keep subject under 72 chars.

Diff:
{code}""",
        "estimated_output": 300,
    },
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def format_cost(usd: float) -> str:
    if usd < 0.01:
        return f"${usd:.6f}"
    elif usd < 1.0:
        return f"${usd:.4f}"
    else:
        return f"${usd:.2f}"


def format_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    elif n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def read_file(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def colorize(text: str, color: str) -> str:
    colors = {
        "red":     "\033[91m",
        "green":   "\033[92m",
        "yellow":  "\033[93m",
        "blue":    "\033[94m",
        "magenta": "\033[95m",
        "cyan":    "\033[96m",
        "bold":    "\033[1m",
        "dim":     "\033[2m",
        "reset":   "\033[0m",
    }
    if not sys.stdout.isatty():
        return text
    return f"{colors.get(color, '')}{text}{colors['reset']}"


def run_git_command(cmd: list[str], cwd: str = ".") -> tuple[int, str]:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, cwd=cwd, timeout=30
        )
        return result.returncode, result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return -1, ""


# ---------------------------------------------------------------------------
# 1. Token Counting & Cost Estimation
# ---------------------------------------------------------------------------

@dataclass
class CostEstimate:
    input_tokens: int
    output_tokens: int
    mode: str
    us_only: bool = False

    @property
    def pricing_tier(self) -> dict:
        return PRICING[self.mode]

    @property
    def multiplier(self) -> float:
        return US_ONLY_MULTIPLIER if self.us_only else 1.0

    @property
    def input_cost(self) -> float:
        return (self.input_tokens / 1_000_000) * self.pricing_tier["input"] * self.multiplier

    @property
    def actual_output_cost(self) -> float:
        return (self.output_tokens / 1_000_000) * self.pricing_tier.get("output", PRICING["standard"]["output"]) * self.multiplier

    @property
    def total_cost(self) -> float:
        return self.input_cost + self.actual_output_cost

    def summary(self) -> str:
        lines = []
        lines.append(colorize(f"{'─' * 52}", "dim"))
        lines.append(colorize("  Cost Estimate — Claude Opus 4.6", "bold"))
        lines.append(colorize(f"{'─' * 52}", "dim"))
        lines.append(f"  Mode:           {self.mode.replace('_', ' ').title()}" +
                      (" + US-only (1.1x)" if self.us_only else ""))
        lines.append(f"  Input tokens:   {format_tokens(self.input_tokens):>10}")
        lines.append(f"  Output tokens:  {format_tokens(self.output_tokens):>10}  (estimated)")

        ctx = EXTENDED_CONTEXT_WINDOW if self.mode == "long_context" else STANDARD_CONTEXT_WINDOW
        remaining = ctx - self.input_tokens
        pct = (self.input_tokens / ctx) * 100
        bar_len = 30
        filled = int(bar_len * pct / 100)
        bar = colorize("█" * filled, "green" if pct < 70 else ("yellow" if pct < 90 else "red"))
        bar += colorize("░" * (bar_len - filled), "dim")
        lines.append(f"  Context used:   [{bar}] {pct:.1f}%")
        lines.append(f"  Remaining:      {format_tokens(max(0, remaining)):>10}")
        lines.append("")
        lines.append(f"  Input cost:     {format_cost(self.input_cost):>12}")
        lines.append(f"  Output cost:    {format_cost(self.actual_output_cost):>12}")
        lines.append(colorize(f"  Total cost:     {format_cost(self.total_cost):>12}", "bold"))
        lines.append(colorize(f"{'─' * 52}", "dim"))

        if self.input_tokens > STANDARD_CONTEXT_WINDOW and self.mode == "standard":
            lines.append(colorize(
                "  ⚠  Input exceeds 200K — will be charged at long-context rates!",
                "yellow"
            ))
        if remaining < 0:
            lines.append(colorize(
                "  ✘  Input EXCEEDS context window! Chunking required.",
                "red"
            ))
        return "\n".join(lines)


def cmd_estimate(args):
    if args.file:
        text = read_file(args.file)
        source = args.file
    elif args.text:
        text = args.text
        source = "<inline text>"
    else:
        text = sys.stdin.read()
        source = "<stdin>"

    input_tokens = estimate_tokens(text)
    output_tokens = args.output_tokens or int(input_tokens * 0.5)

    mode = args.mode
    if mode == "standard" and input_tokens > STANDARD_CONTEXT_WINDOW:
        mode = "long_context"

    est = CostEstimate(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        mode=mode,
        us_only=args.us_only,
    )

    print(f"\n  Source: {source}  ({len(text):,} chars)")
    print(est.summary())

    if args.json:
        print(json.dumps({
            "source": source,
            "chars": len(text),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "mode": mode,
            "us_only": args.us_only,
            "input_cost_usd": round(est.input_cost, 6),
            "output_cost_usd": round(est.actual_output_cost, 6),
            "total_cost_usd": round(est.total_cost, 6),
        }, indent=2))


# ---------------------------------------------------------------------------
# 2. Prompt Compression
# ---------------------------------------------------------------------------

def compress_text(text: str, aggressive: bool = False) -> tuple[str, dict]:
    stats = {"original_chars": len(text), "rules_applied": []}
    result = text

    for phrase, replacement in VERBOSE_PHRASE_MAP.items():
        pattern = re.compile(re.escape(phrase), re.IGNORECASE)
        if pattern.search(result):
            result = pattern.sub(replacement, result)
            stats["rules_applied"].append(f"phrase: '{phrase}' -> '{replacement}'")

    for pat, replacement in COMPRESSION_RULES:
        before = len(result)
        result = re.sub(pat, replacement, result)
        if len(result) < before:
            stats["rules_applied"].append(f"regex: removed {before - len(result)} chars")

    if aggressive:
        before = len(result)
        result = re.sub(r'"""[\s\S]*?"""', '""" ... """', result)
        result = re.sub(r"'''[\s\S]*?'''", "''' ... '''", result)
        if len(result) < before:
            stats["rules_applied"].append("aggressive: collapsed docstrings")

        before = len(result)
        result = re.sub(r'/\*[\s\S]*?\*/', '/* ... */', result)
        if len(result) < before:
            stats["rules_applied"].append("aggressive: collapsed block comments")

    result = result.strip()
    stats["compressed_chars"] = len(result)
    stats["original_tokens"] = estimate_tokens(text)
    stats["compressed_tokens"] = estimate_tokens(result)
    stats["savings_pct"] = round(
        (1 - stats["compressed_tokens"] / max(1, stats["original_tokens"])) * 100, 1
    )
    return result, stats


def cmd_compress(args):
    if args.file:
        text = read_file(args.file)
        source = args.file
    elif args.text:
        text = args.text
        source = "<inline text>"
    else:
        text = sys.stdin.read()
        source = "<stdin>"

    compressed, stats = compress_text(text, aggressive=args.aggressive)

    print(f"\n  {colorize('Prompt Compression Results', 'bold')}")
    print(colorize(f"  {'=' * 48}", "dim"))
    print(f"  Source:           {source}")
    print(f"  Original:         {stats['original_chars']:,} chars -> ~{format_tokens(stats['original_tokens'])} tokens")
    print(f"  Compressed:       {stats['compressed_chars']:,} chars -> ~{format_tokens(stats['compressed_tokens'])} tokens")

    savings_color = "green" if stats["savings_pct"] > 10 else ("yellow" if stats["savings_pct"] > 0 else "red")
    print(f"  Savings:          {colorize(str(stats['savings_pct']) + '%', savings_color)}")
    saved_tokens = stats["original_tokens"] - stats["compressed_tokens"]
    saved_cost = (saved_tokens / 1_000_000) * PRICING["standard"]["input"]
    print(f"  Cost saved/call:  ~{format_cost(saved_cost)}")
    print(f"  Rules applied:    {len(stats['rules_applied'])}")
    print(colorize(f"  {'=' * 48}", "dim"))

    if args.verbose:
        for rule in stats["rules_applied"]:
            print(f"    * {rule}")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(compressed)
        print(f"\n  Done: Compressed output saved to: {args.output}")
    elif args.print:
        print(f"\n{colorize('--- Compressed Output ---', 'cyan')}")
        print(compressed)
        print(colorize('--- End ---', 'cyan'))

    if args.json:
        print(json.dumps(stats, indent=2))


# ---------------------------------------------------------------------------
# 3. File Chunking
# ---------------------------------------------------------------------------

def chunk_text(text: str, max_tokens: int, overlap_tokens: int = 200) -> list[str]:
    chunks = []
    max_chars = int(max_tokens * CHARS_PER_TOKEN)
    overlap_chars = int(overlap_tokens * CHARS_PER_TOKEN)
    lines = text.split("\n")

    current_chunk = []
    current_len = 0

    for line in lines:
        line_len = len(line) + 1
        if current_len + line_len > max_chars and current_chunk:
            chunk_text_str = "\n".join(current_chunk)
            chunks.append(chunk_text_str)

            overlap_lines = []
            overlap_len = 0
            for prev_line in reversed(current_chunk):
                if overlap_len + len(prev_line) + 1 > overlap_chars:
                    break
                overlap_lines.insert(0, prev_line)
                overlap_len += len(prev_line) + 1

            current_chunk = overlap_lines
            current_len = overlap_len

        current_chunk.append(line)
        current_len += line_len

    if current_chunk:
        chunks.append("\n".join(current_chunk))

    return chunks


def cmd_chunk(args):
    text = read_file(args.file)
    total_tokens = estimate_tokens(text)

    system_reserve = args.system_reserve or 2000
    output_reserve = args.output_reserve or 4096
    ctx = STANDARD_CONTEXT_WINDOW
    max_chunk = ctx - system_reserve - output_reserve

    if args.max_tokens:
        max_chunk = args.max_tokens

    overlap = args.overlap or 200
    chunks = chunk_text(text, max_chunk, overlap)

    print(f"\n  {colorize('File Chunking Results', 'bold')}")
    print(colorize(f"  {'=' * 52}", "dim"))
    print(f"  File:             {args.file}")
    print(f"  Total size:       {len(text):,} chars -> ~{format_tokens(total_tokens)} tokens")
    print(f"  Context window:   {format_tokens(ctx)}")
    print(f"  System reserve:   {format_tokens(system_reserve)}")
    print(f"  Output reserve:   {format_tokens(output_reserve)}")
    print(f"  Max chunk size:   {format_tokens(max_chunk)} tokens")
    print(f"  Overlap:          {format_tokens(overlap)} tokens")
    print(f"  Chunks created:   {colorize(str(len(chunks)), 'cyan')}")
    print(colorize(f"  {'=' * 52}", "dim"))

    for i, chunk in enumerate(chunks):
        tok = estimate_tokens(chunk)
        print(f"    Chunk {i + 1:3d}:  {format_tokens(tok):>8} tokens  ({len(chunk):>8,} chars)")

    total_input = sum(estimate_tokens(c) for c in chunks) + system_reserve * len(chunks)
    total_output = output_reserve * len(chunks)
    total_cost = (total_input / 1_000_000) * PRICING["standard"]["input"] + \
                 (total_output / 1_000_000) * PRICING["standard"]["output"]
    print(f"\n  Est. total cost (all chunks): {colorize(format_cost(total_cost), 'bold')}")

    if args.output_dir:
        out = Path(args.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        base = Path(args.file).stem
        for i, chunk in enumerate(chunks):
            chunk_path = out / f"{base}_chunk_{i + 1:03d}.txt"
            chunk_path.write_text(chunk, encoding="utf-8")
        print(f"  Done: Chunks saved to: {out}/")

    if args.json:
        print(json.dumps({
            "file": args.file,
            "total_tokens": total_tokens,
            "max_chunk_tokens": max_chunk,
            "overlap_tokens": overlap,
            "num_chunks": len(chunks),
            "chunks": [{"index": i + 1, "tokens": estimate_tokens(c), "chars": len(c)}
                        for i, c in enumerate(chunks)],
            "estimated_total_cost_usd": round(total_cost, 6),
        }, indent=2))


# ---------------------------------------------------------------------------
# 4. Project Directory Analysis
# ---------------------------------------------------------------------------

@dataclass
class FileAnalysis:
    path: str
    chars: int
    tokens: int
    extension: str


def analyze_directory(root: str, extensions: set[str] = None) -> list[FileAnalysis]:
    if extensions is None:
        extensions = CODE_EXTENSIONS

    results = []
    root_path = Path(root)

    for dirpath, dirnames, filenames in os.walk(root_path):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")]

        for fname in filenames:
            ext = Path(fname).suffix.lower()
            if ext not in extensions:
                continue

            fpath = Path(dirpath) / fname
            try:
                content = fpath.read_text(encoding="utf-8", errors="replace")
                tokens = estimate_tokens(content)
                results.append(FileAnalysis(
                    path=str(fpath.relative_to(root_path)),
                    chars=len(content),
                    tokens=tokens,
                    extension=ext,
                ))
            except (OSError, PermissionError):
                continue

    return sorted(results, key=lambda f: f.tokens, reverse=True)


def cmd_analyze(args):
    root = args.directory
    if not os.path.isdir(root):
        print(f"  Error: '{root}' is not a valid directory.", file=sys.stderr)
        sys.exit(1)

    files = analyze_directory(root)
    total_tokens = sum(f.tokens for f in files)
    total_chars = sum(f.chars for f in files)

    ext_groups: dict[str, int] = {}
    for f in files:
        ext_groups[f.extension] = ext_groups.get(f.extension, 0) + f.tokens
    sorted_exts = sorted(ext_groups.items(), key=lambda x: x[1], reverse=True)

    print(f"\n  {colorize('Project Token Analysis', 'bold')}")
    print(colorize(f"  {'=' * 60}", "dim"))
    print(f"  Directory:        {root}")
    print(f"  Files scanned:    {len(files):,}")
    print(f"  Total size:       {total_chars:,} chars -> ~{format_tokens(total_tokens)} tokens")
    print()

    fits_standard = total_tokens <= STANDARD_CONTEXT_WINDOW
    fits_extended = total_tokens <= EXTENDED_CONTEXT_WINDOW
    if fits_standard:
        print(colorize(f"  [OK] Fits in standard 200K context window ({(total_tokens / STANDARD_CONTEXT_WINDOW * 100):.1f}% used)", "green"))
    elif fits_extended:
        print(colorize(f"  [~~] Fits in 1M extended context (beta) ({(total_tokens / EXTENDED_CONTEXT_WINDOW * 100):.1f}% used)", "yellow"))
        std_cost = (total_tokens / 1_000_000) * PRICING["long_context"]["input"]
        print(f"    Long-context input cost: ~{format_cost(std_cost)}")
    else:
        print(colorize(f"  [!!] Exceeds even 1M extended context -- chunking required", "red"))

    std_input_cost = (total_tokens / 1_000_000) * PRICING["standard"]["input"]
    print(f"\n  Standard input cost (full project): ~{format_cost(std_input_cost)}")

    print(f"\n  {colorize('Token distribution by file type:', 'bold')}")
    for ext, tok in sorted_exts[:15]:
        pct = (tok / total_tokens * 100) if total_tokens > 0 else 0
        bar_len = 25
        filled = int(bar_len * pct / 100)
        bar = "#" * filled + "." * (bar_len - filled)
        print(f"    {ext:>10}  [{bar}]  {format_tokens(tok):>8}  ({pct:.1f}%)")

    top_n = min(args.top or 20, len(files))
    print(f"\n  {colorize(f'Top {top_n} largest files:', 'bold')}")
    for f in files[:top_n]:
        pct_of_ctx = (f.tokens / STANDARD_CONTEXT_WINDOW) * 100
        flag = " !!" if pct_of_ctx > 50 else ""
        print(f"    {format_tokens(f.tokens):>8}  ({pct_of_ctx:5.1f}% of 200K)  {f.path}{flag}")

    print(f"\n  {colorize('Recommendations:', 'bold')}")
    large_files = [f for f in files if f.tokens > STANDARD_CONTEXT_WINDOW * 0.5]
    if large_files:
        print(f"    * {len(large_files)} file(s) use >50% of the 200K context -- consider chunking these")
    if total_tokens > STANDARD_CONTEXT_WINDOW:
        print(f"    * Total project exceeds 200K -- use selective file inclusion or summarization")
    if ext_groups.get(".json", 0) > total_tokens * 0.3:
        print(f"    * JSON files are >30% of tokens -- consider excluding large config/data files")
    if any(f.tokens > 5000 and f.extension == ".md" for f in files):
        print(f"    * Large markdown files detected -- summarize docs before including in prompts")
    print(f"    * Use prompt caching for repeated system prompts / context")
    print(f"    * Batch API saves 50% -- use for non-interactive workloads")

    print(colorize(f"  {'=' * 60}", "dim"))

    if args.json:
        print(json.dumps({
            "directory": root,
            "total_files": len(files),
            "total_chars": total_chars,
            "total_tokens": total_tokens,
            "fits_200k": fits_standard,
            "fits_1m": fits_extended,
            "by_extension": {ext: tok for ext, tok in sorted_exts},
            "top_files": [{"path": f.path, "tokens": f.tokens, "extension": f.extension}
                          for f in files[:top_n]],
        }, indent=2))


# ---------------------------------------------------------------------------
# 5. Smart Context Builder (NEW)
# ---------------------------------------------------------------------------

def cmd_context(args):
    """Build an optimized context from selected files that fits in one prompt."""
    root = args.directory
    if not os.path.isdir(root):
        print(f"  Error: '{root}' is not a valid directory.", file=sys.stderr)
        sys.exit(1)

    system_reserve = args.system_reserve or 2000
    output_reserve = args.output_reserve or 8192
    budget = (STANDARD_CONTEXT_WINDOW - system_reserve - output_reserve)

    all_files = analyze_directory(root)

    # Apply include/exclude filters
    if args.include:
        patterns = args.include
        filtered = []
        for f in all_files:
            for pat in patterns:
                if glob.fnmatch.fnmatch(f.path, pat) or f.path.endswith(pat):
                    filtered.append(f)
                    break
        all_files = filtered

    if args.exclude:
        patterns = args.exclude
        filtered = []
        for f in all_files:
            excluded = False
            for pat in patterns:
                if glob.fnmatch.fnmatch(f.path, pat) or f.path.endswith(pat):
                    excluded = True
                    break
            if not excluded:
                filtered.append(f)
        all_files = filtered

    # Strategy
    if args.strategy == "largest-first":
        all_files = sorted(all_files, key=lambda f: f.tokens, reverse=True)
    elif args.strategy == "smallest-first":
        all_files = sorted(all_files, key=lambda f: f.tokens)
    elif args.strategy == "recent":
        def get_mtime(fa):
            try:
                return os.path.getmtime(os.path.join(root, fa.path))
            except OSError:
                return 0
        all_files = sorted(all_files, key=get_mtime, reverse=True)

    # Greedily pack files into budget
    selected = []
    used_tokens = 0

    for f in all_files:
        header_tokens = estimate_tokens(f"--- {f.path} ---\n")
        needed = f.tokens + header_tokens
        if used_tokens + needed <= budget:
            selected.append(f)
            used_tokens += needed

    print(f"\n  {colorize('Smart Context Builder', 'bold')}")
    print(colorize(f"  {'=' * 60}", "dim"))
    print(f"  Directory:        {root}")
    print(f"  Token budget:     {format_tokens(budget)} (200K - {format_tokens(system_reserve)} sys - {format_tokens(output_reserve)} out)")
    print(f"  Files considered: {len(all_files)}")
    print(f"  Files selected:   {colorize(str(len(selected)), 'cyan')}")
    print(f"  Tokens used:      {format_tokens(used_tokens)} / {format_tokens(budget)} ({used_tokens / budget * 100:.1f}%)")
    print(f"  Files excluded:   {len(all_files) - len(selected)}")
    print(colorize(f"  {'=' * 60}", "dim"))

    print(f"\n  {colorize('Selected files:', 'bold')}")
    for f in selected:
        print(f"    {format_tokens(f.tokens):>8}  {f.path}")

    excluded_files = [f for f in all_files if f not in selected]
    if excluded_files:
        excluded_tokens = sum(f.tokens for f in excluded_files)
        print(f"\n  {colorize(f'Excluded ({len(excluded_files)} files, ~{format_tokens(excluded_tokens)}):', 'yellow')}")
        for f in excluded_files[:10]:
            print(f"    {format_tokens(f.tokens):>8}  {f.path}")
        if len(excluded_files) > 10:
            print(f"    ... and {len(excluded_files) - 10} more")

    if args.output:
        root_path = Path(root)
        parts = []
        for f in selected:
            fpath = root_path / f.path
            content = fpath.read_text(encoding="utf-8", errors="replace")
            parts.append(f"--- {f.path} ---\n{content}")

        combined = "\n\n".join(parts)
        with open(args.output, "w", encoding="utf-8") as out:
            out.write(combined)
        print(f"\n  Done: Context saved to: {args.output}")
        print(f"    Total: {len(combined):,} chars -> ~{format_tokens(estimate_tokens(combined))} tokens")

    est_cost = (used_tokens / 1_000_000) * PRICING["standard"]["input"] + \
               (output_reserve / 1_000_000) * PRICING["standard"]["output"]
    print(f"\n  Est. cost per call: ~{colorize(format_cost(est_cost), 'bold')}")


# ---------------------------------------------------------------------------
# 6. Token Diff (NEW)
# ---------------------------------------------------------------------------

def cmd_diff(args):
    """Compare two files/prompts for token and cost differences."""
    text_a = read_file(args.file_a)
    text_b = read_file(args.file_b)

    tok_a = estimate_tokens(text_a)
    tok_b = estimate_tokens(text_b)
    delta_tok = tok_b - tok_a
    delta_pct = ((tok_b - tok_a) / max(1, tok_a)) * 100

    cost_a = (tok_a / 1_000_000) * PRICING["standard"]["input"]
    cost_b = (tok_b / 1_000_000) * PRICING["standard"]["input"]
    delta_cost = cost_b - cost_a

    print(f"\n  {colorize('Token Diff', 'bold')}")
    print(colorize(f"  {'=' * 56}", "dim"))
    print(f"  {'':18} {'File A':>14}  {'File B':>14}  {'Delta':>14}")
    print(colorize(f"  {'=' * 56}", "dim"))
    print(f"  {'Source':18} {args.file_a:>14}  {args.file_b:>14}")
    print(f"  {'Characters':18} {len(text_a):>14,}  {len(text_b):>14,}  {len(text_b) - len(text_a):>+14,}")
    print(f"  {'Tokens':18} {format_tokens(tok_a):>14}  {format_tokens(tok_b):>14}  {'+' if delta_tok >= 0 else ''}{format_tokens(delta_tok):>13}")
    print(f"  {'Input cost':18} {format_cost(cost_a):>14}  {format_cost(cost_b):>14}  {'+' if delta_cost >= 0 else ''}{format_cost(abs(delta_cost)):>13}")
    print(f"  {'Change':18} {'':>14}  {'':>14}  {delta_pct:>+13.1f}%")
    print(colorize(f"  {'=' * 56}", "dim"))

    if delta_tok < 0:
        print(colorize(f"\n  [OK] File B saves {format_tokens(abs(delta_tok))} tokens ({abs(delta_pct):.1f}% smaller)", "green"))
    elif delta_tok > 0:
        print(colorize(f"\n  [!!] File B uses {format_tokens(delta_tok)} more tokens ({delta_pct:.1f}% larger)", "yellow"))
    else:
        print(f"\n  Same token count.")

    calls = 100
    saving_100 = abs(delta_cost) * calls
    print(f"  Over {calls} API calls: {'+' if delta_cost >= 0 else '-'}{format_cost(saving_100)}")

    if args.json:
        print(json.dumps({
            "file_a": {"path": args.file_a, "chars": len(text_a), "tokens": tok_a, "cost": round(cost_a, 6)},
            "file_b": {"path": args.file_b, "chars": len(text_b), "tokens": tok_b, "cost": round(cost_b, 6)},
            "delta": {"tokens": delta_tok, "pct": round(delta_pct, 2), "cost": round(delta_cost, 6)},
        }, indent=2))


# ---------------------------------------------------------------------------
# 7. Git Cost Estimator (NEW)
# ---------------------------------------------------------------------------

def cmd_gitcost(args):
    """Estimate cost of sending git diff/staged changes to Claude."""
    cwd = args.directory or "."

    rc, _ = run_git_command(["git", "status"], cwd)
    if rc != 0:
        print(f"  Error: Not a git repository or git not available.", file=sys.stderr)
        sys.exit(1)

    if args.staged:
        rc, diff_text = run_git_command(["git", "diff", "--cached"], cwd)
        diff_type = "Staged changes"
    elif args.commit:
        rc, diff_text = run_git_command(["git", "show", args.commit, "--format="], cwd)
        diff_type = f"Commit {args.commit[:8]}"
    elif args.range:
        rc, diff_text = run_git_command(["git", "diff", args.range], cwd)
        diff_type = f"Range {args.range}"
    else:
        rc, diff_text = run_git_command(["git", "diff"], cwd)
        diff_type = "Unstaged changes"

    if rc != 0:
        print(f"  Error: Git command failed.", file=sys.stderr)
        sys.exit(1)

    if not diff_text.strip():
        print(f"\n  No changes found ({diff_type.lower()}).")
        return

    diff_tokens = estimate_tokens(diff_text)

    file_lines = [l for l in diff_text.split("\n") if l.startswith("diff --git")]
    num_files = len(file_lines)

    added = sum(1 for l in diff_text.split("\n") if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff_text.split("\n") if l.startswith("-") and not l.startswith("---"))

    tasks = {
        "Code review":    int(diff_tokens * 0.6),
        "Commit message": 300,
        "Explain changes": int(diff_tokens * 0.4),
        "Find bugs":      int(diff_tokens * 0.3),
    }

    print(f"\n  {colorize('Git Cost Estimator', 'bold')}")
    print(colorize(f"  {'=' * 56}", "dim"))
    print(f"  Type:            {diff_type}")
    print(f"  Files changed:   {num_files}")
    print(f"  Lines added:     {colorize(f'+{added}', 'green')}")
    print(f"  Lines removed:   {colorize(f'-{removed}', 'red')}")
    print(f"  Diff tokens:     ~{format_tokens(diff_tokens)}")
    print(colorize(f"  {'=' * 56}", "dim"))

    pct = (diff_tokens / STANDARD_CONTEXT_WINDOW) * 100
    if pct > 100:
        print(colorize(f"  [!!] Diff exceeds 200K context window -- needs chunking", "red"))
    elif pct > 70:
        print(colorize(f"  [!!] Diff uses {pct:.0f}% of context -- limited room for instructions", "yellow"))
    else:
        print(colorize(f"  [OK] Fits comfortably ({pct:.1f}% of 200K context)", "green"))

    print(f"\n  {colorize('Cost by task:', 'bold')}")
    for task, out_tok in tasks.items():
        in_cost = (diff_tokens / 1_000_000) * PRICING["standard"]["input"]
        out_cost = (out_tok / 1_000_000) * PRICING["standard"]["output"]
        total = in_cost + out_cost
        print(f"    {task:20s}  ~{format_tokens(out_tok):>6} out  ->  {format_cost(total)}")

    print(colorize(f"  {'=' * 56}", "dim"))

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(diff_text)
        print(f"  Done: Diff saved to: {args.output}")

    if args.json:
        print(json.dumps({
            "diff_type": diff_type,
            "files_changed": num_files,
            "lines_added": added,
            "lines_removed": removed,
            "diff_tokens": diff_tokens,
            "tasks": {task: {"output_tokens": out, "cost": round(
                (diff_tokens / 1_000_000) * PRICING["standard"]["input"] +
                (out / 1_000_000) * PRICING["standard"]["output"], 6
            )} for task, out in tasks.items()},
        }, indent=2))


# ---------------------------------------------------------------------------
# 8. Prompt Templates (NEW)
# ---------------------------------------------------------------------------

def cmd_prompt(args):
    """Generate optimized system prompts for common coding tasks."""

    if args.list:
        print(f"\n  {colorize('Available Prompt Templates', 'bold')}")
        print(colorize(f"  {'=' * 56}", "dim"))
        for key, tmpl in PROMPT_TEMPLATES.items():
            tok = estimate_tokens(tmpl["template"])
            print(f"    {colorize(key, 'cyan'):30s}  ~{format_tokens(tok):>5} tok  {tmpl['description']}")
        print(colorize(f"  {'=' * 56}", "dim"))
        print(f"\n  Usage: claude-optimizer prompt <template-name> -f <code-file>")
        return

    template_name = args.template
    if not template_name or template_name not in PROMPT_TEMPLATES:
        if template_name:
            print(f"  Error: Unknown template: '{template_name}'", file=sys.stderr)
        print(f"  Available: {', '.join(PROMPT_TEMPLATES.keys())}")
        sys.exit(1)

    tmpl = PROMPT_TEMPLATES[template_name]

    code = ""
    if args.file:
        code = read_file(args.file)

    prompt_text = tmpl["template"]

    if "{code}" in prompt_text:
        prompt_text = prompt_text.replace("{code}", code)

    if args.vars:
        for var in args.vars:
            if "=" in var:
                key, val = var.split("=", 1)
                prompt_text = prompt_text.replace(f"{{{key}}}", val)

    unresolved = re.findall(r'\{(\w+)\}', prompt_text)
    if unresolved:
        print(colorize(f"\n  [!!] Unresolved placeholders: {', '.join(unresolved)}", "yellow"))
        print(f"  Pass them with: --var {unresolved[0]}=value")

    input_tokens = estimate_tokens(prompt_text)
    output_tokens = tmpl["estimated_output"]

    est = CostEstimate(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        mode="standard",
    )

    tmpl_name = tmpl["name"]
    print(f"\n  {colorize(f'Prompt: {tmpl_name}', 'bold')}")
    print(colorize(f"  {'=' * 52}", "dim"))
    print(f"  Template:         {template_name}")
    if args.file:
        print(f"  Code file:        {args.file}")
    print(f"  Input tokens:     ~{format_tokens(input_tokens)}")
    print(f"  Est. output:      ~{format_tokens(output_tokens)}")
    print(f"  Est. cost:        {format_cost(est.total_cost)}")

    pct = (input_tokens / STANDARD_CONTEXT_WINDOW) * 100
    if pct > 80:
        print(colorize(f"  [!!] Uses {pct:.0f}% of context -- consider compressing or chunking the code", "yellow"))
    print(colorize(f"  {'=' * 52}", "dim"))

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(prompt_text)
        print(f"\n  Done: Prompt saved to: {args.output}")
    elif args.print:
        print(f"\n{colorize('--- Generated Prompt ---', 'cyan')}")
        print(prompt_text)
        print(colorize('--- End ---', 'cyan'))


# ---------------------------------------------------------------------------
# 9. Session Tracker (NEW)
# ---------------------------------------------------------------------------

def load_session() -> dict:
    if os.path.exists(SESSION_FILE):
        try:
            with open(SESSION_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return {
        "started": datetime.datetime.now().isoformat(),
        "calls": [],
        "total_input_tokens": 0,
        "total_output_tokens": 0,
        "total_cost": 0.0,
    }


def save_session(session: dict):
    with open(SESSION_FILE, "w") as f:
        json.dump(session, f, indent=2)


def cmd_session(args):
    """Track cumulative token usage and cost across multiple API calls."""

    if args.action == "log":
        session = load_session()

        input_tok = args.input_tokens
        output_tok = args.output_tokens or 0
        mode = args.mode or "standard"
        label = args.label or f"call-{len(session['calls']) + 1}"

        if not input_tok:
            print("  Error: --input-tokens required for 'log' action.", file=sys.stderr)
            sys.exit(1)

        pricing = PRICING[mode]
        cost = (input_tok / 1_000_000) * pricing["input"] + \
               (output_tok / 1_000_000) * pricing["output"]

        call = {
            "timestamp": datetime.datetime.now().isoformat(),
            "label": label,
            "input_tokens": input_tok,
            "output_tokens": output_tok,
            "mode": mode,
            "cost": round(cost, 6),
        }

        session["calls"].append(call)
        session["total_input_tokens"] += input_tok
        session["total_output_tokens"] += output_tok
        session["total_cost"] = round(session["total_cost"] + cost, 6)

        save_session(session)
        print(f"  Logged: {label} -- {format_tokens(input_tok)} in, {format_tokens(output_tok)} out -> {format_cost(cost)}")
        print(f"  Session total: {format_cost(session['total_cost'])}")

    elif args.action == "show":
        session = load_session()

        print(f"\n  {colorize('Session Tracker', 'bold')}")
        print(colorize(f"  {'=' * 62}", "dim"))
        print(f"  Started:          {session['started'][:19]}")
        print(f"  Total calls:      {len(session['calls'])}")
        print(f"  Total input:      {format_tokens(session['total_input_tokens'])}")
        print(f"  Total output:     {format_tokens(session['total_output_tokens'])}")
        print(f"  Total cost:       {colorize(format_cost(session['total_cost']), 'bold')}")
        print(colorize(f"  {'=' * 62}", "dim"))

        if session["calls"]:
            print(f"\n  {'#':>4}  {'Label':20s}  {'Input':>8}  {'Output':>8}  {'Cost':>10}  {'Mode'}")
            print(f"  {'=' * 62}")
            for i, call in enumerate(session["calls"], 1):
                print(f"  {i:4d}  {call['label']:20s}  {format_tokens(call['input_tokens']):>8}  "
                      f"{format_tokens(call['output_tokens']):>8}  {format_cost(call['cost']):>10}  {call['mode']}")

        if args.budget:
            remaining = args.budget - session["total_cost"]
            pct_used = (session["total_cost"] / args.budget) * 100
            color = "green" if pct_used < 70 else ("yellow" if pct_used < 90 else "red")
            print(f"\n  Budget: {format_cost(session['total_cost'])} / {format_cost(args.budget)} "
                  f"({colorize(f'{pct_used:.1f}%', color)} used, {format_cost(max(0, remaining))} remaining)")

    elif args.action == "reset":
        if os.path.exists(SESSION_FILE):
            os.remove(SESSION_FILE)
        print(f"  Session reset.")

    elif args.action == "export":
        session = load_session()
        output_path = args.export_file or "session_report.json"
        with open(output_path, "w") as f:
            json.dump(session, f, indent=2)
        print(f"  Done: Session exported to: {output_path}")


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="claude-optimizer",
        description=textwrap.dedent("""\
            Claude Opus 4.6 Token Optimizer v2.0
            =====================================
            Optimize prompts, estimate costs, chunk files,
            and budget tokens for your Antigravity projects.
        """),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")

    sub = parser.add_subparsers(dest="command", help="Available commands")

    # --- estimate ---
    est = sub.add_parser("estimate", aliases=["est", "cost"],
                         help="Estimate token count and API cost")
    est.add_argument("-f", "--file", help="Input file path")
    est.add_argument("-t", "--text", help="Inline text to estimate")
    est.add_argument("-o", "--output-tokens", type=int,
                     help="Expected output tokens (default: 50%% of input)")
    est.add_argument("-m", "--mode", default="standard",
                     choices=["standard", "long_context", "fast_mode", "batch"],
                     help="Pricing mode (default: standard)")
    est.add_argument("--us-only", action="store_true",
                     help="Apply US-only inference multiplier (1.1x)")
    est.add_argument("--json", action="store_true", help="Output as JSON")
    est.set_defaults(func=cmd_estimate)

    # --- compress ---
    comp = sub.add_parser("compress", aliases=["comp", "shrink"],
                          help="Compress a prompt to reduce tokens")
    comp.add_argument("-f", "--file", help="Input file path")
    comp.add_argument("-t", "--text", help="Inline text to compress")
    comp.add_argument("-o", "--output", help="Save compressed output to file")
    comp.add_argument("-p", "--print", action="store_true",
                      help="Print compressed output to stdout")
    comp.add_argument("--aggressive", action="store_true",
                      help="Aggressive mode: strip docstrings, collapse block comments")
    comp.add_argument("-v", "--verbose", action="store_true",
                      help="Show rules applied")
    comp.add_argument("--json", action="store_true", help="Output stats as JSON")
    comp.set_defaults(func=cmd_compress)

    # --- chunk ---
    ch = sub.add_parser("chunk", aliases=["split"],
                        help="Split a file into token-limited chunks")
    ch.add_argument("file", help="File to chunk")
    ch.add_argument("-m", "--max-tokens", type=int,
                    help="Max tokens per chunk (auto-calculated if omitted)")
    ch.add_argument("--overlap", type=int, default=200,
                    help="Overlap tokens between chunks (default: 200)")
    ch.add_argument("--system-reserve", type=int, default=2000,
                    help="Tokens reserved for system prompt (default: 2000)")
    ch.add_argument("--output-reserve", type=int, default=4096,
                    help="Tokens reserved for model output (default: 4096)")
    ch.add_argument("-d", "--output-dir",
                    help="Save chunks to this directory")
    ch.add_argument("--json", action="store_true", help="Output as JSON")
    ch.set_defaults(func=cmd_chunk)

    # --- analyze ---
    an = sub.add_parser("analyze", aliases=["scan", "budget"],
                        help="Analyze a project directory for token budgeting")
    an.add_argument("directory", help="Project root directory to analyze")
    an.add_argument("--top", type=int, default=20,
                    help="Show top N largest files (default: 20)")
    an.add_argument("--json", action="store_true", help="Output as JSON")
    an.set_defaults(func=cmd_analyze)

    # --- context (NEW) ---
    ctx = sub.add_parser("context", aliases=["ctx", "pack"],
                         help="Smart context builder: fit max files in one prompt")
    ctx.add_argument("directory", help="Project root directory")
    ctx.add_argument("-o", "--output", help="Save combined context to file")
    ctx.add_argument("-i", "--include", nargs="+",
                     help="Include only files matching patterns (e.g. *.py src/*)")
    ctx.add_argument("-x", "--exclude", nargs="+",
                     help="Exclude files matching patterns")
    ctx.add_argument("-s", "--strategy", default="largest-first",
                     choices=["largest-first", "smallest-first", "recent"],
                     help="File selection strategy (default: largest-first)")
    ctx.add_argument("--system-reserve", type=int, default=2000,
                     help="Tokens reserved for system prompt (default: 2000)")
    ctx.add_argument("--output-reserve", type=int, default=8192,
                     help="Tokens reserved for output (default: 8192)")
    ctx.set_defaults(func=cmd_context)

    # --- diff (NEW) ---
    df = sub.add_parser("diff", aliases=["compare"],
                        help="Compare two files for token/cost differences")
    df.add_argument("file_a", help="First file (baseline)")
    df.add_argument("file_b", help="Second file (comparison)")
    df.add_argument("--json", action="store_true", help="Output as JSON")
    df.set_defaults(func=cmd_diff)

    # --- gitcost (NEW) ---
    gc = sub.add_parser("gitcost", aliases=["git"],
                        help="Estimate cost of sending git changes to Claude")
    gc.add_argument("-d", "--directory", help="Git repo directory (default: current)")
    gc.add_argument("--staged", action="store_true",
                    help="Analyze staged changes only")
    gc.add_argument("--commit", help="Analyze a specific commit hash")
    gc.add_argument("--range", help="Analyze a commit range (e.g. main..feature)")
    gc.add_argument("-o", "--output", help="Save diff to file")
    gc.add_argument("--json", action="store_true", help="Output as JSON")
    gc.set_defaults(func=cmd_gitcost)

    # --- prompt (NEW) ---
    pr = sub.add_parser("prompt", aliases=["tmpl", "template"],
                        help="Generate optimized prompts for coding tasks")
    pr.add_argument("template", nargs="?", help="Template name (use --list to see all)")
    pr.add_argument("-f", "--file", help="Code file to embed in prompt")
    pr.add_argument("--list", action="store_true", help="List available templates")
    pr.add_argument("--var", dest="vars", nargs="+",
                    help="Template variables (e.g. --var goal=readability framework=pytest)")
    pr.add_argument("-o", "--output", help="Save generated prompt to file")
    pr.add_argument("-p", "--print", action="store_true",
                    help="Print generated prompt to stdout")
    pr.set_defaults(func=cmd_prompt)

    # --- session (NEW) ---
    ss = sub.add_parser("session", aliases=["track", "usage"],
                        help="Track cumulative token usage and costs")
    ss.add_argument("action", choices=["log", "show", "reset", "export"],
                    help="log=record a call, show=view session, reset=clear, export=save report")
    ss.add_argument("--input-tokens", type=int, help="Input tokens for this call (for 'log')")
    ss.add_argument("--output-tokens", type=int, help="Output tokens for this call (for 'log')")
    ss.add_argument("--mode", default="standard",
                    choices=["standard", "long_context", "fast_mode", "batch"])
    ss.add_argument("--label", help="Label for this call (e.g. 'code-review-auth')")
    ss.add_argument("--budget", type=float, help="Daily budget in USD (for 'show')")
    ss.add_argument("--export-file", help="Output file for export (default: session_report.json)")
    ss.set_defaults(func=cmd_session)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        print(f"\n  {colorize('Quick examples:', 'bold')}")
        print(f"    claude-optimizer estimate -f prompt.txt")
        print(f"    claude-optimizer compress -f prompt.txt --aggressive -o small.txt")
        print(f"    claude-optimizer chunk large_file.py -d ./chunks/")
        print(f"    claude-optimizer analyze ./my-project/")
        print(f"    claude-optimizer context ./src/ -i *.py -o context.txt")
        print(f"    claude-optimizer diff original.txt compressed.txt")
        print(f"    claude-optimizer gitcost --staged")
        print(f"    claude-optimizer prompt --list")
        print(f"    claude-optimizer prompt code-review -f app.py -p")
        print(f"    claude-optimizer session show --budget 5.00")
        print()
        sys.exit(0)

    args.func(args)


if __name__ == "__main__":
    main()
