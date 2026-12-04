"""Publie les données de la page (JSON + PDF) sur GitHub ; Vercel redéploie ensuite tout seul.

Ne committe QUE web/data/. La clé GITHUB_TOKEN (limitée à ce dépôt) est lue dans .env et
transmise à git par une variable d'environnement : elle n'est jamais écrite sur le disque
ni dans l'URL du dépôt.

Usage : .venv/bin/python -m hackathon_finder.publish [--no-push]
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from .config import PROJECT_ROOT, load_settings
from .export import export_path
from .report import report_path

WEB_DATA = PROJECT_ROOT / "web" / "data"
FILES = ["web/data/hackathons.json", "web/data/rapport-hackathons.pdf"]


class PublishError(Exception):
    pass


def git(*args: str, env: dict | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True,
                            env=env, timeout=120)
    if result.returncode != 0:
        # La sortie de git ne contient pas la clé : elle passe par GIT_ASKPASS.
        raise PublishError(f"git {args[0]} : {result.stderr.strip()[:300]}")
    return result.stdout


def copy_data(settings) -> None:
    WEB_DATA.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(export_path(settings), WEB_DATA / "hackathons.json")
    pdf = report_path(settings)
    if pdf.exists():
        shutil.copyfile(pdf, WEB_DATA / "rapport-hackathons.pdf")


def https_remote() -> str:
    """Adresse HTTPS du dépôt, même si « origin » est en SSH (git@github.com:compte/depot.git)."""
    origin = git("remote", "get-url", "origin").strip()
    if origin.startswith("git@github.com:"):
        origin = "https://github.com/" + origin.split(":", 1)[1]
    if not origin.startswith("https://github.com/"):
        raise PublishError("le dépôt « origin » n'est pas sur GitHub")
    return origin


def push(token: str) -> None:
    """git push en HTTPS (sans dépendre d'une clé SSH), la clé fournie par GIT_ASKPASS."""
    with tempfile.TemporaryDirectory() as tmp:
        askpass = Path(tmp) / "askpass.sh"
        askpass.write_text('#!/bin/sh\ncase "$1" in Username*) echo x-access-token ;; '
                           '*) echo "$EPICKATHONS_TOKEN" ;; esac\n')
        askpass.chmod(0o700)
        env = {**os.environ, "GIT_ASKPASS": str(askpass), "EPICKATHONS_TOKEN": token,
               "GIT_TERMINAL_PROMPT": "0"}
        git("push", https_remote(), "HEAD:main", env=env)
    # Le push passe par l'adresse HTTPS : on aligne la référence locale d'origin/main.
    git("update-ref", "refs/remotes/origin/main", "HEAD")


def publish(settings, do_push: bool = True) -> str:
    copy_data(settings)
    git("add", "--", *FILES)
    if not git("diff", "--cached", "--name-only", "--", *FILES).strip():
        return "rien de nouveau à publier"
    git("commit", "-m", f"chore(data): update hackathons list {date.today():%Y-%m-%d}", "--", *FILES)
    if not do_push:
        return "commit fait, pas de push"
    token = os.getenv("GITHUB_TOKEN", "")
    if not token:
        raise PublishError("GITHUB_TOKEN manquant dans .env")
    push(token)
    return "publié sur GitHub"


def main() -> int:
    parser = argparse.ArgumentParser(description="Publier les données de la page")
    parser.add_argument("--no-push", action="store_true")
    args = parser.parse_args()
    try:
        print(publish(load_settings(), not args.no_push))
    except PublishError as exc:
        print(f"ERREUR {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
