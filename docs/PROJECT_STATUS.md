# Project status

Baseline: 2026-10-28. **Current milestone: M0 (in progress).**

## Confirmed by the user

- No prior AWS or Snowflake account has ever been created.
- GitHub account `daworld10`; repository `flowledger` created by the user.
- $0 out-of-pocket policy, no always-on public demo, synthetic data only.
- The user will personally enter any card details required at account signup.
- The laptop is university-owned: browser access only, no servers, no stored secrets.

## Not yet confirmed

- Personal email for accounts and university acceptable-use check (D020).
- Actual AWS and Snowflake eligibility, credits, and expiry (no account exists yet).

| Area | State | Evidence |
|---|---|---|
| Scope and design baseline | Planned | Documents only |
| Cost and eligibility worksheet | Draft | docs/COST_AND_TRIAL_PLAN.md; prices from third-party listings, not verified in a console |
| GitHub repository | Verified | Repo exists, is private (checked via GitHub API 2026-10-28), and the Claude session can read and push to it; first docs commit pushed |
| AWS account and infrastructure | Not started | None |
| Snowflake account | Not started | None (activation deferred until after M4) |
| Code, tests, CI | Not started | None |
| Credit use and performance | Not measured | None |

## Next actions

1. User confirms personal email and university policy check.
2. Walk through data contracts one decision at a time: USD cents, payment lifecycle, event envelope, topic keys, first vertical slice.
3. Approve the final cost worksheet before any AWS signup.

## Session update template

Date / milestone / branch+commit / action / actual evidence / observed cost or balance / result / blockers / next small task / required approval / shutdown state.

## Status vocabulary

Planned: design only. Implemented: code or configuration exists. Verified: acceptance evidence exists. Blocked: unmet dependency recorded. Deferred: explicit user-approved decision.
