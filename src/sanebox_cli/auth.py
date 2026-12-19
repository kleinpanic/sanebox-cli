"""
SaneBox Authentication Manager.

Supports two auth methods:
1. OAuth flow (official API - requires client_id)
2. Web signin (email + password → extracts session cookie automatically)

Allowed accounts are loaded from config, never hardcoded.
"""

import json
import os
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import requests
from rich.console import Console
from rich.prompt import Prompt

console = Console()

# SaneBox endpoints
SANEBOX_BASE = "https://www.sanebox.com"
SANEBOX_LOGIN_PAGE = f"{SANEBOX_BASE}/login"  # GET: fetch CSRF + form
SANEBOX_LOGIN_POST = f"{SANEBOX_BASE}/sessions"  # POST: submit credentials
SANEBOX_OAUTH_AUTHORIZE = f"{SANEBOX_BASE}/api/oauth/authorize"
SANEBOX_OAUTH_TOKEN = f"{SANEBOX_BASE}/api/oauth/token"

# Config paths
CONFIG_DIR = Path.home() / ".config" / "sanebox-cli"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"
CONFIG_FILE = CONFIG_DIR / "config.json"


def _load_allowed_accounts() -> list[str]:
    """
    Load the allowed account list from config or env — never hardcoded.

    Priority:
      1. SANEBOX_ALLOWED_ACCOUNTS env var (comma-separated)
      2. ~/.config/sanebox-cli/config.json  { "allowed_accounts": [...] }
      3. Empty list (no restriction — all authenticated accounts allowed)
    """
    env_val = os.environ.get("SANEBOX_ALLOWED_ACCOUNTS", "").strip()
    if env_val:
        return [a.strip() for a in env_val.split(",") if a.strip()]

    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text())
            accts = data.get("allowed_accounts", [])
            if isinstance(accts, list):
                return accts
        except (json.JSONDecodeError, TypeError):
            pass

    return []  # no restriction


def get_allowed_accounts() -> list[str]:
    """Public accessor — re-evaluated each call so env changes take effect."""
    return _load_allowed_accounts()


@dataclass
class SaneBoxCredentials:
    """Stored credentials for SaneBox."""

    auth_method: str  # "oauth" | "session" | "signin"
    access_token: str | None = None
    session_cookie: str | None = None
    active_account: str | None = None
    accounts: list[str] = field(default_factory=list)
    created_at: str | None = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now().isoformat()


