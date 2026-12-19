# SaneBox CLI

[![CI](https://github.com/kleinpanic/sanebox-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/kleinpanic/sanebox-cli/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Command-line interface for SaneBox email management. Train senders, manage blacklist, view digests.

> **Status: alpha.** Sign-in works against the SaneBox website, but SaneBox has no
> published API, so the endpoints behind `train`, `blacklist`, `folders`, `digest`,
> `stats` and `accounts list` (`https://www.sanebox.com/api/...`) are placeholders
> in `src/sanebox_cli/api.py` until official endpoints are known. Expect those
> commands to fail against the real service for now.

## Requirements

- Python 3.11 or newer
- A SaneBox account

## Installation

Not on PyPI yet (the CI publishes `v*` tags there once a release is cut); install from GitHub:

```bash
pip install git+https://github.com/kleinpanic/sanebox-cli.git
```

or from a clone:

```bash
git clone https://github.com/kleinpanic/sanebox-cli.git
cd sanebox-cli
pip install .
```

This installs the `sanebox` command.

## Quick Start

```bash
# Login (interactive: signin, session or oauth)
sanebox auth login

# Set active account (if you have multiple)
sanebox accounts use you@example.com

# Train a sender
sanebox train newsletter@spam.com --to SaneLater
sanebox train spam@evil.com --to SaneBlackHole

# View folders
sanebox folders
sanebox folders SaneLater --limit 10

# Blacklist management
sanebox blacklist add spam@example.com
sanebox blacklist list

# View digest and stats
sanebox digest
sanebox stats
```

## Authentication

`sanebox auth login` with no flags asks which method to use (default: signin).

### Option 1: Sign in with email + password (default)

```bash
sanebox auth login -e you@example.com
```

Fetches the CSRF token from `https://www.sanebox.com/login`, posts your
credentials to `/sessions`, and stores the session cookie SaneBox returns. The
password is prompted with hidden input; `-p/--password` exists but puts the
password in your shell history, so prefer the prompt.

### Option 2: Session cookie from your browser

```bash
sanebox auth login --session
```

1. Open https://www.sanebox.com in your browser and log in
2. Open DevTools (F12) → Application → Cookies → `www.sanebox.com`
3. Copy the cookie as `name=value` (e.g. `_sanebox_session=...`); it is sent as-is in the `Cookie` header
4. Paste when prompted

The cookie is checked by requesting `/dashboard` before it is saved.

### Option 3: OAuth

```bash
sanebox auth login --oauth --client-id YOUR_CLIENT_ID
```

Requires a `client_id` (and optionally a client secret) from SaneBox support.
Opens the authorize page in your browser; paste the code it gives you.

### Where credentials live

Credentials are saved to `~/.config/sanebox-cli/credentials.json`, created with
mode `0600` inside a `0700` directory. `sanebox auth logout` deletes the file.

### Restricting accounts

Optionally limit which accounts the CLI may act on, either with an environment
variable:

```bash
export SANEBOX_ALLOWED_ACCOUNTS="you@example.com,other@example.com"
```

or in `~/.config/sanebox-cli/config.json`:

```json
{ "allowed_accounts": ["you@example.com", "other@example.com"] }
```

The environment variable wins. With neither set, any authenticated account is
allowed. `accounts use` refuses accounts outside the list, and API calls are
blocked if the active account is not on it.

## Commands

### Auth
- `sanebox auth login [-e EMAIL] [--session] [--oauth --client-id ID]` - Login to SaneBox
- `sanebox auth status` - Check authentication status
- `sanebox auth logout` - Logout (deletes stored credentials)

### Accounts
- `sanebox accounts list` - List connected accounts (filtered by the allowlist)
- `sanebox accounts use <email>` - Set active account

### Training
- `sanebox train <email> --to <folder>` - Train sender to folder (warns on a non-standard folder name)
- `sanebox untrain <email>` - Remove training

### Folders
- `sanebox folders` - List all SaneBox folders with total/unread counts
- `sanebox folders <name> [--limit N]` - Show emails in a folder (default limit 20)

### Blacklist
- `sanebox blacklist add <email>` - Add to blacklist (trains to `SaneBlackHole`)
- `sanebox blacklist remove <email>` - Remove from blacklist (removes training)
- `sanebox blacklist list` - List blacklisted emails

### Info
- `sanebox digest` - Today's filtered email digest
- `sanebox stats` - Usage statistics

## SaneBox Folders

| Folder | Purpose |
|--------|---------|
| `SaneLater` | Non-urgent emails |
| `SaneNews` | Newsletters |
| `SaneBlackHole` | Auto-delete after 7 days |
| `SaneNoReplies` | Sent items awaiting reply |
| `SaneCC` | CC'd emails |
| `SaneBulk` | Bulk mail |
| `SaneNotSpam` | Rescued from spam |

## Development

```bash
git clone https://github.com/kleinpanic/sanebox-cli.git
cd sanebox-cli
pip install -e ".[dev]"

ruff check src/ tests/
black --check src/ tests/
pytest tests/ -v
```

Tests are offline: HTTP calls are mocked and the config directory is redirected
to a temp dir, so they never touch your real credentials or the SaneBox service.
CI runs the same checks on Python 3.11–3.15.

## License

MIT, as declared in `pyproject.toml`.
