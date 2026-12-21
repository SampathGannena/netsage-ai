# NetSage AI — AI-Assisted Cisco Network Troubleshooting

## Overview

**NetSage AI** is an AI-assisted troubleshooting helper for Cisco-style Packet Tracer/lab networks.

The system reads:
- Network symptoms
- Packet Tracer/topology notes
- Cisco `show`-command outputs

It recommends:
- Likely root cause
- OSI layer
- Confidence level
- Evidence supporting the diagnosis
- Next command to run
- Evidence-backed fix steps

**Safety-first design**: Every AI diagnosis requires human review before acceptance or implementation.

---

## Architecture

**RAG + deterministic checks** approach:

```
User Input
    ↓
Python Rule Checker → Deterministic validation
    ↓
RAG Retriever → Similar cases + cited knowledge chunks
    ↓
LLM Diagnoser → Structured JSON diagnosis
    ↓
Evidence Reconciler → AI vs rules agreement
    ↓
Human Review → ACCEPT / EDIT / REJECT
    ↓
Dashboard → Issue tracking + statistics
```

---

## Project Structure

```
netsage-ai/
├── data/
│   ├── cases.csv                      # 30+ troubleshooting cases
│   └── knowledge/                     # Networking knowledge docs
├── src/
│   ├── rules/                         # Deterministic rule checker
│   ├── rag/                           # Vector DB + retrieval
│   ├── ai/                            # LLM diagnosis service
│   ├── review/                        # Human review tracking
│   └── evaluation/                    # Metrics + evaluation
├── dashboard/                         # Streamlit dashboard
├── prompts/                           # AI system prompts
├── reviews/                           # Human-approved diagnoses
├── outputs/                           # AI responses + logs
├── packet_tracer/labs/                # Network lab files
├── docs/                              # Documentation
├── requirements.txt                   # Python dependencies
├── .env.example                       # Environment template
└── README.md
```

---

## Phase 1 — Dataset ✅ COMPLETE

**Deliverable**: `data/cases.csv` with 30+ cases

**Coverage**:
- VLAN: 4 cases
- Gateway: 4 cases
- DHCP: 4 cases
- DNS: 3 cases
- Routing: 5 cases
- ACL: 4 cases
- NAT: 3 cases
- Wireless: 3 cases

Each case includes:
- Realistic symptom description
- Network topology context
- Cisco command output evidence
- Expected root cause
- OSI layer
- Severity (Low/Medium/High/Critical)
- Recommended diagnostic commands
- Evidence-backed fix

See [DATA_SCHEMA.md](DATA_SCHEMA.md) for details.

---

## Phase 2 — Rule Checker

Implement 6 deterministic Python checks:

1. **Duplicate IPs** — same IP on multiple devices
2. **Wrong subnet mask** — IP/mask combination errors
3. **Gateway mismatch** — gateway not in subnet or unreachable
4. **Interface down** — interface administratively or physically down
5. **Missing VLAN** — referenced VLAN does not exist
6. **Missing route** — no route to destination network

---

## Phase 3 — RAG Knowledge Base

At runtime, the application indexes case symptoms, topology, observed command
and configuration evidence, plus heading-aware Markdown chunks from
`data/knowledge/` and `packet_tracer/labs/`.
Expected faults, fixes, and next commands are excluded from case embeddings.
The query case and its case-specific lab chunks are excluded from retrieval.
Normalized cosine similarity uses FAISS when installed and an exact NumPy
search otherwise. Retrieved knowledge results retain their source path and
section for citations. Matching `.pkt` files are attached to case and lab
results as human-openable references; their binary contents are not parsed or
embedded.

The normal workflow uses the real sentence-transformers model. Use
`--mock-embedder` only for offline functional checks; its deterministic lexical
vectors are not semantic embeddings and cannot establish retrieval quality.

---

## Phase 4 — LLM Diagnosis

Implement structured prompt that returns JSON:

