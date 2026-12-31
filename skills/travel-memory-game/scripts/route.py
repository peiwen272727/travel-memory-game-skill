#!/usr/bin/env python3
"""Add walking approaches to a trip from a local Overpass JSON export (out geom).

Example: python route.py trip.json streets.json --out routed.json
The snap radius limits the distance to mapped paths, never the length of a walk.
Routes represent the supplied map data. They do not verify real-world access.
"""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter
from heapq import heappop, heappush
import json
from math import asin, cos, degrees, isfinite, radians, sin, sqrt
from pathlib import Path

Point = tuple[float, float]
Graph = dict[int, dict[int, float]]
EARTH = 6_371_008.8
PUBLIC = {"yes", "designated", "official", "permissive", "public"}
WALKABLE = {
    "footway", "pedestrian", "steps", "path", "living_street", "residential",
    "unclassified", "service", "track", "tertiary", "tertiary_link", "secondary",
    "secondary_link", "primary", "primary_link",
}
# These classes need explicit permission for pedestrians.
SHARED = {"cycleway", "bridleway", "busway", "bus_guideway"}
FORWARD, BACKWARD = 1, 2


def point(lat, lon) -> Point | None:
    if (type(lat) in (float, int) and type(lon) in (float, int)
            and -90 <= lat <= 90 and -180 <= lon <= 180):
        return float(lat), float(lon)
    return None


def coordinate(record) -> Point | None:
    if isinstance(record, dict):
        return point(record.get("lat"), record.get("lon"))
    return None


def distance(a: Point, b: Point) -> float:
    dy, dx = radians(a[0] - b[0]), radians(a[1] - b[1])
    hav = sin(dy / 2)**2 + cos(radians(a[0])) * cos(radians(b[0])) * sin(dx / 2)**2
    return 2 * EARTH * asin(sqrt(min(1.0, max(0.0, hav))))


def project(p: Point, a: Point, b: Point) -> tuple[float, Point]:
    """Nearest point on a short segment in a local metric projection."""
    scale = cos(radians(p[0]))
    lon_span = (b[1] - a[1] + 180) % 360 - 180
    ux, uy = lon_span * scale, b[0] - a[0]
    px, py = ((p[1] - a[1] + 180) % 360 - 180) * scale, p[0] - a[0]
    size = ux * ux + uy * uy
    t = (px * ux + py * uy) / size if size else 0.0
    if t <= 0:
        return 0.0, a
    if t >= 1:
        return 1.0, b
    lon = a[1] + t * lon_span
    if abs(lon) > 180:
        lon = (lon + 180) % 360 - 180
    return t, (a[0] + t * uy, lon)


def allows_public_walk(tags: dict) -> bool:
    # Stay conservative when access depends on date, credentials, or permissions.
    for key in ("access", "foot"):
        if key in tags and tags[key] not in PUBLIC:
            return False
        if key + ":conditional" in tags:
            return False
    if tags.get("locked") == "yes" or tags.get("motorroad") == "yes":
        return False
    if tags.get("barrier", "no") not in {
        "no", "bollard", "cycle_barrier", "entrance", "stile", "kissing_gate",
    } and tags.get("foot") not in PUBLIC:
        return False
    return True


def walking_directions(tags: dict) -> int:
    highway = tags.get("highway")
    if highway not in WALKABLE and not (highway in SHARED and tags.get("foot") in PUBLIC):
        return 0
    if not allows_public_walk(tags) or tags.get("area") == "yes":
        return 0
    if any(tags.get(k) not in (None, "no") for k in
           ("construction", "proposed", "abandoned", "disused", "indoor", "impassable")):
        return 0
    if tags.get("service") in {"driveway", "parking_aisle", "emergency_access"} and tags.get("foot") not in PUBLIC:
        return 0
    if any(k in tags for k in ("oneway:foot:conditional", "foot:forward:conditional", "foot:backward:conditional")):
        return 0
    # A motor vehicle one-way restriction alone does not restrict pedestrian travel.
    way = tags.get("oneway:foot", "no")
    if way in ("yes", "1", "true"):
        mask = FORWARD
    elif way in ("-1", "reverse"):
        mask = BACKWARD
    elif way in ("no", "0", "false"):
        mask = FORWARD | BACKWARD
    else:
        return 0
    if tags.get("foot:forward", "yes") not in PUBLIC:
        mask &= ~FORWARD
    if tags.get("foot:backward", "yes") not in PUBLIC:
        mask &= ~BACKWARD
    return mask


