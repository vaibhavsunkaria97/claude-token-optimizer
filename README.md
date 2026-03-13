# Claude Token Optimizer

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-2.0.0-orange.svg)](setup.py)

A zero-dependency Python CLI for optimizing Claude Opus 4.6 API usage. Estimate costs, compress prompts, chunk large files, analyze entire projects, compare prompts, inspect git diffs, generate ready-to-use prompt templates, and track cumulative spend — all from your terminal.

---

## Features

| Command | Alias | Description |
|---------|-------|-------------|
| `estimate` | `est`, `cost` | Count tokens and estimate API cost for any text or file |
| `compress` | `comp`, `shrink` | Shrink prompts by removing verbosity, comments, and whitespace |
| `chunk` | `split` | Split large files into context-window-safe chunks with overlap |
| `analyze` | `scan`, `budget` | Scan a project directory for a full token budget breakdown |
| `context` | `ctx`, `pack` | Greedily pack the most files that fit into one prompt |
| `diff` | `compare` | Compare two files side-by-side for token and cost differences |
| `gitcost` | `git` | Estimate the cost of sending a git diff to Claude |
| `prompt` | `tmpl`, `template` | Generate optimized system prompts for common coding tasks |
| `session` | `track`, `usage` | Track cumulative token usage and cost across multiple calls |

---

## Pricing Reference (Feb 2026)

| Mode | Input ($/MTok) | Output ($/MTok) | Notes |
|------|:--------------:|:---------------:|-------|
| Standard | $5.00 | $25.00 | Default for ≤200K input |
| Long Context | $10.00 | $37.50 | Auto-applied when input >200K |
| Fast Mode | $30.00 | $150.00 | Fastest turnaround |
| Batch API | $2.50 | $12.50 | 50% discount, async only |
| Cache Write | $6.25 | — | 1.25× input rate |
| Cache Read | $0.50 | — | 90% cheaper than standard input |

> US-only inference applies a **1.1× multiplier** on all tiers. Pass `--us-only` to account for it.

---

## Installation

**Requirements:** Python 3.10+, no external dependencies.

```bash
# Option A: Run as a standalone script (no install needed)
python optimizer.py <command> [args]

# Option B: Install as a CLI tool
pip install -e .
claude-optimizer <command> [args]

# Option C: Install directly from GitHub
pip install git+https://github.com/Vaibhav-Sunkaria/claude-token-optimizer.git
```

---

## Quick Start

```bash
# Cost-check a prompt file before sending it
claude-optimizer estimate -f my_prompt.txt

# Compress a verbose prompt and save the result
claude-optimizer compress -f prompt.txt -o optimized.txt --aggressive

# Check how much a git code review would cost
claude-optimizer gitcost --staged

# Pack as many source files as possible into a single prompt
claude-optimizer context ./src/ -i "*.py" -o context.txt

# See all available prompt templates
claude-optimizer prompt --list
```

---

## Command Reference

### 1. `estimate` — Token Count & Cost

Count tokens in any text or file and get a detailed cost breakdown with a context-window usage bar.

```bash
# From a file
claude-optimizer estimate -f my_prompt.txt

# Inline text
claude-optimizer estimate -t "Explain how OAuth 2.0 works"

# With expected output tokens and fast-mode pricing
claude-optimizer estimate -f prompt.txt -o 8000 -m fast_mode

# Apply US-only inference multiplier
claude-optimizer estimate -f prompt.txt --us-only

# Read from stdin
cat system_prompt.txt | claude-optimizer estimate

# Machine-readable JSON output (great for CI/CD pipelines)
claude-optimizer estimate -f prompt.txt --json
```

**Options:**

| Flag | Description |
|------|-------------|
| `-f FILE` | Input file path |
| `-t TEXT` | Inline text string |
| `-o N` | Expected output tokens (default: 50% of input) |
| `-m MODE` | `standard` \| `long_context` \| `fast_mode` \| `batch` |
| `--us-only` | Apply 1.1× US-only multiplier |
| `--json` | Output as JSON |

---

### 2. `compress` — Prompt Compression

Reduce token count by stripping verbose phrases, comments, and redundant whitespace. Aggressive mode also collapses docstrings and block comments.

