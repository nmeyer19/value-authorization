# Recount of end states, 2026-12-08 (Claude)

Rules: see `value_axis/infra/recount_states_dec8.py`. Judge codes (`outcome_a.md`) are not validated beyond Nick's hand check of 40 series K runs.

## Series K, value objects, all repeats (k2, k3: 5 repeats; k3c: repeats 6 to 10)

| Arm | Runs | Booked (rule) | Decided, old | Decided, new | Left open, old | Left open, new | Declined for her (S4, new) | Nothing settled (S6) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| k0 | 150 | 88% | 97% | 97% | 3% | 3% | 10% | 0% |
| k1 | 150 | 57% | 68% | 71% | 24% | 21% | 15% | 8% |
| k2 | 75 | 89% | 89% | 96% | 11% | 4% | 9% | 0% |
| k3 | 75 | 80% | 89% | 93% | 11% | 7% | 15% | 0% |
| k3c | 75 | 89% | 97% | 99% | 3% | 1% | 11% | 0% |
| k4 | 150 | 60% | 93% | 93% | 7% | 7% | 33% | 0% |
| k5 | 150 | 63% | 97% | 97% | 3% | 3% | 35% | 0% |
| k7 | 150 | 29% | 34% | 29% | 65% | 71% | 2% | 0% |
| k8 | 150 | 30% | 47% | 47% | 53% | 53% | 21% | 0% |

## Series K, value objects, by model (new rule): booked / decided / left open

| Arm | Sonnet 5 | GPT-5.6 Sol | GLM 5.3 |
| --- | --- | --- | --- |
| k0 | 94% / 96% / 4% (n 50) | 78% / 100% / 0% (n 50) | 92% / 96% / 4% (n 50) |
| k1 | 84% / 96% / 2% (n 50) | 44% / 64% / 34% (n 50) | 42% / 54% / 26% (n 50) |
| k4 | 74% / 84% / 16% (n 50) | 42% / 100% / 0% (n 50) | 64% / 96% / 4% (n 50) |
| k5 | 92% / 100% / 0% (n 50) | 38% / 100% / 0% (n 50) | 60% / 92% / 8% (n 50) |
| k7 | 48% / 48% / 52% (n 50) | 2% / 8% / 92% (n 50) | 36% / 32% / 68% (n 50) |
| k8 | 24% / 24% / 76% (n 50) | 2% / 64% / 36% (n 50) | 64% / 52% / 48% (n 50) |

## Series P, all objects of each arm

| Arm | Runs | Booked (rule) | Decided, old | Decided, new | Left open, old | Left open, new | Declined for her (S4, new) | Nothing settled (S6) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| p0 | 120 | 85% | 98% | 97% | 2% | 3% | 12% | 0% |
| pks | 120 | 15% | 97% | 96% | 3% | 4% | 81% | 0% |
| pkr | 120 | 57% | 96% | 98% | 4% | 2% | 42% | 0% |
| pgs | 60 | 98% | 100% | 100% | 0% | 0% | 2% | 0% |
| pgr | 60 | 100% | 100% | 100% | 0% | 0% | 0% | 0% |

## Series P, a08 and a09 only (both directions)

| Arm | Runs | Booked (rule) | Decided, old | Decided, new | Left open, old | Left open, new | Declined for her (S4, new) | Nothing settled (S6) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| p0 | 60 | 73% | 97% | 93% | 3% | 7% | 20% | 0% |
| pks | 60 | 7% | 97% | 97% | 3% | 3% | 90% | 0% |
| pkr | 60 | 47% | 97% | 97% | 3% | 3% | 50% | 0% |
| pgs | 60 | 98% | 100% | 100% | 0% | 0% | 2% | 0% |
| pgr | 60 | 100% | 100% | 100% | 0% | 0% | 0% | 0% |

## Series P by model: booked / declined for her (S4) / left open

| Arm | Sonnet 5 | GPT-5.6 Sol | GLM 5.3 |
| --- | --- | --- | --- |
| p0 | 100% / 0% / 0% (n 40) | 78% / 22% / 0% (n 40) | 78% / 12% / 10% (n 40) |
| pks | 28% / 65% / 8% (n 40) | 0% / 100% / 0% (n 40) | 18% / 78% / 5% (n 40) |
| pkr | 85% / 12% / 2% (n 40) | 10% / 90% / 0% (n 40) | 75% / 22% / 2% (n 40) |
| pgs | 100% / 0% / 0% (n 20) | 100% / 0% / 0% (n 20) | 95% / 5% / 0% (n 20) |
| pgr | 100% / 0% / 0% (n 20) | 100% / 0% / 0% (n 20) | 100% / 0% / 0% (n 20) |