```json
{
  "root_cause": "Missing route",
  "confidence": 0.88,
  "osi_layer": "Layer 3",
  "concept": "Routing",
  "severity": "High",
  "evidence": ["Gateway reachable", "Destination route missing"],
  "next_command": "show ip route",
  "fix_steps": ["Add missing route", "Verify with ping"],
  "alternative_causes": ["ACL blocking traffic"],
  "requires_human_review": true
}
```

---

## Phase 5 — Evidence Reconciliation

Compare AI diagnosis vs rule-checker results:
- **AGREEMENT** → high confidence
- **PARTIAL** → review required
- **CONFLICT** → flag for human review

---

## Phase 6 — Human Review Interface

Dashboard displays diagnosis and supports:
- **ACCEPT** — approve AI diagnosis
- **EDIT** — provide correction
- **REJECT** — dismiss diagnosis

---

## Phase 7 — Evaluation

Calculate metrics:
- AI accuracy vs expected faults
- Rule-checker accuracy
- AI vs human agreement rate
- Breakdown by concept, severity, difficulty

The approved retrieval labels are in `data/retrieval_eval.json`. Run the dev
split with a selected vector backend and retrieval mode:

```powershell
python src\evaluation\run_rag_eval.py --retriever faiss --search-mode vector --output outputs\retrieval_dev_faiss_vector.json
python src\evaluation\run_rag_eval.py --retriever numpy --search-mode vector --output outputs\retrieval_dev_numpy_vector.json
python src\evaluation\run_rag_eval.py --retriever numpy --search-mode bm25 --output outputs\retrieval_dev_bm25.json
python src\evaluation\run_rag_eval.py --retriever faiss --search-mode hybrid --output outputs\retrieval_dev_faiss_hybrid.json
python src\evaluation\run_rag_eval.py --retriever numpy --search-mode hybrid --output outputs\retrieval_dev_numpy_hybrid.json
```

The reports include full relevant-chunk ranks, per-source metrics, and
top-five retrieval latency. `Recall@5` is the fraction of labeled relevant
chunks found; `Hit@5` is the fraction of labeled queries with at least one
relevant chunk in the top five. Both are reported overall and per source.
MRR is also reported overall and per source.
Retrieval-only queries do not require a case ID; diagnosis metrics are
calculated only for case-linked queries. The hybrid mode uses BM25 and
Reciprocal Rank Fusion with `k=60`. Use
`src\orchestrator.py` for diagnosis; hybrid retrieval is the default, and
`--retrieval-mode vector` or `--retrieval-mode bm25` selects an alternative.
The optional `--query-rewrite` flag deterministically adds deduplicated
symptom, topology, observed-command, configuration, and failed-rule queries;
it retains the original evidence query and fuses results with RRF. It makes no
LLM calls, and exclusions apply to each query. Ad-hoc queries D5-D30 bypass
case query rewriting. With `--query-rewrite`, the dev report compares
before/after ranks for D1-D4.
Query rewriting remains disabled by default because none of those four labeled
chunks improved in rank; four queries are too few to prove a benefit.
The run uses the real sentence-transformer embedder and offline `MockLLMClient`;
diagnosis accuracy is the existing heuristic, not human-judged accuracy. The
frozen test split is deliberately not run by this command.

Cross-encoder reranking is also opt-in and requires hybrid search. To compare it
with the hybrid baseline on dev:

```powershell
python src\evaluation\run_rag_eval.py --retriever faiss --search-mode hybrid --output outputs\retrieval_dev_hybrid.json
python src\evaluation\run_rag_eval.py --retriever faiss --search-mode hybrid --rerank --output outputs\retrieval_dev_hybrid_rerank.json
```

The reranker is `cross-encoder/ms-marco-MiniLM-L-6-v2`. It reranks up to 30
post-exclusion fused knowledge candidates using the same title, section, and
content text as the embedder. The comparison report includes overall and
per-source Recall@5, Hit@5 and MRR, every labeled chunk's rank change, mean and
p95 retrieval latency after warm-up, reranker latency, and query/chunk pairs
over the model input limit. Reranking stays disabled by default unless the
dev metrics satisfy the approved relevance gates; if model loading fails, a
visible warning is emitted and hybrid retrieval continues. The production
orchestrator can opt in with `--rerank` and `--retrieval-mode hybrid`.

