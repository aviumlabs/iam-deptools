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


if __name__ == "__main__":
    unittest.main()
