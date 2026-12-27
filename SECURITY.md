# Security Policy

Flora is designed with a **security-first** architecture so users can safely self-host and connect from mobile devices.

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, report them privately using **GitHub Security Advisories** (under the repository's **Security - Advisories** tab) with:
- A clear description of the vulnerability
- Steps to reproduce or proof of concept
- Potential impact and any suggested fix

We will acknowledge valid reports as quickly as possible and coordinate a fix before public disclosure.

## Core Security Principles

1. **No Arbitrary Execution:** AI outputs are never passed to `eval()`, `exec()`, or raw shell commands.
2. **Allowlisted Plugins Only:** Flora can only invoke explicitly registered, schema-validated functions.
3. **Human-in-the-Loop:** External data transmission or sensitive actions require explicit user confirmation in the UI.
4. **Zero Hardcoded Secrets:** API keys and tokens are loaded strictly from environment variables (`.env` is gitignored).
5. **Safe Defaults:** The backend binds to loopback (`127.0.0.1`) by default with token authentication, strict CORS, and rate limiting.
6. **Encrypted Mobile Access:** Remote mobile usage requires HTTPS/WSS (e.g., via Tailscale or Cloudflare Tunnel rather than opening home router ports).
