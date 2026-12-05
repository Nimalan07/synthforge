# Authentication & RBAC

## Authentication

- **Password Storage**: Argon2 (`pwdlib[argon2]`), never exposed in API responses (`UserRead`, `AuthMeResponse`).
- **Tokens**: Signed JWT (`PyJWT`) with `sub` (user UUID), `email`, `iat`, and `exp`.
- **Endpoints**:
  - `POST /api/v1/auth/register`
  - `POST /api/v1/auth/login` (returns `TokenResponse` and sets `HttpOnly`, `SameSite=lax` cookie `synthforge_access_token`)
  - `POST /api/v1/auth/logout` (clears cookie)
  - `GET /api/v1/auth/me`

## Role-Based Access Control (RBAC)

| Operation | `owner` | `admin` | `member` | `viewer` |
| --- | --- | --- | --- | --- |
| Read datasets, runs, jobs, Copilot | Yes | Yes | Yes | Yes |
| Upload datasets, run synthesis/evaluations/jobs | Yes | Yes | Yes | No (`403`) |
| Manage organization members | Yes | Yes | No (`403`) | No (`403`) |
| Grant/modify/remove `owner` role | Yes | No (`403`) | No (`403`) | No (`403`) |

- Last-owner protection prevents demoting or removing the sole `owner` of an organization (`400`).
