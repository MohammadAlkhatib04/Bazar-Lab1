"""Do not publish as the wrong GitHub account, even if Chrome shows Mosab."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import publish_mosab


class IdentityGuardTests(unittest.TestCase):
    def simulate(self, login, wrong_author=False):
        calls = []

        def git(command, **kwargs):
            calls.append(command)
            self.assertNotIn("GIT_CURL_VERBOSE", kwargs["env"])
            output = ""
            if "credential" in command and "fill" in command:
                output = "username=fixture\npassword=fixture-token-never-log\n"
            elif "--show-current" in command:
                output = "feature/lab2-backend-replication\n"
            elif "get-url" in command:
                output = "https://github.com/" + publish_mosab.REPO + ".git\n"
            elif "log" in command:
                output = "abc\tOther\tother@example.invalid\tOther\tother@example.invalid\n" if wrong_author else ""
            return SimpleNamespace(returncode=0, stdout=output, stderr="")

        def response(data):
            return io.BytesIO(json.dumps(data).encode())

        replies = [response({"login": login, "id": 213587026 if login == "MosabDawood" else 1}),
                   response({"full_name": publish_mosab.REPO, "permissions": {"push": True}})]
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(publish_mosab, "ROOT", Path(temp)), patch.object(publish_mosab, "find_git", return_value="git"), patch("sys.argv", ["publish"]), patch.object(publish_mosab.subprocess, "run", side_effect=git), patch.object(publish_mosab, "urlopen", side_effect=replies), redirect_stdout(output):
                with self.assertRaises(SystemExit):
                    publish_mosab.main()
            logged = (Path(temp) / "tmp" / "mosab-push.txt").read_text()
            self.assertNotIn("fixture-token-never-log", logged + output.getvalue())
        self.assertFalse(any("push" in command for command in calls))
        return output.getvalue()

    def test_wrong_authenticated_account_stops_before_any_push(self):
        output = self.simulate("MohammadAlkhatib04")
        self.assertIn("NOTHING PUSHED", output)

    def test_wrong_commit_author_stops_even_with_mosab_credentials(self):
        output = self.simulate("MosabDawood", wrong_author=True)
        self.assertIn("Unexpected author/committer", output)


if __name__ == "__main__":
    unittest.main()
