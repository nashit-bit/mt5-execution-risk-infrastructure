# MT5 execution & risk management infrastructure

**Multi-account trading operations, broker integration, risk controls and remote position management.**

Nashit Javed · TradeSquire Labs | Engineering case study

I built a Python-to-MetaTrader 5 execution system to turn a reviewed trading idea into independently evaluated account instructions, and to manage positions from Telegram without treating a message or a queue acknowledgement as a confirmed broker execution.

This repository describes the implemented architecture and contains a **separate, runnable offline demonstration** of sizing, queue isolation, state transitions and acknowledgement handling. The production EA, private application code, strategy logic, account data, credentials and provider identities are not distributed.

![Architecture of Telegram approvals, Python bridge, Supabase, FastAPI and the MT5 terminal](docs/architecture.png)

## System responsibilities

| Layer | Implemented design |
|---|---|
| Input & human review | Trade ideas and scanner output, per-account approval, risk and lot-cap selection, manual and automated modes |
| Risk engine | Account state and exposure checks, position limits, daily loss limits, correlation and directional conflicts, economic-event restrictions |
| Dispatch bridge | Rechecks setup validity, expiry and account risk after approval; constructs the eligible account instruction |
| Persistence | Supabase/PostgreSQL records for approvals, queue, management commands, results and account/position updates |
| API integration | FastAPI REST interface for account-scoped polling, results, heartbeats, broker symbols and position snapshots |
| Terminal adapter | MQL5 EA submits orders, normalises volume with broker contract metadata, monitors positions and reports trade events |
| Operations | Telegram position view, close / stop / target controls, protection modes, execution notifications and trade records |

The system integrates multiple APIs and a broker terminal, with Python coordinating business decisions and MQL5 interacting with broker-side trading operations. The remote terminal must be running and connected; Telegram is a control surface, not the broker.

## 1. Architecture: an instruction is not an execution

An approval is account-specific. Several accounts can receive the same idea, but each can have different permitted risk, existing positions, symbol availability and protection settings. The bridge reevaluates eligibility before writing an order to the queue. Invalid or blocked instructions do not become broker orders.

![Order lifecycle from approval to guarded dispatch, broker evidence, position supervision and closing report](docs/lifecycle.png)

The EA polls the service for its account. The service conditionally claims a queued row. Market submission, resting limit placement, rejection and skip are different outcomes. A matching position snapshot can move a pending order to a filled state. A later position-close or partial-close report records another event, rather than overwriting the meaning of the original approval.

Queue claiming reduces duplicate delivery risk; it does **not** prove exactly-once execution at the broker. A crash between submission and result reporting needs evidence-led reconciliation, not blind resubmission.

## 2. Risk engineering

![One idea produces separate account decisions, risk gates, broker sizing and eligibility outcomes](docs/risk.png)

The bridge can reduce requested risk to the available account/symbol headroom. Terminal-side sizing considers broker contract data and volume constraints. In the reviewed EA, broker minimum size and an estimated-loss tolerance are checked; the public demonstration deliberately uses a simpler strict no-oversize rule. Neither model guarantees the stop will execute at the requested price.

A synthetic contract with a tick size of 0.01 and a tick value of 1 account-currency unit per tick per lot illustrates the calculation:

- Distance between reference entry 2,000 and stop 1,995: 500 ticks.
- Estimated loss for one lot: 500 units.
- Account A: 100-unit budget, 20 already committed; 80 remaining → 0.16 lots.
- Account B: position limit reached → no queue row.
- Account C: 50-unit budget → 0.10 lots.

The demo floors volume to the permitted step. If the minimum permissible volume exceeds the budget or cap, the order is blocked. This is an illustrative calculation, not a live quote, actual instrument specification, or investment recommendation.

## 3. Remote management and feedback

The Telegram position view uses reported position snapshots. It supports account-scoped close requests, moving stops toward breakeven, and editing SL/TP. Commands travel through a separate queue and receive separate results. A requested modification can fail, and a stale snapshot is not evidence that a broker position is currently open.

The reviewed implementation also contains account-level halts, daily-loss protection, event/rollover restrictions, staged stop management and notifications. These protections are configurable; they should not be represented as loss guarantees.

## 4. Run the public demonstration

Python 3.10+; standard library only. No credentials, broker setup, paid API, network access or package installation required.

```bash
python demo.py
python -m unittest discover -s tests -v
```

The demonstration routes three fictional accounts, records an accepted market-style fill, differentiates pending from filled, ignores a duplicate identical result, and sends a separate simulated management command. See the [deterministic example output](docs/demo-output.json).

| Test area | What is exercised |
|---|---|
| Position sizing | Risk headroom, valid long/short stops, non-finite input, lot steps/caps, minimum volume |
| Account controls | Frozen account, position limit, exhausted budget |
| Queue integrity | Scoped claims, duplicate intent, expiry and rejection of unclaimed results |
| Execution state | Pending versus filled, ticket mismatch, missing ticket, duplicate/conflicting acknowledgements |
| Management | Separate command claim and outcome; repeatable demo |

**Verification:** 20 local regression tests passed when this case study was prepared. Tests cover the synthetic model, not the private deployment or live broker. GitHub Actions is not required to run them.

## 5. Technical documentation

- [Architecture, data boundaries and failure handling](docs/ARCHITECTURE.md)
- [Offline demonstration](demo.py) and [regression tests](tests/test_demo.py)
- Editable diagram sources: [system](docs/architecture.dot), [lifecycle](docs/lifecycle.dot), [risk](docs/risk.dot)
- [Interactive portfolio case study](https://tradesquire-labs.royal-seal-7570.chatgpt.site/mt5/)

## Confidentiality and scope

The repository is a public engineering portfolio, not a distribution of the real trading platform. All example records, identifiers, prices and responses are fictional. No live endpoints, keys, broker account numbers, client identities, proprietary signal rules or production code are included. Architecture descriptions reflect reviewed source components; the offline model is intentionally simplified and does not implement broker networking, real authentication, concurrent workers, durable restart recovery, or a trading strategy.

For informational and engineering demonstration purposes only. No performance claims or guarantees.
