# Contributing to Flora

Thanks for helping build Flora! Every contribution—code, plugins, documentation, voice tuning, or security review—is welcome.

## Workflow

1. Fork this repository and create a feature branch:
   `git checkout -b feat/short-description`
2. Keep changes focused and modular inside `/backend`, `/frontend`, or `/docs`.
3. Never commit `.env` files, API keys, tokens, or recorded audio files.
4. Open a Pull Request clearly describing what changed and how you tested it.

## Plugin Safety Guidelines

New public functions/plugins must:
- Define strict input/output validation schemas
- Avoid `eval`, `exec`, dynamic shell execution, or unrestricted file access
- Fail gracefully with clear error messages
- Request user confirmation for any action with external side effects
