# SYNTHFORGE Production Nginx TLS Setup

Nginx is the sole public entry point in `docker-compose.prod.yml` (`80:80` and `443:443`).
All HTTP traffic on port 80 is redirected to HTTPS (`301`), except `/nginx-health` for local container healthchecks.

## Supplying Production Certificates

Mount a directory containing valid TLS certificate and private key files into `/etc/nginx/certs` (read-only) by setting `TLS_CERTS_DIR`:

- `tls.crt` — PEM-encoded leaf certificate + intermediate chain
- `tls.key` — PEM-encoded private key (mode `0600`, never committed to Git)

Example:

```bash
export TLS_CERTS_DIR=/etc/letsencrypt/live/app.example.com
# Ensure tls.crt -> fullchain.pem and tls.key -> privkey.pem exist inside $TLS_CERTS_DIR
```

Private keys and certificates matching `infra/nginx/certs/*.crt`, `*.key`, and `*.pem` are excluded in `.gitignore`.
