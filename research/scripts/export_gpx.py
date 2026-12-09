"""Read and write ordered segments in WGS84, with optional elevation in metres."""
import argparse
import math
from pathlib import Path

import gpxpy
from gpxpy import gpx


def coordinate(lat, lon, elevation=None):
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError(f"Niepoprawne współrzędne WGS84: {lat}, {lon}")
    try:
        elevation = float(elevation)
    except (TypeError, ValueError):
        elevation = None
    if elevation is not None and not math.isfinite(elevation):
        elevation = None
    return lat, lon, elevation


def read_gpx(path):
    try:
        with Path(path).open("rb") as stream:
            document = gpxpy.parse(stream)
        tracks = [segment.points for track in document.tracks for segment in track.segments
                  if segment.points]
        source = tracks or [route.points for route in document.routes if route.points]
        if not source:
            raise ValueError("brak punktów track/route")
        return [[coordinate(point.latitude, point.longitude, point.elevation)
                 for point in segment] for segment in source]
    except (gpx.GPXException, ValueError, TypeError) as error:
        raise ValueError(f"{path}: {error}") from error


def export_gpx(path, segments, name):
    document = gpx.GPX()
    track = gpx.GPXTrack(name=name)
    document.tracks.append(track)
    for segment in segments:
        track.segments.append(gpx.GPXTrackSegment([
            gpx.GPXTrackPoint(*coordinate(*point)) for point in segment
        ]))
    with Path(path).open("x", encoding="utf-8") as stream:
        stream.write(document.to_xml())


def main():
    parser = argparse.ArgumentParser(description="Sprawdź strukturę i punkty końcowe pliku GPX.")
    parser.add_argument("gpx", type=Path)
    args = parser.parse_args()
    try:
        segments = read_gpx(args.gpx)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    print(f"Segmenty: {len(segments)}, punkty: {sum(map(len, segments))}")
    print(f"Start (lat, lon, ele): {segments[0][0]}; koniec: {segments[-1][-1]}")


if __name__ == "__main__":
    main()
