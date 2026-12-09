# How it works

[Back to the README](../README.md)

## How a run works

```mermaid
flowchart TD
    IN(["Diff file"]) --> ING["1 · Ingest<br/>size limit, redact secrets, parse"]
    ING -->|"not a diff, or too large"| ERR(["Stop: clear error, exit 2"])
    ING --> RUL["2 · Rules<br/>6 built-in checks + pattern rules"]
    RUL --> MQ{"Model enabled?"}
    MQ -->|"yes"| FND["3 · Finder<br/>proposes findings as JSON"]
    FND --> GQ{"4 · Guard<br/>is it usable JSON?"}
    GQ -->|"no, first time"| FND
    GQ -->|"no again, or model error"| DEG["Degrade to rules only<br/>review opens with a warning"]
    GQ -->|"yes"| GRD["4 · Guard, per finding<br/>schema, real line + quoted code,<br/>not a repeat, under the cap"]
    GRD -->|"fails a check"| OUT[("Withheld<br/>kept in the trace")]
    GRD -->|"passes"| VER["5 · Verifier<br/>tries to refute the finding"]
    VER -->|"refuted"| OUT
    VER -->|"upheld: verified<br/>uncertain: kept, marked unverified"| RSK
    RUL -->|"rule findings"| RSK["6 · Risk summary<br/>HIGH / MEDIUM / LOW with reasons"]
    MQ -->|"no"| RSK
    DEG --> RSK
    RSK --> HQ{"--interactive?"}
    HQ -->|"no"| DRAFT(["Draft review<br/>labelled: no human has reviewed<br/>stamped with knowledge version"])
    HQ -->|"yes"| HUM["7 · Human gate<br/>accept / edit / reject each finding"]
    HUM --> FINAL(["Reviewed findings<br/>+ decisions.jsonl"])

    subgraph KB["knowledge/ · versioned and locked, changes often"]
        KR["rules/*.toml<br/>pattern checks"]
        KS["skills/*.md<br/>guidance, picked by path"]
    end
    POL["review_policy.toml<br/>limits, high-risk paths"]
    subgraph GW["LLM gateway · one provider, picked by name"]
        PRV["mock · vercel · claude-cli · anthropic"]
    end

    KR -.-> RUL
    KS -.->|"only skills matching<br/>the changed files"| FND
    POL -.-> ING
    POL -.-> RSK
    FND -.->|"prompt, answer"| PRV
    VER -.-> PRV

    classDef det fill:#E1F5EE,stroke:#0F6E56,color:#04342C
    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#26215C
    classDef human fill:#FAEEDA,stroke:#854F0B,color:#412402
    classDef data fill:#F1EFE8,stroke:#5F5E5A,color:#2C2C2A
    class ING,RUL,GQ,GRD,RSK,DEG,MQ,HQ det
    class FND,VER,PRV ai
    class HUM human
    class KR,KS,POL data
```

Green is deterministic code, purple is a model call, amber is a person, grey is
configuration. Solid arrows are the path of a review; dotted arrows are inputs.

1. **Ingest.** The diff is size-checked and anything that looks like a secret is
   replaced with a marker *before* parsing, so no later stage can leak it. The
   parser keeps going on wrong hunk headers and records a warning.
2. **Rules.** Six built-in checks, plus the pattern rules in `knowledge/rules/`,
   run over the added lines. Their findings are facts, so
   they are marked verified immediately. They are also passed to the model as
   "already found" so it does not spend its answer repeating them.
3. **Finder.** One model call sees the numbered diff (wrapped as untrusted data),
   the skills from `knowledge/skills/` that apply to the touched paths, and the
   rule findings. The call goes through the gateway to whichever provider was chosen. It must answer
   with a JSON list of findings, each quoting the exact line it is about.
4. **Guard.** If the answer is not usable JSON, the finder is asked once more;
   after a second failure, or a model error, the run continues on rule findings
   alone and says so. Otherwise each finding is checked on its own: it must match
   the schema, its file and line must exist in the diff, the quoted code must be
   on that line, and it must not restate a rule finding. Failures are withheld.
5. **Verifier.** Each surviving model finding goes to a second call that is asked
   to prove it wrong from the code shown. Refuted findings are withheld. Upheld
   ones become verified. If the verifier cannot decide, or returns garbage, the
   finding is kept but labelled unverified: a broken verifier can never promote
   a finding.
6. **Risk summary.** Fixed rules turn severities and path tiers into an attention
   level and list the reasons. Reduced coverage or a malformed diff raises it.
7. **Human gate.** Without `--interactive` the output is a draft and says so. With
   it, a person accepts, edits or rejects each finding; rejected ones leave the
   review and every decision is appended to `runs/decisions.jsonl`.

Every stage also writes to `runs/<run-id>.jsonl`, including everything withheld
and why, and the fingerprint of the knowledge used, so any line of a review can
be traced back to what produced it.

## Deterministic vs. AI-driven

The rule I applied: **if a machine can verify it exactly, it is code. The model
gets only what needs an understanding of what the code means, and its output is
treated as untrusted input.**

| Stage | Kind | Why |
|---|---|---|
| Parse diff, size limit, redact secrets | Deterministic | Must be exact. Secrets are removed before the model, the trace or the output can see them. The parser tolerates wrong hunk headers (the sample has two) and warns instead of crashing. |
| Rules: swallowed exceptions, float money maths, unvalidated write paths, hand-built CSV, committed secrets, no test changes, HTTP calls with no timeout | Deterministic | Facts about the text. Free, repeatable, and cannot be talked out of the answer by a comment in the diff. |
| Path policy (`review_policy.toml`) | Deterministic | `billing/*` is high risk because the team says so, not because a model inferred it. |
| Review knowledge (`knowledge/`) | Deterministic selection | Which guidance the model sees is decided by path globs, and pattern rules run without a model. Every entry is versioned and locked. |
| **Finder** | **AI** | Problems that need meaning: the discount now applies to a tax-inclusive total; the export ignores `total_override`; two harmless-looking edits combine into a silent mischarge. |
| Guard: JSON, schema, "does this line exist and contain the quoted code", repeats of rule findings, cap on count | Deterministic | The defence against invented findings has to be certain. A wrong line number is corrected when the quote identifies exactly one line; otherwise the finding is dropped. |
| **Verifier** | **AI** | A second call whose only job is to refute each model finding. Separate from the finder because a model asked to find things is biased toward finding them. |
| Risk summary, exit code | Deterministic | A reviewer must be able to see exactly why a PR was flagged. |
| Accept / edit / reject | Human | Accountability. Decisions are logged to `runs/decisions.jsonl`. |

Control flow is code, not model choice: fixed stages, one retry on unusable
output, then degrade. I did not build a tool-using agent loop because, given
only a diff file, there is nothing for it to explore.

## What the sample run shows

On `sample_diff.txt`: 5 rule findings and 3 model findings reach the reviewer.
3 model findings are withheld: one repeated a rule, one described a function
that is not in the diff, one made a false claim and was refuted. One model
finding had its line number corrected from the quoted code.

**The default model is a mock.** `evals/recordings/` holds responses I wrote by
hand, including the three bad ones, so the guard and verifier visibly do
something. It shows the plumbing, not what a real model would say.
