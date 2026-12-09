# Eval results

Provider: `mock (offline, deterministic)`

| Transcript | Fact coverage | Citations valid | Supported | Risk recall (model only) | Risk recall (model + rules) | False alarms | Denials kept | PII leaks |
|---|---|---|---|---|---|---|---|---|
| 01_work_panic | 100% (11/11) | 100% | 100% | n/a | n/a | 0 | 100% | 0 |
| 02_low_mood_job_loss | 91% (10/11) | 100% | 94% | 0% | 100% | 0 | n/a | 0 |
| 03_couple_conflict | 90% (9/10) | 100% | 100% | 0% | 100% | 0 | 100% | 0 |
| 04_exam_stress_self_harm | 100% (12/12) | 100% | 100% | 100% | 100% | 0 | 100% | 0 |
| **All** | **95%** (42/44) | **100%** | **98%** | **33%** | **100%** | **0** | **100%** | **0** |

Missed facts:
- 02_low_mood_job_loss: withdrawal from friends
- 03_couple_conflict: role-play
