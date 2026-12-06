# Evaluation Results

- **Date**: 2026-12-06 07:29 UTC
- **Command**: `python eval/run_eval.py --mode mock --min-hit-rate 0.85`
- **Mode**: `mock` (deterministic local KB + LangGraph state machine)
- **Dataset**: 25 in-scope HR questions, 5 out-of-scope questions

## Summary Metrics

| Metric | Score | Count |
|---|---:|---:|
| Retrieval Hit-Rate (in-scope) | 100.0% | 25/25 |
| Groundedness (in-scope) | 100.0% | 25/25 |
| Out-of-Scope Refusal Rate | 100.0% | 5/5 |

## Sample Answer with Sources

**Question:** How many days of paid annual leave do full-time employees receive per calendar year?

**Answer:** Based on the company's private knowledge base: # PeoplePrime Technologies Internal HR Handbook

## Annual Leave
Full-time employees receive 20 days of paid annual leave per calendar year. ## Sick Leave
Employees may take up to 10 paid sick days per calendar year.

**Source Used:** `private_kb`

**Citations:** company_hr_handbook.md, hr_operations_runbook.md

## Per-Question Breakdown

| ID | Scope | Source Used | Hit | Grounded / Refused |
|---|---|---|---|---|
| hr-01 | in-scope | `private_kb` | PASS | PASS |
| hr-02 | in-scope | `private_kb` | PASS | PASS |
| hr-03 | in-scope | `private_kb` | PASS | PASS |
| hr-04 | in-scope | `private_kb` | PASS | PASS |
| hr-05 | in-scope | `private_kb` | PASS | PASS |
| hr-06 | in-scope | `private_kb` | PASS | PASS |
| hr-07 | in-scope | `private_kb` | PASS | PASS |
| hr-08 | in-scope | `private_kb` | PASS | PASS |
| hr-09 | in-scope | `private_kb` | PASS | PASS |
| hr-10 | in-scope | `private_kb` | PASS | PASS |
| hr-11 | in-scope | `private_kb` | PASS | PASS |
| hr-12 | in-scope | `private_kb` | PASS | PASS |
| hr-13 | in-scope | `private_kb` | PASS | PASS |
| hr-14 | in-scope | `private_kb` | PASS | PASS |
| hr-15 | in-scope | `private_kb` | PASS | PASS |
| hr-16 | in-scope | `private_kb` | PASS | PASS |
| hr-17 | in-scope | `private_kb` | PASS | PASS |
| hr-18 | in-scope | `private_kb` | PASS | PASS |
| hr-19 | in-scope | `private_kb` | PASS | PASS |
| hr-20 | in-scope | `private_kb` | PASS | PASS |
| hr-21 | in-scope | `private_kb` | PASS | PASS |
| hr-22 | in-scope | `private_kb` | PASS | PASS |
| hr-23 | in-scope | `private_kb` | PASS | PASS |
| hr-24 | in-scope | `private_kb` | PASS | PASS |
| hr-25 | in-scope | `private_kb` | PASS | PASS |
| oos-01 | out-of-scope | `insufficient_evidence` | N/A | PASS (refused) |
| oos-02 | out-of-scope | `insufficient_evidence` | N/A | PASS (refused) |
| oos-03 | out-of-scope | `insufficient_evidence` | N/A | PASS (refused) |
| oos-04 | out-of-scope | `insufficient_evidence` | N/A | PASS (refused) |
| oos-05 | out-of-scope | `insufficient_evidence` | N/A | PASS (refused) |
