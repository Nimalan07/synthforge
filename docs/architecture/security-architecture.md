# Security Architecture

## Authentication & Tenant Isolation Flow

```mermaid
flowchart TD
  Req["Incoming API Request"] --> Auth["Verify JWT (Bearer Header or HttpOnly Cookie)"]
  Auth -->|Missing / Invalid / Expired / Inactive| E401["401 Unauthorized"]
  Auth -->|Valid| User["Load Authenticated User"]
  User --> Scope["Resolve Organization from URL/Header or DB Resource"]
  Scope --> Member{"Is User an OrganizationMember?"}
  Member -->|No| E403["403 Forbidden"]
  Member -->|Yes| Role{"Role in Allowed Roles?"}
  Role -->|No| E403
  Role -->|Yes| Exec["Execute Tenant-Scoped Operation"]
```

## Security Controls

- **Password Hashing**: Argon2 via `pwdlib[argon2]` (`PasswordHash.recommended()`).
- **Browser Session**: `HttpOnly`, `SameSite=lax` cookie (`synthforge_access_token`) + `X-Requested-With: XMLHttpRequest` + explicit CORS origin allowlist (`localhost:3000`, `127.0.0.1:3000`). No tokens stored in `localStorage`.
- **RBAC Roles**: `owner`, `admin`, `member`, `viewer`.
- **Database Resilience**: Global `SQLAlchemyError` handler returns `503` without exposing SQL queries or credentials.
