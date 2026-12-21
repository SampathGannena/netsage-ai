"""
Case Ingestor - Load cases from CSV and convert to CaseData objects.
"""

import csv
from pathlib import Path
from typing import List, Dict, Any, Optional
from .models import CaseData


class CaseIngestor:
    """Load and ingest cases from CSV file."""
    
    # Expected CSV columns (must match data/cases.csv)
    REQUIRED_COLUMNS = [
        "case_id",
        "symptom",
        "topology_note",
        "show_outputs",
        "expected_fault",
        "osi_layer",
        "concept",
        "severity",
        "expected_next_command",
        "expected_fix",
    ]
    
    @staticmethod
    def load_cases(
        csv_path: str,
        artifact_dir: Optional[str] = None,
    ) -> List[CaseData]:
        """
        Load all cases from CSV file.
        
        Args:
            csv_path: Path to data/cases.csv
        
        Returns:
            List of CaseData objects
        """
        cases = []
        csv_file = Path(csv_path)
        
        if not csv_file.exists():
            raise FileNotFoundError(f"Cases file not found: {csv_path}")
        
        artifacts_by_case = CaseIngestor._find_packet_tracer_artifacts(
            Path(artifact_dir) if artifact_dir else csv_file.parent / "knowledge",
            csv_file.resolve().parent.parent,
        )

        try:
            with open(csv_file, 'r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                
                missing_columns = set(CaseIngestor.REQUIRED_COLUMNS) - set(reader.fieldnames or [])
                if missing_columns:
                    raise ValueError(
                        f"Cases CSV is missing required columns: {sorted(missing_columns)}"
                    )
                
                for row in reader:
                    case = CaseData(
                        case_id=row["case_id"].strip(),
                        symptom=row["symptom"].strip(),
                        topology_note=row["topology_note"].strip(),
                        show_outputs=row["show_outputs"].strip(),
                        expected_fault=row["expected_fault"].strip(),
                        osi_layer=row["osi_layer"].strip(),
                        concept=row["concept"].strip(),
                        severity=row["severity"].strip(),
                        expected_next_command=row["expected_next_command"].strip(),
                        expected_fix=row["expected_fix"].strip(),
                        config_snippet=(row.get("config_snippet") or "").strip(),
                        related_artifacts=artifacts_by_case.get(
                            row["case_id"].strip(), []
                        ),
                    )
                    
                    # Validate case
                    CaseIngestor._validate_case(case)
                    cases.append(case)
        
        except (OSError, csv.Error, KeyError, ValueError) as e:
            raise RuntimeError(f"Error loading cases from {csv_path}: {str(e)}")
        
        if not cases:
            raise ValueError("No cases loaded from CSV")
        
        return cases

    @staticmethod
    def _find_packet_tracer_artifacts(
        artifact_dir: Path,
        project_root: Path,
    ) -> Dict[str, List[str]]:
        """Associate .pkt files with case IDs without attempting binary parsing."""
        artifacts: Dict[str, List[str]] = {}
        if not artifact_dir.is_dir():
            return artifacts

        for path in sorted(artifact_dir.glob("*.pkt")):
            case_id = path.stem.split("_", maxsplit=1)[0]
            try:
                artifact_path = path.resolve().relative_to(project_root).as_posix()
            except ValueError:
                artifact_path = path.name
            artifacts.setdefault(case_id, []).append(artifact_path)
        return artifacts
    
    @staticmethod
    def _validate_case(case: CaseData) -> None:
        """Validate a case has required fields."""
        if not case.case_id or not case.symptom or not case.expected_fault:
            raise ValueError(f"Case {case.case_id} missing required fields")
    
    @staticmethod
    def load_and_index_by_concept(csv_path: str) -> Dict[str, List[CaseData]]:
        """
        Load cases and index by concept.
        
        Args:
            csv_path: Path to data/cases.csv
        
        Returns:
            Dict mapping concept to list of cases
        """
        cases = CaseIngestor.load_cases(csv_path)
        concepts = {}
        
        for case in cases:
            if case.concept not in concepts:
                concepts[case.concept] = []
            concepts[case.concept].append(case)
        
        return concepts
    
    @staticmethod
    def load_and_index_by_severity(csv_path: str) -> Dict[str, List[CaseData]]:
        """
        Load cases and index by severity.
        
        Args:
            csv_path: Path to data/cases.csv
        
        Returns:
            Dict mapping severity to list of cases
        """
        cases = CaseIngestor.load_cases(csv_path)
        severities = {}
        
        for case in cases:
            if case.severity not in severities:
                severities[case.severity] = []
            severities[case.severity].append(case)
        
        return severities
    
    @staticmethod
    def get_statistics(csv_path: str) -> Dict[str, Any]:
        """
        Get statistics about the dataset.
        
        Args:
            csv_path: Path to data/cases.csv
        
        Returns:
            Dict with statistics
        """
        cases = CaseIngestor.load_cases(csv_path)
        
        concepts = {}
        severities = {}
        osi_layers = {}
        
        for case in cases:
            # Count concepts
            concepts[case.concept] = concepts.get(case.concept, 0) + 1
            
            # Count severities
            severities[case.severity] = severities.get(case.severity, 0) + 1
            
            # Count OSI layers
            osi_layers[case.osi_layer] = osi_layers.get(case.osi_layer, 0) + 1
        
        return {
            "total_cases": len(cases),
            "concepts": concepts,
            "severities": severities,
            "osi_layers": osi_layers,
            "cases": cases,
        }
