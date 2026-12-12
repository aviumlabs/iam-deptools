#!/usr/bin/env python
# setup_secrets.py
# Copyright 2024, 2025, 2026 Michael Konrad
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#       http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Setup Secrets Utility.

Generates cryptographically secure passwords and can persist them either to a
local file (the bare password value) or into a Kubernetes Secret object.

This is the shared secret tooling for both the Docker (compose) and Kubernetes
(Helm chart) deployments of IdentityIQ. Both deployments consume the local
``.secret_db`` file as a *bare* password value, so ``--write-file`` always
writes just the value -- never a ``key=value`` pair.

Usage:
  # Write a bare password to a local file (Docker .secret_db, K8s local mount)
  python3 setup_secrets.py --write-file .secret_db --keys postgres_password

  # Generate a password for an existing key
  python3 setup_secrets.py --keys "postgres_password" --length 32 --type complex

  # Inject generated secrets into a Kubernetes Secret object (requires kubectl)
  python3 setup_secrets.py --name db-secret --keys "postgres_password=admin" --namespace tck8s-iam --inject

  # Generate locally only, do not touch Kubernetes
  python3 setup_secrets.py --keys "postgres_password" --no-inject
"""

import secrets
import string
import subprocess
import sys
import argparse
from pathlib import Path

# Password generation is stdlib-only and therefore portable across targets.
def generate_password(length, password_type):
    """Generates a secure random password based on the specified type."""
    if password_type == "alphanumeric":
        characters = string.ascii_letters + string.digits
    elif password_type == "complex":
        characters = string.ascii_letters + string.digits + "!@#$%^&*()-_=+<>?\"'\""
    else:
        raise ValueError(f"Invalid password type: {password_type}. Use 'alphanumeric' or 'complex'.")

    return ''.join(secrets.choice(characters) for _ in range(length))


# Local file writing is portable (no external dependencies) and serves both
# the Docker compose secret and the K8s local .secret_db mount. It writes only
# the bare password value, exactly as both deployments expect.
def write_password_file(path, secret_data, key):
    """Write the bare password value for ``key`` to ``path`` (no key=value)."""
    if not secret_data:
        raise ValueError("No generated password available; pass --keys with at least one key.")
    if key:
        if key not in secret_data:
            raise ValueError(f"Key '{key}' not found in generated secrets.")
        value = secret_data[key]
        label = f"'{key}'"
    else:
        value = next(iter(secret_data.values()))
        label = "the first generated key"

    with open(path, "w") as handle:
        handle.write(value)
    print(f"Wrote {len(value)}-char password {label} to {path}")


# Kubernetes injection is K8s-only. It stays in the script for convenience but
# is opt-in (--inject) and degrades gracefully when kubectl is unavailable.
def create_kubernetes_secret(secret_name, keys, namespace):
    """Creates a Kubernetes Secret using 'kubectl create secret generic'."""
    try:
        # Base command
        cmd = ["kubectl", "create", "secret", "generic", secret_name, "--namespace", namespace]

        # Add each key/value pair
        for key, value in keys.items():
            cmd.extend(["--from-literal", f"{key}={value}"])

        subprocess.run(cmd, check=True, capture_output=True)
        print(f"Successfully created secret {secret_name} in namespace {namespace}")
    except subprocess.CalledProcessError as error:
        print(f"Error creating secret {secret_name}: {error.stderr.decode()}")
    except FileNotFoundError:
        print("Error: 'kubectl' not found. Install kubectl to use --inject, "
              "or pass --no-inject to generate locally only.")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Project directory detection and the .pgpass / .secret_db generators.
#
# Both deployments share a *single* src/ssb directory (the canonical IdentityIQ
# mount). The .pgpass file lives there, while .secret_db is per-project: it is
# written to the project root (tcdocker-iam or tck8s-iam) because each
# deployment has its own, independent database password.
#
# The PostgreSQL service host is derived from the project leaf name:
#   tcdocker-iam -> tcdocker-iam-db
#   tck8s-iam    -> tck8s-iam-db
#
# ``--pgpass`` writes the shared .pgpass and the project-specific .secret_db.
# It is opt-in and requires running from a project directory.
# ---------------------------------------------------------------------------
PROJECT_DIR_NAMES = ("tcdocker-iam", "tck8s-iam")
PGPASS_PORT = 5432
PGPASS_DB = "identityiq"
PGPASS_USER = "identityiq"
# Rows in .pgpass, in order. Each IdentityIQ role uses its own name as the
# password; the 'postgres' row uses the postgres password from .secret_db.
PGPASS_ROLE_NAMES = ("identityiq", "identityiqPlugin", "identityiqah", "postgres")
DEFAULT_POSTGRES_PASSWORD = "postgres"


def find_project_dir():
    """Return the enclosing project directory (tcdocker-iam or tck8s-iam).

    Walks up from the current directory looking for a directory whose leaf name
    is one of ``PROJECT_DIR_NAMES``. Returns the resolved :class:`pathlib.Path`
    or ``None`` when not run from within a project directory.
    """
    cwd = Path.cwd().resolve()
    if cwd.name in PROJECT_DIR_NAMES:
        return cwd
    for parent in cwd.parents:
        if parent.name in PROJECT_DIR_NAMES:
            return parent
    return None


def project_db_host(project_dir):
    """Derive the PostgreSQL service host from the project directory name.

    ``tcdocker-iam`` -> ``tcdocker-iam-db``; ``tck8s-iam`` -> ``tck8s-iam-db``.
    """
    return f"{project_dir.name}-db"


def find_ssb_dir():
    """Return the shared ``src/ssb`` directory (a sibling of the projects).

    Searches upward from the current directory for a directory named ``ssb``.
    Returns the resolved :class:`pathlib.Path` or ``None`` if none is found.
    """
    cwd = Path.cwd().resolve()
    for parent in [cwd, *cwd.parents]:
        candidate = parent / "ssb"
        if candidate.is_dir():
            return candidate
    return None


def read_postgres_password(secret_db_path):
    """Read the bare postgres password from a ``.secret_db`` file.

    Returns the stripped value, or ``None`` if the file is missing/empty.
    """
    if not secret_db_path.is_file():
        return None
    content = secret_db_path.read_text().strip()
    return content or None


def write_pgpass(host, postgres_password, pgpass_path):
    """Write the shared ``.pgpass`` file.

    ``postgres_password`` is the postgres row's password (read from
    ``.secret_db``); the IdentityIQ role rows use their own name as password.
    Returns the path written.
    """
    if postgres_password is None:
        postgres_password = DEFAULT_POSTGRES_PASSWORD
    lines = [f"{host}:{PGPASS_PORT}:{name}:{name}:{name}" for name in PGPASS_ROLE_NAMES[:-1]]
    lines.append(f"{host}:{PGPASS_PORT}:postgres:postgres:{postgres_password}")
    pgpass_path.parent.mkdir(parents=True, exist_ok=True)
    pgpass_path.write_text("\n".join(lines) + "\n")
    return pgpass_path


def generate_pgpass_and_secret_db(args, secret_data):
    """Write the project-specific ``.secret_db`` and the shared ``.pgpass``.

    Requires running from a project directory (``tcdocker-iam`` or
    ``tck8s-iam``); otherwise fails with a clear message. The postgres password
    is taken from a freshly generated value, an existing ``.secret_db``, or a
    newly generated one when ``--keys postgres_password`` was not supplied.
    Returns ``(secret_db_path, pgpass_path)``.
    """
    project_dir = find_project_dir()
    if project_dir is None:
        print("Error: --pgpass must be run from a project directory whose leaf "
              "name is 'tcdocker-iam' or 'tck8s-iam'. "
              "Run it from the project root.", file=sys.stderr)
        sys.exit(1)

    host = project_db_host(project_dir)
    ssb_dir = find_ssb_dir()
    if ssb_dir is None:
        print("Error: could not locate the shared src/ssb directory.", file=sys.stderr)
        sys.exit(1)

    secret_db_path = project_dir / ".secret_db"
    pgpass_path = ssb_dir / ".pgpass"

    # Resolve the postgres password: from --keys, an existing .secret_db, or a
    # freshly generated one so the command is self-contained. Always record it
    # in secret_data so it can be persisted to .secret_db.
    postgres_password = secret_data.get("postgres_password")
    if not postgres_password:
        postgres_password = read_postgres_password(secret_db_path)
    if not postgres_password:
        postgres_password = generate_password(args.length, args.type)
        print(f"Generated postgres password: {postgres_password}")
    secret_data["postgres_password"] = postgres_password

    # Persist the bare password value to the project-specific directory.
    write_password_file(str(secret_db_path), secret_data, "postgres_password")
    # Persist the shared .pgpass (host derived from the project directory).
    write_pgpass(host, secret_data["postgres_password"], pgpass_path)

    print(f"Wrote .secret_db to {secret_db_path}")
    print(f"Wrote .pgpass to {pgpass_path} (host {host})")
    return secret_db_path, pgpass_path



def main():
    parser = argparse.ArgumentParser(description="Generate and persist IdentityIQ secrets.")
    parser.add_argument("--name", help="The name of the Kubernetes Secret (used with --inject).")
    parser.add_argument("--keys", "-k", help="A comma-separated list of key=value pairs. "
                          "A bare key (no '=') has a password generated for it.")
    parser.add_argument("--namespace", "-n", default="default", help="The Kubernetes namespace (default: 'default').")
    parser.add_argument("--length", "-l", type=int, default=32, help="The length of generated passwords (default: 32).")
    parser.add_argument("--type", "-t", choices=["alphanumeric", "complex"], default="alphanumeric",
                         help="The type of password: 'alphanumeric' or 'complex' (default: alphanumeric).")
    parser.add_argument("--write-file", "-f", metavar="PATH", help="Write the generated password (bare value) to a "
                         "local file. Serves the Docker compose secret and the K8s local .secret_db mount.")
    parser.add_argument("--key", help="When --write-file is given, write this key's value. Defaults to the first generated key.")
    parser.add_argument("--inject", action="store_true", help="Inject generated secrets into a Kubernetes Secret "
                         "(requires kubectl). Implied by --name when neither --inject nor --no-inject is given.")
    parser.add_argument("--no-inject", action="store_true", help="Generate locally only; do not touch Kubernetes.")
    parser.add_argument("--pgpass", action="store_true", help="Write the shared .pgpass (src/ssb/.pgpass) and the "
                        "project-specific .secret_db. Requires running from a project directory "
                        "(leaf name 'tcdocker-iam' or 'tck8s-iam').")

    args = parser.parse_args()

    # --pgpass requires a project directory; fail fast before generating any
    # passwords.
    if args.pgpass and find_project_dir() is None:
        print("Error: --pgpass must be run from a project directory whose leaf "
              "name is 'tcdocker-iam' or 'tck8s-iam'. Run it from the project root.",
              file=sys.stderr)
        sys.exit(1)

    # Parse keys. A "key=value" pair uses the given value; a bare "key" has a
    # password generated for it.
    secret_data = {}
    key_pairs = args.keys.split(",") if args.keys else []
    for pair in key_pairs:
        if "=" in pair:
            k, v = pair.split("=", 1)
            secret_data[k.strip()] = v.strip()
        else:
            k = pair.strip()
            secret_data[k] = generate_password(args.length, args.type)
            print(f"Generated password for {k}: {secret_data[k]}")

    # Persist the bare password value to a local file (portable, both targets).
    if args.write_file:
        write_password_file(args.write_file, secret_data, args.key)

    # Inject into Kubernetes (K8s-only, opt-in, degrades gracefully).
    if args.inject:
        create_kubernetes_secret(args.name, secret_data, args.namespace)
    elif args.no_inject:
        print("Skipping Kubernetes injection (--no-inject).")
    elif args.name:
        create_kubernetes_secret(args.name, secret_data, args.namespace)

    # Generate the shared .pgpass and the project-specific .secret_db (opt-in,
    # requires a project directory). This supersedes --write-file for the
    # .secret_db path.
    if args.pgpass:
        generate_pgpass_and_secret_db(args, secret_data)
        print("Success!")
        return

    print("Success!")


if __name__ == "__main__":
    main()
