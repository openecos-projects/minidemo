"""Boundary and negative controls for the internal GDS screens."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import klayout.db as k
from access import marked_access
from audit import sta_script, verify_gradient, verify_strict
from balance_fill import cold_windows, run_solver, stats
from check_fill import compare
from prepare import verified_checkpoint
from checkpoint import COPIED, FILES, STAMP
from common import sha
from density import N, STEP, grid, windows
from enclosure import missing
from fill_boundary import interior
from geometry import small
from gradient import differences
from pack_m4 import anchors, repack, sweep
from rows import contacts, fill
from spacing import pairs


class Screens(unittest.TestCase):
    def test_repack_clears_crossing_tiles_and_preserves_distant_array_members(self):
        layout = k.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("rv32_soc")
        dm = layout.layer(84, 2)
        for suffix, w, h in (("", 1000, 1000), ("_V", 220, 890), ("_H", 890, 220)):
            tile = layout.create_cell("PV_DM_84" + suffix)
            tile.shapes(dm).insert(k.Box(0, 0, w, h))
            if suffix:
                top.insert(k.CellInstArray(tile.cell_index(), k.Trans(w, 50000)))
        tile = layout.cell("PV_DM_84")
        # Four tiles. One crosses the left edge, one touches the halo.
        for x in (99500, 98700):
            top.insert(
                k.CellInstArray(
                    tile.cell_index(),
                    k.Trans(x, 110000 if x == 99500 else 120000),
                    k.Vector(-1800, 0),
                    k.Vector(0, 0),
                    2,
                    1,
                )
            )
        central = k.Region(k.Box(50000, 50000, 51000, 51000))
        with patch(
            "pack_m4.fill", return_value={0: central, 1: k.Region(), 2: k.Region()}
        ):
            result = repack(layout, 100000, 100000)
        self.assertEqual(result["status"], "REPACKED")
        self.assertEqual(result["before_nm2"], 500000)
        self.assertEqual(result["after_nm2"], 1000000)
        remaining = k.Region(top.begin_shapes_rec(dm))
        expected = k.Region(k.Box(150000, 150000, 151000, 151000))
        expected.insert(k.Box(97700, 110000, 98700, 111000))
        expected.insert(k.Box(96900, 120000, 97900, 121000))
        expected.insert(k.Box(220, 50000, 440, 50890))
        expected.insert(k.Box(890, 50000, 1780, 50220))
        self.assertTrue((remaining ^ expected).is_empty())

    def test_strict_repair_preserves_markers_and_requires_clean_reload(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            first, fixed = root / "strict", root / "strict_repair"
            (root / "physical").mkdir()
            (first / "recheck").mkdir(parents=True)
            for path in (root / "physical", first):
                (path / "routed.v").write_text("module demo; endmodule\n")
            clean = "ROUTED 1\nNET_COUNTS 3 1 0\nINSTANCES 2\nRELOAD_COMPLETE\n"
            (first / "recheck/log").write_text(clean)
            marker = first / "recheck/drc.rpt"
            marker.touch()
            verify_strict(root, root, 3, 2)
            marker.write_text(
                "violation type: Metal Spacing\n  srcs: net:N\n"
                "  bbox = (0.4100, 0.7000) - (0.4150, 0.7100) on Layer MET1\n"
            )
            with self.assertRaises(AssertionError):
                verify_strict(root, root, 3, 2)
            (first / "routed.def").write_text(
                "UNITS DISTANCE MICRONS 1000 ;\nNETS 1 ;\n"
                "    - N + ROUTED MET1 ( 500 700 ) PDK_VIA1_HV ;\nEND NETS\n"
            )
            (fixed / "recheck").mkdir(parents=True)
            (fixed / "routed.v").write_bytes((first / "routed.v").read_bytes())
            (fixed / "recheck/log").write_text(clean)
            (fixed / "recheck/drc.rpt").touch()
            (root / "access.txt").write_text("500 700\n")
            (root / "repair_nets.txt").write_text("N\n")
            (fixed / "log").write_text(
                "RIPUP_COUNT 1\nAVOID_ACCESS 500 700\nREMOVED_ACCESS_GUARDS 1\n"
            )
            verify_strict(root, root, 3, 2)
            for path in (
                root / "access.txt",
                root / "repair_nets.txt",
                fixed / "log",
                fixed / "routed.v",
                fixed / "recheck/log",
                fixed / "recheck/drc.rpt",
            ):
                content = path.read_text()
                path.write_text("modified\n")
                with self.assertRaises(AssertionError, msg=str(path)):
                    verify_strict(root, root, 3, 2)
                path.write_text(content)

    def test_access_follows_named_signal_and_marker_geometry(self):
        report = (
            "violation type: Metal Spacing\n"
            "  srcs: net:_19865_\n"
            "  bbox = (464.9000, 590.0100) - (464.9150, 590.1000) on Layer MET1\n"
        )
        design = (
            "UNITS DISTANCE MICRONS 1000 ;\nNETS 2 ;\n"
            "    - _19865_ ( pin S ) + USE SIGNAL\n"
            "      + ROUTED MET2 ( 465000 590055 ) ( * 590200 )\n"
            "      NEW MET1 ( 465000 590055 ) PDK_VIA1_HV\n"
            "      NEW MET1 ( 465000 500000 ) PDK_VIA1_HV ;\n"
            "    - _123_ + ROUTED MET1 ( 464900 590055 ) PDK_VIA1_HV ;\n"
            "END NETS\n"
        )
        self.assertEqual(marked_access(report * 3, design), [(465000, 590055)])
        for other in (
            report.replace("MET1", "MET2"),
            report.replace("Metal Spacing", "Short"),
            report.replace("_19865_", "_1986_"),
            report.replace("464.9150", "464.9140"),
        ):
            self.assertFalse(marked_access(other, design))
        self.assertFalse(marked_access(report, design.replace("VIA1_HV", "VIA1_VH")))
        with self.assertRaises(ValueError):
            marked_access(report, design.replace("MICRONS 1000", "MICRONS 2000"))
        with self.assertRaises(ValueError):
            marked_access(report.replace("464.9150", "464.9149"), design)

    def test_repack_cancels_shared_bins(self):
        draw = [[0] * N for _ in range(N)]
        pool = [[0] * N for _ in range(N)]
        # Only the first column differs across two overlapping windows.
        draw[0][0] = STEP**2
        pool[0][1] = STEP**2
        pool[0][3] = STEP**2
        pool[3][0] = STEP**2
        self.assertIn((1, 0), cold_windows(draw, pool))
        pool[0][2] = STEP**2
        self.assertNotIn((1, 0), cold_windows(draw, pool))

    def test_whole_tiles_with_staggered_expiry(self):
        # At row 90 the left rectangle no longer excludes anchor 75.
        # The second rectangle still does, until row 91.
        legal = [0] * 92
        legal[0] = 1
        legal[1] = 1 << 100
        legal[90] = legal[91] = 1 << 75
        tiles = sweep(legal, 220, 220, 230)
        self.assertEqual(tiles.size(), 3)
        self.assertTrue(tiles.space_check(230).is_empty())
        self.assertEqual(tiles.bbox().top, 91 * 5 + 220)

    def test_tile_anchors_avoid_partial_grid_obstacles(self):
        blocked = k.Region(k.Box(219, 1, 224, 893))
        rows = anchors(blocked, 220, 890)
        self.assertEqual(rows[0] & ((1 << 45) - 1), 0)
        self.assertTrue(rows[0] & (1 << 45))
        self.assertTrue(rows[179] & 1)

    def test_gradient_selection_and_infeasibility(self):
        solver = Path(os.environ["YOSYS"]).with_name("z3")
        drawing = [[STEP**2 // 5] * N for _ in range(N)]
        fixed = [[0] * N for _ in range(N)]
        free = [[0] * N for _ in range(N)]
        for j in range(2):
            for i in range(2):
                drawing[j][i] += STEP**2 // 4
        self.assertEqual(cold_windows(drawing, free), [(0, 2), (2, 0)])
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            status, _ = run_solver(solver, folder, drawing, fixed, free, 10, 80)
            self.assertEqual(status, "unsat")
        free = [[STEP**2 // 5] * N for _ in range(N)]
        with TemporaryDirectory() as directory:
            status, budgets = run_solver(
                solver, Path(directory), drawing, fixed, free, 10, 80
            )
            self.assertEqual(status, "sat")
            selected = [
                [round(budgets[f"f_{i}_{j}"]) for i in range(N)] for j in range(N)
            ]
            self.assertTrue(stats(drawing, selected, 0.1, 0.8)["screen_clean"])

    def test_fill_boundary_matches_the_density_grid(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "routed.def"
            bounds = "DIEAREA ( 0 0 ) ( 1200000 1200000 ) ;\n"
            source.write_text("UNITS DISTANCE MICRONS 1000 ;\n" + bounds)
            self.assertEqual(
                interior(source, 2500).bbox(), k.Box(2500, 2500, 1197500, 1197500)
            )
            source.write_text("UNITS DISTANCE MICRONS 2000 ;\n" + bounds)
            with self.assertRaises(AssertionError):
                interior(source, 2500)
            source.write_text(
                "UNITS DISTANCE MICRONS 1000 ;\n"
                + bounds.replace("1200000", "1300000", 1)
            )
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
            parent_record = {
                "completed": True,
                "checkpoint_sha256": sha(original / STAMP),
            }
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
            result = {
                "parent_run": "original",
                "artifacts": {name: hashes[name] for name in COPIED},
            }
            with patch("prepare.backend_inputs", return_value=original.parent):
                self.assertEqual(
                    verified_checkpoint(repair.parent, result, {"inputs": inputs}),
                    (original / STAMP, record_path),
                )
                without_parent = dict(inputs)
                del without_parent[str(record_path)]
                with self.assertRaises(AssertionError):
                    verified_checkpoint(
                        repair.parent, result, {"inputs": without_parent}
                    )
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
            self.assertEqual(
                sta_script(base, root / "result", "sta"),
                f"read_db {{{root / 'result/routed.odb'}}}\n",
            )
            unrelated = root / "routed.odb"
            unrelated.touch()
            tcl.write_text(f"read_db {{{unrelated}}}\n")
            with self.assertRaises(AssertionError):
                sta_script(base, root / "result", "sta")

    def test_gradient_status_must_match_measurements(self):
        windows = [
            (x, y, 0.25 if x < 600 else 0.5)
            for y in range(0, 1101, 50)
            for x in range(0, 1101, 50)
        ]
        density = {"layers": {"M1": {"windows": windows}}}
        grids = {}
        for pitch, x in ((50, 550), (100, 500)):
            flagged = [[x, y, x + pitch, y, 0.25] for y in range(0, 1101, pitch)]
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
