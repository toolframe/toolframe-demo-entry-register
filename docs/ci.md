# CI and publishing

## Local validation

Use Git, uv 0.12.8, Python 3.14.7 and access to PyPI. From the repository root
run the following command.

```shell
artifacts=$(mktemp -d)
uv run --isolated --no-project --python 3.14.7 python scripts/ci.py \
  --output-dir "$artifacts/dist" --keep-workdir
```

CI copies the current tracked and unignored files to a temporary workspace and
builds the candidate wheel from its sdist. It resolves the SDK and SQLite
provider using the wheel metadata and test dependencies. An empty output
directory receives both distributions after validation passes. Use
`--keep-workdir` to retain the temporary workspace or `UV_CACHE_DIR` to reuse
a download cache.

1. Ruff and pytest check the source with the UI extra, real SQLite storage and Streamlit page tests.
2. Twine 7.0.0 checks the wheel and sdist with `--strict`.
3. A clean headless installation verifies imports, the plugin entry point, read-only MCP methods, and the packaged migration, usage document, template and MIT license. The test checks that SQLite and Streamlit are absent from this base installation.
4. A separate test step installs the UI extra and development dependencies and runs the full suite against the wheel, with tests copied outside the source tree. Both installations run `uv pip check`.

The release guard can also be checked locally without creating a tag:

```shell
uv run --isolated --no-project --python 3.14.7 python scripts/check_release.py refs/tags/v0.4.2
```

Run `actionlint` (locally verified with 1.7.12) from this repository to validate
the workflows and their inline shell commands. There are no standalone shell
scripts. `python scripts/ci.py --help` describes the script options.

## GitHub Actions

`ci.yml` runs on pushes to `main`, pull requests, manual dispatches, and reusable
workflow calls. It uses Ubuntu 24.04, Python 3.14.7, uv 0.12.8, read-only repository
permissions, and a 20-minute timeout. Successful runs retain the wheel and sdist
as `python-dists-<github.sha>` for seven days. This verifies the Python plugin;
it does not establish support for the complete Toolframe application on Linux.

Actions are pinned to full commit IDs.

Package CI runs the Ruff hooks on tracked files, including Python scripts
with a shebang and no filename extension. Dispatch `quality.yml` to run the
same hooks separately.

Package validation keeps Ruff, pytest and pytest-asyncio at their development
lockfile versions. It selects the latest stable published Toolframe versions that
satisfy the candidate wheel and test requirements. The `toolframe-pypi-selection`
artifact contains the selected dependency wheels, their versions and SHA-256
digests in `latest/selection.json`, and the candidate wheel and sdist hashes
in `candidate.sha256`. Set `TOOLFRAME_CI_SELECTION` to a new absolute directory
to retain the dependency selection during a local run.

The latest SDK job verifies and reuses those wheels. The minimum SDK job uses
the declared inclusive SDK floor. It selects compatible test dependencies up to
the versions selected for this run. Both jobs load the candidate in an SDK worker and run package
tests. The weekly workflow tests latest, and a manual compatibility run tests
both endpoints against one candidate. Publishing waits for both and checks the
release files against `candidate.sha256` before upload.

`publish.yml` publishes to PyPI on manual dispatch only. Run it
against a tag exactly matching `v<project.version>`; the current version requires
`v0.4.2`. A branch dispatch or mismatched tag fails before validation or upload.
The workflow reuses `ci.yml` at the same revision, then downloads that run's
validated distributions. It never rebuilds in the publishing job. CI has no
concurrency group, so it cannot cancel the calling publish workflow. Publishing
uses its own non-cancelling concurrency group per tag and index.

## Publication

See [releasing](releasing.md) for dependency order, Trusted Publisher bindings, version tags and consumer installation checks.

## Local verification scope

Local execution is on macOS arm64 with Python 3.14.7. The recorded results cover
fresh environments, source and installed-wheel tests, metadata and packaged
asset checks, plus static workflow validation. They are not evidence of an
executed GitHub-hosted Ubuntu run or a successful OIDC publication. This plugin
validation does not cover other providers in the composition template or the
full Toolframe launcher.

The first page render has a bounded 60-second timeout for cold native-library
imports. Later interactions retain their normal limits; tests do not use retries
or skip assertions.
