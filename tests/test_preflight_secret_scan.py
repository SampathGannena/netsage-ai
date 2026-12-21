import json
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import preflight_secret_scan as scanner


def test_detects_high_risk_tokens_and_network_credentials(tmp_path):
    source = tmp_path / "secrets.md"
    secret_values = (
        "sk-proj-0123456789ABCDEFGHIJKLMN",
        "AKIAABCDEFGHIJKLMNOP",
        "ASIAABCDEFGHIJKLMNOP",
        "Bearer longBearerSecret123456",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signatureValue987",
        "OpenAiSecretValue98765",
        "EnableSecretValue98765",
        "UserSecretValue98765",
        "CommunityValue98765",
        "TacacsValue98765",
        "RadiusValue98765",
        "UriPassword98765",
    )
    source.write_text(
        "\n".join(
            [
                f"api_key = '{secret_values[0]}'",
                f"access_key: {secret_values[1]}",
                f"secondary_id: {secret_values[2]}",
                f"Authorization: {secret_values[3]}",
                secret_values[4],
                "-----BEGIN RSA PRIVATE KEY-----",
                f'client_secret: "{secret_values[5]}"',
                f"enable secret 5 {secret_values[6]}",
                f"username ops secret 0 {secret_values[7]}",
                f"snmp-server community {secret_values[8]} RO",
                f"tacacs-server key {secret_values[9]}",
                f"radius-server key {secret_values[10]}",
                f"https://netadmin:{secret_values[11]}@router.example.net/api",
            ]
        ),
        encoding="utf-8",
    )

    report = scanner.scan_paths([source])
    categories = {item["category"] for item in report["findings"]}

    assert report["finding_count"] >= 13
    assert {
        "openai_api_key",
        "aws_access_key_id",
        "bearer_token",
        "jwt",
        "pem_private_key",
        "credential_assignment",
        "enable_secret",
        "username_secret",
        "snmp_community",
        "tacacs_key",
        "radius_key",
        "uri_credentials",
    } <= categories
    serialized = json.dumps(report)
    for secret in secret_values:
        assert secret not in serialized
    assert all("masked_match" in item for item in report["findings"])


def test_ignores_placeholders_and_environment_variable_lookups(tmp_path):
    source = tmp_path / "safe.yaml"
    source.write_text(
        "\n".join(
            [
                "api_key: <REDACTED>",
                "password: placeholder",
                "secret_key=changeme",
                "passwd: dummy",
                "access_token: ${ACCESS_TOKEN}",
                'client_secret: os.environ["CLIENT_SECRET"]',
                'api_key: getenv("OPENAI_API_KEY")',
                "username lab secret example",
                "snmp-server community ****** RO",
            ]
        ),
        encoding="utf-8",
    )

    report = scanner.scan_paths([source])

    assert report["finding_count"] == 0


def test_directory_scan_skips_generated_and_binary_content(tmp_path):
    target = tmp_path / "input"
    (target / "docs").mkdir(parents=True)
    (target / "reports").mkdir()
    (target / ".venv").mkdir()
    (target / "docs" / "reference.MD").write_text(
        "password: realNetworkSecret98765\n",
        encoding="utf-8",
    )
    (target / "docs" / "lab.pkt").write_text(
        "password: binaryLikeSecret98765\n",
        encoding="utf-8",
    )
    (target / "reports" / "generated.json").write_text(
        "api_key: generatedSecret98765\n",
        encoding="utf-8",
    )
    (target / ".venv" / "settings.json").write_text(
        "api_key: ignoredSecret98765\n",
        encoding="utf-8",
    )

    report = scanner.scan_paths([target])

    assert report["scanned_files"] == 1
    assert report["finding_count"] == 1
    assert report["findings"][0]["path"].endswith("reference.MD")


def test_cli_writes_only_masked_json_report_and_returns_finding_status(
    tmp_path, monkeypatch, capsys
):
    root = tmp_path / "project"
    reports = root / "reports"
    reports.mkdir(parents=True)
    source = tmp_path / "case.json"
    secret = "sk-proj-0123456789ABCDEFGHIJKLMN"
    source.write_text(json.dumps({"api_key": secret}), encoding="utf-8")
    monkeypatch.setattr(scanner, "PROJECT_ROOT", root)
    monkeypatch.setattr(scanner, "REPORTS_DIR", reports)

    code = scanner.main(
        [str(source), "--json-out", str(reports / "scan.json")]
    )

    output = capsys.readouterr().out
    saved_report = (reports / "scan.json").read_text(encoding="utf-8")
    assert code == 1
    assert secret not in output
    assert secret not in saved_report
    assert "masked_match" in saved_report


def test_env_assignment_allowlist_does_not_hide_unrelated_secret():
    findings = scanner._line_findings(
        'api_key=os.environ["API_KEY"]; password="realPassphrase98765"'
    )

    assert findings == [
        {
            "category": "credential_assignment",
            "masked_match": "real...65",
        }
    ]
