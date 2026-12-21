## What and why

<!-- One or two sentences. Link the issue if there is one. -->

## How it was verified

<!-- Commands run and results. Do not claim accuracy numbers without evidence. -->

- [ ] `pytest -q` passes
- [ ] `python scripts/verify_e2e.py` passes (if behaviour changed)
- [ ] README / docs updated where behaviour changed
- [ ] No secrets, private documents or personal data in the diff
- [ ] Tenant isolation preserved (every new query filters by tenant)
