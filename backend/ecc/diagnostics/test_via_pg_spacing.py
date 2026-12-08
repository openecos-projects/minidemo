#!/usr/bin/env python3
"""Geometry rejection controls based on an observed routed M2 spacing box."""
import unittest

from analyze_via_pg_spacing import gap_matches, vertical_pg_stripes


class ViaPGSpacingControls(unittest.TestCase):
    def setUp(self):
        self.gap = [349800, 394915, 349865, 395085]
        self.stripes = [[349500, 160000, 349800, 575950]]
        self.vias = {'MET3_MET2_VIA2_6': [[-50, -85, 50, 85]]}
        self.route = 'MET2 ( 349915 395000 ) MET3_MET2_VIA2_6'

    def test_observed_gap(self):
        matches = gap_matches(self.gap, self.route, self.stripes, self.vias)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['gap_dbu'], 65)

    def test_inconsistent_geometry_is_not_matched(self):
        cases = [
            ([349801, 394915, 349865, 395085], self.route, self.stripes, self.vias),
            (self.gap, self.route.replace('MET3_MET2_VIA2_6', 'UNKNOWN'), self.stripes, self.vias),
            (self.gap, self.route, [], self.vias),
            (self.gap, self.route, [[349500, 160000, 349801, 575950]], self.vias),
            (self.gap, self.route, self.stripes, {'MET3_MET2_VIA2_6': [[-49, -85, 50, 85]]}),
            (self.gap, self.route, [[349500, 160000, 349800, 394914]], self.vias),
        ]
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(gap_matches(*case), [])

    def test_invalid_gap_is_rejected(self):
        for box in [[349800.5, 394915, 349865, 395085],
                    [349800, 394915, 349800, 395085]]:
            with self.subTest(box=box), self.assertRaises(ValueError):
                gap_matches(box, self.route, self.stripes, self.vias)

    def test_explicit_coordinate_and_shorthand_agree(self):
        template = ('SPECIALNETS 1 ;\n- VSS\n'
                    '  + ROUTED MET2 300 + SHAPE STRIPE '
                    '( 349650 160000 ) ( %s 575950 )\n;\nEND SPECIALNETS')
        self.assertEqual(vertical_pg_stripes(template % '*', ['VSS']),
                         vertical_pg_stripes(template % '349650', ['VSS']))
        with self.assertRaises(ValueError):
            vertical_pg_stripes(template % '349651', ['VSS'])
        with self.assertRaises(ValueError):
            vertical_pg_stripes(template % '*', ['VDD', 'VSS'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