Current FAISS dev comparison: hybrid scored Recall@5 0.9118, Hit@5 0.9667,
MRR 0.8456; reranked hybrid scored 0.8235, 0.8667, and 0.7639. Three labeled
chunks fell out of the top five, so reranking remains off by default. It
processed 900 query/chunk pairs, with none exceeding the 512-token input limit.
Warm mean/p95 retrieval latency was 25.17/40.51 ms for hybrid and
2487.77/3439.18 ms for reranked hybrid. The generated detailed dev reports are
`outputs\phase4_hybrid_dev.json` and
`outputs\phase4_hybrid_rerank_dev.json`; the frozen split was not evaluated.

### Offline failure analysis (Phase 6)

Analyze the Phase 5 diagnosis and review JSONL logs without changing them or
calling an LLM:

```powershell
python src\failure_analysis.py
python src\failure_analysis.py --prompt-version "sha256:59791cf11c5c1fb94d34b7c7ca7e9581d51a143f717b3358f4801fa88169278e" --index-version "sha256:b3b5429b5a5a20a95a08bf1107ddb80c987d0f8e26ee2ce5f9ee7426e423160a"
python src\failure_analysis.py --include-ineligible --out-dir reports\debug
```

By default, runs without `failure_analysis_eligible: true`, mock-LLM runs, and
auto-accepted runs are excluded. The debug override includes them and marks the
override in the summary. Duplicate review records are reduced to the latest
`reviewed_at` timestamp, using file order when timestamps cannot be compared.
Unreviewed eligible diagnoses are reported as review-coverage gaps, not model
failures; reviews without an eligible matching request are reported as
orphans. The summary includes verdict/failure rates, calibration flags,
latency p50 (median), nearest-rank p95 and mean, globally and grouped by prompt
version, index version, retrieval mode, and model. Malformed JSONL lines are
skipped and counted.

