"""Offline-capable localhost monitoring dashboard for NetSage AI."""

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import parse_qs, urlsplit


SRC_DIR = Path(__file__).resolve().parent
ROOT = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from failure_analysis import (  # noqa: E402
    DEFAULT_REVIEWS_PATH,
    DEFAULT_RUNS_PATH,
    _calibration_mismatch,
    _deduplicate_reviews,
    _failure_category,
    _ineligibility_reasons,
    _latency_stats,
    _parse_timestamp,
    _read_jsonl,
    _request_id,
    run_analysis,
)
from preflight_secret_scan import DEFAULT_TARGETS, scan_paths  # noqa: E402
from regression_gate import run_regression_gate  # noqa: E402
from orchestrator import load_dotenv_if_present  # noqa: E402


SECRET_SCAN_TARGETS = DEFAULT_TARGETS
RECENT_RUN_LIMIT = 100
TRIAGE_CASE_LIMIT = 500
_SENSITIVE_FIELD = re.compile(
    r"(?:api.?key|access.?token|auth.?token|token|authorization|password|passwd|secret|"
    r"credential|private.?key|snmp.?community|community.?string|community)",
    re.IGNORECASE,
)
_TEXT_REDACTIONS = (
    (
        re.compile(
            r"""(?i)(["']?(?:api[_-]?key|secret[_-]?key|access[_-]?token|"""
            r"""auth[_-]?token|password|passwd|client[_-]?secret)["']?\s*[:=]\s*)"""
            r"""(?:"[^"\r\n]*"|'[^'\r\n]*'|[^\s,;]+)"""
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)(\bauthorization\s*:\s*(?:basic|bearer)\s+)[^\s,;]+"
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]{8,}=*"),
        "Bearer [REDACTED]",
    ),
    (
        re.compile(
            r"\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{12,}|gsk_[A-Za-z0-9_-]{12,}|"
            r"(?:AKIA|ASIA)[0-9A-Z]{16})\b"
        ),
        "[REDACTED]",
    ),
    (
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\."
            r"[A-Za-z0-9_-]{5,}\b"
        ),
        "[REDACTED]",
    ),
    (
        re.compile(
            r"(?im)(\bsnmp-server\s+community\s+)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(
            r"(?im)(\b(?:enable\s+)?secret\s+(?:\d+\s+)?)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(
            r"(?im)(\busername\s+)\S+"
            r"(\s+(?:(?:privilege\s+\d+\s+)?(?:secret|password)\s+\d*\s*))"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>[REDACTED]\g<2>[REDACTED]",
    ),
    (
        re.compile(
            r"(?im)(\b(?:tacacs-server|radius-server)\s+key(?:\s+\d+)?\s+)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(
            r"(?im)(\b(?:tacacs|radius)\s+server\s+\S+\s+key(?:\s+\d+)?\s+)"
            r"(?:\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\g<1>[REDACTED]",
    ),
    (
        re.compile(
            r"(?i)(\b[a-z][a-z0-9+.-]*://)[^:/@\s]+:[^@/\s?#]+@"
        ),
        r"\g<1>[REDACTED]@",
    ),
    (
        re.compile(
            r"(?is)(-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----).*?"
            r"(-----END [A-Z0-9 ]*PRIVATE KEY-----)"
        ),
        r"\1[REDACTED]\2",
    ),
)


HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NetSage AI | Local Monitor</title>
<style>
:root{color-scheme:light dark;--bg:#f4f6fa;--panel:#fff;--text:#172033;--muted:#667085;--line:#dce2eb;--accent:#2563eb;--good:#16803c;--warn:#b7791f;--bad:#c53030;--track:#e6eaf0}
@media(prefers-color-scheme:dark){:root{--bg:#10141c;--panel:#191f2a;--text:#e7edf7;--muted:#a3afc2;--line:#303949;--accent:#80aaff;--good:#62d58a;--warn:#f3c567;--bad:#ff8585;--track:#303949}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--panel);border-bottom:1px solid var(--line);padding:14px 22px;display:flex;align-items:center;gap:14px;flex-wrap:wrap}
h1{font-size:19px;margin:0 auto 0 0}.status{color:var(--muted)}.badge{border:1px solid var(--line);border-radius:999px;padding:4px 10px;font-weight:700;font-size:11px}.clean,.live,.eligible{color:var(--good)}.blocked,.mock,.ineligible{color:var(--bad)}
button,select,input{font:inherit;color:var(--text);background:var(--panel);border:1px solid var(--line);border-radius:7px;padding:7px 10px}button{cursor:pointer}button.primary{background:var(--accent);border-color:var(--accent);color:white}
main{max-width:1450px;margin:22px auto;padding:0 20px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.card,.panel{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:16px}.label{color:var(--muted);font-size:12px}.metric{font-size:26px;font-weight:750;margin-top:5px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:14px;margin-top:14px}.panel{margin-top:14px}.panel h2{font-size:16px;margin:0 0 14px}.panel h3{font-size:14px;margin:17px 0 9px}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 0}.tab.active{background:var(--accent);color:#fff;border-color:var(--accent)}.section[hidden]{display:none}
.stack{height:22px;display:flex;background:var(--track);border-radius:7px;overflow:hidden}.stack span{display:flex;align-items:center;justify-content:center;color:#fff;font-size:11px;white-space:nowrap;min-width:0}.accept{background:#228b55}.edit{background:#d3921e}.reject{background:#c64545}
.bar-row{display:grid;grid-template-columns:minmax(120px,1.3fr) 3fr 45px;gap:10px;align-items:center;margin:9px 0}.track{height:13px;border-radius:8px;background:var(--track);overflow:hidden}.fill{height:100%;background:var(--accent);border-radius:8px}.latency{display:flex;height:25px;border-radius:7px;overflow:hidden;background:var(--track)}.latency span{display:flex;align-items:center;justify-content:center;color:white;white-space:nowrap;font-size:11px}.retrieval{background:#2875c7}.generation{background:#8c58bd}
.table-wrap{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px}th,td{text-align:left;padding:9px;border-bottom:1px solid var(--line);vertical-align:top}th{color:var(--muted);font-weight:650}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);border-radius:7px;padding:12px;max-height:430px;overflow:auto}details{border-bottom:1px solid var(--line);padding:10px 0}summary{cursor:pointer;font-weight:650}small,.muted{color:var(--muted)}.controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0}.gate-pass{color:var(--good)}.gate-warn{color:var(--warn)}.gate-fail{color:var(--bad)}.error{color:var(--bad);white-space:pre-wrap}
@media(max-width:600px){header{padding:12px}main{padding:0 12px}.metric{font-size:22px}.bar-row{grid-template-columns:105px 1fr 35px}}
</style>
</head>
<body>
<header>
  <h1>NetSage AI · Local Monitor</h1>
  <span id="connection" class="status">Connecting…</span>
  <span id="security" class="badge">Security scan…</span>
  <button id="refresh" class="primary">Refresh</button>
  <label><input id="auto" type="checkbox"> Auto-refresh 10s</label>
  <label><input id="include" type="checkbox"> Include mock/ineligible</label>
</header>
<main>
  <nav>
    <button class="tab active" data-tab="overview">Overview &amp; cohorts</button>
    <button class="tab" data-tab="release">Phase 7 release gate</button>
    <button class="tab" data-tab="triage">Actionable triage</button>
    <button class="tab" data-tab="explorer">Run log explorer</button>
  </nav>
  <section id="overview" class="section">
    <div class="cards">
      <div class="card"><div class="label">Evaluated runs</div><div id="kpi-evaluated" class="metric">—</div></div>
      <div class="card"><div class="label">Acceptance rate</div><div id="kpi-accept" class="metric">—</div></div>
      <div class="card"><div class="label">Unreviewed backlog</div><div id="kpi-backlog" class="metric">—</div></div>
      <div class="card"><div class="label">p95 end-to-end latency</div><div id="kpi-latency" class="metric">—</div></div>
      <div class="card"><div class="label">Malformed log lines</div><div id="kpi-malformed" class="metric">—</div></div>
    </div>
    <div class="grid">
      <article class="panel"><h2>Verdict distribution</h2><div id="verdict-chart" class="stack"></div><div id="verdict-legend" class="muted"></div></article>
      <article class="panel"><h2>Failure &amp; calibration triage</h2><div id="failure-chart"></div></article>
      <article class="panel"><h2>Latency split</h2><div id="latency-chart" class="latency"></div><p id="latency-caption" class="muted"></p></article>
      <article class="panel"><h2>System &amp; configuration health</h2><div id="system-health"></div></article>
    </div>
    <article class="panel"><h2>Version-stratified cohorts</h2><div class="table-wrap"><table><thead><tr><th>Prompt</th><th>Index</th><th>Mode</th><th>LLM</th><th>Samples</th><th>Accept %</th><th>p95 E2E ms</th></tr></thead><tbody id="cohort-table"></tbody></table></div></article>
  </section>
  <section id="release" class="section" hidden>
    <article class="panel"><h2>Baseline vs candidate</h2>
      <div class="controls"><label>Baseline <select id="baseline"></select></label><label>Candidate <select id="candidate"></select></label><button id="compare" class="primary">Compare cohorts</button></div>
      <div id="gate-summary" class="muted">Choose version pairs and compare.</div><div id="gate-details"></div>
    </article>
  </section>
  <section id="triage" class="section" hidden>
    <article class="panel"><h2>Actionable cases</h2><div class="controls"><label>Filter <select id="triage-filter"><option value="all">All</option><option>REJECT</option><option>EDIT</option><option>SCHEMA</option><option>PENDING</option><option>CALIBRATION</option></select></label><span id="triage-count" class="muted"></span></div><div id="triage-list"></div></article>
  </section>
  <section id="explorer" class="section" hidden>
    <article class="panel"><h2>Recent diagnosis runs</h2><div class="controls"><input id="run-search" type="search" placeholder="Search case, request, provider or model"><span id="run-count" class="muted"></span></div><div class="table-wrap"><table><thead><tr><th>Time</th><th>Case</th><th>Request</th><th>Provider / model</th><th>Run</th><th>Eligibility</th><th>Verdict</th><th>Validation</th><th>Retrieval / E2E ms</th></tr></thead><tbody id="run-table"></tbody></table></div></article>
  </section>
</main>
<script>
const $=id=>document.getElementById(id);
const esc=value=>String(value??"").replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
let overview=null,refreshTimer=null;
function fmt(value,digits=1){return value===null||value===undefined?"—":Number(value).toFixed(digits)}
function rateLabel(value){return value===null||value===undefined?"—":fmt(value,1)+"%"}
function renderVerdicts(data){const counts=data.counts||{},percent=data.percentages||{},items=[["ACCEPT","accept"],["EDIT","edit"],["REJECT","reject"]];$("verdict-chart").innerHTML=items.map(([name,cls])=>`<span class="${cls}" style="width:${Math.max(0,Number(percent[name]||0))}%">${Number(percent[name]||0)>=12?esc(name+" "+fmt(percent[name],0)+"%"):""}</span>`).join("");$("verdict-legend").textContent=items.map(([name])=>`${name}: ${counts[name]||0} (${rateLabel(percent[name])})`).join(" · ")}
function renderFailure(data){const counts=data.counts||{},cal=data.calibration_mismatch||{},values=Object.entries(counts).filter(([key])=>key!=="unclassified_verdict").map(([key,value])=>[key,value]);values.push(["calibration_mismatch",cal.count||0]);const max=Math.max(1,...values.map(x=>Number(x[1]||0)));$("failure-chart").innerHTML=values.map(([name,value])=>`<div class="bar-row"><span>${esc(name)}</span><div class="track"><div class="fill" style="width:${100*Number(value||0)/max}%"></div></div><strong>${esc(value)}</strong></div>`).join("")}
function renderCohorts(rows){$("cohort-table").innerHTML=(rows||[]).map(row=>{const g=row.group||{},f=row.funnel||{},v=row.verdict_rates||{},l=row.latency_ms||{};return `<tr><td>${esc(g.prompt_version??"—")}</td><td>${esc(g.index_version??"—")}</td><td>${esc(g.retrieval_mode??"—")}</td><td>${esc(g.llm_model??"—")}</td><td>${esc(f.evaluated_runs??0)}</td><td>${esc(rateLabel((v.percentages||{}).ACCEPT))}</td><td>${esc(fmt(((l.end_to_end||{}).p95),1))}</td></tr>`}).join("")}
function renderSystem(data){const c=data.config||{},s=data.security_scan||{},j=data.ingestion||{};$("security").textContent=s.status||"UNKNOWN";$("security").className="badge "+(s.status==="CLEAN"?"clean":"blocked");$("system-health").innerHTML=`<div><b>Provider:</b> ${esc(c.llm_provider||"unknown")} · ${esc(c.llm_model||"unknown")}</div><div><b>Embedding:</b> ${esc(c.embedding_model||"unknown")}</div><div><b>.env:</b> ${c.env_present?"present":"missing"} (values hidden)</div><div><b>Pre-flight:</b> ${esc(s.files_scanned||0)} files, ${esc(s.findings_count||0)} findings, ${esc(s.scan_errors_count||0)} scan errors</div><div><b>JSONL:</b> ${esc(j.valid_records||0)} records, ${esc(j.malformed_lines||0)} malformed lines</div>`}
function renderLatency(data){const r=data.retrieval||{},e=data.end_to_end||{},g=data.estimated_non_retrieval_overhead||{};const retrieval=Math.max(0,Number(r.p50||0)),overhead=Math.max(0,Number(g.p50||0)),denom=Math.max(1,retrieval+overhead);$("latency-chart").innerHTML=`<span class="retrieval" style="width:${100*retrieval/denom}%">Retrieval ${fmt(r.p50)} ms</span><span class="generation" style="width:${100*overhead/denom}%">Other ${fmt(g.p50)} ms</span>`;$("latency-caption").textContent=`p50 retrieval ${fmt(r.p50)} ms · p50 end-to-end ${fmt(e.p50)} ms · p95 end-to-end ${fmt(e.p95)} ms. “Other” is estimated as end-to-end minus retrieval and is not isolated LLM generation time.`}
function renderTriage(rows){const filter=$("triage-filter").value;const filtered=(rows||[]).filter(row=>filter==="all"|| (filter==="SCHEMA"&&row.failure_category==="schema_validation_failure") || (filter==="PENDING"&&row.human_decision==="PENDING") || (filter==="CALIBRATION"&&row.calibration_mismatch) || row.human_decision===filter);$("triage-count").textContent=`${filtered.length} cases`;$("triage-list").innerHTML=filtered.map(row=>{const detail={queries:row.queries,retrieved_chunk_ids:row.retrieved_chunk_ids,parsed_output:row.parsed_output,errors:row.errors,human_decision:row.human_decision,correction_reason:row.correction_reason,final_diagnosis:row.final_diagnosis,notes:row.notes,failure_category:row.failure_category,calibration_mismatch:row.calibration_mismatch};return `<details><summary>${esc(row.case_id||"—")} · ${esc(row.human_decision||"PENDING")} · ${esc(row.failure_category||"no failure category")} · ${esc(row.request_id||"")}</summary><pre>${esc(JSON.stringify(detail,null,2))}</pre></details>`}).join("")}
function renderRuns(rows){const q=$("run-search").value.trim().toLowerCase();const filtered=(rows||[]).filter(row=>!q||[row.case_id,row.request_id,row.provider,row.model,row.verdict].join(" ").toLowerCase().includes(q));$("run-count").textContent=`Showing ${filtered.length} of ${(rows||[]).length} recent runs`;$("run-table").innerHTML=filtered.map(row=>`<tr><td>${esc(row.timestamp||"—")}</td><td>${esc(row.case_id||"—")}</td><td>${esc(row.request_id||"—")}</td><td>${esc(row.provider||"—")} / ${esc(row.model||"—")}</td><td><span class="badge ${row.run_type==="MOCK"?"mock":"live"}">${esc(row.run_type||"UNKNOWN")}</span></td><td><span class="badge ${row.eligible?"eligible":"ineligible"}">${row.eligible?"ELIGIBLE":"INELIGIBLE"}</span></td><td>${esc(row.verdict||"PENDING")}</td><td>${esc(row.validation_status||"—")}</td><td>${esc(fmt(row.retrieval_latency_ms))} / ${esc(fmt(row.end_to_end_latency_ms))}</td></tr>`).join("")}
function populateCohorts(rows){const pairs=new Map();(rows||[]).forEach(row=>{const g=row.group||{};if(g.prompt_version!==null&&g.prompt_version!==undefined&&g.index_version!==null&&g.index_version!==undefined){const pair={prompt:String(g.prompt_version),index:String(g.index_version)};pairs.set(JSON.stringify(pair),pair)}});const opts=[...pairs.entries()];for(const id of ["baseline","candidate"]){const select=$(id),previous=select.value;select.replaceChildren();opts.forEach(([value,pair])=>select.add(new Option(`${pair.prompt} / ${pair.index}`,value)));if([...select.options].some(o=>o.value===previous))select.value=previous}if(opts.length>1&&$("candidate").selectedIndex===0)$("candidate").selectedIndex=opts.length-1}
function render(data){overview=data;const f=data.funnel||{},v=data.verdict_rates||{},lat=data.latency_ms||{};$("kpi-evaluated").textContent=f.evaluated_runs??0;$("kpi-accept").textContent=rateLabel((v.percentages||{}).ACCEPT);$("kpi-backlog").textContent=f.unreviewed_runs??0;$("kpi-latency").textContent=fmt((lat.end_to_end||{}).p95);$("kpi-malformed").textContent=(data.ingestion||{}).malformed_lines??0;renderVerdicts(v);renderFailure(data.failure_breakdown||{});renderLatency(data.latency_ms||{});renderSystem(data);renderCohorts(data.cohort_breakdown||[]);renderTriage(data.triage_cases||[]);renderRuns(data.recent_runs||[]);populateCohorts(data.cohort_breakdown||[]);$("connection").textContent=`Updated ${new Date(data.generated_at).toLocaleTimeString()}`}
async function refresh(){try{const include=$("include").checked;const response=await fetch(`/api/overview?include_ineligible=${include}`,{cache:"no-store"});if(!response.ok)throw new Error(`HTTP ${response.status}`);render(await response.json())}catch(error){$("connection").textContent=`Connection error: ${error.message}`}}
async function compare(){if(!$("baseline").value||!$("candidate").value||$("baseline").value===$("candidate").value){$("gate-summary").textContent="Choose two distinct version pairs to compare.";return}const b=JSON.parse($("baseline").value),c=JSON.parse($("candidate").value);const query=new URLSearchParams({baseline_prompt:b.prompt,baseline_index:b.index,candidate_prompt:c.prompt,candidate_index:c.index});$("gate-summary").textContent="Comparing…";try{const response=await fetch(`/api/regression?${query}`,{cache:"no-store"});const data=await response.json();if(!response.ok)throw new Error(data.error||`HTTP ${response.status}`);$("gate-summary").innerHTML=`Overall: <b class="gate-${esc(String(data.overall_verdict||"").toLowerCase())}">${esc(data.overall_verdict||"UNKNOWN")}</b>`;$("gate-details").innerHTML=`<h3>Gates</h3><pre>${esc(JSON.stringify(data.gates,null,2))}</pre><h3>Paired transitions</h3><pre>${esc(JSON.stringify(data.paired_case_transitions,null,2))}</pre><h3>Metric deltas</h3><pre>${esc(JSON.stringify(data.metric_deltas,null,2))}</pre>`}catch(error){$("gate-summary").textContent=`Comparison failed: ${error.message}`}}
document.querySelectorAll(".tab").forEach(button=>button.addEventListener("click",()=>{document.querySelectorAll(".tab").forEach(b=>b.classList.toggle("active",b===button));document.querySelectorAll(".section").forEach(section=>section.hidden=section.id!==button.dataset.tab)}));
$("refresh").addEventListener("click",refresh);$("include").addEventListener("change",refresh);$("triage-filter").addEventListener("change",()=>overview&&renderTriage(overview.triage_cases));$("run-search").addEventListener("input",()=>overview&&renderRuns(overview.recent_runs));$("compare").addEventListener("click",compare);
$("auto").addEventListener("change",()=>{if(refreshTimer)clearInterval(refreshTimer);refreshTimer=$("auto").checked?setInterval(refresh,10000):null});
refresh();
</script>
</body>
</html>"""


def _include_ineligible(value: Optional[str]) -> bool:
    return bool(value and value.strip().casefold() in {"1", "true", "yes", "on"})


def _secret_environment_values() -> List[str]:
    values = []
    for key, value in os.environ.items():
        if _SENSITIVE_FIELD.search(key) and value and len(value) >= 4:
            values.append(value)
    return sorted(set(values), key=len, reverse=True)


def _redact_text(value: str, secrets: Sequence[str]) -> str:
    redacted = value
    for secret in secrets:
        redacted = redacted.replace(secret, "[REDACTED]")
    for pattern, replacement in _TEXT_REDACTIONS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def _redact_payload(value: Any, secrets: Optional[Sequence[str]] = None) -> Any:
    known_secrets = list(secrets) if secrets is not None else _secret_environment_values()
    if isinstance(value, dict):
        return {
            _redact_text(key, known_secrets) if isinstance(key, str) else key: (
                "[REDACTED]"
                if isinstance(key, str) and _SENSITIVE_FIELD.search(key)
                else _redact_payload(item, known_secrets)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact_payload(item, known_secrets) for item in value]
    if isinstance(value, tuple):
        return [_redact_payload(item, known_secrets) for item in value]
    if isinstance(value, str):
        return _redact_text(value, known_secrets)
    return value


def _configured_model(provider: str) -> str:
    if provider == "groq":
        return (
            os.getenv("GROQ_MODEL")
            or os.getenv("LLM_MODEL")
            or "llama-3.3-70b-versatile"
        )
    if provider == "openai":
        return os.getenv("LLM_MODEL") or "gpt-4"
    if provider == "mock":
        return "deterministic-mock"
    return os.getenv("LLM_MODEL") or "unknown"


def _latency_split(runs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    overhead_rows = []
    for run in runs:
        retrieval = run.get("retrieval_latency_ms")
        end_to_end = run.get("end_to_end_latency_ms")
        if (
            isinstance(retrieval, (int, float))
            and not isinstance(retrieval, bool)
            and isinstance(end_to_end, (int, float))
            and not isinstance(end_to_end, bool)
        ):
            overhead_rows.append(
                {
                    "estimated_non_retrieval_overhead_ms": max(
                        0.0, end_to_end - retrieval
                    )
                }
            )
    return _latency_stats(
        overhead_rows, "estimated_non_retrieval_overhead_ms"
    )


def _run_details(
    runs_path: Path,
    reviews_path: Path,
    include_ineligible: bool,
) -> Dict[str, Any]:
    run_records, malformed_runs = _read_jsonl(Path(runs_path))
    review_records, malformed_reviews = _read_jsonl(Path(reviews_path))
    reviews, duplicate_reviews = _deduplicate_reviews(review_records)
    reviews_by_id = {
        request_id: review.payload
        for review in reviews
        if (request_id := _request_id(review.payload)) is not None
    }

    all_runs = []
    triage = []
    eligible_runs = []
    for item in run_records:
        run = item.payload
        reasons = _ineligibility_reasons(run)
        is_eligible = not reasons
        if is_eligible or include_ineligible:
            eligible_runs.append(run)

        request_id = _request_id(run)
        review = reviews_by_id.get(request_id) if request_id else None
        verdict = (
            str(review.get("human_decision", "")).strip().upper()
            if review is not None
            else "PENDING"
        )
        all_runs.append(
            {
                "line_number": item.line_number,
                "timestamp": run.get("timestamp"),
                "case_id": run.get("case_id"),
                "request_id": request_id,
                "provider": run.get("llm_provider"),
                "model": run.get("llm_model"),
                "run_type": (
                    "MOCK"
                    if run.get("is_mock_llm") is True
                    else "LIVE"
                    if run.get("is_mock_llm") is False
                    else "UNKNOWN"
                ),
                "eligible": is_eligible,
                "ineligibility_reasons": reasons,
                "verdict": verdict,
                "validation_status": run.get("validation_status"),
                "retrieval_latency_ms": run.get("retrieval_latency_ms"),
                "end_to_end_latency_ms": run.get("end_to_end_latency_ms"),
            }
        )

        if not is_eligible and not include_ineligible:
            continue
        failure_category = _failure_category(run, review)
        calibration_mismatch = _calibration_mismatch(run, review)
        if (
            review is None
            or verdict in {"EDIT", "REJECT"}
            or failure_category in {"schema_validation_failure", "empty_retrieval"}
            or calibration_mismatch
        ):
            triage.append(
                {
                    "case_id": run.get("case_id"),
                    "request_id": request_id,
                    "queries": run.get("queries", []),
                    "retrieved_chunk_ids": run.get("retrieved_chunk_ids", []),
                    "parsed_output": run.get("parsed_output"),
                    "errors": run.get("errors", []),
                    "human_decision": verdict,
                    "correction_reason": (
                        review.get("correction_reason") if review else None
                    ),
                    "final_diagnosis": (
                        review.get("final_diagnosis") if review else None
                    ),
                    "notes": review.get("notes") if review else None,
                    "failure_category": failure_category,
                    "calibration_mismatch": calibration_mismatch,
                }
            )

    def chronological_key(row: Dict[str, Any]):
        parsed = _parse_timestamp(row.get("timestamp"))
        return (
            parsed is not None,
            parsed or datetime.min.replace(tzinfo=timezone.utc),
            row["line_number"],
        )

    run_order = {
        row["request_id"]: chronological_key(row)
        for row in all_runs
        if row.get("request_id") is not None
    }
    all_runs.sort(key=chronological_key, reverse=True)
    triage.sort(
        key=lambda row: run_order.get(
            row.get("request_id"),
            (False, datetime.min.replace(tzinfo=timezone.utc), 0),
        ),
        reverse=True,
    )
    return {
        "all_runs": all_runs,
        "triage": triage[:TRIAGE_CASE_LIMIT],
        "eligible_runs": eligible_runs,
        "valid_run_records": len(run_records),
        "valid_review_records": len(review_records),
        "malformed_lines": malformed_runs + malformed_reviews,
        "malformed_run_lines": malformed_runs,
        "malformed_review_lines": malformed_reviews,
        "duplicate_review_records": duplicate_reviews,
    }


def _failure_summary(
    runs_path: Path,
    reviews_path: Path,
    include_ineligible: bool,
) -> Dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="netsage-dashboard-phase6-") as temp_dir:
        return run_analysis(
            Path(runs_path),
            Path(reviews_path),
            Path(temp_dir),
            include_ineligible=include_ineligible,
        )


def build_overview(
    runs_path: Path = DEFAULT_RUNS_PATH,
    reviews_path: Path = DEFAULT_REVIEWS_PATH,
    include_ineligible: bool = False,
) -> Dict[str, Any]:
    """Build the live, JSON-serializable dashboard payload without exposing secrets."""
    failure = _failure_summary(runs_path, reviews_path, include_ineligible)
    details = _run_details(runs_path, reviews_path, include_ineligible)
    scan_report = scan_paths(SECRET_SCAN_TARGETS)
    provider = (os.getenv("LLM_PROVIDER") or "openai").strip().casefold()
    if not provider:
        provider = "openai"

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "include_ineligible": include_ineligible,
        "config": {
            "llm_provider": provider,
            "llm_model": _configured_model(provider),
            "embedding_model": os.getenv("EMBEDDING_MODEL")
            or "all-MiniLM-L6-v2",
            "env_present": (ROOT / ".env").is_file(),
        },
        "security_scan": {
            "status": (
                "CLEAN"
                if scan_report["finding_count"] == 0
                and not scan_report["scan_errors"]
                else "BLOCKED"
            ),
            "files_scanned": scan_report["scanned_files"],
            "findings_count": scan_report["finding_count"],
            "scan_errors_count": len(scan_report["scan_errors"]),
        },
        "ingestion": {
            "valid_records": (
                details["valid_run_records"] + details["valid_review_records"]
            ),
            "valid_run_records": details["valid_run_records"],
            "valid_review_records": details["valid_review_records"],
            "malformed_lines": details["malformed_lines"],
            "malformed_run_lines": details["malformed_run_lines"],
            "malformed_review_lines": details["malformed_review_lines"],
            "duplicate_review_records": details["duplicate_review_records"],
        },
        "funnel": failure["funnel"],
        "ineligible_reason_counts": failure["ineligible_reason_counts"],
        "verdict_rates": failure["verdict_rates"],
        "failure_breakdown": failure["failure_breakdown"],
        "latency_ms": {
            **failure["latency_ms"],
            "estimated_non_retrieval_overhead": _latency_split(
                details["eligible_runs"]
            ),
        },
        "cohort_breakdown": failure["version_stratified_metrics"],
        "triage_cases": details["triage"],
        "recent_runs": details["all_runs"][:RECENT_RUN_LIMIT],
        "recent_run_count": len(details["all_runs"]),
    }
    return _redact_payload(payload)


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(
        _redact_payload(payload),
        ensure_ascii=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


def make_handler(
    runs_path: Path = DEFAULT_RUNS_PATH,
    reviews_path: Path = DEFAULT_REVIEWS_PATH,
):
    class DashboardHandler(BaseHTTPRequestHandler):
        def log_message(self, format_string: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path == "/":
                body = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; "
                    "script-src 'unsafe-inline'; connect-src 'self'; "
                    "img-src 'self' data:; base-uri 'none'; form-action 'none'",
                )
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return

            params = parse_qs(parsed.query, keep_blank_values=True)
            if parsed.path == "/api/overview":
                try:
                    payload = build_overview(
                        runs_path,
                        reviews_path,
                        include_ineligible=_include_ineligible(
                            params.get("include_ineligible", [None])[0]
                        ),
                    )
                except (OSError, ValueError, TypeError) as exc:
                    _json_response(
                        self,
                        500,
                        {"error": "overview_unavailable", "error_type": type(exc).__name__},
                    )
                    return
                _json_response(self, 200, payload)
                return

            if parsed.path == "/api/regression":
                def value(name: str) -> Optional[str]:
                    result = params.get(name, [None])[0]
                    return result[:256] if result else None

                try:
                    with tempfile.TemporaryDirectory(
                        prefix="netsage-dashboard-phase7-"
                    ) as temp_dir:
                        report = run_regression_gate(
                            Path(runs_path),
                            Path(reviews_path),
                            Path(temp_dir),
                            baseline_prompt=value("baseline_prompt"),
                            baseline_index=value("baseline_index"),
                            candidate_prompt=value("candidate_prompt"),
                            candidate_index=value("candidate_index"),
                            retrieval_mode=value("retrieval_mode"),
                            llm_model=value("llm_model"),
                        )
                except (OSError, ValueError, TypeError) as exc:
                    _json_response(
                        self,
                        500,
                        {
                            "error": "regression_comparison_unavailable",
                            "error_type": type(exc).__name__,
                        },
                    )
                    return
                _json_response(self, 200, report)
                return

            _json_response(self, 404, {"error": "not_found"})

        def do_POST(self) -> None:
            _json_response(self, 405, {"error": "method_not_allowed"})

    return DashboardHandler


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the local read-only NetSage monitoring dashboard."
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument("--runs-path", type=Path, default=DEFAULT_RUNS_PATH)
    parser.add_argument("--reviews-path", type=Path, default=DEFAULT_REVIEWS_PATH)
    parser.add_argument(
        "--once",
        action="store_true",
        help="Build and validate the dashboard payload, then exit without serving",
    )
    args = parser.parse_args(argv)
    load_dotenv_if_present(ROOT / ".env")

    if args.once:
        payload = build_overview(args.runs_path, args.reviews_path)
        json.dumps(payload, ensure_ascii=True, allow_nan=False)
        print(
            "Dashboard payload valid: "
            f"{payload['ingestion']['valid_records']} records, "
            f"{payload['funnel']['evaluated_runs']} evaluated, "
            f"security={payload['security_scan']['status']}."
        )
        return 0

    server = ThreadingHTTPServer(
        (args.host, args.port),
        make_handler(args.runs_path, args.reviews_path),
    )
    address, port = server.server_address[:2]
    print(f"NetSage dashboard listening at http://{address}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nDashboard stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
