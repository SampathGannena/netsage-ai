# NetSage AI — RAG & LLM Run Commands

This guide provides all commands to run the RAG (Retrieval-Augmented Generation) and LLM (Language Model) components of NetSage AI.

---

## Prerequisites

```bash
# Navigate to project directory
cd d:\RAG Networks\netsage-ai

# Install dependencies
python -m pip install -r requirements.txt

# Copy and configure environment
copy .env.example .env
# Edit .env with your LLM API key (OpenAI or Groq)
```

---

## 1️⃣ RAG RETRIEVAL COMMANDS

### Example 1: RAG Similarity Search (No LLM)

Query similar network cases using embeddings:

```bash
# Run RAG retrieval example
python example_phase/example_phase4.py
```

**What it does:**
- Loads 30 network cases from `data/cases.csv`
- Creates embeddings for each case
- Queries by symptom (e.g., "VLAN configuration issue")
- Returns top-5 similar cases with similarity scores

**Output:**
- Displays retrieved cases ranked by relevance
- Shows evidence from similar historical cases
- No LLM inference needed

---

### Example 2: RAG with FAISS Index (Faster)

Use vector database for faster retrieval:

```bash
# Activate FAISS indexing
python src/orchestrator.py --case C001 --use-faiss
```

**What it does:**
- Builds FAISS vector index from case embeddings
- Retrieves similar cases in milliseconds
- 10-50x faster than mock retriever

**Requirements:**
- `faiss-cpu` or `faiss-gpu` installed (in `requirements.txt`)

---

### Example 3: RAG with Real Embeddings

Use sentence-transformers instead of mock embeddings:

```bash
# Enable real sentence-transformer embeddings
python src/orchestrator.py --case C001 --use-embedder
```

**What it does:**
- Uses `sentence-transformers/all-MiniLM-L6-v2` for embeddings
- More accurate semantic similarity
- Slower than mock (1-2s per case) but better quality

**Default:**
- Falls back to mock embedder if sentence-transformers isn't available

---

---

## 2️⃣ LLM DIAGNOSIS COMMANDS

### Example 1: LLM with Mock Client (No API Key Needed)

Run diagnosis with deterministic mock LLM:

```bash
# Single case diagnosis
python src/orchestrator.py --case C001

# All cases (batch processing)
python src/orchestrator.py --all
```

**What it does:**
- Loads case from CSV
- Runs RAG retrieval (mock embeddings)
- Runs deterministic rule checker
- Calls MockLLMClient (no external API)
- Prompts for human review (Accept/Edit/Reject)
- Saves diagnosis to `outputs/ai_diagnoses.json`

**Output Files:**
- `outputs/ai_diagnoses.json` — AI diagnosis for each case
- `outputs/evaluation_results.csv` — Evaluation metrics
- `reviews/human_reviews.jsonl` — Human reviewer feedback

---

### Example 2: LLM with OpenAI GPT-4

Real LLM inference with OpenAI:

```bash
# Set API key first
set OPENAI_API_KEY=sk-...

# Single case
python src/orchestrator.py --case C001 --use-openai

# All cases (batch)
python src/orchestrator.py --all --use-openai
```

**Requirements:**
- `OPENAI_API_KEY` in `.env` or environment
- Valid OpenAI account with API credits

**Configuration in `.env`:**
```env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4
LLM_API_BASE=https://api.openai.com/v1
LLM_TEMPERATURE=0.3
```

---

### Example 3: LLM with Groq (Recommended - Fast & Cheap)

Fast inference with Groq LLMs:

```bash
# Set Groq API key
set GROQ_API_KEY=gsk_...

# Single case with Groq
python src/orchestrator.py --case C001 --use-openai

# All cases with Groq
python src/orchestrator.py --all --use-openai
```

**Requirements:**
- `GROQ_API_KEY` in `.env` or environment
- Groq free tier account from https://console.groq.com

**Configuration in `.env`:**
```env
LLM_PROVIDER=groq
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.1-405b-reasoning
LLM_TEMPERATURE=0.3
```

**Groq Models:**
- `llama-3.1-405b-reasoning` ⭐ (Recommended: best reasoning)
- `llama-3.1-70b-versatile` (Fast, good quality)
- `mixtral-8x7b-32768` (Fastest, lower quality)

---

---

## 3️⃣ COMBINED RAG + LLM WORKFLOWS

### Full Workflow: Single Case

Run complete diagnosis pipeline for one case:

```bash
python src/orchestrator.py --case C001
```

**Pipeline:**
```
Case → RAG Retrieval → Rule Engine → LLM Diagnosis 
  → Reconciliation → Human Review → Evaluation → Save Results
```

**Interactive prompts:**
- Accept/Edit/Reject diagnosis
- Save human feedback to `reviews/human_reviews.jsonl`

---

### Full Workflow: Batch Processing (All Cases)

Process all 30 cases automatically:

```bash
# Interactive mode (prompt for each case)
python src/orchestrator.py --all

# Auto-accept mode (no prompts, faster)
python src/orchestrator.py --all --auto-accept
```

**Output:**
- `outputs/ai_diagnoses.json` — All diagnoses
- `outputs/evaluation_results.csv` — Metrics for all cases
- `reviews/human_reviews.jsonl` — Human feedback

**Execution time:**
- ~5-10 seconds per case (mock LLM)
- ~30 seconds per case (OpenAI/Groq)

