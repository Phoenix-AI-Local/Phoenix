# Contributing to Phoenix AI

Thank you for your interest in contributing to **Phoenix AI**!

## Getting Started

1. Fork the repository and clone your fork locally.
2. Create a Python 3.11+ virtual environment and install dependencies:
   ```bash
   python -m venv venv
   pip install -r requirements.txt
   pip install pytest
   ```
3. Create a feature or fix branch from `main`:
   ```bash
   git checkout -b feat/your-feature-name
   ```

## Development Guidelines

- **Local-First & Zero-Bloat:** Avoid adding heavy external dependencies when Python's standard library or lightweight solutions suffice.
- **Cross-Platform Awareness:** Keep Windows and Linux compatibility in mind (use `os.path.join`, guard Windows-only APIs like `atiadlxx.dll` or `taskkill`).
- **Security Boundaries:** Never weaken `CONSTITUTION.md`, the localhost/Tailscale security guard in `app.py`, or workspace path guards in `modules/llm/tool_calling.py` and `modules/coder/workspace.py`.
- **No Secrets or Runtime Data:** Never commit files from `data/`, `logs/`, `models/`, `backups/`, or `.env`.
- **Clean Docs:** Keep technical documentation in plain English without emojis.

## Running Tests

Before opening a Pull Request, run the full test suite:

```bash
pytest -v tests
```

## Pull Request Process

1. Ensure all tests pass locally and in GitHub Actions CI.
2. Keep PRs focused and include a clear summary of what changed and why.
3. Update `README.md` or `CHANGELOG.md` if you add user-facing features.
