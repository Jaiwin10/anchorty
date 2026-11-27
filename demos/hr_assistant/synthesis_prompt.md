# Synthesis prompt — HR policy document set

The three documents in `documents/` (and the changed leave policy in `documents_v2/`) are **synthetic**. They were
written by an LLM from the prompt below and are committed as `scripts/build_demo_documents.py`, which renders them to
PDF/DOCX deterministically. Every organisation, person, address and figure is fictional.

## Prompt used

> You are writing internal HR documents for a fictional ship-management company, "Meridian Fleet Services", which has
> shore offices in Singapore, Mumbai and Rotterdam. Write three documents in a realistic corporate register:
>
> 1. **Leave Policy for Shore Staff** (policy HR-POL-004, version 3.2, effective 1 January 2026): scope (shore staff only;
>    seafarers are covered by a collective agreement), annual leave entitlement and accrual, probation limit, notice
>    periods, carry-forward limit and deadline, encashment rule, sick leave with certificate rules, hospitalisation leave,
>    maternity/paternity/adoption leave, compassionate and marriage leave, unpaid leave, public holidays, helpdesk contact.
> 2. **Salary and Payroll Procedures** (procedure HR-PRO-011): pay date and weekend rule, payslips, overtime eligibility
>    and rates with a grade table, salary advance, annual review, bank-detail changes, expense reimbursement, final settlement.
> 3. **Employee Benefits Handbook, 2024 Edition**: allowances table, learning budget and study leave, provident fund,
>    long-service awards, and a short "leave at a glance" table.
>
> Use concrete numbers everywhere (days, percentages, amounts, deadlines). Keep each document under 700 words.
>
> Deliberately include two realistic quality problems that real HR corpora have, without pointing them out:
> - **version drift**: the 2024 benefits handbook's leave table states an annual-leave entitlement that differs from the
>   current 2026 leave policy (the handbook says the policy prevails);
> - **a documentation gap**: medical and dental insurance is mentioned, but coverage limits and the claims procedure are
>   in a separate insurer document that is not part of the set.

## Regression-mode variant (`documents_v2/`)

> Produce version 3.3 of the leave policy, effective 1 July 2026, identical except: annual leave becomes 25 working days,
> up to 8 days may be carried forward, and the carry-forward deadline moves to 30 June. Leave the other two documents unchanged.

## Why these properties matter for the demonstration

- The **gap** (insurance) lets the groundability guard show that it flags unsupported requirements instead of letting the
  agent hallucinate them.
- The **contradiction** (24 vs 22 days) gives Undertow a real cross-document conflict to detect, test and harden against.
- The **v2 change** lets regression mode separate genuine agent regressions from tests made stale by a policy change.
