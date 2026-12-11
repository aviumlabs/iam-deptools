# iam-deptools

`iiqdeptools.py` — IdentityIQ build/deploy orchestration script. This repo is the
single source of truth for the scripts, shared across the `tck8s-iam` (Kubernetes)
and `tcdocker-iam` (Docker) deployments as a git submodule.

## Layout

```
src/iiqdeptools.py     # build/deploy orchestration (Kubernetes --init/--update)
src/setup_secrets.py   # generate + persist IdentityIQ secrets (Docker & Kubernetes)
tests/                 # unittest-based test suite
pyproject.toml         # project metadata + pytest config (pythonpath = ["src"])
```

Both scripts are standalone modules (no `__init__.py`): each is invoked directly,
e.g. `python3 /usr/local/bin/iiqdeptools.py` or `python3 setup_secrets.py` inside
the app container.

## Running the tests

```bash
python3 -m pytest -q
```

The suite uses `unittest` and is discovered by pytest. The `pythonpath = ["src"]`
setting in `pyproject.toml` makes `import iiqdeptools` and `import setup_secrets`
resolve without modifying the tests.

## Notes

- `deptools.py` (the generic Tomcat/PostgreSQL helpers) is **not** tracked here.
  It is baked into the Tomcat image (`tomcat-ant-img`) and ships at runtime in
  `/usr/local/bin`.
- `setup_secrets.py` writes the **bare** password value to `--write-file` (no
  `key=value`). Both the Docker compose secret and the K8s local `.secret_db`
  mount consume just the value, so the file format is target-agnostic.
- `--inject` (and the backward-compatible `--name` default) create a Kubernetes
  Secret via `kubectl`; it is skipped on non-Kubernetes hosts and with `--no-inject`.
