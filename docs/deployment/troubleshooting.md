# Troubleshooting

## 1. Celery Worker Not Picking Up Tasks
- Ensure the worker was started with `-Q celery,synthesis,evaluation` and `--pool=solo` on Windows:
  ```powershell
  .\venv\Scripts\celery.exe -A app.workers.celery_app:celery_app worker --loglevel=INFO --pool=solo -Q celery,synthesis,evaluation
  ```

## 2. `401 Unauthorized` in Browser or Tests
- Verify you signed in via `/login` (which sets the `HttpOnly` `synthforge_access_token` cookie) or passed `Authorization: Bearer <token>`.
- In `APP_ENV=production`, cookies require HTTPS (`Secure=True`). Keep `APP_ENV=development` for `http://localhost:3000`.

## 3. Copilot Returns `503` or `504`
- Confirm Ollama is running (`Invoke-RestMethod http://localhost:11434/api/tags`) and `qwen3.5:4b` is installed (`ollama list`).

## 4. Docker `dockerDesktopLinuxEngine` Pipe Error
- Start Docker Desktop and wait for the Linux engine to initialize, then run `docker compose up -d`.
