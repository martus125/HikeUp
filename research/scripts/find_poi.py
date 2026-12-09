"""List POIs matching a name, with both POI and routing identifiers."""
import argparse
import csv
import sys
import unicodedata

import study  # adds the backend directory to the import path
from services.map_service import load_points, nearest_routing_node_id


def normalized(value):
    value = unicodedata.normalize("NFKD", value.casefold()).replace("ł", "l")
    return "".join(char for char in value if not unicodedata.combining(char))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    args = parser.parse_args()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("name", "poi_id", "routing_node_id", "lat", "lon"))
    for point in load_points():
        if normalized(args.name) in normalized(point.get("name", "")):
            writer.writerow((point["name"], point["id"], nearest_routing_node_id(point),
                             point.get("lat"), point.get("lng", point.get("lon"))))


if __name__ == "__main__":
    main()
