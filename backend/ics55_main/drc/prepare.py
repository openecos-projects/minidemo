"""Check that the screen starts from a content-matched accepted signal route."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from acceptance import post_route
from checkpoint import COPIED, STAMP, check
from common import pdk, sha, verify
from run_layout import backend_inputs, run_dir


def audited_backend(run, base):
    def read(path):
        return json.loads(path.read_text())

    audit = read(run / "audit/results.json")
    assert audit["status"] == "PASS" and audit["backend_run"] == base.name
    assert set(audit["prior_sha256"]) == {"functional", "backend"}
    for stage, digest in audit["prior_sha256"].items():
        path = run / stage / "results.json"
        assert sha(path) == digest, f"Changed audited stage: {stage}"
        record = read(path)
        assert record["status"] == "PASS", stage
        if stage == "backend":
            assert record["backend_run"] == base.name
    report = run / "audit/backend_audit.json"
    assert sha(report) == audit["artifacts"][report.name], "Changed backend audit"
    report = read(report)
    assert report["status"] == "INTERNAL_MULTICORNER_ROUTE_CHECKS_CLEAN"
    assert report["run"] == base.name
    evidence = report["evidence_sha256"]
    for name in ("physical/results.json", "post_route/results.json"):
        assert sha(base / name) == evidence[name], f"Changed backend evidence: {name}"


def verified_checkpoint(base, result, manifest):
    """Verify the seal and bind any copied checkpoint to a recorded parent."""
    physical = base / "physical"
    if "parent_run" not in result:
        check(physical, result["checkpoint_sha256"])
        return (physical / STAMP,)

    parent = backend_inputs(result["parent_run"]) / "physical"
    assert not parent.samefile(physical), "Repair must name a different parent"
    bound = manifest["inputs"]
    parent_result = parent / "results.json"
    assert bound.get(str(parent_result.resolve())) == sha(parent_result), parent_result
    origin = json.loads(parent_result.read_text())
    assert origin["completed"]
    hashes = check(parent, origin["checkpoint_sha256"])
    for name in COPIED:
        assert bound.get(str((parent / name).resolve())) == hashes[name], name
        assert result["artifacts"][name] == hashes[name] == sha(physical / name), name
    return (parent / STAMP, parent_result)


def prepare(run, base):
    audited_backend(run, base)
    physical = base / "physical"
    result = json.loads((physical / "results.json").read_text())
    assert result["completed"]
    for name in ["routed.odb", "routed.def", "routed.v", "config.tcl"]:
        assert sha(physical / name) == result["artifacts"][name], name
    assert sha(physical / "inputs.json") == result["pdk_inputs_sha256"]
    manifest = json.loads((physical / "inputs.json").read_text())
    verify(manifest)
    checkpoint_inputs = verified_checkpoint(base, result, manifest)
    routed = json.loads((base / "post_route/results.json").read_text())
    post_route(base, routed)
    verify(json.loads((base / "post_route/inputs.json").read_text()))
    assert routed["routed"] and routed["missing_nets"] == routed["drc_count"] == 0
    assert all(
        min(row["setup_ns"], row["hold_ns"]) >= 0 and row["violation_report_entries"] == 0
        for row in routed["views"] if row["period_ns"] == routed["target_period_ns"]
    )
    deck = pdk() / "pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc"
    assert sha(deck) == "e979fded0bef271f4635736163b03b7db2071569a88feb7cab211413feb7f1db"
    return checkpoint_inputs


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Python assertions required")
    name = sys.argv[1]
    for path in prepare(run_dir(name), backend_inputs(name)):
        print(path)
