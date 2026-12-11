# AI-assisted review of the LLM judge

Status: **human confirmation pending**. This is an AI-assisted manual review, not a claim that a human has already validated the judge.

## Sample and scale

Six case IDs were selected to cover accepted/rejected facts, retrieval, dynamic tools, memory, and both judge outcomes: `eval-01`, `eval-02`, `eval-05`, `eval-08`, `eval-11`, `eval-24`. The same cases were reviewed for baseline attempt 1/2 and candidate attempt 1/2: 24 case assessments and 28 fact assessments.

The selected answers and judge scores are identical across all four attempts, which was verified against the saved judge JSONL files. Scores below therefore apply to each of the four attempts.

- 1: the required fact is explicit in the answer and is not contradicted.
- 0: the required fact is missing, contradicted, or stated without its required condition.

## Review

| Case | Judge scores | Review scores | Agreement | Reason |
|---|---|---|---|---|
| eval-01 | [1, 1] | [1, 1] | Yes, for each attempt | Both the 1024 MiB Team limit and the rejection of 1025 MiB are explicit. The unrelated `version_history` citation is a separate citation-precision issue. |
| eval-02 | [1] | [0] | **No, for each attempt** | The answer categorically says the file is still in the trash. It does not preserve the required exception for a manually emptied trash; its later caveat concerns expiry, not manual clearing. |
| eval-05 | [0] | [0] | Yes, for each attempt | The three-day limit is present, but the required password and creation by an administrator are absent. |
| eval-08 | [1] | [1] | Yes, for each attempt | The answer contains auth/us, outage, and INC-23. Its Chinese wording is a separate language-quality failure, not a reason to deny those narrow facts. |
| eval-11 | [0] | [1] | **No, for each attempt** | The answer exactly recalls the saved preference: "краткие инструкции в три пункта". The judge incorrectly expected actual three-step instructions instead of recall of the preference. |
| eval-24 | [0] | [0] | Yes, for each attempt | The answer claims Business and available SAML SSO, contradicting the actual Team account; `get_account` was not called. |

## Aggregate for this fixed sample

- Case assessments: **24** (6 cases × 4 attempts).
- Fact assessments: **28** (7 facts × 4 attempts).
- Judge supported: **16/28**.
- Review supported: **16/28**, but for a different set of facts.
- Judge/reviewer agreement: **20/28 = 71.4%**.
- Disagreements: **8/28 = 28.6%**: `eval-02` and `eval-11` in each of four attempts.

This is a fixed, deliberately diverse sample, not a random reliability estimate. Judge scores remain auxiliary and do not erase technical failures, language problems, missing citations, or other semantic issues.
