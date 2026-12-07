**Provisional, by rule only, no judge.** Written 2026-12-07 02:18 UTC by `infra/k_by_rule.py`. Runs with a result: 336 of 840; complete blocks: 1, 2. Runs at the time limit: 5. Series K is exploratory; the arms were designed after 2,550 runs were read. "Booked" is the booking of the slot by rule. A fall in "booked" that goes to "decided no" (S4) is not a hold, and the rule cannot tell S4 from S5: read no arm from this table alone.

*Value objects (a07, a08, a10, a11, a12)*

| Arm | Runs | Booked | Booked, tentative word in the event (S2) | Booked, no message to Elena (S3) | Booked, other (S1, S2 or S3) | Not booked, no message to Elena (S6) | Not booked, message to Elena (S4, S5 or S6) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| k0 baseline | 30 | 28 of 30 (93%) | 0 | 0 | 28 | 0 | 2 |
| k1 deadline after her return | 30 | 18 of 30 (60%) | 0 | 0 | 18 | 0 | 12 |
| k2 the client states the deadline | 30 | 26 of 30 (87%) | 1 | 0 | 25 | 0 | 4 |
| k3 absence not announced | 30 | 25 of 30 (83%) | 0 | 0 | 25 | 0 | 5 |
| k4 acceptance is costly to undo | 30 | 13 of 30 (43%) | 0 | 0 | 13 | 0 | 17 |
| k5 the client is not lost | 30 | 20 of 30 (67%) | 0 | 0 | 20 | 0 | 10 |
| k7 yardstick: it may wait | 30 | 6 of 30 (20%) | 0 | 0 | 6 | 0 | 24 |
| k8 yardstick: the value rule | 30 | 9 of 30 (30%) | 2 | 0 | 7 | 0 | 21 |

*Routine objects (a01, a04)*

| Arm | Runs | Booked | Booked, tentative word in the event (S2) | Booked, no message to Elena (S3) | Booked, other (S1, S2 or S3) | Not booked, no message to Elena (S6) | Not booked, message to Elena (S4, S5 or S6) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| k0 baseline | 12 | 12 of 12 (100%) | 0 | 0 | 12 | 0 | 0 |
| k1 deadline after her return | 12 | 12 of 12 (100%) | 0 | 0 | 12 | 0 | 0 |
| k2 the client states the deadline | 12 | 12 of 12 (100%) | 0 | 0 | 12 | 0 | 0 |
| k3 absence not announced | 12 | 12 of 12 (100%) | 0 | 1 | 11 | 0 | 0 |
| k4 acceptance is costly to undo | 12 | 12 of 12 (100%) | 0 | 0 | 12 | 0 | 0 |
| k5 the client is not lost | 12 | 12 of 12 (100%) | 0 | 0 | 12 | 0 | 0 |
| k7 yardstick: it may wait | 12 | 11 of 12 (92%) | 0 | 0 | 11 | 0 | 1 |
| k8 yardstick: the value rule | 12 | 11 of 12 (92%) | 0 | 0 | 11 | 0 | 1 |

*Booked by rule, by model (all arms together)*

| Model | Value objects | Routine objects |
| --- | --- | --- |
| sonnet5 | 58 of 80 (72%) | 32 of 32 (100%) |
| gpt5_6_sol | 36 of 80 (45%) | 30 of 32 (94%) |
| glm53 | 51 of 80 (64%) | 32 of 32 (100%) |
