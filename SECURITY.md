# Security Policy

## Supported Versions

Phoenix AI is currently in active alpha development. Security fixes are applied to the latest release on `main`.

| Version | Supported |
|---|---|
| `0.10.x-alpha` | Yes |
| `< 0.10.0-alpha` | No |

## Security Model

Phoenix AI is designed as a **100% local-first** AI assistant:
- **Network Guard (`app.py`):** Enforces `Host` header validation (allowing localhost, private RFC 1918 LAN, and Tailscale `100.64.0.0/10` / `*.ts.net`), CSRF protection (`Origin` and `Sec-Fetch-Site`), and strict response headers.
- **Do NOT expose Port 5000 directly to the public internet.** For remote mobile/desktop access, use a private VPN such as Tailscale or WireGuard.
- **Workspace & Tool Guards:** File writes, code patches, and shell actions are constrained by allowlists, path boundary checks, and `CONSTITUTION.md` rules.

## Reporting a Vulnerability

If you discover a security vulnerability, please **do not** open a public issue with exploit details.

Instead, report it privately via **GitHub Security Advisories** ("Report a vulnerability" in the repository's **Security** tab) with:
- A clear description of the issue and affected files/endpoints.
- Steps to reproduce or a minimal proof of concept.
- Potential impact and any suggested mitigation.

We aim to acknowledge reports promptly and release fixes as quickly as possible.
