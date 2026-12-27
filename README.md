# Flora

An open-source, mobile-ready AI voice assistant featuring a warm female voice persona, modular public plugins, and a security-first architecture.

> **Status:** Early development (`v0.1.0-dev`) — foundation & architecture phase.

## Vision

Most hobbyist voice assistant repos are hard to configure, desktop-only, or unsafe to expose online. **Flora** is built to be:
- **Simple to self-host** with a clean, modular backend and `.env` setup
- **Mobile-first** via an installable Progressive Web App (PWA) for Android and iOS
- **Multilingual** — designed to adapt smoothly across English, Bangla, and Banglish
- **Security-first** — strict tool allowlisting, auth tokens, rate limiting, and zero arbitrary code execution

## Planned Architecture

| Layer | Design | Purpose |
| --- | --- | --- |
| **Backend** | Python + FastAPI + WebSockets | Low-latency async API & real-time voice loop |
| **AI Brain** | Multi-provider LLM adapter | Swap between cloud APIs or local models easily |
| **Voice** | Modular STT + neural female TTS | Natural, responsive voice output |
| **Frontend** | Responsive PWA | Installable mobile & desktop Flora Orb UI |
| **Plugins** | Allowlisted, schema-validated tools | Safe public tasks (weather, search, notes, reminders) |

## Repository Structure

```text
flora/
├── backend/    # FastAPI server, LLM router, voice pipeline, safe plugins
├── frontend/   # Mobile-first PWA interface
├── docs/       # Architecture & secure remote access guides
└── .github/    # Automated CI & security checks
```

## Roadmap

- [x] Repository foundation, license, and security policy
- [ ] Step 2: Secure FastAPI core backend & Flora persona router
- [ ] Step 3: Voice pipeline (STT + sweet female neural TTS)
- [ ] Step 4: Mobile-first PWA interface (Flora Orb)
- [ ] Step 5: Sandboxed public plugin system with confirmation prompts
- [ ] Step 6: CI security checks, Docker quickstart, and `v0.1.0` release

## Security

Please review [SECURITY.md](SECURITY.md) before self-hosting or contributing. Always use HTTPS/WSS when connecting from a mobile device outside your local network.

## Author

Built and maintained by **Md. Naimul Hasan** ([@Md-Naimul-Hasan](https://github.com/Md-Naimul-Hasan)).

## License

Released under the [MIT License](LICENSE).
