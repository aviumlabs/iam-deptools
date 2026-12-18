"""
Verify the CLI wrappers for the generic Tomcat management operations
(start_app/stop_app/reload_app/is_app_running) added to iiqdeptools.py.

Historically these functions were only callable programmatically (they were
imported from deptools.py and re-exported on iiq's public interface, but the
iiq CLI had no flag to invoke them). This test locks in the new CLI flags:

    -s, --start-app APP     start_app(APP)
    -t, --stop-app APP      stop_app(APP)
    -r, --reload-app APP    reload_app(APP)
    -S, --status APP        is_app_running(APP)  (prints a friendly status)
    -B, --backup-db SCHEMA  backup_db(SCHEMA)  (replaces the old -r flag)

It also verifies that -r now means --reload-app (not --backup-db).
"""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

# iiqdeptools.py lives in <repo>/scripts and imports `deptools`, which ships in
# the tomcat-ant-img image directory. Locate that directory by walking up from
# the test file (same approach as test_modes.py) and add it so the import
# resolves locally.
def _find_tomcat_img(start_dir):
    directory = os.path.dirname(os.path.abspath(start_dir))
    while directory:
        if os.path.isdir(os.path.join(directory, 'tomcat-ant-img')):
            return os.path.join(directory, 'tomcat-ant-img')
        parent = os.path.dirname(directory)
        if parent == directory:
            break
        directory = parent
    return None


tomcat_img = _find_tomcat_img(os.path.abspath(__file__))
if tomcat_img:
    sys.path.insert(0, tomcat_img)  # deptools.py (generic Tomcat/PostgreSQL helpers)

# The module reads BACKUP_HOME at import time and _preflight_env() requires
# six environment variables, so seed them before importing iiqdeptools.
os.environ.setdefault('BACKUP_HOME', '/tmp/iiqbk')
os.environ.setdefault('SSB_HOME', '/tmp/ssb')
os.environ.setdefault('CATALINA_BASE', '/tmp/cat')
os.environ.setdefault('TC_INSTANCE_NAME', 'tck8s-iam')
os.environ.setdefault('POSTGRES_PASSWORD_FILE', '/tmp/db-secret')
os.environ.setdefault('SECRETS_HOME', '/tmp/secrets')
os.environ.setdefault('TC_HOSTNAME_FQDN', 'svc.tck8s-iam.svc.cluster.local')

import iiqdeptools as iiq

REQUIRED_ENV = [
    'BACKUP_HOME', 'SSB_HOME', 'CATALINA_BASE', 'TC_INSTANCE_NAME',
    'POSTGRES_PASSWORD_FILE', 'SECRETS_HOME',
]


class TestTomcatCliWrappers(unittest.TestCase):
    """-s/-t/-r/-S/-B dispatch to the generic Tomcat management functions."""

    def setUp(self):
        for k in REQUIRED_ENV:
            os.environ.setdefault(k, '/tmp/iamtest')
        # Snapshot the real functions so tearDown can restore them.
        self._orig = {
            name: getattr(iiq, name)
            for name in ('start_app', 'stop_app', 'reload_app',
                         'is_app_running', 'check_valid_characters')
        }

    def tearDown(self):
        for name, fn in self._orig.items():
            setattr(iiq, name, fn)

    @patch('iiqdeptools.sys.exit')
    def test_start_stop_reload_flags(self, mock_exit):
        # sys.exit is patched to a no-op, so main() returns instead of exiting.
        with patch.object(iiq, 'start_app', return_value=None) as m_start, \
             patch.object(iiq, 'stop_app', return_value=None) as m_stop, \
             patch.object(iiq, 'reload_app', return_value=None) as m_reload:
            iiq.main(['-s', 'identityiq'])
            iiq.main(['-t', 'identityiq'])
            iiq.main(['-r', 'identityiq'])
        m_start.assert_called_once_with('identityiq')
        m_stop.assert_called_once_with('identityiq')
        m_reload.assert_called_once_with('identityiq')

    @patch('iiqdeptools.sys.exit')
    def test_status_flag_uses_is_app_running(self, mock_exit):
        buf = io.StringIO()
        with patch.object(iiq, 'is_app_running', return_value=True), \
             patch.object(iiq, 'check_valid_characters', return_value=True), \
             redirect_stdout(buf), patch('iiqdeptools.sys.exit'):
            iiq.main(['-S', 'identityiq'])
        self.assertIn('is running', buf.getvalue())

    @patch('iiqdeptools.sys.exit')
    def test_r_is_reload_not_backup(self, mock_exit):
        # Regression: -r used to mean --backup-db. It must now mean reload.
        with patch.object(iiq, 'reload_app', return_value=None) as m_reload, \
             patch.object(iiq, 'backup_db', side_effect=AssertionError(
                 'backup_db must not run for -r')):
            iiq.main(['-r', 'identityiq'])
        m_reload.assert_called_once_with('identityiq')

    @patch('iiqdeptools.sys.exit')
    def test_backup_now_uses_B(self, mock_exit):
        # backup-db moved to -B; -r must no longer trigger it.
        with patch.object(iiq, 'backup_db', return_value=None) as m_backup, \
             patch.object(iiq, 'reload_app', return_value=None):
            iiq.main(['-B', 'mydb'])
            iiq.main(['-r', 'identityiq'])
        m_backup.assert_called_once_with('mydb')

    @patch('iiqdeptools.sys.exit')
    def test_status_requires_valid_app_name(self, mock_exit):
        with patch.object(iiq, 'is_app_running', return_value=True) as m_running, \
             patch.object(iiq, 'check_valid_characters', return_value=False):
            iiq.main(['-S', 'bogus-app name'])
        # Invalid name -> no is_app_running call, just the error message.
        m_running.assert_not_called()


if __name__ == '__main__':
    unittest.main()
