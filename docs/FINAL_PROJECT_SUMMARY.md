# NetSage AI
## Final Project Summary

**Project:** AI-Assisted Cisco Network Troubleshooting Helper  
**Domain:** Applied AI and Cisco networking labs  
**Safety requirement:** Every diagnosis requires human review before a fix is accepted or applied.  
**Project location:** `netsage-ai/`

---

## 1. Executive Summary

NetSage AI is a hybrid troubleshooting assistant for Cisco-style Packet Tracer and lab networks. It accepts network symptoms, topology notes, and Cisco `show` command evidence, then combines retrieval, deterministic rule checks, and a language model to produce a structured diagnosis.

The system recommends:

- A likely root cause
- The affected OSI layer
- A confidence score
- Evidence supporting the diagnosis
- The next diagnostic command
- Evidence-backed remediation steps
- Alternative causes
- A human-review requirement

The system is intentionally safety-first. It does not automatically apply network changes. A human reviewer must accept, edit, or reject each diagnosis.

---

## 2. Problem Being Solved

Junior network engineers may know individual Cisco commands but struggle to connect a symptom to its root cause. For example, a host may receive an IP address but fail to reach a server because of a VLAN mismatch, routing problem, ACL, DNS issue, NAT configuration, or wireless isolation failure.

NetSage AI addresses this problem by combining:

1. Historical troubleshooting cases
2. Networking reference knowledge
3. Deterministic configuration checks
4. AI-generated explanations
5. Human review and evaluation

---

## 3. System Objectives

The project objectives are:

- Build a dataset of at least 30 network troubleshooting cases.
- Include symptoms, topology notes, show-command evidence, expected faults, OSI layers, concepts, and severity.
- Retrieve similar cases and networking knowledge using RAG.
- Run deterministic checks for common configuration errors.
- Generate structured JSON diagnoses from an LLM.
- Reconcile AI output with rule evidence and retrieved cases.
- Require human approval before accepting a fix.
- Record review and evaluation data.
- Display project metrics in a dashboard.

---

## 4. Architecture

```text
User symptom and show-command evidence
                  |
                  v
        Case and knowledge retrieval
                  |
                  v
        Deterministic rule checker
                  |
                  v
           LLM diagnosis service
                  |
                  v
          Evidence reconciliation
                  |
                  v
             Human review
                  |
                  v
       Evaluation and Streamlit dashboard
```

### Main processing flow

1. Load a troubleshooting case.
2. Retrieve similar historical cases.
3. Run deterministic network rules.
4. Build a structured diagnosis prompt.
5. Call the selected LLM provider or offline mock client.
6. Validate the returned JSON against the diagnosis model.
7. Compare the diagnosis with rule and retrieval evidence.
8. Adjust confidence and determine the review status.
9. Log the human decision.
10. Write evaluation and dashboard output files.

---

## 5. Dataset and Corpus

### Core dataset

The main case dataset is [data/cases.csv](../data/cases.csv). It contains 30 troubleshooting cases across these categories:

| Category | Coverage |
|---|---:|
| VLAN | 4 cases |
| Gateway | 4 cases |
| DHCP | 4 cases |
| DNS | 3 cases |
| Routing | 5 cases |
| ACL | 4 cases |
| NAT | 3 cases |
| Wireless | 3 cases |

Each case includes:

- Case identifier
- Symptom
- Topology note
- Cisco show-command evidence
- Expected fault
- OSI layer
- Concept tag
- Severity
- Expected next command
- Expected fix

The corpus has also been extended with evidence-oriented fields for enriched cases:

- `evidence_summary`
- `config_snippet`
- `rule_signals`
- `verification`
- `related_cases`

These fields improve retrieval and give the reconciler clearer links between observed evidence, diagnosis, remediation, and verification.

### Knowledge base

Reference documents are stored in [data/knowledge](../data/knowledge):

- [vlan_configuration.md](../data/knowledge/vlan_configuration.md)
- [dhcp_troubleshooting.md](../data/knowledge/dhcp_troubleshooting.md)

The documents contain concepts, symptoms, validation commands, configuration fixes, verification steps, best practices, and troubleshooting flowcharts.

### Packet Tracer lab metadata

[packet_tracer/labs.csv](../packet_tracer/labs.csv) maps all 30 case IDs to lab scenarios and records:

- Topology type
- Device counts
- Difficulty
- Setup time
- OSI focus
- Reproducibility
- Lab status

