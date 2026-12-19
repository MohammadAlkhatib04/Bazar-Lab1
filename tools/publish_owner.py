"""Publish only after verifying both commit identity and authenticated GitHub user.

The token stays in memory, is never written to a file or command line, and is
used for BOTH /user verification and Git HTTP authentication. A Chrome login
alone is not accepted as proof of the Git credential's identity.
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "MohammadAlkhatib04"
EMAIL = "213587026+MosabDawood@users.noreply.github.com"
REPO = "MohammadAlkhatib04/Bazar-Lab1"
BRANCHES = {"feature/lab2-backend-replication": "origin/main",
            "integration/lab2-validation": "origin/feature/lab2-frontend-cache"}


def find_git():
    choices = [shutil.which("git"), r"C:\Program Files\Git\cmd\git.exe",
               r"C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1216-1161-0_26.1216.1161.0_x64__3k8sg7r9htsxt\dependencies\native\git\cmd\git.exe"]
    # Normal PowerShell does not inherit Codex's bundled Git PATH.
    # Discover updated installed runtimes instead of relying on one version.
    windows_apps = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps"
    try:
        runtimes = sorted(windows_apps.glob("OpenAI.CodexPrimaryRuntime.*"), reverse=True)
        choices.extend(runtime / "dependencies/native/git/cmd/git.exe" for runtime in runtimes)
    except OSError:
        pass
    return next((str(path) for path in choices if path and Path(path).is_file()), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default=find_git())
    parser.add_argument("--include-integration", action="store_true",
                        help="Also publish the reviewed integration branch after the backend branch")
    args = parser.parse_args()
    if not args.git:
        parser.error("Git not found; pass --git with the Git executable path")
    env = os.environ.copy()
    # Git treats the presence of GIT_CURL_VERBOSE as enabling verbosity, even
    # when its text is "0". Remove trace variables instead of assigning zero.
    for name in ("GIT_TRACE", "GIT_TRACE_CURL", "GIT_CURL_VERBOSE", "GCM_TRACE", "GCM_TRACE_SECRETS"):
        env.pop(name, None)
    log_path = ROOT / "tmp" / "owner-push.txt"
    log_path.parent.mkdir(exist_ok=True)
    with log_path.open("w", encoding="utf-8") as log:
        def emit(message):
            print(message, flush=True)
            log.write(message + "\n")
            log.flush()

        def git(*arguments, check=True):
            result = subprocess.run([args.git, *arguments], cwd=ROOT, env=env,
                                    capture_output=True, encoding="utf-8", errors="replace")
            if result.stdout or result.stderr:
                emit(result.stdout + result.stderr)
            if check and result.returncode:
                raise RuntimeError("Git command failed: " + " ".join(arguments))
            return result

        def github(path, token):
            req = Request("https://api.github.com" + path,
                          headers={"Authorization": "Bearer " + token,
                                   "Accept": "application/vnd.github+json",
                                   "User-Agent": "Bazar-Lab2-Identity-Check"})
            with urlopen(req, timeout=30) as response:
                return json.load(response)

        try:
            branch = git("branch", "--show-current").stdout.strip()
            if branch not in BRANCHES:
                raise RuntimeError("Not an authorized Mosab feature/integration branch")
            if git("status", "--porcelain").stdout.strip():
                raise RuntimeError("Uncommitted changes: review them before publication")
            if git("remote", "get-url", "origin").stdout.strip() != "https://github.com/" + REPO + ".git":
                raise RuntimeError("Unexpected remote; no credentials transmitted")
            # Extra HTTP Authorization headers can override credential helpers.
            # Inspect privately; never print a potentially secret config value.
            configured = subprocess.run([args.git, "config", "--get-regexp", r"^http\..*extraheader$"],
                                        cwd=ROOT, env=env, capture_output=True, encoding="utf-8", errors="replace")
            if configured.stdout.strip():
                raise RuntimeError("Existing HTTP extraHeader configuration could override identity; stopped before login/push")
            emit("Authenticate as MohammadAlkhatib04 if Git Credential Manager opens. No push occurs before identity verification.")
            # Do not print this command's output: it contains the credential.
            credential = subprocess.run([args.git, "-c", "credential.username=" + LOGIN, "credential", "fill"],
                                        cwd=ROOT, env=env, input="protocol=https\nhost=github.com\nusername=" + LOGIN + "\n\n",
                                        capture_output=True, encoding="utf-8", errors="replace")
            fields = dict(line.split("=", 1) for line in credential.stdout.splitlines() if "=" in line)
            token = fields.get("password")
            if credential.returncode or not token:
                raise RuntimeError("No usable owner credential. Complete Git sign-in as MohammadAlkhatib04 and rerun.")
            user = github("/user", token)
            if user.get("login", "").casefold() != LOGIN.casefold():
                raise RuntimeError("Git authenticated as " + str(user.get("login")) + "; expected MohammadAlkhatib04. NOTHING PUSHED.")
            repository = github("/repos/" + REPO, token)
            if repository.get("full_name", "").casefold() != REPO.casefold() or not repository.get("permissions", {}).get("push"):
                raise RuntimeError("Mosab has no write access; accept the collaborator invitation first")
            emit("Verified GitHub account: MohammadAlkhatib04; repository write access confirmed.")
            # Use exactly the verified credential for all subsequent Git requests,
            # overriding credential helpers. Environment values never enter logs.
            env.update(GIT_CONFIG_COUNT="3", GIT_CONFIG_KEY_0="http.https://github.com/.extraheader", GIT_CONFIG_VALUE_0="",
                       GIT_CONFIG_KEY_1="http.https://github.com/.extraheader",
                       GIT_CONFIG_VALUE_1="Authorization: Basic " + base64.b64encode((LOGIN + ":" + token).encode()).decode(),
                       GIT_CONFIG_KEY_2="credential.helper", GIT_CONFIG_VALUE_2="",
                       GIT_TERMINAL_PROMPT="0")
            git("fetch", "origin")
            branches = [branch]
            if args.include_integration and branch != "integration/lab2-validation":
                branches.append("integration/lab2-validation")
            for publishing in branches:
                base = BRANCHES[publishing]
                git("merge-base", "--is-ancestor", base, publishing)
                identity = git("log", "--format=%H%x09%an%x09%ae%x09%cn%x09%ce", base + ".." + publishing).stdout
                for line in identity.splitlines():
                    _, author, email, committer, committer_email = line.split("\t")
                    if (author, email, committer, committer_email) not in [("MosabDawood", EMAIL, "MosabDawood", EMAIL), (LOGIN, "MohammadAlkhatib04@users.noreply.github.com", LOGIN, "MohammadAlkhatib04@users.noreply.github.com")]:
                        raise RuntimeError("Unexpected author/committer in " + publishing + "; stopped")
                remote = "refs/remotes/origin/" + publishing
                exists = git("show-ref", "--verify", "--quiet", remote, check=False).returncode == 0
                start = "origin/" + publishing if exists else base
                git("merge-base", "--is-ancestor", start, publishing)
                commits = git("rev-list", "--reverse", start + ".." + publishing).stdout.split()
                for index, commit in enumerate(commits, 1):
                    emit(f"Publishing {publishing}: commit {index}/{len(commits)} as MohammadAlkhatib04")
                    git("push", "origin", commit + ":refs/heads/" + publishing)
                git("branch", "--set-upstream-to=origin/" + publishing, publishing)
                local = git("rev-parse", publishing).stdout.strip()
                actual = git("ls-remote", "--heads", "origin", "refs/heads/" + publishing).stdout.split()
                if not actual or actual[0] != local:
                    raise RuntimeError("Final remote hash did not match")
                emit("SUCCESS: verified " + publishing + " at " + local + "; pushed using MohammadAlkhatib04's verified credential")
        except (RuntimeError, OSError, URLError, HTTPError, ValueError) as error:
            # Exception strings never include a credential/header in this code.
            emit("STOPPED: " + str(error))
            raise SystemExit(1)


if __name__ == "__main__":
    main()
