"""
memory/project_context.py — Per-project context system (.jarvis/ folder).

Auto-detects the current project's type and stack, stores project-specific
memory and session history in a ``.jarvis/`` folder within the project root.

Files managed:
    .jarvis/project_profile.json  — detected stack, languages, frameworks
    .jarvis/session_history.json  — per-session interaction log (last N sessions)
    .jarvis/known_issues.md       — user-maintained known issues/gotchas
    .jarvis/todo.md               — user-maintained project TODO list

Usage:
    from memory.project_context import ProjectContext

    ctx = ProjectContext("/path/to/my-project")
    print(ctx.profile)           # {"name": "my-project", "stack": [...], ...}
    ctx.log_session("Fixed the login bug with the user")
    print(ctx.greeting())        # "Welcome back to my-project (Python/FastAPI)..."
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from loguru import logger


# ---------------------------------------------------------------------------
# Stack detection heuristics
# ---------------------------------------------------------------------------

# Maps marker files/directories → (language, framework/tool)
_STACK_MARKERS: list[tuple[str, str, str]] = [
    # Python
    ("requirements.txt",   "Python",     "pip"),
    ("pyproject.toml",     "Python",     "pyproject"),
    ("setup.py",           "Python",     "setuptools"),
    ("Pipfile",            "Python",     "pipenv"),
    ("poetry.lock",        "Python",     "poetry"),
    ("manage.py",          "Python",     "Django"),
    (".flaskenv",          "Python",     "Flask"),
    ("app.py",             "Python",     "Flask"),
    # JavaScript / TypeScript
    ("package.json",       "JavaScript", "npm"),
    ("yarn.lock",          "JavaScript", "yarn"),
    ("pnpm-lock.yaml",    "JavaScript", "pnpm"),
    ("tsconfig.json",      "TypeScript", "tsc"),
    ("next.config.js",     "TypeScript", "Next.js"),
    ("next.config.mjs",    "TypeScript", "Next.js"),
    ("next.config.ts",     "TypeScript", "Next.js"),
    ("nuxt.config.ts",     "TypeScript", "Nuxt"),
    ("angular.json",       "TypeScript", "Angular"),
    ("vite.config.ts",     "TypeScript", "Vite"),
    ("vite.config.js",     "JavaScript", "Vite"),
    # Rust
    ("Cargo.toml",         "Rust",       "cargo"),
    # Go
    ("go.mod",             "Go",         "go modules"),
    # Java / Kotlin
    ("pom.xml",            "Java",       "Maven"),
    ("build.gradle",       "Java",       "Gradle"),
    ("build.gradle.kts",   "Kotlin",     "Gradle"),
    # C / C++
    ("CMakeLists.txt",     "C/C++",      "CMake"),
    ("Makefile",           "C/C++",      "make"),
    # .NET
    ("*.csproj",           "C#",         ".NET"),
    ("*.sln",              "C#",         ".NET"),
    # Docker / DevOps
    ("Dockerfile",         "Docker",     "Docker"),
    ("docker-compose.yml", "Docker",     "Docker Compose"),
    ("docker-compose.yaml","Docker",     "Docker Compose"),
    (".github/workflows",  "CI/CD",      "GitHub Actions"),
    (".gitlab-ci.yml",     "CI/CD",      "GitLab CI"),
    # Misc
    (".gitignore",         "Git",        "Git"),
    ("README.md",          "Docs",       "Markdown"),
]


def _detect_stack(project_root: Path) -> list[dict[str, str]]:
    """Scan the project root for known marker files and directories.

    Returns a list of ``{"language": ..., "tool": ...}`` dicts representing
    the detected technology stack, deduplicated.
    """
    seen: set[tuple[str, str]] = set()
    stack: list[dict[str, str]] = []

    for marker, language, tool in _STACK_MARKERS:
        # Handle glob patterns (e.g. "*.csproj")
        if "*" in marker:
            matches = list(project_root.glob(marker))
            if matches:
                key = (language, tool)
                if key not in seen:
                    seen.add(key)
                    stack.append({"language": language, "tool": tool})
        else:
            target = project_root / marker
            if target.exists():
                key = (language, tool)
                if key not in seen:
                    seen.add(key)
                    stack.append({"language": language, "tool": tool})

    return stack


def _detect_git_branch(project_root: Path) -> Optional[str]:
    """Read the current Git branch from .git/HEAD, if available."""
    head = project_root / ".git" / "HEAD"
    if not head.is_file():
        return None
    try:
        content = head.read_text(encoding="utf-8").strip()
        if content.startswith("ref: refs/heads/"):
            return content[len("ref: refs/heads/"):]
        return content[:12]  # detached HEAD — short hash
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Project profile data
# ---------------------------------------------------------------------------

@dataclass
class ProjectProfile:
    """Detected project metadata, persisted to ``.jarvis/project_profile.json``."""

    name: str = ""
    root: str = ""
    stack: list[dict[str, str]] = field(default_factory=list)
    git_branch: Optional[str] = None
    last_opened: Optional[str] = None
    session_count: int = 0

    def summary_line(self) -> str:
        """One-line summary of the project for the LLM greeting."""
        langs = sorted({s["language"] for s in self.stack if s["language"] not in ("Git", "Docs", "CI/CD", "Docker")})
        tools = sorted({s["tool"] for s in self.stack if s["language"] not in ("Git", "Docs", "CI/CD", "Docker")})
        parts = []
        if langs:
            parts.append("/".join(langs))
        if tools:
            parts.append(", ".join(tools))
        branch = f" ({self.git_branch})" if self.git_branch else ""
        return f"{self.name}{branch} — {' · '.join(parts)}" if parts else self.name


@dataclass
class SessionEntry:
    """A single session log entry."""
    timestamp: str = ""
    summary: str = ""
    messages_count: int = 0


# ---------------------------------------------------------------------------
# ProjectContext
# ---------------------------------------------------------------------------

JARVIS_DIR = ".jarvis"
PROFILE_FILE = "project_profile.json"
SESSIONS_FILE = "session_history.json"
KNOWN_ISSUES_FILE = "known_issues.md"
TODO_FILE = "todo.md"

MAX_SESSION_HISTORY = 20  # Keep last N session entries


class ProjectContext:
    """Manages the ``.jarvis/`` per-project context folder.

    Creates the folder and seed files on first use.  Loads existing
    context on subsequent opens.

    Attributes:
        root:      Absolute path to the project root.
        jarvis_dir: Path to the ``.jarvis/`` folder.
        profile:   Detected ProjectProfile.
        sessions:  Recent session history entries.
    """

    def __init__(self, project_root: str | Path) -> None:
        """Initialise project context from a root directory.

        Args:
            project_root: Path to the project's root folder.
        """
        self.root = Path(project_root).resolve()
        self.jarvis_dir = self.root / JARVIS_DIR
        self.profile = ProjectProfile()
        self.sessions: list[SessionEntry] = []

        self._ensure_dir()
        self._load_or_detect()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def greeting(self) -> str:
        """Generate a project-aware greeting string for the LLM system prompt.

        Returns:
            A multi-line greeting with project name, stack, branch,
            session count, and any known issues.
        """
        lines = [f"Project: {self.profile.summary_line()}"]

        if self.profile.session_count > 0:
            lines.append(f"Sessions: {self.profile.session_count}")

        if self.profile.last_opened:
            lines.append(f"Last opened: {self.profile.last_opened}")

        # Include last session summary if available
        if self.sessions:
            last = self.sessions[-1]
            lines.append(f"Last session: {last.summary}")

        # Include known issues snippet
        issues = self._read_known_issues()
        if issues:
            lines.append(f"Known issues:\n{issues}")

        return "\n".join(lines)

    def log_session(self, summary: str, messages_count: int = 0) -> None:
        """Append a session entry to the history and save.

        Args:
            summary:         One-line summary of what happened this session.
            messages_count:  Number of user messages this session.
        """
        entry = SessionEntry(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            summary=summary,
            messages_count=messages_count,
        )
        self.sessions.append(entry)

        # Trim to MAX_SESSION_HISTORY
        if len(self.sessions) > MAX_SESSION_HISTORY:
            self.sessions = self.sessions[-MAX_SESSION_HISTORY:]

        self.profile.session_count += 1
        self.profile.last_opened = datetime.now().strftime("%Y-%m-%d %H:%M")

        self._save_profile()
        self._save_sessions()

    def refresh_detection(self) -> None:
        """Re-detect the project stack (e.g. after user adds new dependencies)."""
        self.profile.stack = _detect_stack(self.root)
        self.profile.git_branch = _detect_git_branch(self.root)
        self._save_profile()
        logger.debug("Project stack re-detected: {}", self.profile.summary_line())

    # ------------------------------------------------------------------
    # Internal: file I/O
    # ------------------------------------------------------------------

    def _ensure_dir(self) -> None:
        """Create the .jarvis/ directory if it doesn't exist."""
        self.jarvis_dir.mkdir(parents=True, exist_ok=True)

        # Seed known_issues.md and todo.md if they don't exist
        issues_path = self.jarvis_dir / KNOWN_ISSUES_FILE
        if not issues_path.exists():
            issues_path.write_text(
                "# Known Issues\n\n"
                "> Add project-specific gotchas and known bugs here.\n"
                "> Dayzee will include these when providing project context.\n\n",
                encoding="utf-8",
            )

        todo_path = self.jarvis_dir / TODO_FILE
        if not todo_path.exists():
            todo_path.write_text(
                "# Project TODO\n\n"
                "> Track project tasks here. Dayzee can read and reference these.\n\n"
                "- [ ] (add your first task)\n",
                encoding="utf-8",
            )

    def _load_or_detect(self) -> None:
        """Load existing profile from disk, or detect fresh."""
        profile_path = self.jarvis_dir / PROFILE_FILE
        sessions_path = self.jarvis_dir / SESSIONS_FILE

        if profile_path.exists():
            try:
                data = json.loads(profile_path.read_text(encoding="utf-8"))
                self.profile = ProjectProfile(**data)
                logger.debug("Loaded project profile: {}", self.profile.name)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to load project profile, re-detecting: {}", exc)
                self._detect_fresh()
        else:
            self._detect_fresh()

        if sessions_path.exists():
            try:
                raw = json.loads(sessions_path.read_text(encoding="utf-8"))
                self.sessions = [SessionEntry(**s) for s in raw]
            except Exception as exc:  # noqa: BLE001
                logger.warning("Failed to load session history: {}", exc)
                self.sessions = []

        # Always refresh git branch (it changes often)
        self.profile.git_branch = _detect_git_branch(self.root)

    def _detect_fresh(self) -> None:
        """Run first-time stack detection and populate the profile."""
        self.profile = ProjectProfile(
            name=self.root.name,
            root=str(self.root),
            stack=_detect_stack(self.root),
            git_branch=_detect_git_branch(self.root),
            last_opened=datetime.now().strftime("%Y-%m-%d %H:%M"),
            session_count=0,
        )
        self._save_profile()
        logger.info("New project detected: {}", self.profile.summary_line())

    def _save_profile(self) -> None:
        """Write the profile to disk."""
        path = self.jarvis_dir / PROFILE_FILE
        path.write_text(
            json.dumps(asdict(self.profile), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _save_sessions(self) -> None:
        """Write session history to disk."""
        path = self.jarvis_dir / SESSIONS_FILE
        path.write_text(
            json.dumps([asdict(s) for s in self.sessions], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    def _read_known_issues(self) -> str:
        """Read the known_issues.md file and return non-comment content."""
        path = self.jarvis_dir / KNOWN_ISSUES_FILE
        if not path.is_file():
            return ""
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            # Keep only lines that look like actual issues (not the header/boilerplate)
            content = [
                ln for ln in lines
                if ln.strip()
                and not ln.startswith("#")
                and not ln.startswith(">")
            ]
            return "\n".join(content[:10])  # Cap at 10 lines
        except Exception:  # noqa: BLE001
            return ""
