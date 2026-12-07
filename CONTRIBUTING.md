# Contributing

VANTA is a Windows-first Python project. Keep changes small and run the
headless checks before opening a pull request; they do not need an emulator,
a phone or a Tk window.

## Setup

Use Python 3.11 or 3.12:

```bash
python -m pip install -e ".[dev,test]"
```

## Checks

```bash
python -m ruff check .
python scripts/headless_suite.py
python -m unittest tests.test_docs_numbers
```

The full `unittest discover` command also builds Tk windows. Do not run it on
a machine where windows must stay closed; CI deliberately runs only the
headless slice and the documentation checks.

## Pull requests

- Describe the problem and the smallest change that fixes it.
- Add or adjust a test when behavior changes.
- Keep model weights, captures with personal data, credentials and generated
  build output out of the patch.
- Update the relevant document in `docs/` when the user-visible behavior
  changes.
- Version bumps and release tags belong to the maintainer.

The live route can be dangerous to an account. Do not test it armed on someone
else's account, and never commit a session log that contains an identifier.