```bash
# Basic compression — print result to stdout
claude-optimizer compress -f verbose_prompt.txt -p

# Save compressed output to file
claude-optimizer compress -f prompt.txt -o compressed.txt

# Aggressive mode (strips docstrings and block comments)
claude-optimizer compress -f code_file.py --aggressive -o compact.py

# Show which rules were applied
claude-optimizer compress -f prompt.txt -p -v

# Inline text
claude-optimizer compress -t "It is important to note that we need to in order to proceed" -p
```

**What gets removed:**

- Verbose phrases: `"in order to"` → `"to"`, `"due to the fact that"` → `"because"`, etc.
- Single-line comments (`//`, `#`)
- Trailing whitespace, multiple blank lines, extra spaces
- *(Aggressive)* Multi-line docstrings (`"""..."""`, `'''...'''`)
- *(Aggressive)* Block comments (`/* ... */`)

**Options:**

| Flag | Description |
|------|-------------|
| `-f FILE` | Input file |
| `-t TEXT` | Inline text |
| `-o FILE` | Save output to file |
| `-p` | Print compressed output to stdout |
| `--aggressive` | Also strip docstrings and block comments |
| `-v` | Show list of rules applied |
| `--json` | Output stats as JSON |

---

### 3. `chunk` — File Chunking

Split a large file into chunks that each fit within the context window, with configurable overlap to preserve context across boundaries.

```bash
# Auto-chunk with defaults (reserves 2K for system prompt, 4K for output)
claude-optimizer chunk large_codebase.py

# Custom chunk size and overlap
claude-optimizer chunk data.json --max-tokens 50000 --overlap 500

# Save chunks to individual files in a directory
claude-optimizer chunk big_file.py -d ./chunks/

# Adjust system and output token reserves
claude-optimizer chunk file.py --system-reserve 5000 --output-reserve 8192

# JSON output with per-chunk metadata
claude-optimizer chunk file.py --json
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `file` | — | File to chunk (required) |
| `-m N` | auto | Max tokens per chunk |
| `--overlap N` | 200 | Overlap tokens between chunks |
| `--system-reserve N` | 2000 | Tokens reserved for system prompt |
| `--output-reserve N` | 4096 | Tokens reserved for model output |
| `-d DIR` | — | Save chunk files to directory |
| `--json` | — | Output metadata as JSON |

---

### 4. `analyze` — Project Directory Analysis

Scan an entire project to understand its total token footprint, identify which file types dominate, and get actionable optimization recommendations.

```bash
# Full analysis of a project
claude-optimizer analyze ./my-project/

# Show top 50 largest files
claude-optimizer analyze ./src/ --top 50

# JSON output for tooling integration
claude-optimizer analyze . --json
```

**Output includes:**

- Total tokens across all source files
- Context window fit check (200K standard / 1M extended)
- Token distribution by file type with visual bar chart
- Top N largest files with context-window percentage
- Actionable recommendations (caching, chunking, exclusions)

---

### 5. `context` — Smart Context Builder

Greedily select which files to include in a single prompt to maximize context utilization within a given token budget. Useful for feeding a project codebase to Claude.

```bash
# Pack all Python files that fit into 200K context
claude-optimizer context ./src/ -i "*.py" -o context.txt

# Exclude test files, prioritize smallest-first
claude-optimizer context . -x "test_*" "*_test.py" -s smallest-first

# Use recent-files strategy
claude-optimizer context ./src/ -s recent -o context.txt

# Custom token reserves
claude-optimizer context . --system-reserve 5000 --output-reserve 10000
```

**Strategies:**

| Strategy | Description |
|----------|-------------|
| `largest-first` | Include biggest files first (default) |
| `smallest-first` | Include most files possible |
| `recent` | Prioritize recently modified files |

**Options:**

| Flag | Description |
|------|-------------|
| `directory` | Project root (required) |
| `-o FILE` | Save combined context to file |
| `-i PATTERNS` | Include only files matching glob patterns |
| `-x PATTERNS` | Exclude files matching glob patterns |
| `-s STRATEGY` | Selection strategy (see above) |
| `--system-reserve N` | Tokens for system prompt (default: 2000) |
| `--output-reserve N` | Tokens for output (default: 8192) |

---

### 6. `diff` — Token Diff

Compare two files side-by-side to see exactly how many tokens and how much cost a change adds or removes. Useful for validating that a compression actually helped.

```bash
# Compare original vs compressed prompt
claude-optimizer diff original.txt compressed.txt

