"""Automated Section 11 Release Gate & Integration Verification Harness.

Exits 0 ONLY when all required gates pass against live endpoints.
Exits 2 when one or more gates are BLOCKED / NOT COMPLETE (per PDF Release Rule).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = ROOT_DIR.parent
sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel, create_engine  # noqa: E402
from sqlmodel.pool import StaticPool  # noqa: E402

from app.composer.adapters import (  # noqa: E402
    HttpBucketEvidenceAdapter,
    HttpCapabilityRegistryAdapter,
    HttpMduAdapter,
    HttpTantraHandoffAdapter,
    RegistryUnavailableError,
    build_ecosystem_matrix,
)
from app.database import get_session  # noqa: E402
from app.main import app  # noqa: E402


def main() -> int:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    gates: list[dict[str, object]] = []

    with Session(engine) as session:
        app.dependency_overrides[get_session] = lambda: session
        client = TestClient(app)

        # Gate 1: Core Composer Function (local deterministic engine)
        snap = {
            "snapshot_id": "gate-snap-01",
            "capabilities": [
                {
                    "capability_id": "cap.core.test",
                    "name": "Core Test",
                    "owner": "Composer",
                    "layer": "core",
                    "purpose": "Gate verification",
                    "version": "1.0.0",
                }
            ],
        }
        client.post("/composer/snapshots", json=snap)
        comp = client.post(
            "/composer/compose",
            json={
                "snapshot_id": "gate-snap-01",
                "composition_id": "gate-comp-01",
                "save": True,
                "objective": {
                    "title": "Gate Check",
                    "required_capabilities": ["cap.core.test"],
                },
            },
        )
        repro = client.post("/composer/compositions/gate-comp-01/reproduce")
        core_ok = (
            comp.status_code == 200
            and comp.json().get("is_valid") is True
            and repro.status_code == 200
            and repro.json().get("deterministic_match") is True
        )
        gates.append(
            {
                "gate": "Core function",
                "status": "PASS" if core_ok else "FAIL",
                "owner": "Rhugved Chavan",
                "evidence": f"config_hash={comp.json().get('config_hash', '')[:16]}",
            }
        )

        matrix = {r.integration: r.model_dump(mode="json") for r in build_ecosystem_matrix(live_probe=True)}

        # Gate 2: Authenticated MDU
        mdu_adapter = HttpMduAdapter.from_env()
        mdu_probe = mdu_adapter.probe()
        if mdu_probe.status == "live":
            try:
                mdu_summary = mdu_adapter.get_discovery_summary()
                mdu_gate_status = "PASS"
                mdu_detail = f"Live MDU summary fetched: keys={list(mdu_summary.keys())}"
            except RegistryUnavailableError as exc:
                mdu_gate_status = "BLOCKED"
                mdu_detail = exc.message
        else:
            mdu_gate_status = "BLOCKED"
            mdu_detail = f"{mdu_probe.missing_contract or ''} | {mdu_probe.detail}"
        gates.append(
            {
                "gate": "MDU Canonical Registry",
                "status": mdu_gate_status,
                "owner": "MDU Owners + Rhugved Chavan",
                "evidence": mdu_detail,
            }
        )

        # Gate 3: Bucket + Replay
        bucket_probe = HttpBucketEvidenceAdapter.from_env().probe()
        gates.append(
            {
                "gate": "Evidence / Bucket + Replay",
                "status": "PASS" if bucket_probe.status == "live" else "BLOCKED",
                "owner": bucket_probe.owner,
                "evidence": bucket_probe.detail,
            }
        )

        # Gate 4: TANTRA hand-off
        tantra_probe = HttpTantraHandoffAdapter.from_env().probe()
        gates.append(
            {
                "gate": "TANTRA hand-off",
                "status": "PASS" if tantra_probe.status == "live" else "BLOCKED",
                "owner": tantra_probe.owner,
                "evidence": tantra_probe.detail,
            }
        )

        # Gate 5: BIQOS / Registry / Kendra / Pravah
        for gate_name, key in [
            ("BIQOS integration", "BIQOS / CXO Suite"),
            ("Capability Registry", "Capability Registry"),
            ("Niyantran Kendra", "Niyantran Kendra (Raj)"),
            ("Pravah telemetry", "Pravah (Rayyan / Alay)"),
        ]:
            entry = matrix[key]
            gates.append(
                {
                    "gate": gate_name,
                    "status": "PASS" if entry["status"] == "live" else "BLOCKED",
                    "owner": entry["owner"],
                    "evidence": f"{entry.get('missing_contract') or ''} | {entry['detail']}",
                }
            )

        app.dependency_overrides.clear()

    all_passed = all(g["status"] == "PASS" for g in gates)
    report = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "release_ready": all_passed,
        "release_decision": "APPROVED_FOR_TAG" if all_passed else "BLOCKED_DO_NOT_TAG",
        "gates": gates,
    }

    out_path = REPO_DIR / "evidence" / "demo" / "release-gate-report.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if all_passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
