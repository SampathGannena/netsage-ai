import json
from pathlib import Path

import pandas as pd
import streamlit as st
import plotly.express as px


ROOT = Path(__file__).resolve().parents[1]


@st.cache_data
def load_cases():
    p = ROOT / "data" / "cases.csv"
    if p.exists():
        return pd.read_csv(p)
    return pd.DataFrame()


@st.cache_data
def load_ai_outputs():
    p = ROOT / "outputs" / "ai_diagnoses.json"
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            return pd.json_normalize(data)
        except Exception:
            return pd.DataFrame()
    return pd.DataFrame()


@st.cache_data
def load_evaluation():
    p = ROOT / "outputs" / "evaluation_results.csv"
    if p.exists():
        return pd.read_csv(p)
    return pd.DataFrame()


@st.cache_data
def load_reviews():
    # Try JSONL format first (current format), fall back to CSV
    p_jsonl = ROOT / "reviews" / "human_reviews.jsonl"
    p_csv = ROOT / "reviews" / "responsible_ai_log.csv"
    
    if p_jsonl.exists():
        try:
            records = []
            with open(p_jsonl, "r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        records.append(json.loads(line))
            return pd.DataFrame(records)
        except Exception:
            pass
    
    if p_csv.exists():
        try:
            return pd.read_csv(p_csv)
        except Exception:
            pass
    
    return pd.DataFrame()


def main():
    st.set_page_config(layout="wide", page_title="NetSage AI Dashboard")
    st.title("NetSage AI — Dashboard")

    cases = load_cases()
    ai = load_ai_outputs()
    evals = load_evaluation()
    reviews = load_reviews()

    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Total cases", len(cases))
    with col2:
        st.metric("AI diagnoses", len(ai))
    with col3:
        st.metric("Human reviews logged", len(reviews))

    st.header("Issue Type Distribution")
    if not cases.empty and "concept" in cases.columns:
        fig = px.histogram(cases, x="concept", title="Issues by Concept")
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No case data available to show issue distribution.")

    st.header("Severity Distribution")
    if not cases.empty and "severity" in cases.columns:
        fig2 = px.histogram(cases, x="severity", title="Cases by Severity")
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No severity data available.")

    st.header("AI vs Human Review")
    if not reviews.empty:
        summary = reviews["human_decision"].value_counts().reset_index()
        summary.columns = ["decision", "count"]
        fig3 = px.pie(summary, names="decision", values="count", title="Human Review Decisions")
        st.plotly_chart(fig3, use_container_width=True)

        if "ai_confidence" in reviews.columns:
            st.subheader("AI confidence distribution (reviewed cases)")
            st.plotly_chart(px.histogram(reviews, x="ai_confidence", nbins=20), use_container_width=True)
    else:
        st.info("No human review records found.")

    st.header("Rule Checker Results")
    if not ai.empty and "rule_results" in ai.columns:
        # rule_results is a nested dict/string containing results
        def extract_rule_summary(row):
            try:
                rr = row
                if isinstance(rr, str):
                    rr = json.loads(rr)
                if isinstance(rr, dict):
                    return f"Pass: {rr.get('passed', 0)}, Fail: {rr.get('failed', 0)}, Unknown: {rr.get('unknown', 0)}"
            except Exception:
                pass
            return None
        
        summaries = ai["rule_results"].apply(extract_rule_summary)
        rule_df = pd.concat([
            ai[["case_id"]].reset_index(drop=True),
            summaries.rename("rule_check_summary").reset_index(drop=True)
        ], axis=1).dropna(subset=["rule_check_summary"])
        
        if not rule_df.empty:
            st.dataframe(rule_df)
        else:
            st.info("No rule-check results found.")
    else:
        st.info("No rule-check results embedded in AI outputs.")

    st.header("Sample AI Diagnoses")
    if not ai.empty:
        show_cols = [c for c in ["case_id", "root_cause", "confidence", "osi_layer", "concept", "severity"] if c in ai.columns]
        st.dataframe(ai[show_cols].head(50))
    else:
        st.info("No AI diagnosis outputs found.")

    st.header("Evaluation Results")
    if not evals.empty:
        st.dataframe(evals)
    else:
        st.info("No evaluation results found.")

    st.markdown("---")
    st.caption("Data sources: data/cases.csv, outputs/ai_diagnoses.json, outputs/evaluation_results.csv, reviews/responsible_ai_log.csv")


if __name__ == "__main__":
    main()