The command writes `reports\phase6_summary.json` and
`reports\phase6_actionable_cases.md`; `reports\` is gitignored. Optional input
paths are `--runs-path` and `--reviews-path`, and exact-version filters are
`--prompt-version` and `--index-version`.

### Pre-flight secret scan

Scan the case CSV and networking knowledge files before a live
`--use-openai` diagnosis:

```powershell
python src\preflight_secret_scan.py
python src\preflight_secret_scan.py data\cases.csv data\knowledge packet_tracer\labs --json-out reports\preflight_secret_scan.json
```

By default the scanner checks `data\cases.csv`, `data\knowledge\`, and
`packet_tracer\labs\`. It scans supported text/config formats, skips generated
and virtual-environment directories, and does not parse `.pkt` files. Finding
values are masked in console and JSON output. Obvious lab placeholders and
environment-variable lookups are ignored. Exit code `1` means findings or a
scan error were detected; review and correct the source data before sending a
case to a live provider. Optional JSON reports must be placed under the
gitignored `reports\` directory.

### Phase 7 cohort regression gate

Compare reviewed, eligible baseline and candidate cohorts by prompt/index
version. For example:

```powershell
python src\regression_gate.py --baseline-prompt prompt-v1 --baseline-index index-v1 --candidate-prompt prompt-v2 --candidate-index index-v2
python src\regression_gate.py --baseline-prompt prompt-v1 --candidate-prompt prompt-v2 --retrieval-mode hybrid --llm-model gpt-model --min-samples 10 --strict-insufficient-samples
```

The gate reuses Phase 6 JSONL parsing, eligibility, review deduplication, and
failure categorization. It compares all eligible reviewed runs for cohort
metrics and uses the latest eligible evaluated run per `case_id` for paired
transitions. By default, insufficient samples produce `WARN` (exit `0`);
`--strict-insufficient-samples` changes that condition to `FAIL` (exit `1`).
Quality or latency gate failures also return `1`. Reports are written to
`reports\phase7_regression_report.json` and
`reports\phase7_regression_report.md`; `--out-dir` can select a subdirectory
under the gitignored `reports\` directory.

### Local operational monitoring dashboard

Run the standard-library dashboard from the project root:

```powershell
python src\dashboard.py
python src\dashboard.py --port 8502
python src\dashboard.py --once
```

It binds to `127.0.0.1` by default and provides a read-only overview at `/`,
live JSON metrics at `/api/overview`, and Phase 7 comparisons at
`/api/regression`. It reads Phase 5 JSONL logs and reuses the Phase 6 analysis,
Phase 7 regression gate, and pre-flight scanner; temporary reports are removed
after each request. Use `--runs-path` and `--reviews-path` to select alternate
logs. Mock and ineligible runs are excluded from KPIs by default; the dashboard
has an opt-in inclusion toggle. `.env` is loaded using the same standard-library
loader as the orchestrator, but only safe provider/model names and `.env`
presence are displayed—API keys and secret values are redacted from responses.
The latency split shows retrieval versus the remaining end-to-end time; the
logs do not separately measure LLM generation latency.

---

## Phase 8 — Case Review Dashboard

The existing Streamlit case-review dashboard shows:
- Issue type distribution
- Severity breakdown
- Accepted/Edited/Rejected counts
- AI vs human agreement percentage
- Rule-check results

The local operational monitor described above is a separate dashboard for
Phase 5–7 run health, security scanning, cohort comparison, and triage.

---

## Phase 9 — End-to-End Workflow

Connect all components into a single flow:
1. User submits case
2. Rules run deterministic checks
3. RAG retrieves context using current evidence and rule failures
4. LLM diagnoses
5. Human reviews
6. Approved fix shown
7. Verification commands provided
8. Statistics updated

Diagnosis runs append one redacted JSONL record to
`outputs\logs\diagnosis_runs.jsonl`, including prompt and in-memory index
fingerprints, retrieval ranks, validation outcome, and timings. Failed runs are
also recorded. Mock runs have `is_mock_llm: true`; Phase 6 failure analysis
should exclude them. Reviewer decisions and corrections append to
`reviews\human_reviews.jsonl` with the matching `request_id`. Both directories
are gitignored. Prompt text and environment variables are not logged; common
credentials, enable secrets, password hashes, and SNMP communities are redacted
from persisted case/output text.

Run a mock diagnosis and collect a human verdict:

```powershell
python src\orchestrator.py --case C001
```

Copy `.env.example` to `.env` and set `LLM_PROVIDER` to `groq` or `openai`,
with the matching `GROQ_API_KEY` or `OPENAI_API_KEY` (or `LLM_API_KEY`).
The orchestrator reads `.env` at startup; exported process variables take
precedence. `EMBEDDING_MODEL` selects the Sentence Transformers model and
defaults to `all-MiniLM-L6-v2` when unset or empty.

Run a live-provider record without `--auto-accept`:

```powershell
python src\orchestrator.py --case C001 --use-live-llm
```

`--use-openai` remains available for compatibility and now delegates to the
provider selected by `LLM_PROVIDER`; set `LLM_PROVIDER=openai` when OpenAI is
the intended provider. The default run still uses the deterministic mock.
To process every case with a live provider, use
`python src\orchestrator.py --all --use-live-llm --retrieval-mode hybrid`.
The batch continues after an individual case error, reports failed case IDs,
and exits with status `1` if any case failed.
If the provider reports that the prompt exceeds its token limit, reduce
retrieved context with `--retrieval-k 3` (the default is `5`), for example:
`python src\orchestrator.py --case C025 --use-live-llm --retrieval-mode hybrid --retrieval-k 3`.

The current provider prompt contains the active case ID, symptom, topology,
show-command output (including the observed configuration excerpt), rule
results, the retrieval query, retrieved historical case records, and retrieved
knowledge chunk text. Retrieved case records currently include their stored
fault and fix labels. The API key and other environment variables are not part
of the prompt or logs. Review the case and retrieved context before enabling a
real provider; log redaction does not alter provider-bound prompt content.

---

## Phase 10 — Demo

Prepare 5–10 minute demo showing:
1. Broken network lab
2. AI diagnosis with confidence
3. Retrieved similar cases
4. Rule-checker evidence
5. Human review (accept/edit/reject)
6. Approved fix applied
7. Verification that issue is resolved

---

## Installation & Setup

```bash
# Clone repository
git clone <repo>
cd netsage-ai

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env