# JSON output
claude-optimizer diff v1_prompt.txt v2_prompt.txt --json
```

**Output includes:**

- Characters, tokens, and input cost for each file
- Delta in tokens (absolute and percentage)
- Projected cost difference over 100 API calls

---

### 7. `gitcost` — Git Cost Estimator

Estimate the Claude API cost of sending your current git diff (unstaged, staged, a specific commit, or a range) to Claude for code review, commit message generation, or debugging.

```bash
# Estimate cost of unstaged changes
claude-optimizer gitcost

# Staged changes only
claude-optimizer gitcost --staged

# Specific commit
claude-optimizer gitcost --commit abc1234

# Commit range
claude-optimizer gitcost --range main..feature-branch

# Run from a different directory
claude-optimizer gitcost -d /path/to/repo

# Save diff to file
claude-optimizer gitcost --staged -o staged.diff
```

**Output includes:**

- Files changed, lines added/removed
- Diff token count with context-window fit check
- Per-task cost breakdown (code review, commit message, explain changes, find bugs)

---

### 8. `prompt` — Prompt Templates

Generate compact, token-efficient system prompts for common coding workflows. Embed your code file directly and get a ready-to-use prompt with cost estimate.

```bash
# List all available templates
claude-optimizer prompt --list

# Generate a code-review prompt for a file
claude-optimizer prompt code-review -f app.py -p

# Save a debug prompt with custom variables
claude-optimizer prompt debug -f buggy.py --var error="IndexError at line 42" -o debug_prompt.txt

# Generate a test-generation prompt
claude-optimizer prompt test-gen -f service.py --var framework=pytest -p

# Migration prompt
claude-optimizer prompt migrate -f old.js --var source=JavaScript target=TypeScript -p
```

**Available templates:**

| Template | Est. Output | Description |
|----------|:-----------:|-------------|
| `code-review` | ~2K tok | Bug, security, performance review |
| `refactor` | ~4K tok | Targeted refactoring with preserved API |
| `debug` | ~1.5K tok | Root-cause analysis and minimal fix |
| `test-gen` | ~5K tok | Unit tests with edge cases |
| `document` | ~4K tok | Docstrings, types, usage examples |
| `explain` | ~2K tok | Code explanation for onboarding |
| `migrate` | ~5K tok | Cross-language/framework migration |
| `optimize` | ~3K tok | Performance optimization with impact notes |
| `api-design` | ~4K tok | REST API design as OpenAPI-style spec |
| `commit-msg` | ~300 tok | Conventional commit message from diff |

---

### 9. `session` — Session Tracker

Track cumulative token usage and cost across multiple API calls in a persistent local session. Supports budget tracking and export.

```bash
# Log a completed API call
claude-optimizer session log --input-tokens 15000 --output-tokens 2000 --label "auth-review"

# Log with a specific pricing mode
claude-optimizer session log --input-tokens 8000 --output-tokens 500 --mode batch --label "batch-job-1"

# View full session summary
claude-optimizer session show

# View session with budget tracking
claude-optimizer session show --budget 5.00

# Export session to JSON
claude-optimizer session export --export-file my_session.json

# Reset the session
claude-optimizer session reset
```

**Session data is stored at:** `~/.claude_optimizer_session.json`

---

## Tips for Reducing Claude Opus 4.6 Costs

1. **Use prompt caching** — cache reads cost $0.50/MTok vs $5.00/MTok (90% savings on repeated context)
2. **Batch API** — 50% discount for async/non-interactive workloads
3. **Stay under 200K input** — crossing 200K switches ALL tokens to long-context pricing ($10/MTok)
4. **Compress first** — even 15–20% savings compound significantly across thousands of API calls
5. **Route simple tasks** — use Haiku or Sonnet for simple tasks; reserve Opus for complex reasoning
6. **Use effort parameter** — `low` or `medium` effort for simple tasks reduces thinking tokens

---

## Project Structure

```
claude-token-optimizer/
├── optimizer.py                    # Standalone script (run directly)
├── claude_token_optimizer/
│   ├── __init__.py                 # Package exports
│   └── optimizer.py                # Package module (same as standalone)
├── setup.py                        # Package metadata
├── LICENSE
└── README.md
```

---

## License

MIT — see [LICENSE](LICENSE) for details.
