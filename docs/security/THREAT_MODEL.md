# SECURITY & THREAT MODEL SPECIFICATION — VOID

See the [platform audit](../state/PLATFORM_AUDIT.md#security-findings-and-extension-release-gates) for source findings and extension-specific release gates.

## 1. Threat Modeling Matrix (STRIDE Analysis)

| Threat Category | Potential Attack Vector | VOID Mitigation Strategy |
| :--- | :--- | :--- |
| **Spoofing** | Forged session tokens, spoofing private members | Short-lived asymmetric JWTs (Ed25519) + HTTP-only cookies; Argon2id password hashing; unique UUIDv7 identities. |
| **Tampering** | Mutating project specs or permissions without auth | Capability-based authorization enforced on backend; transactional advisory locks on merges; SHA-256 revision content hashing. |
| **Repudiation** | Denying an unauthorized merge, approval, or deletion | Comprehensive `audit_logs` tracking actor ID, client IP, action, resource, before/after JSON diff, and timestamp. |
| **Information Disclosure** | Cross-workspace data leakage in search or AI | Mandatory `workspace_id` filtering on all SQL repositories; CapBAC verification prior to search hits, file downloads, and AI tool calls. |
| **Denial of Service** | Resource exhaustion via scraper or large files | Strict rate limiting (SlowAPI); 15MB file upload cap; 10s scraper timeout; async background job execution. |
| **Elevation of Privilege** | Private member escaping to global workspace | Strict `scoped_workspace_id` constraint verified at middleware level; private members rejected on global discovery endpoints. |

---

## 2. Ingestion Engine Security (SSRF & Prompt Injection)

Application knowledge uses a separate read-only path. The registry verifies the artifact and current consent, and the declarative host resolves the actor's workspace or project record partition. The model receives only bounded, escaped evidence. Citation opens reauthorize the exact record. Application excerpts and sourced replies are excluded from shared caching and automatic prompt-history replay. [Phase 9 threat controls](../decisions/0024-intelligence-application-knowledge.md)

```mermaid
flowchart TD
    INPUT["External URL / Document Text"] --> PROMPT_GUARD["Prompt Injection Sanitizer"]
    PROMPT_GUARD --> ISOLATE["Sandwich Prompting & XML Tagging\n(<untrusted_external_data>...</untrusted_external_data>)"]
    ISOLATE --> LLM["LLM Structured Extractor"]
    LLM --> STRICT_SCHEMA["Pydantic Strict Type Enforcement"]
    STRICT_SCHEMA --> PROPOSAL["Draft Change Proposal (Zero DB Write)"]
    PROPOSAL --> USER["Manual Human-in-the-Loop Review"]
```

### SSRF Defense Verification Steps
1. Reject any URL with non-HTTP/HTTPS schemes.
2. Resolve DNS hostname to IPv4/IPv6.
3. Verify IP is not loopback (`127.0.0.0/8`, `::1`), private RFC1918 (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), or link-local cloud metadata (`169.254.169.254`).
4. Disable HTTP client automatic redirection across differing hosts without re-verifying the target IP.

---

## 3. Cryptographic & Credential Hygiene

- **Password Storage**: Argon2id (`time_cost=3`, `memory_cost=64MB`, `parallelism=4`).
- **Temporary Secrets**: Generated using `secrets.token_urlsafe(32)` (256-bit entropy) with 7-day expiration.
- **Signed Storage URLs**: Object storage files (S3/MinIO) are private by default; temporary presigned GET URLs have an expiration of 300 seconds.
- **Input Sanitization**: Rich-text HTML content rendered from Tiptap is sanitized using DOMPurify before rendering to prevent XSS.