---

### Combined with Real RAG & Real LLM

Optimal production setup:

```bash
python src/orchestrator.py --all \
    --use-faiss \
    --use-embedder \
    --use-openai \
    --auto-accept
```

**Flags:**
- `--use-faiss` — Fast vector search
- `--use-embedder` — Real sentence-transformer embeddings
- `--use-openai` — Real LLM (configure `OPENAI_API_KEY` in `.env`)
- `--auto-accept` — No human prompts (batch mode)

---

---

## 4️⃣ EXAMPLE SCRIPTS

### Phase 4: RAG Only

```bash
python example_phase/example_phase4.py
```

Demonstrates:
- Loading cases from CSV
- Embedding cases
- Querying by symptom
- Similarity ranking

---

### Phase 5: RAG + LLM Diagnosis

```bash
python example_phase/example_phase5.py
```

Demonstrates:
- Loading cases
- Retrieving similar cases
- Running rule checks
- Calling LLM diagnoser
- Structured JSON output

---

### Phase 6: Full Reconciliation

```bash
python example_phase/example_phase6.py
```

Demonstrates:
- RAG retrieval
- LLM diagnosis
- Evidence reconciliation
- Conflict detection between AI and rules

---

### Phase 8: Evaluation Metrics

```bash
python example_phase/example_phase8.py
```

Demonstrates:
- Computing accuracy metrics
- Comparing AI diagnosis to expected fault
- Generating summary statistics

---

---

## 5️⃣ ENVIRONMENT VARIABLES

### Quick Reference

```env
# LLM Provider Selection
LLM_PROVIDER=openai              # or "groq" or "mock"

# OpenAI Configuration
OPENAI_API_KEY=sk-...
LLM_MODEL=gpt-4
LLM_API_BASE=https://api.openai.com/v1

# Groq Configuration
GROQ_API_KEY=gsk_...
GROQ_MODEL=llama-3.1-405b-reasoning

# Common
LLM_TEMPERATURE=0.3              # 0.0=deterministic, 1.0=creative

# Paths
CASES_CSV_PATH=./data/cases.csv
OUTPUTS_PATH=./outputs
REVIEWS_PATH=./reviews
```

---

## 6️⃣ TROUBLESHOOTING

### "OPENAI_API_KEY not found"

```bash
# Set in .env
OPENAI_API_KEY=sk-...

# Or set in terminal (PowerShell)
$env:OPENAI_API_KEY="sk-..."
python src/orchestrator.py --case C001 --use-openai
```

### "GROQ_API_KEY not found"

```bash
# Set in .env
GROQ_API_KEY=gsk_...

# Or set in terminal (PowerShell)
$env:GROQ_API_KEY="gsk_..."
python src/orchestrator.py --case C001 --use-openai
```

### "Unknown LLM provider"

Check `.env` or environment:
- Should be `openai`, `groq`, or `mock`
- Case-sensitive!

### Slow RAG Retrieval?

Add `--use-faiss` flag:
```bash
python src/orchestrator.py --all --use-faiss
```

### Empty diagnosis output?

- Mock LLM may return incomplete JSON
- Use `--use-openai` or `--use-groq` for real LLM
- Check case ID exists in `data/cases.csv`

---

## 7️⃣ COMMON WORKFLOWS

### Development: Test One Case

```bash
python src/orchestrator.py --case C001
```

### Testing: All Cases with Mock LLM

```bash
python src/orchestrator.py --all --auto-accept
```

### Production: Groq (Fast & Cheap)

```bash
python src/orchestrator.py --all --use-faiss --use-embedder --auto-accept
```

### Production: OpenAI (High Quality)

```bash
python src/orchestrator.py --all --use-faiss --use-embedder --use-openai --auto-accept
```

### Validation: Check RAG Quality

```bash
python example_phase/example_phase4.py
```

### Performance Testing: Benchmark

```bash
# Time the mock LLM pipeline
python src/orchestrator.py --all --auto-accept

# Time with real LLM
python src/orchestrator.py --all --use-openai --auto-accept
```

---

## 📊 Output Files

After running any command, check these files:

| File | Purpose |
|------|---------|
| `outputs/ai_diagnoses.json` | Raw AI diagnosis + RAG results |
| `outputs/evaluation_results.csv` | Metrics (accuracy, confidence, etc.) |
| `reviews/human_reviews.jsonl` | Human reviewer feedback |
| `outputs/logs/` | Debug logs |

**View results:**

```bash
# Pretty-print AI diagnoses
python -m json.tool outputs/ai_diagnoses.json | head -100

# View evaluation metrics
type outputs/evaluation_results.csv

# Count human reviews
(Get-Content reviews/human_reviews.jsonl | Measure-Object -Line).Lines
```

---

## ⚡ Quick Commands Cheat Sheet

```bash
# Just RAG (mock embeddings)
python example_phase/example_phase4.py

# Just LLM (mock + mock RAG)
python src/orchestrator.py --case C001

# RAG + LLM (real embeddings + mock LLM)
python src/orchestrator.py --case C001 --use-embedder

# RAG + LLM (real embeddings + real LLM)
python src/orchestrator.py --all --use-embedder --use-openai --auto-accept

# RAG + LLM + FAISS (production)
python src/orchestrator.py --all --use-faiss --use-embedder --use-openai --auto-accept
```

---

**Last Updated:** 2026-09-01
