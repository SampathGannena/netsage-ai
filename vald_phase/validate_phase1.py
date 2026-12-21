#!/usr/bin/env python3
"""
Phase 1 Validation: Verify cases.csv is complete and properly formatted.
"""

import pandas as pd
import sys
from pathlib import Path

def validate_cases_csv():
    """Validate the cases.csv dataset."""
    
    cases_path = Path("data/cases.csv")
    
    if not cases_path.exists():
        print(f"❌ ERROR: {cases_path} not found")
        return False
    
    # Load dataset
    try:
        df = pd.read_csv(cases_path)
        print(f"✅ Loaded {len(df)} cases from cases.csv")
    except Exception as e:
        print(f"❌ ERROR loading CSV: {e}")
        return False
    
    # Validate required columns
    required_cols = [
        'case_id', 'symptom', 'topology_note', 'show_outputs',
        'expected_fault', 'osi_layer', 'concept', 'severity',
        'expected_next_command', 'expected_fix'
    ]
    
    missing_cols = [col for col in required_cols if col not in df.columns]
    if missing_cols:
        print(f"❌ ERROR: Missing columns: {missing_cols}")
        return False
    print(f"✅ All required columns present")
    
    # Check for required values
    for col in required_cols:
        null_count = df[col].isnull().sum()
        if null_count > 0:
            print(f"❌ ERROR: Column '{col}' has {null_count} null values")
            return False
    print(f"✅ No null values in any column")
    
    # Validate case IDs are unique
    if len(df['case_id'].unique()) != len(df):
        print(f"❌ ERROR: Duplicate case_ids found")
        return False
    print(f"✅ All case_ids are unique")
    
    # Validate case ID format
    invalid_ids = df[~df['case_id'].str.match(r'^C\d{3}$')]['case_id'].tolist()
    if invalid_ids:
        print(f"❌ ERROR: Invalid case_id format (should be Cxxx): {invalid_ids}")
        return False
    print(f"✅ All case_ids follow correct format (Cxxx)")
    
    # Validate concept values
    valid_concepts = {'VLAN', 'Gateway', 'DHCP', 'DNS', 'Routing', 'ACL', 'NAT', 'Wireless'}
    invalid_concepts = df[~df['concept'].isin(valid_concepts)]['concept'].unique().tolist()
    if invalid_concepts:
        print(f"❌ ERROR: Invalid concepts: {invalid_concepts}")
        return False
    print(f"✅ All concepts are valid")
    
    # Validate severity values
    valid_severity = {'Low', 'Medium', 'High', 'Critical'}
    invalid_severity = df[~df['severity'].isin(valid_severity)]['severity'].unique().tolist()
    if invalid_severity:
        print(f"❌ ERROR: Invalid severity levels: {invalid_severity}")
        return False
    print(f"✅ All severity levels are valid")
    
    # Validate OSI layers
    valid_layers = {'Layer 1', 'Layer 2', 'Layer 3', 'Layer 4', 'Layer 1/2', 'Layer 2/3', 'Layer 3/4'}
    invalid_layers = df[~df['osi_layer'].isin(valid_layers)]['osi_layer'].unique().tolist()
    if invalid_layers:
        print(f"❌ ERROR: Invalid OSI layers: {invalid_layers}")
        return False
    print(f"✅ All OSI layers are valid")
    
    # Check minimum case count
    if len(df) < 30:
        print(f"❌ ERROR: Dataset has only {len(df)} cases; minimum is 30")
        return False
    print(f"✅ Dataset has {len(df)} cases (minimum 30 required)")
    
    # Validate concept distribution
    concept_dist = df['concept'].value_counts().to_dict()
    print("\n📊 Concept Distribution:")
    for concept in sorted(valid_concepts):
        count = concept_dist.get(concept, 0)
        status = "✅" if count > 0 else "⚠️ "
        print(f"  {status} {concept:12} : {count:2} cases")
    
    # Check minimum distribution
    min_per_concept = 3  # At least 3 per concept (flexible for smaller datasets)
    under_distributed = [c for c, cnt in concept_dist.items() if cnt < min_per_concept]
    if under_distributed:
        print(f"⚠️  WARNING: {under_distributed} have fewer than {min_per_concept} cases")
    
    # Validate severity distribution
    severity_dist = df['severity'].value_counts().to_dict()
    print("\n📊 Severity Distribution:")
    for sev in ['Low', 'Medium', 'High', 'Critical']:
        count = severity_dist.get(sev, 0)
        print(f"  {sev:12} : {count:2} cases")
    
    # Validate OSI layer distribution
    osi_dist = df['osi_layer'].value_counts().to_dict()
    print("\n📊 OSI Layer Distribution:")
    for layer in sorted(osi_dist.keys()):
        count = osi_dist[layer]
        print(f"  {layer:12} : {count:2} cases")
    
    # Check for reasonable text lengths
    print("\n📏 Content Length Validation:")
    short_symptoms = df[df['symptom'].str.len() < 20]
    if len(short_symptoms) > 0:
        print(f"⚠️  {len(short_symptoms)} cases have very short symptoms")
    
    short_fixes = df[df['expected_fix'].str.len() < 20]
    if len(short_fixes) > 0:
        print(f"⚠️  {len(short_fixes)} cases have very short fixes")
    
    print("✅ Content length validation passed")
    
    # Summary statistics
    print("\n📈 Summary Statistics:")
    print(f"  Total cases        : {len(df)}")
    print(f"  Unique concepts    : {df['concept'].nunique()}")
    print(f"  Avg symptom length : {df['symptom'].str.len().mean():.0f} chars")
    print(f"  Avg evidence length: {df['show_outputs'].str.len().mean():.0f} chars")
    print(f"  Avg fix length     : {df['expected_fix'].str.len().mean():.0f} chars")
    
    return True

if __name__ == "__main__":
    print("=" * 60)
    print("NetSage AI — Phase 1 Validation")
    print("=" * 60)
    print()
    
    success = validate_cases_csv()
    
    print()
    print("=" * 60)
    if success:
        print("✅ PHASE 1 VALIDATION PASSED")
        print("Dataset is ready for Phase 2 (Rule Checker Implementation)")
    else:
        print("❌ PHASE 1 VALIDATION FAILED")
        print("Please fix the errors above before proceeding")
        sys.exit(1)
    print("=" * 60)
