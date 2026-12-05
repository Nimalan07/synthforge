# AI Copilot Security

## Architecture Safeguards

1. **Zero Bound Tools**: `backend/app/services/copilot/` contains no `ToolNode`, `tools_condition`, `bind_tools`, SQL execution, or filesystem access.
2. **Pre-LLM Authorization**: `POST /api/v1/copilot/chat` enforces JWT authentication and `OrganizationMember` tenant isolation (`403`) before `llm.invoke()` is called.
3. **No Raw Data or Secrets**: Only aggregate evaluation metrics and sanitized metadata are serialized into `ExperimentContext`; raw dataset rows, `storage_key`, `JWT_SECRET_KEY`, and `DATABASE_URL` are never passed to Ollama.
4. **Deterministic Fallbacks & Grounding**: Missing evaluations return deterministic responses without invoking the LLM; non-DP and unverified DP runs deterministically include `PRIVACY_BOUNDARY_CAVEAT`.
5. **Input/Output Guardrails**: Questions are capped at 2,000 characters with null-byte rejection (`422`), and `<script>` / `<iframe>` tags are stripped from LLM output.