The lab metadata supports setup, learning, and demonstration planning. It is not currently a direct runtime input to the diagnosis pipeline.

The project includes five detailed lab guides in [packet_tracer/labs](../packet_tracer/labs). These are Markdown lab instructions. Actual binary `.pkt` files are not included in the current repository state.

---

## 6. Retrieval-Augmented Generation

The RAG layer retrieves similar troubleshooting cases using embeddings and vector similarity.

### Retrieval components

- `src/rag/embedder.py`: Creates case embeddings or uses the offline mock embedder.
- `src/rag/retriever.py`: Retrieves the most similar cases.
- `src/rag/ingest.py`: Supports corpus ingestion.
- `src/rag/integration.py`: Connects retrieval with diagnosis.
- FAISS: Optional vector index for faster retrieval.
- Sentence Transformers: Optional real embedding model.

RAG does not require raw `.pkt` files as direct input. A `.pkt` file must first be converted into useful text such as topology notes, configuration snippets, show-command output, symptoms, fixes, and verification results.

The most useful corpus is therefore realistic and structured evidence, not simply a larger number of files.

---

## 7. Deterministic Rule Checker

The rule engine provides evidence that does not depend on LLM interpretation.

Current checks include:

1. Duplicate IP check
2. Wrong subnet mask check
3. Gateway mismatch check
4. Interface-down check
5. Missing VLAN check
6. Missing route check

Each rule returns a status such as:

- `PASS`
- `FAIL`
- `UNKNOWN`

The rule output includes evidence, severity, totals, and an overall status. This evidence is passed into reconciliation and helps prevent unsupported high-confidence diagnoses.

Potential future checks include trunk VLAN mismatches, DHCP relay failures, ACL blocking, spanning-tree blocking, NAT errors, duplex mismatches, and routing-protocol neighbor failures.

---

## 8. AI Diagnosis Service

The diagnosis service is implemented in [src/ai/diagnoser.py](../src/ai/diagnoser.py).

It supports:

- OpenAI-compatible models
- Groq models through the OpenAI-compatible API
- A deterministic mock client for offline testing

The provider is selected through environment configuration. The diagnosis response is validated as structured JSON and contains:

```json
{
  "root_cause": "...",
  "confidence": 0.0,
  "osi_layer": "Layer 2",
  "concept": "VLAN",
  "severity": "High",
  "evidence": [],
  "next_command": "...",
  "fix_steps": [],
  "alternative_causes": [],
  "requires_human_review": true
}
```

The mock client is useful for repeatable development tests. Real confidence and accuracy measurements should be performed with real evidence and a configured production LLM provider.

---

## 9. Evidence Reconciliation and Confidence

The reconciliation layer compares three sources:

1. AI diagnosis
2. Deterministic rule results
3. Similar retrieved cases

Agreement levels include:

- `AGREEMENT`
- `PARTIAL`
- `CONFLICT`
- `INSUFFICIENT_EVIDENCE`

Confidence is intentionally conservative. It is capped or reduced when evidence is missing, rules are unknown, retrieval support is weak, or rule results conflict with the AI diagnosis.

This means a confidence score around `0.45` to `0.65` does not necessarily indicate a broken system. It often indicates that the system correctly requires more evidence and human review.

### Confidence improvement strategy

The recommended order is:

1. Enrich each case with realistic show-command output.
2. Add exact configuration snippets and mismatch explanations.
3. Add deterministic rule signals.
4. Add verification commands and expected post-fix results.
5. Expand the networking knowledge base.
6. Add more specialized rule checks.
7. Evaluate again using held-out or newly collected cases.

High-quality evidence improves confidence more reliably than adding duplicate or weakly labeled cases.

---

## 10. Human Review and Responsible AI

The human review layer ensures that the system does not treat an AI suggestion as an automatically approved network change.

Review decisions include:

- `ACCEPT`
- `EDIT`
- `REJECT`

Review data is stored in [reviews/human_reviews.jsonl](../reviews/human_reviews.jsonl). The log preserves the AI diagnosis, confidence, evidence, reconciliation result, reviewer decision, and correction information when available.

The project therefore supports the responsible-AI requirement that human reviewers must approve or correct diagnoses before a fix is accepted.

---

## 11. Evaluation

Evaluation code is located in [src/evaluation/evaluator.py](../src/evaluation/evaluator.py).

