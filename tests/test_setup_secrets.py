import os
import shutil
import tempfile
import unittest
from unittest.mock import patch
import sys

# The module lives in src/ (pythonpath = ["src"] in pyproject.toml), so it
# imports as `setup_secrets`, not `scripts.setup_secrets`.
import setup_secrets as script


class TestSetupSecrets(unittest.TestCase):

    @patch('setup_secrets.subprocess.run')
    @patch('setup_secrets.generate_password')
    def test_alphanumeric(self, mock_gen, mock_run):
        mock_gen.return_value = "test_pass_123"

        with patch('sys.argv', ['setup_secrets.py', '--name', 'key1', '--keys', 'key1', '--length', '10', '--type', 'alphanumeric']):
            script.main()

            mock_gen.assert_called_with(10, "alphanumeric")
            mock_run.assert_called_once()
            cmd = mock_run.call_args[0][0]
            self.assertEqual(cmd[0], "kubectl")
            # 'kubectl create secret generic key1 --namespace default --from-literal key1=value'
            self.assertTrue(any("key1" in arg for arg in cmd))
            self.assertTrue(any("test_pass_123" in arg for arg in cmd))

    @patch('setup_secrets.subprocess.run')
    @patch('setup_secrets.generate_password')
    def test_complex(self, mock_gen, mock_run):
        mock_gen.return_value = "complex!@#123"

        with patch('sys.argv', ['setup_secrets.py', '--name', 'key2', '--keys', 'key2', '--length', '20', '--type', 'complex']):
            script.main()

            mock_gen.assert_called_with(20, "complex")
            mock_run.assert_called_once()
            cmd = mock_run.call_args[0][0]
            self.assertEqual(cmd[0], "kubectl")
            self.assertTrue(any("key2" in arg for arg in cmd))
            self.assertTrue(any("complex!@#123" in arg for arg in cmd))

    def test_invalid_type(self):
        with patch('sys.argv', ['setup_secrets.py', '--name', 'key', '--keys', 'key', '--length', '10', '--type', 'wrong']):
            with self.assertRaises(SystemExit):
                script.main()

    @patch('setup_secrets.subprocess.run')
    def test_cli_missing(self, mock_run):
        mock_run.side_effect = FileNotFoundError

        with patch('sys.argv', ['setup_secrets.py', '--name', 'key', '--keys', 'key', '--length', '10', '--type', 'alphanumeric']):
            with self.assertRaises(SystemExit):
                script.main()

    @patch('setup_secrets.generate_password')
    @patch('setup_secrets.write_password_file')
    def test_write_file_bare_value(self, mock_write, mock_gen):
        # --write-file must write only the bare password value, never key=value.
        mock_write.return_value = None
        mock_gen.return_value = "barevalue123"
        with patch('sys.argv', ['setup_secrets.py', '--write-file', '/tmp/out', '--keys', 'postgres_password']):
            script.main()
        # write_password_file receives the bare value, not a key=value pair.
        mock_write.assert_called_once()
        path, secret_data, key = mock_write.call_args[0]
        self.assertEqual(path, '/tmp/out')
        self.assertIsNone(key)
        self.assertEqual(secret_data, {'postgres_password': 'barevalue123'})

    @patch('setup_secrets.create_kubernetes_secret')
    def test_no_inject_skips_kubectl(self, mock_create):
        with patch('sys.argv', ['setup_secrets.py', '--keys', 'key', '--no-inject']):
            script.main()
        mock_create.assert_not_called()

    # ------------------------------------------------------------------
    # .pgpass / .secret_db generator (--pgpass)
    # ------------------------------------------------------------------
    def _make_project_layout(self):
        """Temp layout: an ``ssb`` dir sits as a sibling of the project dir.

        Mirrors the repo layout where the shared ``src/ssb`` (the canonical
        IdentityIQ mount) is a sibling of the project directories
        (``tcdocker-iam`` / ``tck8s-iam``). Returns the project dir as a Path.
        """
        self._tmp = tempfile.mkdtemp()
        project = script.Path(self._tmp) / "tcdocker-iam"
        project.mkdir(parents=True, exist_ok=True)
        (script.Path(self._tmp) / "ssb").mkdir(parents=True, exist_ok=True)
        return project

    def _chdir(self, path):
        self._prev_cwd = os.getcwd()
        os.chdir(path)
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        os.chdir(self._prev_cwd)

    def tearDown(self):
        if getattr(self, "_tmp", None):
            shutil.rmtree(self._tmp, ignore_errors=True)

    def test_find_project_dir(self):
        project = self._make_project_layout()
        with self._chdir(project):
            self.assertEqual(str(script.find_project_dir()), os.path.abspath(str(project)))
        with self._chdir(self._tmp):
            self.assertIsNone(script.find_project_dir())

    def test_project_db_host(self):
        self.assertEqual(script.project_db_host(script.Path("tcdocker-iam")), "tcdocker-iam-db")
        self.assertEqual(script.project_db_host(script.Path("tck8s-iam")), "tck8s-iam-db")

    def test_pgpass_requires_project_dir(self):
        project = self._make_project_layout()
        # Run from a sibling of the project dir (the shared ssb's parent), which
        # is NOT inside any project directory.
        with self._chdir(self._tmp):
            with patch('sys.argv', ['setup_secrets.py', '--pgpass', '--keys', 'postgres_password']):
                with self.assertRaises(SystemExit):
                    script.main()
            self.assertFalse(os.path.exists(project / ".secret_db"))

    @patch('setup_secrets.generate_password')
    def test_pgpass_writes_both_files(self, mock_gen):
        mock_gen.return_value = "knownpgpass"
        project = self._make_project_layout()
        with self._chdir(project):
            with patch('sys.argv', ['setup_secrets.py', '--pgpass', '--keys', 'postgres_password=knownpgpass']):
                script.main()
        self.assertEqual((project / ".secret_db").read_text().strip(), "knownpgpass")
        pgpass = (project.parent / "ssb" / ".pgpass").read_text()
        lines = [l for l in pgpass.splitlines() if l]
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(l.startswith("tcdocker-iam-db:5432:") for l in lines))
        self.assertIn("tcdocker-iam-db:5432:postgres:postgres:knownpgpass", pgpass)

    @patch('setup_secrets.generate_password')
    def test_pgpass_self_contained(self, mock_gen):
        mock_gen.return_value = "generated123"
        project = self._make_project_layout()
        with self._chdir(project):
            with patch('sys.argv', ['setup_secrets.py', '--pgpass', '--length', '8', '--type', 'alphanumeric']):
                script.main()
        pgpass = (project.parent / "ssb" / ".pgpass").read_text()
        self.assertIn("tcdocker-iam-db:5432:postgres:postgres:generated123", pgpass)

    @patch('setup_secrets.generate_password')
    def test_pgpass_generates_fresh_secret_db(self, mock_gen):
        # --pgpass is self-contained: it must generate a FRESH postgres password
        # and ignore any pre-existing .secret_db. One command writes BOTH files.
        mock_gen.return_value = "freshly-generated"
        project = self._make_project_layout()
        # Seed an existing .secret_db with a stale password; it must be ignored.
        with open(project / ".secret_db", "w") as handle:
            handle.write("existingpgpass")
        with self._chdir(project):
            with patch('sys.argv', ['setup_secrets.py', '--pgpass']):
                script.main()
        pgpass = (project.parent / "ssb" / ".pgpass").read_text()
        # The shared .pgpass uses the freshly generated password, not the old one.
        self.assertIn("tcdocker-iam-db:5432:postgres:postgres:freshly-generated", pgpass)
        self.assertNotIn("existingpgpass", pgpass)
        # The project .secret_db is overwritten with the fresh password too.
        self.assertEqual((project / ".secret_db").read_text().strip(), "freshly-generated")


if __name__ == "__main__":
    unittest.main()
