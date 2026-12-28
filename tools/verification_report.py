"""Summarize fresh Maven reports and check preserved design sources without changing them."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    baseline = json.loads((ROOT / "thiet_ke/bo_so_do_day_du/preserved_hashes.json").read_text(encoding="utf-8"))
    changed = [name for name, checksum in baseline.items() if not (ROOT / name).is_file() or sha256(ROOT / name) != checksum]
    if changed:
        raise SystemExit("Preserved sources differ: " + ", ".join(changed))
    sources = [ROOT / "backend/pom.xml", *list((ROOT / "backend/src").rglob("*.java")), *list((ROOT / "backend/src").rglob("*.yml")), *list((ROOT / "backend/src").rglob("*.sql")), *list((ROOT / "backend/src").rglob("*.json"))]
    newest = max(path.stat().st_mtime_ns for path in sources)
    suites = []
    for path in sorted((ROOT / "backend/target/surefire-reports").glob("TEST-*.xml")):
        if path.stat().st_mtime_ns < newest:
            raise SystemExit("Test report is older than source. Run Maven verify first.")
        suite = ET.parse(path).getroot()
        suites.append({"suite": suite.attrib["name"], **{key: int(suite.attrib.get(key, 0)) for key in ("tests", "failures", "errors", "skipped")}})
    if len(suites) < 2 or any(suite["failures"] or suite["errors"] or suite["skipped"] for suite in suites):
        raise SystemExit("Missing, failing or skipped test suites. Inspect surefire-reports.")
    jar = ROOT / "backend/target/backend-0.1.0-SNAPSHOT.jar"
    # Test-only changes do not require Maven to rewrite an identical main JAR.
    # Test report freshness above still covers every test source and fixture.
    packaged_sources = [ROOT / "backend/pom.xml", *[p for p in (ROOT / "backend/src/main").rglob("*") if p.is_file()]]
    if not jar.is_file() or jar.stat().st_mtime_ns < max(p.stat().st_mtime_ns for p in packaged_sources):
        raise SystemExit("Packaged JAR is older than source. Run Maven verify first.")
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_tests": sum(suite["tests"] for suite in suites),
        "suites": suites,
        "preserved_sources_checked": len(baseline),
        "preserved_sources_changed": changed,
        "jar_sha256": sha256(jar),
        "java_source_fingerprint": hashlib.sha256("\n".join(f"{p.relative_to(ROOT).as_posix()} {sha256(p)}" for p in sorted(sources)).encode()).hexdigest(),
        "scope": "Identity, synthetic MQTT/TLS/PPG, bidirectional PPG pages, recording navigation and permission revocation, firmware C++ wire fixtures and reboot reconciliation, statistics, alerts/notifications, FCM/WNS HTTP contracts, HTTPS/WSS, AI tools/conversation pagination, PDF/TXT parser and authorized page previews, PostgreSQL knowledge/citations, actual operator CLI, Spring-FastAPI network and Ollama protocol fixtures",
        "default_maven_vector_scope": "Default PostgreSQL test suites exclude V9. Actual pgvector/model runtime evidence is separate in output/local-runtime-verification.json.",
        "not_yet_verified": ["Flutter native build/picker/end-to-end", "real FCM/WNS delivery", "general medical LLM/embedding quality and grounding beyond the synthetic technical fixture", "storage recovery/retention", "real ESP32/MAX30102", "Internet deployment and operational resilience", "Mosquitto load and recovery under faults"],
        "complete_system": False,
    }
    target = ROOT / "output/implementation-verification.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{report['total_tests']} tests passed; {len(baseline)} preserved sources unchanged. Report: {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