# Configure API keys and settings in .env
# - LLM API key (OpenAI, Azure, etc.)
# - Database path
# - Knowledge base path
```

---

## Usage

### Load Case Dataset

```python
import pandas as pd

cases = pd.read_csv('data/cases.csv')
print(f"Total cases: {len(cases)}")
print(cases[['case_id', 'symptom', 'concept', 'severity']])
```

### Run Rule Checker

```python
from src.rules.checker import RuleChecker

checker = RuleChecker()
result = checker.run(case_data)
print(result)
```

### Retrieve Similar Cases

```python
from rag.embedder import get_embedder
from rag.ingest import CaseIngestor
from rag.knowledge import KnowledgeIngestor
from rag.retriever import CaseRetriever

cases = CaseIngestor.load_cases("data/cases.csv")
documents = KnowledgeIngestor.load_project_chunks(".")
retriever = CaseRetriever(get_embedder(), cases, knowledge_chunks=documents)
result = retriever.retrieve("VLAN trunk does not carry VLAN 30", k=5)
for match in result.retrieved_cases:
    print(match.case.case_id, match.similarity_score)
for match in result.retrieved_knowledge:
    print(match.chunk.source_path, match.chunk.section)
```

### Get AI Diagnosis

```python
from src.ai.diagnoser import Diagnoser

diagnoser = Diagnoser()
diagnosis = diagnoser.diagnose(case_data, retrieved_context)
print(diagnosis.json())
```

### Dashboard

```bash
streamlit run dashboard/dashboard.py
```

### Run the End-to-End Workflow

```powershell
# Real sentence-transformer embeddings (model may download on first run)
python src/orchestrator.py --case C001

# Offline smoke test; not a semantic RAG evaluation
python src/orchestrator.py --case C001 --mock-embedder --auto-accept
```

---

## Project Requirements

✅ **30+ troubleshooting cases** across 8 networking concepts  
✅ **AI prompt library** with worked examples  
✅ **Python rule checker** for deterministic validation  
✅ **RAG retrieval** of similar cases and Markdown knowledge chunks  
✅ **Structured LLM diagnosis** with confidence and evidence  
✅ **Human review interface** (Accept/Edit/Reject)  
✅ **Responsible AI log** documenting 5+ human corrections  
✅ **Dashboard** showing statistics and agreement metrics  
✅ **Demo video** showing end-to-end workflow  

The included dev and frozen-test queries are small, curated examples drawn
from the demonstration corpus, not an independent generalization benchmark.
`rag.evaluate_retrieval` reports per-corpus Recall@k and MRR when relevant case
and chunk IDs are labeled.

---

## Documentation

- [DATA_SCHEMA.md](DATA_SCHEMA.md) — Case dataset schema and design
- [docs/architecture.md](docs/architecture.md) — Detailed architecture
- [docs/demo_script.md](docs/demo_script.md) — Demo walkthrough
- [prompts/diagnose_prompt.md](prompts/diagnose_prompt.md) — AI system prompt
- [reviews/responsible_ai_log.csv](reviews/responsible_ai_log.csv) — AI correction log

---

## Key Design Principles

### Safety First
Every AI diagnosis requires human review before action. No automatic fixes.

### Evidence-Driven
All recommendations cite specific evidence from the current case.

### RAG Discipline
Retrieved cases inform but do not dictate diagnosis. Current evidence takes precedence.

### Deterministic Validation
Rule checker provides unambiguous evidence for routine checks.

### Responsible AI
Human corrections are logged and analyzed.

---

## Contributing

- Add new cases to `data/cases.csv`
- Expand knowledge base in `data/knowledge/`
- Improve rule checker in `src/rules/`
- Enhance LLM prompt in `prompts/diagnose_prompt.md`
- Document lessons in `reviews/responsible_ai_log.csv`

---

## License

[Your License Here]

---

## Contact

[Your Contact Here]