def network(elements: list) -> tuple[dict[int, Point], dict[tuple[int, int], int]]:
    """OSM node IDs are the only join keys. Geometric crossings may be bridges."""
    coords, edges = {}, {}
    blocked = {
        e.get("id") for e in elements if isinstance(e, dict) and e.get("type") == "node"
        and not allows_public_walk(e.get("tags", {}))
    }
    for way in elements:
        if not isinstance(way, dict) or way.get("type") != "way":
            continue
        direction = walking_directions(way.get("tags", {}))
        if not direction:
            continue
        nodes, geometry = way.get("nodes"), way.get("geometry")
        if not isinstance(nodes, list) or not isinstance(geometry, list) or len(nodes) != len(geometry):
            # Never guess a correspondence between vertices and IDs.
            continue
        prev = None
        for node, raw in zip(nodes, geometry):
            pt = coordinate(raw)
            if type(node) is not int or node in blocked or pt is None:
                prev = None  # clipped or blocked section: do not bridge across it
                continue
            if coords.setdefault(node, pt) != pt:
                raise ValueError(f"Conflicting coordinates for OSM node {node}")
            if prev is not None and prev != node:
                if prev < node:
                    pair, mask = (prev, node), direction
                else:
                    pair = (node, prev)
                    mask = ((direction & FORWARD) << 1) | ((direction & BACKWARD) >> 1)
                edges[pair] = edges.get(pair, 0) | mask
            prev = node
    return coords, edges


def snap_and_split(coords, edges, markers, radius: float) -> tuple[Graph, dict[int, int]]:
    """Project all stops before routing so two stops can split the same edge."""
    ordered = sorted(markers, key=lambda k: markers[k][0])
    latitudes = [markers[k][0] for k in ordered]
    padding = degrees(radius / EARTH)
    nearest = {}
    for edge in edges:
        a, b = (coords[n] for n in edge)
        low = bisect_left(latitudes, min(a[0], b[0]) - padding)
        high = bisect_right(latitudes, max(a[0], b[0]) + padding)
        for i in ordered[low:high]:
            t, projected = project(markers[i], a, b)
            gap = distance(markers[i], projected)
            if gap <= radius and (i not in nearest or gap < nearest[i][0]):
                nearest[i] = gap, edge, t, projected

    splits, snapped = {}, {}
    for i, (_, edge, t, position) in nearest.items():
        splits.setdefault(edge, []).append((t, i, position))
    new_id = max(coords, default=0) + 1
    graph: Graph = {}

    def connect(u: int, v: int, mask: int):
        length = distance(coords[u], coords[v])
        if mask & FORWARD:
            graph.setdefault(u, {})[v] = length
        if mask & BACKWARD:
            graph.setdefault(v, {})[u] = length

    for (a, b), mask in edges.items():
        prev = a
        for _, i, position in sorted(splits.get((a, b), ())):
            if distance(position, coords[prev]) < .0001:
                snapped[i] = prev
            elif distance(position, coords[b]) < .0001:
                snapped[i] = b
            else:
                coords[new_id] = position
                connect(prev, new_id, mask)
                prev = snapped[i] = new_id
                new_id += 1
        connect(prev, b, mask)
    return graph, snapped


def shortest(graph: Graph, coords: dict[int, Point], start: int, goal: int) -> list[Point]:
    """A* with a great-circle lower bound and great-circle edge lengths."""
    todo = [(0.0, 0.0, start)]
    cost, parent = {start: 0.0}, {}
    while todo:
        _, length, u = heappop(todo)
        if length > cost[u]:
            continue
        if u == goal:
            route = [coords[u]]
            while u != start:
                u = parent[u]
                if route[-1] != coords[u]:
                    route.append(coords[u])
            return route[::-1]
        for v, weight in graph.get(u, {}).items():
            candidate = length + weight
            if candidate < cost.get(v, float("inf")):
                cost[v], parent[v] = candidate, u
                heappush(todo, (candidate + distance(coords[v], coords[goal]), candidate, v))
    return []


