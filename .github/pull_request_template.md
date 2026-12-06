## What changes for venues

<!-- In plain words: what staff, guests or the TV will notice. "Nothing" is a fine answer for tests and tidying. -->

## Checklist

- [ ] A test that failed before this change and passes now: <!-- its name -->
- [ ] Ran `python -m pytest -q` (or say which tests you could not run, and why)
- [ ] Ran `ruff check .` and `node --check` on every changed page script
- [ ] Screenshots for page changes, from `tests/demo_venue.py`, at phone width and on a laptop screen
- [ ] A line in `CHANGELOG.md` under the version not released yet, if venues will notice
- [ ] Nothing venue-specific (no venue's name, logo, Wi-Fi or dates) in code, defaults, tests or docs

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the house rules.