class AuthManager:
    """Manage SaneBox authentication."""

    def __init__(self):
        self.credentials: SaneBoxCredentials | None = None
        self._load_credentials()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _load_credentials(self) -> None:
        if CREDENTIALS_FILE.exists():
            try:
                data = json.loads(CREDENTIALS_FILE.read_text())
                self.credentials = SaneBoxCredentials(**data)
            except (json.JSONDecodeError, TypeError):
                self.credentials = None

    def _save_credentials(self) -> None:
        # The file holds a bearer token or session cookie: create it 0600 from
        # the start (no world-readable window) and keep its directory private.
        CREDENTIALS_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(CREDENTIALS_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(fd, 0o600)  # tighten a pre-existing file too
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps(self.credentials.__dict__, indent=2))

    # ------------------------------------------------------------------
    # Status helpers
    # ------------------------------------------------------------------

    def is_authenticated(self) -> bool:
        if not self.credentials:
            return False
        return bool(self.credentials.access_token or self.credentials.session_cookie)

    def get_auth_headers(self) -> dict:
        if not self.credentials:
            raise ValueError("Not authenticated. Run 'sanebox auth login'")
        if self.credentials.auth_method == "oauth":
            return {
                "Authorization": f"Bearer {self.credentials.access_token}",
                "Content-Type": "application/json",
            }
        # session / signin
        return {
            "Cookie": self.credentials.session_cookie,
            "Content-Type": "application/json",
        }

    # ------------------------------------------------------------------
    # Sign-in via web (email + password → session cookie)
    # ------------------------------------------------------------------

    def login_signin(self, email: str, password: str) -> bool:
        """
        Authenticate by POSTing credentials to SaneBox /sessions endpoint,
        then extracting the session cookie from the response.

        SaneBox uses Rails: GET /login for CSRF token, POST /sessions with
        fields: email, password, authenticity_token, utf8.
        """
        console.print("[cyan]Signing in to SaneBox...[/cyan]")

        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/122.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Referer": SANEBOX_LOGIN_PAGE,
                "Origin": SANEBOX_BASE,
            }
        )

        # Step 1: GET /login — pick up Rails CSRF token (authenticity_token)
        try:
            get_resp = session.get(SANEBOX_LOGIN_PAGE, timeout=15)
            get_resp.raise_for_status()
        except requests.RequestException as exc:
            console.print(f"[red]Failed to reach SaneBox login page: {exc}[/red]")
            return False

        csrf_token = None
        try:
            from html.parser import HTMLParser

            class _CSRFParser(HTMLParser):
                token = None

                def handle_starttag(self, tag, attrs):
                    attrs_dict = dict(attrs)
                    if tag == "input" and attrs_dict.get("name") == "authenticity_token":
                        self.token = attrs_dict.get("value")
                    elif tag == "meta" and attrs_dict.get("name") == "csrf-token":
                        self.token = attrs_dict.get("content")

            parser = _CSRFParser()
            parser.feed(get_resp.text)
            csrf_token = parser.token
        except Exception:
            pass

        if not csrf_token:
            console.print("[yellow]Warning: no CSRF token found — login may fail[/yellow]")

        # Step 2: POST to /sessions with email + password + CSRF
        payload: dict = {
            "email": email,
            "password": password,
            "utf8": "✓",
        }
        if csrf_token:
            payload["authenticity_token"] = csrf_token

        try:
            post_resp = session.post(
                SANEBOX_LOGIN_POST,
                data=payload,
                allow_redirects=True,
                timeout=15,
            )
        except requests.RequestException as exc:
            console.print(f"[red]Login request failed: {exc}[/red]")
            return False

        # Step 3: Detect bad credentials — Rails redirects back to /login on failure
        final_url = post_resp.url
        body_lower = post_resp.text.lower()
        if "/login" in final_url or (
            "invalid" in body_lower or "incorrect" in body_lower or "didn't recognize" in body_lower
        ):
            console.print("[red]Invalid email or password.[/red]")
            return False

        # Step 4: Extract session cookie
        cookie_names = ["_sanebox_session", "_session", "session", "remember_user_token"]
        session_cookie_str = None

        for name in cookie_names:
            val = session.cookies.get(name)
            if val:
                session_cookie_str = f"{name}={val}"
                break

        # Fallback: grab all cookies as a single header string
        if not session_cookie_str and session.cookies:
            session_cookie_str = "; ".join(f"{c.name}={c.value}" for c in session.cookies)

        if not session_cookie_str:
            console.print(
                "[red]Login may have failed — no session cookie returned.[/red]\n"
                "[dim]Check your email/password, or use "
                "'sanebox auth login --session' to paste a cookie manually.[/dim]"
            )
            return False

        self.credentials = SaneBoxCredentials(
            auth_method="signin",
            session_cookie=session_cookie_str,
            active_account=email,
            accounts=[email],
        )
        self._save_credentials()
        console.print(f"[green]✓ Signed in as {email}[/green]")
        return True

    def login_session(self, session_cookie: str) -> bool:
        """Login using session cookie extracted from browser."""
        console.print("[cyan]Validating session cookie...[/cyan]")
        try:
            response = requests.get(
                f"{SANEBOX_BASE}/dashboard",
                headers={"Cookie": session_cookie},
                allow_redirects=False,
                timeout=10,
            )
            if response.status_code in [200, 302]:
                self.credentials = SaneBoxCredentials(
                    auth_method="session",
                    session_cookie=session_cookie,
                    accounts=[],
                )
                self._save_credentials()
                console.print("[green]✓ Session login successful![/green]")
                return True
            else:
                console.print(f"[red]Invalid session: status {response.status_code}[/red]")
                return False
        except Exception as exc:
            console.print(f"[red]Session validation failed: {exc}[/red]")
            return False

    # ------------------------------------------------------------------
    # OAuth
    # ------------------------------------------------------------------

    def login_oauth(self, client_id: str, client_secret: str = "") -> bool:
        """Login using OAuth flow (requires client_id from SaneBox support)."""
        console.print("[cyan]Starting OAuth flow...[/cyan]")

        auth_url = (
            f"{SANEBOX_OAUTH_AUTHORIZE}"
            f"?client_id={client_id}"
            f"&response_type=code"
            f"&redirect_uri=urn:ietf:wg:oauth:2.0:oob"
        )

        console.print("\n[bold]Opening browser for authorization...[/bold]")
        console.print(f"[dim]{auth_url}[/dim]\n")
        webbrowser.open(auth_url)

        auth_code = Prompt.ask("Paste the authorization code from the browser")
        if not auth_code:
            console.print("[red]No code provided[/red]")
            return False

        try:
            response = requests.post(
                SANEBOX_OAUTH_TOKEN,
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "code": auth_code,
                    "grant_type": "authorization_code",
                    "redirect_uri": "urn:ietf:wg:oauth:2.0:oob",
                },
                timeout=15,
            )
            if response.status_code == 200:
                token_data = response.json()
                self.credentials = SaneBoxCredentials(
                    auth_method="oauth",
                    access_token=token_data.get("access_token"),
                    accounts=token_data.get("accounts", []),
                )
                self._save_credentials()
                console.print("[green]✓ OAuth login successful![/green]")
                return True
            else:
                console.print(f"[red]OAuth error: {response.text}[/red]")
                return False
        except Exception as exc:
            console.print(f"[red]OAuth failed: {exc}[/red]")
            return False

    # ------------------------------------------------------------------
    # Account management
    # ------------------------------------------------------------------

    def set_active_account(self, email: str) -> None:
        """Set the active email account."""
        if not self.credentials:
            raise ValueError("Not authenticated")

        allowed = get_allowed_accounts()
        if allowed and email not in allowed:
            raise ValueError(
                f"Account '{email}' is not in your allowed accounts list.\n"
                f"Add it via: SANEBOX_ALLOWED_ACCOUNTS env var or "
                f"~/.config/sanebox-cli/config.json"
            )

        self.credentials.active_account = email
        self._save_credentials()
        console.print(f"[green]Active account set to: {email}[/green]")

    def logout(self) -> None:
        """Clear stored credentials."""
        self.credentials = None
        if CREDENTIALS_FILE.exists():
            CREDENTIALS_FILE.unlink()
        console.print("[green]Logged out successfully[/green]")

    def status(self) -> dict:
        """Get authentication status."""
        if not self.credentials:
            return {"authenticated": False, "message": "Not logged in. Run 'sanebox auth login'"}
        return {
            "authenticated": True,
            "auth_method": self.credentials.auth_method,
            "active_account": self.credentials.active_account,
            "accounts": self.credentials.accounts,
            "created_at": self.credentials.created_at,
        }
