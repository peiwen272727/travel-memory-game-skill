"""Offline walking routes on a synthetic grid, with no files or network fixtures."""

from pathlib import Path
import runpy
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/travel-memory-game/scripts/route.py"
fill = runpy.run_path(str(SCRIPT))["fill"]

# A rectangle and a vertical path crossing its lower side without a junction.
GRID = {1: (0, 0), 2: (0, .004), 3: (.003, .004), 4: (.003, 0),
        5: (-.001, .002), 6: (.001, .002)}


def stop(node):
    lat, lon = GRID[node]
    return {"lat": lat, "lon": lon, "confidence": "confirmed"}


def way(*nodes, **tags):
    return {"type": "way", "nodes": list(nodes), "tags": {"highway": "footway", **tags},
            "geometry": [{"lat": GRID[n][0], "lon": GRID[n][1]} for n in nodes]}


def route(stops, *ways, radius=60, approximate=False):
    return fill({"stops": stops}, {"elements": list(ways)}, radius, approximate)


class WalkingRoutes(unittest.TestCase):
    def test_two_stops_project_to_same_edge_in_travel_order(self):
        stops = [dict(stop(1), lat=.0001, lon=x) for x in (.003, .001)]
        route(stops, way(1, 2))
        self.assertNotIn("approach", stops[0])
        path = stops[1]["approach"]
        self.assertEqual(len(path), 2)
        for (lat, lon), expected in zip(path, stops):
            self.assertEqual(lat, 0)
            self.assertAlmostEqual(lon, expected["lon"])

    def test_restricted_shortcut_requires_detour_through_shared_nodes(self):
        for tags in ({"access": "private"}, {"foot": "no"}, {"highway": "motorway"}):
            with self.subTest(tags=tags):
                stops = [stop(1), stop(4)]
                route(stops, way(1, 2), way(2, 3, 4), way(1, 4, **tags))
                self.assertEqual(stops[1]["approach"], [list(GRID[n]) for n in (1, 2, 3, 4)])

    def test_crossing_without_shared_node_is_disconnected(self):
        stops = [stop(1), stop(6)]
        route(stops, way(1, 2), way(5, 6))
        self.assertNotIn("approach", stops[1])

    def test_clipped_geometry_does_not_create_a_shortcut(self):
        clipped = way(1, 2, 3)
        clipped["geometry"][1] = None
        stops = [stop(1), stop(3)]
        route(stops, clipped)
        self.assertNotIn("approach", stops[1])

    def test_pedestrian_direction_follows_way_order(self):
        stops = [stop(1), stop(2), stop(1)]
        route(stops, way(2, 1, **{"oneway:foot": "yes"}))
        self.assertNotIn("approach", stops[1])
        self.assertEqual(stops[2]["approach"], [list(GRID[2]), list(GRID[1])])

    def test_approximate_and_unlabelled_coordinates_require_opt_in(self):
        for label in ("approximate", None):
            stops = [stop(1), stop(2), dict(stop(1), confidence="unknown")]
            if label is None:
                del stops[1]["confidence"]
            else:
                stops[1]["confidence"] = label
            route(stops, way(1, 2))
            self.assertNotIn("approach", stops[1])
            route(stops, way(1, 2), approximate=True)
            self.assertIn("approach", stops[1])
            self.assertNotIn("approach", stops[2])

    def test_shortest_public_path_manual_override_and_snap_limit(self):
        manual = [[0, .004], [.001, .002], [0, 0]]
        stops = [stop(1), stop(2), dict(stop(1), approach=manual), stop(6)]
        report = route(stops, way(1, 4, 3, 2), way(1, 2), radius=10)
        self.assertEqual(stops[1]["approach"], [list(GRID[1]), list(GRID[2])])
        self.assertEqual(stops[2]["approach"], manual)
        self.assertNotIn("approach", stops[3])
        self.assertIn("1 routed, 1 preserved, 1 schematic", report)


if __name__ == "__main__":
    unittest.main()