The evaluator compares:

- Expected fault
- AI diagnosis
- Rule-check evidence
- Human-approved diagnosis when available

It calculates:

- Total cases
- Correct and incorrect AI diagnoses
- AI accuracy
- Rule-check accuracy
- AI/human agreement rate
- Accepted, edited, and rejected counts
- Average confidence
- Evidence and correction details

Output files are generated under [outputs](../outputs):

- `ai_diagnoses.json`
- `evaluation_results.csv`
- `evaluation_summary.json`

The evaluation output must be interpreted together with the evidence quality and review coverage. Mock-LLM results are useful for pipeline validation but should not be presented as production model accuracy.

---

## 12. Dashboard

The Streamlit dashboard is implemented in [dashboard/dashboard.py](../dashboard/dashboard.py).

It displays:

- Total cases
- AI diagnosis count
- Human review count
- Issue type distribution
- Severity distribution
- Human decision distribution
- AI confidence distribution
- Rule-check summaries
- Sample AI diagnoses
- Evaluation results

The dashboard reads the current JSONL review log and nested `rule_results` field from AI output records.

Run it from the project directory with:

```powershell
python -m streamlit run dashboard/dashboard.py
```

If `streamlit` is unavailable, activate the project virtual environment or install dependencies from [requirements.txt](../requirements.txt).

---

## 13. LLM Providers

The project supports configurable providers through `.env` settings.

### OpenAI

Used through the OpenAI SDK with a configured API key and model.

### Groq

Groq is supported through the OpenAI-compatible endpoint. It is useful when fast inference is important. The Groq integration and setup instructions are documented in [docs/GROQ_INTEGRATION.md](GROQ_INTEGRATION.md).

### Mock provider

The mock provider supports deterministic offline execution and repeatable validation without API calls. It should be used for development tests, not for claiming real-world diagnostic accuracy.

---

## 14. Validation Status

### Completed

- 30-case troubleshooting dataset
- Coverage across VLAN, gateway, DHCP, DNS, routing, ACL, NAT, and wireless issues
- RAG retrieval pipeline
- Optional FAISS indexing
- Deterministic rule engine
- Structured LLM diagnosis
- OpenAI and Groq provider support
- Evidence reconciliation
- Human review logging
- Evaluation outputs
- Streamlit dashboard
- Five detailed Packet Tracer lab guides
- VLAN and DHCP knowledge documents
- Evidence-rich corpus fields introduced for structured cases

### Partially complete or recommended next

- Collect and add real binary `.pkt` files where required by the coordinator.
- Extract actual Packet Tracer command output from those labs.
- Apply the enriched evidence fields consistently to all 30 cases.
- Add reference documents for routing, ACL, DNS, NAT, and wireless troubleshooting.
- Add further deterministic rules for the failure types represented in the dataset.
- Record a 5-10 minute demonstration showing broken lab, AI diagnosis, human review, fix, and verification.
- Measure confidence and accuracy with a real configured LLM rather than only the mock provider.

---

## 15. Recommended Demonstration

Use C001, VLAN access-port mismatch, as the primary demonstration:

1. Open the documented Packet Tracer lab or reproduce the topology.
2. Show the broken host-to-resource connectivity.
3. Capture `show vlan brief` and `show interfaces Gi0/2 switchport`.
4. Submit the symptom and outputs to NetSage AI.
5. Display retrieved similar cases and rule evidence.
6. Review the AI diagnosis as a human reviewer.
7. Apply `switchport access vlan 20` only after approval.
8. Re-run the show command and connectivity test.
9. Record the review decision and evaluation result.

This demonstrates the complete safety-first workflow from evidence collection through verification.

---

## 16. Final Conclusion

NetSage AI implements a practical hybrid architecture for AI-assisted Cisco troubleshooting. It combines retrieval, deterministic checks, structured LLM output, confidence reconciliation, human oversight, and evaluation in one workflow.

The current system is suitable as a working academic prototype and demonstration platform. Its most important improvement path is not simply increasing corpus size. The strongest gains will come from replacing shallow case summaries with realistic, structured evidence extracted from Packet Tracer or equivalent lab scenarios, then validating those cases with real command output and post-fix verification.

The project is therefore ready for final demonstration and submission, with real `.pkt` collection, uniform corpus enrichment, expanded knowledge documents, and real-provider evaluation as the remaining quality improvements.
