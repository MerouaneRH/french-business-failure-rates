"""Prepare the map of the dashboard from the official outlines of the departments.

Source: "Contours administratifs", data.gouv.fr, from IGN Admin Express and OpenStreetMap
contributors, ODbL 1.0 licence. The result is derived from it and keeps the same licence.
https://www.data.gouv.fr/datasets/contours-administratifs

The five overseas departments are drawn beside the mainland, and the centre of Paris is repeated at
a larger scale. Coordinates are flat, in arbitrary units.

uv run python scripts/build_map.py departements-1000m.geojson dashboard/departments.geojson
"""

import json
import math
import sys
from pathlib import Path

MIDDLE_LATITUDE = math.radians(46.5)
# department: (centre of the drawing, scale)
OVERSEAS = {
    "971": ((-5.0, -50.7), 1.7),
    "972": ((-5.0, -48.9), 2.0),
    "973": ((-5.0, -46.9), 0.34),
    "974": ((-5.0, -44.8), 2.0),
    "976": ((-5.0, -42.9), 2.6),
}
PARIS = ("75", "92", "93", "94")
PARIS_CENTRE, PARIS_DRAWING, PARIS_SCALE = (1.62, -48.86), (7.1, -50.3), 6.5
DECIMALS = 2


def flat(point: list[float]) -> tuple[float, float]:
    longitude, latitude = point[:2]
    return longitude * math.cos(MIDDLE_LATITUDE), -latitude


def polygons(geometry: dict) -> list:
    coordinates = geometry["coordinates"]
    return coordinates if geometry["type"] == "MultiPolygon" else [coordinates]


def moved(shape: list, centre: tuple, target: tuple, scale: float) -> list:
    def move(point):
        x = target[0] + (point[0] - centre[0]) * scale
        y = target[1] + (point[1] - centre[1]) * scale
        return [round(x, DECIMALS), round(y, DECIMALS)]

    result = []
    for polygon in shape:
        rings = []
        for ring in polygon:
            points = [move(point) for point in ring]
            kept = [p for i, p in enumerate(points) if i == 0 or p != points[i - 1]]
            if len(kept) >= 4:
                rings.append(kept)
        if rings:
            result.append(rings)
    return result


def box_centre(shape: list) -> tuple[float, float]:
    points = [point for polygon in shape for ring in polygon for point in ring]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def feature(code: str, name: str, shape: list) -> dict:
    return {
        "type": "Feature",
        "properties": {"code": code, "name": name},
        "geometry": {"type": "MultiPolygon", "coordinates": shape},
    }


def build(source: dict) -> dict:
    drawn = []
    for item in source["features"]:
        code, name = item["properties"]["code"], item["properties"]["nom"]
        shape = [
            [[flat(p) for p in ring] for ring in polygon] for polygon in polygons(item["geometry"])
        ]
        if code in OVERSEAS:
            target, scale = OVERSEAS[code]
            drawn.append(feature(code, name, moved(shape, box_centre(shape), target, scale)))
        elif len(code) == 2:
            drawn.append(feature(code, name, moved(shape, (0, 0), (0, 0), 1)))
        if code in PARIS:
            drawn.append(
                feature(code, name, moved(shape, PARIS_CENTRE, PARIS_DRAWING, PARIS_SCALE))
            )
    return {"type": "FeatureCollection", "features": drawn}


def main() -> None:
    source = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    result = json.dumps(build(source), ensure_ascii=False, separators=(",", ":"))
    Path(sys.argv[2]).write_text(result, encoding="utf-8")
    print(f"{len(result) / 1000:.0f} kB")


if __name__ == "__main__":
    main()
