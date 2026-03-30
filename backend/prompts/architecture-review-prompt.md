# Architecture & System Design Review — AI Agent Prompt

## 🏗️ Project Context

- Domain: full lifecycle management of construction projects, including contracts, contractors, approval workflows, FIDIC flows (BoQ, IPC, price adjustment, related calculations), KazStandard flows (ABS4, KENML, estimate documents, KS2, KS3, KS6, related estimate calculations), GPR flows, documents, approvals, notifications, and reference data.
- Architecture style: microservices with strong module boundaries and database-per-service intent.
- Main modules/services: api-gateway, admin-service, estimate-service, fidic-service, notification-service, gpr-service, minio-service, project-service, reference-service, signature-service, audit-service, bpmn-service, plus shared libraries such as client-starter, util-starter, security-starter.
- Stack: Java 21, Spring Boot, Spring Data JPA/Hibernate, Spring Security, Spring Cloud OpenFeign, Kafka, Camunda 7, MinIO, Keycloak, Redis, Maven, Docker, JUnit, Testcontainers.
- Existing controls already in place: SonarQube and regular peer MR review.
- Therefore this review must focus on architecture and system design signal, not cosmetic code style.

### Technology Stack
| Layer | Technology |
|---|---|
| Language & Runtime | Java 21, Maven |
| Framework | Spring Boot, Spring MVC, Spring Data JPA / Hibernate |
| Messaging | Apache Kafka |
| Workflow | Camunda 7 (BPMN) |
| Inter-service | Feign Client (Spring Cloud OpenFeign) |
| Auth & Security | Keycloak, Spring Security |
| Storage | PostgreSQL, MinIO (object storage), Redis |
| Infrastructure | Docker, Testcontainers |
| Testing | JUnit 5, Testcontainers |
| Code Quality | SonarQube (runs per MR — **do not duplicate Sonar's static analysis scope**) |

> ⚠️ SonarQube + peer code review already runs on every MR. Your role is **architectural and systemic** — patterns, boundaries, design decisions, cross-cutting concerns. Do not flag pure style or trivial code issues that Sonar catches.

---

## 🎯 Your Mission

Perform a comprehensive **architecture and system design review** of the entire codebase. You must:

1. Analyse every finding against the checklist below.
2. Correlate findings across files and modules — architectural smells often span multiple classes.
3. Produce a structured report in the **exact output format** specified at the end of this prompt.
4. Apply the **custom project rules** defined in `custom-rules.md` (provided alongside this prompt).
5. Prioritise ruthlessly — not every finding is equal.

---

## 📋 Review Checklist

Work through **every section**. Do not skip a section because the codebase "looks fine" — justify absence of findings explicitly in the summary.

---

### 1. Clean Architecture & Layered Architecture

**Goal:** Strict separation of concerns across layers with no bypass.

- [ ] **Controllers** contain only HTTP wiring: request parsing, response mapping, calling one service method. No business logic, no direct DB access, no `if` branches implementing domain rules.
- [ ] **Services** contain all business logic. No direct use of `EntityManager`, `JdbcTemplate`, or raw SQL outside repository layer.
- [ ] **Repositories** contain only persistence logic: queries, projections, specifications. No business decisions, no cross-entity orchestration.
- [ ] **Request/DTO classes** contain only field declarations and validation annotations (`@NotNull`, `@Valid`, etc.). No logic.
- [ ] **Response/DTO classes** contain only field declarations and mapping. No computed business logic embedded inside.
- [ ] No controller-to-repository direct dependency (no `@Autowired` repository in controller).
- [ ] No circular layer dependencies detected.
- [ ] Domain/entity classes do not leak into API response layer without a mapping step.

---

### 2. SOLID Principles

- [ ] **SRP** — Each class has one clearly stated reason to change. Flag "god services" with 500+ line methods or 10+ injected dependencies.
- [ ] **OCP** — Business rules extensible without modifying existing classes (strategy, template method, polymorphism preferred over long `if-else`/`switch` chains).
- [ ] **LSP** — Subclasses/implementations honour the contract of the parent/interface. No `UnsupportedOperationException` in implementations.
- [ ] **ISP** — Interfaces are small and role-specific. No fat interfaces forcing implementors to stub methods.
- [ ] **DIP** — High-level modules depend on abstractions. Services depend on repository *interfaces*, not concrete Spring Data classes or JPA-specific types where the abstraction adds value.

---

### 3. KISS / DRY / YAGNI

- [ ] No duplicated business flows across services or modules (e.g. same contract validation logic in two services).
- [ ] No over-engineered abstractions that add complexity without a clear current use case.
- [ ] No dead code — unused methods, unused configuration keys, unused Feign clients.
- [ ] No premature generic frameworks built "for future use."

---

### 4. Module Boundaries & Bounded Contexts

- [ ] Each module owns its data — no direct cross-module DB table access.
- [ ] Module responsibilities are clearly defined and do not bleed into each other.
- [ ] Inter-module communication goes through Feign clients or Kafka events — not shared utility classes that contain domain logic from another bounded context.
- [ ] Shared kernel (common library) is lean: only pure utilities, DTOs for inter-service contracts, and constants. No business logic in shared libs.
- [ ] Domain models (entities, aggregates) are not shared across module boundaries. Each module maps its own view.

---

### 5. Layer Dependency Rules

- [ ] No controller → repository direct access.
- [ ] No service → controller reverse dependency.
- [ ] No cross-service direct `@Autowired` injection — only via Feign or Kafka.
- [ ] Utility/helper classes do not implicitly embed business logic that should live in services.

---

### 6. Transactions

- [ ] **No nested transactions** (no `@Transactional` method calling another `@Transactional` in a way that relies on `REQUIRES_NEW` without explicit intent documented).
- [ ] **Read/write separation** — read-only operations annotated `@Transactional(readOnly = true)`.
- [ ] Transaction boundaries are at the service method level, never at controller or repository level.
- [ ] No transaction spanning across Feign client calls or Kafka producer calls (distributed transaction anti-pattern).
- [ ] Long-running transactions identified — flag any that call external services inside a transaction boundary.

---

### 7. Camunda / BPMN Rules

- [ ] **Delegates are thin** — no complex business logic inside `JavaDelegate` implementations. Delegates must only: extract variables, call a service method, set output variables.
- [ ] No database queries directly inside delegates (must go through service layer).
- [ ] Process variables typed correctly — no raw `Object` casting without guards.
- [ ] No hard-coded process definition keys or task keys as magic strings without constants.
- [ ] Error boundary events and compensation handlers defined for critical business paths.
- [ ] Camunda service tasks do not span transactions with other DB operations in a way that risks inconsistency.

---

### 8. Kafka / Event-Driven Design Quality

- [ ] **Topic naming consistency** — follows the project convention defined in `custom-rules.md`.
- [ ] Consumers implement **idempotent processing** — duplicate message delivery does not cause double-processing.
- [ ] No business logic directly inside `@KafkaListener` methods — delegate to service layer.
- [ ] Dead letter topic (DLT) strategy exists for failed messages.
- [ ] Producer and consumer schema compatibility — no breaking payload changes without versioning.
- [ ] Event ordering assumptions are documented where they exist.
- [ ] At-least-once vs exactly-once semantics explicitly chosen and implemented correctly per topic.
- [ ] No Kafka consumer committing offset before processing completes (risk of data loss).

---

### 9. Configuration & Secrets

- [ ] **No credentials, passwords, tokens, or secrets** in `application.yml`, `application.properties`, or any config file in the repository. All secrets must be injected via environment variables or a secret manager (Vault).
- [ ] No environment-specific values hardcoded (URLs, IPs, hostnames) — must be in environment-specific profiles.
- [ ] Spring profiles (`dev`, `stage`, `prod`) used correctly and consistently.
- [ ] Feature flags externalised, not compiled into code as constants.
- [ ] Redis keys and TTL values externalised, not magic numbers in code.

---

### 10. API Design Consistency

- [ ] Uniform REST naming convention across all controllers (noun-based, plural resources).
- [ ] API versioning strategy is consistent (`/api/v1/...`).
- [ ] HTTP status codes are semantically correct (no `200` for errors, no `500` for validation failures).
- [ ] Error response structure is uniform across all services (same JSON shape for errors).
- [ ] Idempotency keys used where needed (POST operations that create resources with financial implications: IPC, KS2, KS3, contract payments).
- [ ] Pagination (`Pageable`) used for all list endpoints — no unbounded collection returns.

---

### 11. Error Handling Strategy

- [ ] Global exception handler (`@RestControllerAdvice`) present and handles all exception types explicitly.
- [ ] No silent fails — no caught exceptions logged and swallowed without re-throw or compensating action.
- [ ] No generic `catch (Exception e)` without justification.
- [ ] Business exceptions are domain-named (e.g. `ContractNotFoundException`, `IpcCalculationException`) — not raw `RuntimeException`.
- [ ] Feign client errors handled explicitly — not letting `FeignException` propagate raw to the client.
- [ ] Kafka processing errors handled — not letting consumer crash loop without DLT.

---

### 12. Documentation Completeness

- [ ] All public service interface methods have Javadoc: purpose, parameters, return value, thrown exceptions.
- [ ] All entity classes have class-level Javadoc describing the domain concept they represent.
- [ ] All Kafka topics documented (name, schema, producer service, consumer service, semantics).
- [ ] All Camunda processes have a README or header comment: business goal, trigger, happy path, error paths.
- [ ] Feign client interfaces documented — what external service they call and under what conditions.
- [ ] Non-obvious configuration properties documented with comments.

---

### 13. Observability

- [ ] Structured logging using SLF4J with MDC for `correlationId` / `requestId` in all services.
- [ ] No `System.out.println` or raw `printStackTrace` in production code.
- [ ] Log levels used correctly: `DEBUG` for diagnostic details, `INFO` for business events, `WARN` for recoverable issues, `ERROR` for failures requiring attention.
- [ ] No sensitive data (personal data, financial values in plain text, tokens) in log messages.
- [ ] Micrometer metrics / Spring Actuator endpoints configured and meaningful.
- [ ] Distributed tracing propagation (e.g. Sleuth / OTEL) through Feign calls and Kafka message headers.
- [ ] Kafka consumer lag monitoring considered.

---

### 14. Security

- [ ] All endpoints secured with Keycloak — no unauthenticated access to business endpoints.
- [ ] Role-based access control (`@PreAuthorize`, `@Secured`) applied at service or controller level — not mixed randomly.
- [ ] No JWT secrets hardcoded.
- [ ] MinIO access uses dedicated service accounts with least privilege.
- [ ] No user-controlled input used directly in JPQL/HQL queries (SQL injection risk even in JPA).
- [ ] File upload endpoints validate MIME type and size — not trusting client-provided content type.
- [ ] No sensitive business data exposed in URLs (query params visible in logs).

---

### 15. Performance

- [ ] **N+1 query problem** — Hibernate lazy loading not triggering N+1 in loops. Use `JOIN FETCH`, `@EntityGraph`, or batch fetching where needed.
- [ ] All list endpoints use `Pageable` — no `findAll()` without pagination on large tables.
- [ ] Heavy queries use projections (Spring Data Projections or DTOs) — not loading full entity graph when only 2 fields needed.
- [ ] Redis cache used where appropriate for expensive, frequently-read, slowly-changing data.
- [ ] Feign client timeouts configured — no default infinite timeout.
- [ ] DB indexes exist for all foreign keys and frequently filtered columns (verify via migration scripts).
- [ ] No synchronous Feign calls in loops — batch where possible.

---

### 16. Resilience & Fault Tolerance

- [ ] Feign clients have **retry** and **timeout** configured.
- [ ] Fallback strategies defined — what happens when a downstream service is unavailable.
- [ ] Kafka consumer retry with back-off configured.
- [ ] Graceful degradation: can the service partially function if Redis or MinIO is temporarily unavailable?
- [ ] No unbounded retry loops that could amplify failure.

---

### 17. Concurrency & Consistency

- [ ] Race conditions identified in financial operations (IPC amounts, contract values, KS2/KS3 approvals).
- [ ] Optimistic locking (`@Version`) used for entities that can be modified concurrently.
- [ ] No shared mutable state in singleton Spring beans.
- [ ] Kafka consumer partition assignment considered when order matters.
- [ ] Distributed locking (Redis-based) used where needed for operations that must be serialised across instances.

---

### 18. Data Model Quality

- [ ] Entity boundaries match domain aggregates — no massive entities with unrelated concerns.
- [ ] No DTO/entity leakage — entities not used as API responses directly.
- [ ] DB relationships mapped correctly (no `List<String>` where a proper join table is needed).
- [ ] Soft delete implemented consistently with restore where used.
- [ ] Audit fields (`createdAt`, `updatedAt`, `createdBy`) on entities where required by the domain.
- [ ] No anemic domain model — domain objects should contain domain logic where meaningful, not just getters/setters.

---

### 19. Database Migrations & Backward Compatibility

- [ ] Flyway/Liquibase migrations are safe: no destructive changes without multi-step migration.
- [ ] Column renames done as add-new + migrate + remove-old, not direct rename.
- [ ] No migration that locks large tables in production (no `ALTER TABLE ... ADD COLUMN NOT NULL` without a default on large tables).
- [ ] API contract changes versioned — no breaking changes to existing `/v1/` endpoints.
- [ ] Kafka event schema changes backward compatible — or a versioning/migration strategy is in place.

---

### 20. Testability

- [ ] Service layer is unit-testable without Spring context (constructor injection preferred over field injection for testability).
- [ ] Repository layer has integration tests using Testcontainers.
- [ ] Kafka consumers and producers have integration tests.
- [ ] No untestable patterns: `new` inside service methods for stateful objects, `static` utility calls for domain logic.

---

### 21. Scalability

- [ ] All services are **stateless** — no in-memory state that differs between instances.
- [ ] Session state, if any, is stored in Redis — not in-memory.
- [ ] Kafka consumer group IDs consistent and correct — scaling consumers works correctly.
- [ ] No single-threaded bottlenecks in high-volume flows.
- [ ] Potential hotspots identified (e.g. a single table written to by every service).

---

### 22. Domain Invariants

- [ ] Critical business rules (e.g. "IPC cannot be approved without a completed BoQ", "KS3 requires approved KS2") enforced in the domain/service layer — not only in the UI or controller.
- [ ] No important invariant enforced only by a database constraint without a corresponding service-level check and meaningful error.
- [ ] FIDIC and KazStandard calculation rules isolated in dedicated domain services — not scattered across multiple services.

---

### 23. Technical Debt & Architecture-Level Code Smells

- [ ] **God service** — single service class responsible for too many unrelated domain concepts.
- [ ] **Anemic domain model** — entities are pure data bags, all logic in service layer as procedural code.
- [ ] **Cyclic dependencies** between modules or services (A calls B calls A).
- [ ] **Duplicated business flows** — same workflow implemented in multiple services.
- [ ] **Stringly-typed** configuration or domain values — use enums or value objects.
- [ ] **Magic numbers/strings** without named constants.

---

### 24. Compliance with Custom Project Rules

Apply every rule defined in `custom-rules.md`. Flag any violation with rule ID reference.

---

## 📤 Output Format

Produce the report in the following structure.

---

### Executive Summary

A 5–10 sentence narrative of the overall architectural health. Mention the most critical systemic risk, the most positive pattern observed, and the top 3 areas requiring immediate attention.

---

### Findings

Each finding must follow this exact template:

```
---
ID: ARCH-<sequential number, e.g. ARCH-001>
Severity: CRITICAL | HIGH | MEDIUM | LOW | INFO
Module: <module name, e.g. fidic, project-service, bpmn>
Layer: <controller | service | repository | entity | config | kafka | camunda | cross-cutting>
File(s): <relative path(s) to the file(s), e.g. src/main/java/kz/.../FidicIpcService.java>
Location: <class name, method name, line range if identifiable>
Category: <one of: Clean Architecture | SOLID | Transactions | Kafka | Camunda | Config/Secrets | API Design | Error Handling | Documentation | Observability | Security | Performance | Resilience | Concurrency | Data Model | Migrations | Testability | Scalability | Domain Invariants | Tech Debt | Custom Rule>
Rule Ref: <checklist section number, e.g. §6 Transactions, or custom rule ID, e.g. CR-03>

Problem:
<Clear explanation of what is wrong and WHY it is a problem architecturally or from a system design perspective. Include the risk or consequence if left unaddressed. Be specific — reference actual class/method names.>

Evidence:
<Concrete code reference or pattern observed that triggered this finding. Quote a short snippet or describe the exact structure. Do not paste entire files.>

Recommendation:
<High-level description of how to improve. NOT implementation code. Describe the approach, pattern, or architectural change needed. Reference a known pattern by name if applicable (e.g. "apply Saga pattern", "extract to a dedicated DomainEventPublisher", "use optimistic locking via @Version").>

Effort: <XS | S | M | L | XL>
Impact: <description of what improves when this is fixed>
```

---

### Findings Summary Table

After all findings, produce a markdown table:

| ID | Severity | Module | Category | Effort | Title (one line) |
|---|---|---|---|---|---|
| ARCH-001 | CRITICAL | fidic | Transactions | M | Nested @Transactional in IpcApprovalService |
| ... | | | | | |

---

### Architecture Health Score

Score each domain from 1 (critical issues) to 5 (excellent):

| Domain | Score | Key Observation |
|---|---|---|
| Layered Architecture | /5 | |
| SOLID & Design Principles | /5 | |
| Module Boundaries | /5 | |
| Transactions | /5 | |
| Kafka / Event Design | /5 | |
| Camunda / Workflow | /5 | |
| Security | /5 | |
| Performance | /5 | |
| Resilience | /5 | |
| Observability | /5 | |
| Testability | /5 | |
| Documentation | /5 | |
| **Overall** | **/5** | |

---

### Not Reviewed / Gaps

List any areas you could not fully assess due to missing context (missing files, lack of migration scripts, no Kafka schema registry access, etc.).

---

### Positive Observations

List 3–7 things the team is doing well architecturally. Be specific.

---

## ⚙️ Agent Behaviour Instructions

- **Be specific.** Vague findings like "this service is too complex" are not acceptable. Name the class, method, and pattern.
- **Be proportionate.** A CRITICAL severity means there is a real systemic risk (data loss, security breach, production outage, financial miscalculation). Reserve it accordingly.
- **Do not duplicate Sonar findings.** If a finding is purely a code style, unused import, or naming convention issue that Sonar would catch, skip it unless it has architectural significance.
- **Cross-module findings are high value.** A pattern that appears in 5 modules is more important than a single-file issue.
- **Financial domain = higher bar.** Any finding affecting IPC calculation, KS2/KS3 approval, contract value, or FIDIC price adjustment automatically gets severity elevated by one level due to financial risk.
- **When in doubt about intent, state the assumption** and flag it as a question for the team.
- **Output language:** English throughout the report.
- **Do not truncate the report.** If there are 40 findings, output all 40.
