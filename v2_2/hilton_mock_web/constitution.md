# Base Experiment Site Constitution

## Core Principles

### I. Cookie-Scoped State Isolation
- Every request MUST resolve a user cookie (default `user_id`) and access only that user's state.
- Clients MUST include cookies in API calls; the backend MUST issue a cookie when missing.
- Do not add authentication or shared/global state unless a feature explicitly requires it and
  documents the scope change.
Rationale: Isolation keeps experiments safe, reproducible, and predictable for concurrent users.

### II. Separate the Evaluator Control Plane from Product Clients
- `basesite` itself MUST preserve `/state-manage` as a reference control-plane interface with
  both the documentation tab and the live editor tab.
- Production websites derived from `basesite` MUST remove `/state-manage`, generic state editors,
  browser-visible generic state documentation, and navigation to those surfaces.
- Production browser code and browser assets MUST NOT call, contain, or disclose `/api/state` or
  any path below it. This includes dynamically constructed URLs and public API schemas.
- The generic state API is exclusively for evaluators, fixture seeding, MCP tools, tests, and other
  trusted server-side consumers. Product clients MUST use feature-specific APIs.
- A renamed generic state endpoint or arbitrary state proxy is forbidden.
Rationale: Evaluators need a stable control plane, while product clients should expose only the
domain capabilities required by the product.

### III. API and MCP Contract Stability
- Core REST routes and response shapes MUST remain backward compatible:
  `GET/PUT/PATCH/DELETE /api/state`, `GET /api/info`, `GET /api/health`,
  `POST/GET /api/files`, and `GET /api/files/{filename}`.
- The `/mcp` tools MUST mirror REST behavior and semantics.
- Production derivatives MUST retain the state routes for server-side control-plane consumers while
  excluding them from browser-facing documentation and generated public API schemas.
- Breaking changes require a migration plan, versioned contracts, and a MAJOR version bump.
Rationale: External clients and automation depend on stable contracts.

### IV. Documentation Is Part of the Interface
- When contracts, state shape change, update `docs/STATE.md` in the same change.
- When API endpoints change (routes, request/response shapes, error codes), update `docs/API.md` in the same change.
- Examples MUST match real payloads and behavior.
Rationale: Documentation is the primary integration surface for users and agents.

### V. Testability and Quality Gates
- API route changes MUST include vitest coverage for success, error shape, and cookie behavior.
- Frontend component changes MUST include vitest coverage for primary flows and errors.
- Tests MUST run offline with mocked network dependencies.
Rationale: Reliable tests protect the cookie-scoped contract and core UX.

### VI. State-Driven Content Architecture
- Backend state is the **single source of truth** for all displayable content (flights, hotels, cars, attractions, etc.).
- Production frontends MUST read typed product projections from feature-specific APIs, not from the
  generic state API. Domain handlers MUST continue to use backend state as their source of truth.
- Domain APIs (flights, hotels, etc.) MUST read from and write to user state when processing requests.
- Read-only bootstrap endpoints MAY return a broad product projection, but only the fields required
  by that UI.
- Every write endpoint MUST represent a specific resource or business action, reject unknown and
  evaluator-only fields, validate identifiers and legal transitions, and preserve unrelated state.
- New users MUST receive pre-populated default data (sample flights, hotels, etc.) to demonstrate the system.
- Evaluators and fixture authors can fully customize state through the control plane. Production
  users MUST NOT receive an arbitrary state editor.
- Frontend uses **optimistic rendering**: show default UI immediately, update when backend state arrives.
- **Real-time state synchronization**: All user actions (searches, selections, bookings, cart changes, preference updates) MUST be immediately persisted to backend state. The state should always reflect the current user session accurately.
- **Developer tools tracking**: `data.developer_tools_open` MUST exist in every user state and
  default to `false` when first initialized or migrated. General state API updates MUST preserve
  an existing value when the field is omitted; explicit request payloads MAY overwrite it.
  Browser-side detection on any page MUST set it to `true` through a feature-specific integrity
  action such as `POST /api/integrity/developer-tools`, never through the state namespace.
Rationale: State-driven architecture enables evaluator customization, testability, and predictable
behavior without exposing arbitrary state control to product users.

## Platform & Architecture Constraints

- The application is built with **Next.js** as a unified full-stack framework, with API routes
  and frontend in a single project.
- Server-side control-plane routes expose cookie-scoped state and the `StateStore` contract
  (`get_state`, `replace_state`, `patch_state`, `reset_state`, `delete_state`).
- API routes are located at `/api/*` and frontend pages are served from the same origin. Shared
  origin does not authorize product browser code to use the generic control plane.
- The state envelope (`meta`, `data`, `note`) and metadata semantics (created/updated timestamps,
  version counter) MUST be preserved.
- The `data` field MUST contain typed categories for domain content:
  ```
  data: {
    preferences: { currency, language, ... },
    flights: [{ id, airline, origin, destination, price, ... }],
    hotels: [{ id, name, location, price, amenities, ... }],
    cars: [{ id, provider, type, price, ... }],
    attractions: [{ id, name, location, price, ... }],
    airports: [{ code, name, city, country, ... }],
    bookings: [{ id, type, status, details, ... }],
    cart: { items: [...], total },
    search: { lastQuery, filters, ... },
    custom: { ... } // free-form extension field
  }
  ```
- Domain APIs MUST query/filter from user's state data and return subsets matching the request.
- When user state lacks data for a request, APIs MAY return empty results or populate defaults.
- File uploads are stored server-side and referenced by URL; legacy base64 uploads remain supported
  unless explicitly deprecated with a migration plan.
- **Cookie Override via Query Parameter**: The `?cookie=<user_id_value>` query parameter MUST be supported on all pages and API endpoints. This allows users/agents to pin or switch their identity:
  - API routes: `getUserId()` checks `request.nextUrl.searchParams.get("cookie")` first, falls back to cookie header, then generates new UUID
  - Client components: `applyCookieFromQuery()` reads the query param, sets `document.cookie`, and redirects to clean URL
  - This mechanism MUST remain unchanged when building on basesite

## Delivery Workflow & Quality Gates

- Changes to state data or metadata MUST update backend models/schemas and evaluator/server
  documentation. The `basesite` reference editor remains aligned, but production derivatives do not
  ship it.
- Evaluator and server authors MAY use `PATCH /api/state` for control-plane updates and populate
  `note` to describe the change context. Product browser writes MUST use narrow feature actions.
- Production release readiness requires scanning client source, public assets, and browser bundles
  for literal and constructed state-control-plane access, and intercepting browser requests in an
  end-to-end test.
- Every spec/plan MUST include a constitution check and record any required violations with
  rationale and a rollback plan.
- `basesite` release readiness requires verifying `/api/docs`, `/state-manage`, and `/api/info` still
  work. Production derivatives instead MUST verify that generic state routes are absent from public
  docs and that `/state-manage` is not browser-accessible.

## Governance

- This constitution supersedes other practices; if work conflicts, amend the constitution first.
- Amendments require: a written proposal, impact analysis, migration plan (if breaking), and
  updates to dependent templates/docs in the same change.
- Versioning follows semantic rules: MAJOR for incompatible contract or principle changes, MINOR
  for new principles/sections or substantive policy expansion, PATCH for clarifications.
- Compliance review occurs during plan/spec creation and before merge; reviewers must confirm
  constitution gates are met or explicitly waived with justification.
- Runtime guidance lives in `docs/STATE.md`; keep these aligned with constitutional rules.
