# iam-deptools

`iiqdeptools.py` — IdentityIQ build/deploy orchestration script. This repo is the
single source of truth for the script, shared across the `tck8s-iam` and
`tc-docker` Helm charts as a git submodule.

## Layout

```
src/iiqdeptools.py     # the build/deploy script (standalone module)
tests/                 # unittest-based test suite
pyproject.toml         # project metadata + pytest config (pythonpath = ["src"])
```

`iiqdeptools.py` is a standalone script (no `__init__.py`): it is invoked as
`python3 /usr/local/bin/iiqdeptools.py` in the app container.

## Running the tests

```bash
python3 -m pytest -q
```

The suite uses `unittest` and is discovered by pytest. `test_modes.py` imports
`iiqdeptools` directly; the `pythonpath = ["src"]` setting in `pyproject.toml`
makes that import resolve without modifying the test.

## Notes

- `deptools.py` (the generic Tomcat/PostgreSQL helpers) is **not** tracked here.
  It is baked into the Tomcat image (`tomcat-ant-img`) and ships at runtime in
  `/usr/local/bin`.
- `test_setup_secrets.py` is intentionally excluded: it tests `setup_secrets.py`,
  which lives in the chart repo.
