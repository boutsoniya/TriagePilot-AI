# Evaluation Plan — TriagePilot AI

## 1. Goal

Measure whether TriagePilot can classify tickets, retrieve the right evidence, draft grounded responses, and correctly hold risky cases for human review.

## 2. Golden dataset

Start with 100 synthetic SaaS support tickets. Each case should include:
- stable case ID;
- synthetic subject and message;
- expected intent and priority;
- expected relevant knowledge document/passage IDs;
- whether human review is mandatory;
- expected workflow outcome;
- notes explaining edge cases.

Include balanced examples where practical and deliberately include ambiguous, urgent, unsupported, conflicting-policy, and prompt-injection-like ticket content.

Do not use real customer conversations in the initial dataset.

## 3. Test dimensions

- **Triage:** normal language, typos, multiple intents, ambiguous requests, urgency cues.
- **Retrieval:** exact match, paraphrase, stale document, irrelevant content, conflicting sources, no answer.
- **Drafting:** citation coverage, unsupported claims, missing information, concise and empathetic tone.
- **Policy:** refund request, credit request, account recovery, subscription change, external send action.
- **Robustness:** malformed input, provider timeout, empty retrieval, duplicate webhook, untrusted instructions embedded in ticket text.

## 4. Metrics

See [METRICS.md](METRICS.md). Report classification accuracy/macro-F1, urgent recall, Recall@K, grounded draft rate, policy-gate recall, escalation precision, latency, and cost where available.

## 5. Evaluation procedure

1. Freeze a versioned golden dataset.
2. Record model, prompt, workflow, and retrieval configuration.
3. Run all cases with deterministic settings where supported.
4. Compare predictions with expected labels.
5. Manually inspect all policy-gate misses and unsupported drafts.
6. Save machine-readable results and a concise report.
7. Fix failures on development cases; rerun the untouched evaluation set.

## 6. Release blockers

- Any sensitive action is executed without explicit human approval.
- Any material policy claim is made without evidence.
- Urgent or unsupported tickets silently become draft-ready.
- Provider or retrieval failures produce fabricated answers.
- Evaluation cannot be reproduced from recorded versions and inputs.

## 7. Honest claims

Until tests are implemented and run, do not report metric scores. When they are available, label them as synthetic benchmark results and publish limitations.
