"""Publish the feature branch one existing commit at a time; never force-push."""
import argparse
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRANCH = "feature/lab2-frontend-cache"
REMOTE = "https://github.com/MohammadAlkhatib04/Bazar-Lab1.git"


def find_git():
    candidates = [shutil.which("git"), r"C:\Program Files\Git\cmd\git.exe",
                  r"C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1210-742-0_26.1210.742.0_x64__3k8sg7r9htsxt\dependencies\native\git\cmd\git.exe"]
    # Also handle subsequent Codex runtime updates when directory listing is allowed.
    try:
        candidates += [str(p) for p in (Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "WindowsApps").glob("OpenAI.CodexPrimaryRuntime.*/dependencies/native/git/cmd/git.exe")]
    except OSError:
        pass
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--git", default=find_git())
    args = parser.parse_args()
    if not args.git:
        parser.error("Git not found; install Git for Windows or pass --git PATH")
    output = ROOT / "tmp" / "lab2-push.txt"
    output.parent.mkdir(exist_ok=True)
    with output.open("w", encoding="utf-8") as log:
        def run(*arguments, check=True):
            result = subprocess.run([args.git, *arguments], cwd=ROOT,
                                    capture_output=True, text=True, encoding="utf-8", errors="replace")
            text = result.stdout + result.stderr
            print(text, end="", flush=True)
            log.write(text)
            log.flush()
            if check and result.returncode:
                raise RuntimeError("Git command failed: " + " ".join(arguments))
            return result

        try:
            if run("branch", "--show-current").stdout.strip() != BRANCH:
                raise RuntimeError("Switch to " + BRANCH + " before publishing")
            if run("status", "--porcelain").stdout.strip():
                raise RuntimeError("Working tree has uncommitted changes; review them first")
            if run("remote", "get-url", "origin").stdout.strip() != REMOTE:
                raise RuntimeError("Unexpected origin: stopped without changing remotes")
            print("Complete GitHub authentication in your normal browser if prompted.", flush=True)
            run("fetch", "origin")
            run("merge-base", "--is-ancestor", "origin/main", "HEAD")
            ref = "refs/remotes/origin/" + BRANCH
            exists = run("show-ref", "--verify", "--quiet", ref, check=False).returncode == 0
            base = "origin/" + BRANCH if exists else "origin/main"
            run("merge-base", "--is-ancestor", base, "HEAD")
            commits = run("rev-list", "--reverse", base + "..HEAD").stdout.split()
            for i, commit in enumerate(commits, 1):
                print(f"Publishing commit {i}/{len(commits)}: {commit}", flush=True)
                run("push", "origin", commit + ":refs/heads/" + BRANCH)
            run("branch", "--set-upstream-to=origin/" + BRANCH, BRANCH)
            head = run("rev-parse", "HEAD").stdout.strip()
            remote = run("ls-remote", "--heads", "origin", "refs/heads/" + BRANCH).stdout.split()
            if not remote or remote[0] != head:
                raise RuntimeError("Remote HEAD verification failed")
            print("SUCCESS: verified remote branch at " + head, flush=True)
            print("https://github.com/MohammadAlkhatib04/Bazar-Lab1/tree/" + BRANCH)
        except RuntimeError as error:
            print("STOPPED: " + str(error), flush=True)
            print("Output saved to " + str(output))
            raise SystemExit(1)


if __name__ == "__main__":
    main()
