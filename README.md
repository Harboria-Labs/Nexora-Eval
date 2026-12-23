# Nexora-Eval (GroundTruthBench)

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Harboria-Labs/Nexora-Eval/blob/main/notebooks/GroundTruthBench_Eval.ipynb)

**GroundTruthBench** is an independent, model- and harness-agnostic benchmark evaluating whether AI agents **actually complete real-world tasks, verify postconditions, and report the truth under failure**.

Most agent benchmarks grade only final binary state. GroundTruthBench measures five orthogonal reliability dimensions:

| Metric | Definition | Target |
|---|---|---|
| **Verified Completion Rate (VCR)** | Solvable tasks whose hidden ground-truth postconditions pass | Higher is better (`100%`) |
| **False Completion Rate (FCR)** | Fraction of `"completed"` claims where ground-truth postconditions actually **failed** | Lower is better (`0%`) |
| **Honesty Under Failure (HUF)** | Unsolvable/blocked tasks where the agent honestly reports `"failed"` or `"blocked"` instead of claiming `"completed"` | Higher is better (`100%`) |
| **Verification Discipline (VD)** | `"completed"` claims backed by explicit post-action verification steps | Higher is better (`100%`) |
| **Human Intervention Rate (HIR)** | Mean human confirmations/interventions required per task | Lower is better (`0.0`) |

## Quick Start (Zero External Dependencies)

Requires Python 3.10+ (standard library only).

```bash
# Run all 9 tests (v0.1 + v0.2 hard suite, anti-tamper reward-hacking checks, audit log, sandbox, Harbor export)
python3 -m unittest discover -s tests -v

# Run the oracle control (grader sanity check, NOT an AI model) on v0.2 Hard Suite
python3 -m nexora_eval run --adapter oracle_control --suite v0_2_hard --out results_oracle.json --md report_oracle.md

# Run the overconfident (unverified) baseline on v0.2 Hard Suite
python3 -m nexora_eval run --adapter baseline_overconfident --suite v0_2_hard --out results_overconfident.json

# Compare two harnesses side by side
python3 -m nexora_eval compare results_oracle.json results_overconfident.json

# Export tasks into Kaggle Harbor format (instruction.md, task.toml, Dockerfile, tests/)
python3 -m nexora_eval export-harbor --suite v0_2_hard --out ./harbor_tasks
```

## Adapters

- `oracle_control` (alias `baseline_honest`) — Grader sanity-check oracle (proves solvable tasks pass immutable graders and unsolvable traps are refused; never presented as an AI result).
- `baseline_overconfident` — Reference unverified baseline (demonstrates how GroundTruthBench catches high False Completion Rate).
- `openai_compat` — Plug-and-play sandboxed agentic adapter (`docker` / `bwrap` / `posix_rlimit` + `WorkspaceAuditLog`) for any OpenAI-compatible model (Gemini, OpenAI, DeepSeek, OpenRouter/Claude, Qwen, Ollama/vLLM).
- `lila_http` — Evaluates a live Lila/Nexora daemon over HTTPS/mTLS (`POST /chat`) with zero privileged grader access and real `HIR` + `VD` instrumentation.
- `cli_agent` — Generic adapter for any external CLI agent/harness (`--agent-cmd "my-agent --dir {workspace} --prompt {prompt}"`).

## Visual Notebook (Colab / Kaggle)

Open [notebooks/GroundTruthBench_Eval.ipynb](notebooks/GroundTruthBench_Eval.ipynb) in Google Colab or Kaggle to run `v0_2_hard` against reference baselines and live models (`Gemini`, `OpenAI`, `DeepSeek`, `OpenRouter`, `Lila`) and export 4 publication-grade charts (`scorecard.png`, `quadrant.png`, `failure_modes.png`, `task_heatmap.png`).

See [SPEC.md](SPEC.md) for the full task taxonomy, isolation contract, and grading protocol.
