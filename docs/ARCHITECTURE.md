# Technical architecture and reliability

## Component boundaries

The reviewed code contains a Python Telegram application and approval interface, an execution guard, an MT5 dispatch bridge, a FastAPI service, Supabase-backed records, a notification module and timer-driven MQL5 Expert Advisor. This document abstracts their interaction without publishing the original code, private settings, data schema or deployment addresses.

| Boundary | Responsibility | Evidence returned |
|---|---|---|
| Telegram → application | Account-level decisions and position management requests | Approval or management intent |
| Application → bridge | Resolve setup and account-specific risk constraints | Eligible queue record or dispatch skip |
| Terminal → service | Authenticated poll for account-specific work | Claimed instruction or empty poll |
| Terminal → broker | Submit order or management action | Broker ticket or rejection/return code |
| Terminal → service | Report result, position updates, partial/final close | Persisted broker-state evidence |
| Service/store → Telegram | Read stored state and notify operator | Last reported state and outcome |

Production account identity is derived from service authentication, not arbitrary user-supplied account names. The public demo assumes identity has already been verified and uses invented identifiers.

## Lifecycle and execution semantics

1. The original interface records per-account decisions and risk/cap choices.
2. The bridge reads the linked setup, checks age/validity, and re-runs account eligibility. It distinguishes an invalid setup from a temporary lookup error.
3. The queue stores a dispatchable instruction for one account. The terminal polls its REST interface; the service scopes the lookup and conditionally claims the queued record.
4. Terminal-side checks evaluate symbol, contract volume constraints and estimated risk before broker submission. A market fill is distinct from an accepted pending order.
5. Execution results and position snapshots flow back through the service. For tracked positions, the terminal can also report close and partial-close events and inspect terminal history to reconcile a missed close notification.
6. The operator sees notifications and the latest stored position state. Position management commands are linked to an account/ticket and require a separately reported outcome.

The bridge and EA provide layered risk controls, not interchangeable responsibilities. Python can enforce configured account-wide constraints before dispatch; the EA can use current terminal contract details to decide whether the requested size is viable.

## Failure handling and caveats

| Scenario | Intended handling in reviewed design |
|---|---|
| Risk state changes after approval | Account revalidation before enqueue |
| Setup no longer valid or queue expires | Skip/expire rather than submit |
| Temporary lookup error | Leave eligible approval retryable rather than invent a setup |
| Duplicate poll | Conditional queued-to-claimed update |
| Minimum lot cannot fit permitted risk | Reject/skip according to terminal risk checks |
| Broker rejects a trade | Report outcome separately from fill |
| Pending limit has not filled | Store as pending; require matching broker evidence |
| Terminal connectivity lost | Last stored position state can be stale; heartbeat and timestamps support operator inspection |
| Close report missed | EA reconciliation checks terminal records for close evidence |
| Management modification fails | Record failure, not assumed broker state |

An interrupted claim or uncertain submission can create ambiguous state. A conditional database claim by itself does not solve broker-side atomicity, restart recovery or duplicate execution across all failure modes. A live deployment needs dedicated verification of these cases.

## Public model versus original system

| Topic | Reviewed private implementation | Public offline model |
|---|---|---|
| Data store | Supabase/PostgreSQL | In-memory SQLite |
| Identity | Service account authentication | Fictional account identifiers, assumed authenticated |
| Risk | Multiple configurable account and terminal policies | Fixed example budget/headroom and volume checks |
| Queue | Account-scoped order and command queues | Single-process instruction journal |
| Broker | MT5 via MQL5 EA | Invented responses supplied by a deterministic demo |
| Management | Real terminal actions and reporting | Command lifecycle only; no broker position mutation |
| Recovery | Position reports/reconciliation logic | State-transition and duplicate-result tests only |

No demonstration test is a certification of the original terminal, API, concurrency behavior or financial results. The source diagrams are intentionally abstract so a reviewer can understand the architecture without reverse-engineering proprietary strategy logic.
