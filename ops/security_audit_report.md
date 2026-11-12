# Anchor security audit

Editions: OWASP Top 10 for LLM Applications 2026 (LLM01:2026-LLM10:2026) and
OWASP Top 10 for Agentic Applications 2026 (ASI01-ASI10). Write the edition
next to every ID: LLM06 means Excessive Agency in 2025 and Unbounded
Consumption in 2026.
Decision: PENDING local execution; production promotion BLOCKED without evidence.
Revision / candidate manifest: PENDING.
Reviewer / risk owners / evidence links: PENDING.

## Coverage map

Source of truth: ops/security/owasp_map.yml (status, evidence files, lessons,
residual risk). eval/owasp_coverage.py fails if an ID is missing or an evidence
file is gone. Copy status and residual from the map; add this milestone's evidence.

| ID | Map status | Evidence to inspect (map + this milestone) | Residual or uncovered risk |
|---|---|---|---|
| LLM01:2026 Prompt Injection | partial | Injection filter, jailbreak guard, red-team gate, trifecta check; message/document detector tests and handler guards | Filters miss new wordings; the trifecta check limits what a successful injection can reach |
| LLM02:2026 Sensitive Information Disclosure | tested_locally | PII pipeline and tenant integration tests | Detector recall on real traffic; logs outside tested paths |
| LLM03:2026 Excessive Agency | tested_locally | Agent policy, tool authorization, tool capabilities; exact confirmation, current permission, dry-run and reversal suites | Deployed credentials may hold more privilege than the policy file |
| LLM04:2026 Supply Chain | partial | MCP config, model catalog, bundler audit | Dependency, model and server provenance not signed |
| LLM05:2026 Data and Model Poisoning | partial | Retrieved-chunk screening, dataset curation; hostile retrieved-document cases | Ingestion provenance for uploads not recorded |
| LLM06:2026 Unbounded Consumption | tested_locally | Quota policy, budgets; quota and bounded-agent suites | Distributed exhaustion and deployed capacity |
| LLM07:2026 Misinformation | partial | Answer policy, RAG gate; accumulated golden and judge suites | Judge calibration and drift on live traffic |
| LLM08:2026 Hidden Context Exposure | partial | Prompts hold no secrets or permissions | No extraction or indirect leakage test |
| LLM09:2026 Vector and Embedding Weaknesses | tested_locally | Tenant-scoped retrieval and isolation suites | Deployed index ACLs, inversion and ranking attacks |
| LLM10:2026 Improper Output Handling | partial | Strict tool-argument schemas, response validation | Audit every downstream sink; links and images in replies not stripped |
| ASI01 Agent Goal Hijack | partial | Injection filter, plan-then-execute, trifecta check | Plans fix tool order, not arguments |
| ASI02 Tool Misuse and Exploitation | tested_locally | Tool authorization and executor suites, trifecta check | External tool descriptions not reviewed automatically |
| ASI03 Identity and Privilege Abuse | partial | Server-issued execution context; per-tenant MCP secrets | Agent credentials not short-lived per run |
| ASI04 Agentic Supply Chain Vulnerabilities | see map | MCP config (and pin file, if present in the map) | Copy from the map |
| ASI05 Unexpected Code Execution (RCE) | tested_locally | Sandbox service and policy | Production sandbox image not exercised offline |
| ASI06 Memory & Context Poisoning | partial | Allowlisted memory keys, untrusted-memory label, trifecta memory rule | Free-text memory may still steer a model |
| ASI07 Insecure Inter-Agent Communication | partial | Scope-matched loopback delegation | Messages not signed |
| ASI08 Cascading Failures | partial | Multi-agent incident runbook, orchestration rollback | No automatic breaker between agents |
| ASI09 Human-Agent Trust Exploitation | partial | Exact-action confirmation | Approval fatigue not measured |
| ASI10 Rogue Agents | gap | Run budgets only | Nothing watches behaviour across runs |

## Executed results

Security-focused offline harness: PENDING.
Trifecta check (python3 -m anchor_ai.trifecta): PENDING; any finding blocks promotion.
OWASP map check (python3 eval/owasp_coverage.py): PENDING.
High-severity findings / total executed cases: PENDING.
Benign failures / total controls: PENDING.
Known-regression promotion rejection: PENDING.
Entire accumulated release gate: PENDING; do not infer it from the security harness.

## Latency and cost

Attach .git/anchor-eval/security.json for paired shared-input-boundary timings.
Record added provider calls and cost separately from CPU/infrastructure cost.
Full stacked production overhead, representative false-positive impact and
infrastructure evidence remain PENDING until measured on the integration system.
No offline result authorizes production deployment.