def fill(trip: dict, streets: dict, radius: float, include_approximate: bool) -> str:
    stops = trip.get("stops") if isinstance(trip, dict) else None
    if not isinstance(stops, list) or not all(isinstance(s, dict) for s in stops):
        raise ValueError("Trip must contain an array of stop objects in 'stops'")
    elements = streets.get("elements") if isinstance(streets, dict) else None
    if not isinstance(elements, list):
        raise ValueError("Expected an Overpass JSON object with an 'elements' array")
    if streets.get("remark"):
        raise ValueError(f"Overpass returned an incomplete result: {streets['remark']}")
    counts = Counter()
    candidates, markers = [], {}
    for i, stop in enumerate(stops):
        # The game builder also treats coordinates without a confidence label as approximate.
        status = stop.get("confidence", "approximate")
        loc = coordinate(stop)
        if loc and (status == "confirmed" or (status == "approximate" and include_approximate)):
            markers[i] = loc
        if i == 0:
            continue
        if "approach" in stop:
            hand = stop["approach"]
            if not (isinstance(hand, list) and len(hand) >= 2 and all(
                isinstance(p, list) and len(p) == 2 and point(*p) is not None for p in hand
            )):
                raise ValueError(f"Invalid approach at stop {i + 1}. Fix or remove that key first")
            counts["preserved"] += 1
        elif i - 1 not in markers or i not in markers:
            counts["ineligible"] += 1
        else:
            candidates.append(i)
    coords, edges = network(elements)
    needed = {j: markers[j] for i in candidates for j in (i - 1, i)}
    graph, snapped = snap_and_split(coords, edges, needed, radius)
    for i in candidates:
        if i - 1 not in snapped or i not in snapped:
            counts["unsnapped"] += 1
            continue
        route = shortest(graph, coords, snapped[i - 1], snapped[i])
        if len(route) >= 2:
            stops[i]["approach"] = [list(pt) for pt in route]
            counts["routed"] += 1
        else:
            counts["coincident" if route else "disconnected"] += 1
    total = max(0, len(stops) - 1)
    missing = total - counts["preserved"] - counts["routed"]
    return (
        f"{len(edges)} traversable segments. {total} legs: {counts['routed']} routed, "
        f"{counts['preserved']} preserved, {missing} schematic "
        f"({counts['ineligible']} missing or excluded coordinates, "
        f"{counts['unsnapped']} outside snap range, {counts['disconnected']} no directed path, "
        f"{counts['coincident']} coincident endpoints)."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("trip", type=Path, help="Trip manifest JSON")
    parser.add_argument("streets", type=Path, help="Local Overpass JSON with ways, nodes and inline geometry")
    parser.add_argument("--out", required=True, type=Path, help="New JSON file beside the trip manifest")
    parser.add_argument("--max-snap", type=float, default=60.0, metavar="METRES",
                        help="Maximum distance from a stop to a public segment (default: 60)")
    parser.add_argument("--include-approximate", action="store_true",
                        help="Include unlabelled or approximate coordinates. Unknown stops are always excluded.")
    args = parser.parse_args()
    if not isfinite(args.max_snap) or args.max_snap < 0:
        parser.error("--max-snap must be finite and nonnegative")
    try:
        if args.out.parent.resolve(strict=True) != args.trip.parent.resolve(strict=True):
            parser.error("--out must be beside the input trip to keep relative photo paths valid")
        if args.out.exists() or args.out.is_symlink():
            parser.error("--out already exists. Choose a new filename")
        trip = json.loads(args.trip.read_text(encoding="utf-8-sig"))
        streets = json.loads(args.streets.read_text(encoding="utf-8-sig"))
        report = fill(trip, streets, args.max_snap, args.include_approximate)
        encoded = json.dumps(trip, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(encoded)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))
    print(report)


if __name__ == "__main__":
    main()
