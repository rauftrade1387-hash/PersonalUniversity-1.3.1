# Contributing

This is a personal project by Mohammad Rauf Hosseindost. Issues and pull requests are welcome.

## Local setup
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
PU_DATA_DIR=./.data .venv/bin/python run.py --port 8765
```

## Before opening a PR
- `python -m compileall -q app.py run.py engine data` must pass.
- The server must boot and `/api/health` must return 200.
- Unknown `/api/*` routes must return JSON 404 (not the SPA HTML shell).
- No answers/keys in the client: exam grading stays server-side.
- All SQL stays parameterised; new endpoints validate input.

CI (`.github/workflows/ci.yml`) runs the same smoke test on every push and pull request.
