"""Boundary and negative controls for the internal GDS screens."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import klayout.db as k
from audit import sta_script, verify_gradient
from check_fill import compare
from prepare import verified_checkpoint
from checkpoint import COPIED, FILES, STAMP
from common import sha
from density import grid, windows
from enclosure import missing
from fill_boundary import interior
from geometry import small
from gradient import differences
from rows import contacts, fill
from spacing import pairs


class Screens(unittest.TestCase):
    def test_fill_boundary_matches_the_density_grid(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "routed.def"
            bounds = "DIEAREA ( 0 0 ) ( 1200000 1200000 ) ;\n"
            source.write_text("UNITS DISTANCE MICRONS 1000 ;\n" + bounds)
            self.assertEqual(interior(source, 2500).bbox(), k.Box(2500, 2500, 1197500, 1197500))
            source.write_text("UNITS DISTANCE MICRONS 2000 ;\n" + bounds)
            with self.assertRaises(AssertionError):
                interior(source, 2500)
            source.write_text("UNITS DISTANCE MICRONS 1000 ;\n" + bounds.replace("1200000", "1300000", 1))
            with self.assertRaises(AssertionError):
                interior(source, 2500)

    def test_repaired_checkpoint_requires_parent_and_copy_digests(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "original/physical"
            repair = root / "repair/physical"
            original.mkdir(parents=True)
            repair.mkdir(parents=True)
            hashes = {}
            for name in FILES:
                (original / name).write_text(name + "\n")
                hashes[name] = sha(original / name)
            (original / STAMP).write_text(json.dumps(hashes))
            parent_record = {"completed": True, "checkpoint_sha256": sha(original / STAMP)}
            record_path = original / "results.json"
            record_path.write_text(json.dumps(parent_record))
            self.assertEqual(
                verified_checkpoint(original.parent, parent_record, {}),
                (original / STAMP,),
            )
            inputs = {str(record_path): sha(record_path)}
            for name in COPIED:
                inputs[str(original / name)] = hashes[name]
                (repair / name).write_bytes((original / name).read_bytes())
            result = {"parent_run": "original", "artifacts": {name: hashes[name] for name in COPIED}}
            with patch("prepare.backend_inputs", return_value=original.parent):
                self.assertEqual(
                    verified_checkpoint(repair.parent, result, {"inputs": inputs}),
                    (original / STAMP, record_path),
                )
                without_parent = dict(inputs)
                del without_parent[str(record_path)]
                with self.assertRaises(AssertionError):
                    verified_checkpoint(repair.parent, result, {"inputs": without_parent})
                (repair / "pre_detail.odb").write_text("different database")
                result["artifacts"]["pre_detail.odb"] = sha(repair / "pre_detail.odb")
                with self.assertRaises(AssertionError):
                    verified_checkpoint(repair.parent, result, {"inputs": inputs})

    def test_odb_alias_and_unrelated_same_basename(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "backend"
            odb = base / "physical/routed.odb"
            odb.parent.mkdir(parents=True)
            odb.touch()
            alias = root / "archive"
            alias.symlink_to(base, target_is_directory=True)
            (base / "post_route").mkdir()
            tcl = base / "post_route/sta.tcl"
            tcl.write_text(f"read_db {{{alias / 'physical/routed.odb'}}}\n")
            self.assertEqual(sta_script(base, root / "result", "sta"),
                             f"read_db {{{root / 'result/routed.odb'}}}\n")
            unrelated = root / "routed.odb"
            unrelated.touch()
            tcl.write_text(f"read_db {{{unrelated}}}\n")
            with self.assertRaises(AssertionError):
                sta_script(base, root / "result", "sta")

    def test_gradient_status_must_match_measurements(self):
        windows = [(x, y, 0.25 if x < 600 else 0.5)
                   for y in range(0, 1101, 50) for x in range(0, 1101, 50)]
        density = {"layers": {"M1": {"windows": windows}}}
        grids = {}
        for pitch, x in ((50, 550), (100, 500)):
            flagged = [[x, y, x + pitch, y, 0.25]
                       for y in range(0, 1101, pitch)]
            grids[str(pitch)] = {"M1": {"pairs": flagged, "flagged": len(flagged)}}
        record = {"status": "OPEN", "grids": grids}
        verify_gradient(density, record)
        with self.assertRaises(AssertionError):
            verify_gradient(density, dict(record, status="SCREEN_PASS"))

    def test_cut_projection(self):
        self.assertEqual(len(list(pairs({(0, 0): "a", (89, 219): "b"}))), 1)
        self.assertFalse(list(pairs({(0, 0): "a", (90, 219): "b"})))
        self.assertFalse(list(pairs({(0, 0): "a", (0, 220): "b"})))
        self.assertTrue(list(pairs({(0, 0): "a", (0, 699): "b"}, 360, 340)))

    def test_area(self):
        r = k.Region(k.Box(0, 0, 100, 420))
        self.assertTrue(small(r, 42000).is_empty())
        self.assertFalse(small(r, 42001).is_empty())

    def test_opposite_sides(self):
        cut = k.Region(k.Box(0, 0, 90, 90))
        ways = [(40, 0), (0, 40), (30, 30)]
        for x, y, ok in [
            (40, 0, True),
            (0, 40, True),
            (30, 30, True),
            (39, 0, False),
            (29, 30, False),
        ]:
            self.assertEqual(missing(cut, cut.sized(x, y, 2), ways).is_empty(), ok)

    def test_window_coordinates(self):
        rows = list(
            windows(grid(k.Region(k.Box(0, 0, 50000, 50000))), grid(k.Region()))
        )
        self.assertEqual(rows[0], (0, 0, 0.25))
        self.assertEqual(sum(v for x, y, v in rows), 0.25)
        for pitch, n in [(50, 1012), (100, 264)]:
            deltas = list(differences(rows, pitch))
            self.assertEqual(len(deltas), n)
            self.assertEqual(sum(d[-1] > 0.2 for d in deltas), 2)

    def test_row_gaps(self):
        taps, distance = contacts(0, 600, [(0, 600)])
        self.assertLessEqual(distance, 150)
        self.assertEqual(len(set(taps)), len(taps))
        self.assertEqual([pos for pos, _ in fill(10, 45)], [10, 42, 44])
        with self.assertRaises(AssertionError):
            contacts(0, 600, [(0, 4)])

    def test_original_metal_change_rejected(self):
        layout = k.Layout()
        top = layout.create_cell("rv32_soc")
        layer = layout.layer(81, 1)
        top.shapes(layer).insert(k.Box(0, 0, 100, 100))
        changed = layout.dup()
        changed.top_cell().shapes(layer).insert(k.Box(300, 0, 400, 100))
        with self.assertRaises(AssertionError):
            compare(layout, changed, [changed.create_cell("PV_DM_82").cell_index()])


if __name__ == "__main__":
    unittest.main()
