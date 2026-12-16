"""Publish country-level GoatCounter visits and a Natural Earth mini-map.

The API key is read from a GitHub Actions secret, never saved to the output.
Only aggregate country counts are published. No IP addresses or city data.
"""
from collections import Counter
from datetime import datetime, timezone, timedelta
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "https://junsungpark-rs.goatcounter.com/api/v0/stats/locations"
GEOGRAPHY = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson"
# The site's GoatCounter recording began in December 2026.
START = "2026-12-01T00:00:00Z"
OUT = Path(__file__).resolve().parent / "assets" / "visitor-map.json"
WIDTH, HEIGHT = 480, 240
SOURCE = "Natural Earth (public domain)"


def get_json(url, token=None):
    headers = {"Accept": "application/json", "User-Agent": "JunsungPark-Website-VisitorMap"}
    if token:
        headers.update({"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    request = Request(url, headers=headers)
    with urlopen(request, timeout=45) as response:
        return json.load(response)


def all_stats(token, end):
    """Read all pages of the country breakdown; never request region details."""
    rows, offset = [], 0
    while True:
        query = urlencode({"start": START, "end": end, "limit": 100, "offset": offset})
        data = get_json(API + "?" + query, token)
        batch = data.get("stats")
        if batch is None and "stats" in data:
            batch = []
        if not isinstance(batch, list):
            raise ValueError("GoatCounter response is missing the stats list.")
        rows.extend(batch)
        if not data.get("more"):
            return rows
        if not batch:
            raise ValueError("GoatCounter returned an empty page with more results.")
        offset += len(batch)
        if offset > 10000:
            raise ValueError("Unexpected number of rows in the country breakdown.")


def projection(lon, lat):
    """Plate carree, from WGS84 lon/lat to the map's SVG viewBox."""
    return (round((float(lon) + 180) * WIDTH / 360, 1),
            round((90 - float(lat)) * HEIGHT / 180, 1))


def clean_name(value):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower())


def valid_label(lon, lat):
    return (isinstance(lon, (int, float)) and isinstance(lat, (int, float))
            and math.isfinite(lon) and math.isfinite(lat)
            and -180 <= lon <= 180 and -90 <= lat <= 90)


def get_polygons(feature):
    g = feature.get("geometry") or {}
    if g.get("type") == "Polygon":
        return [g["coordinates"]]
    if g.get("type") == "MultiPolygon":
        return g["coordinates"]
    return []


def ring_area(ring):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:]))) / 2 if len(ring) > 3 else 0


def ring_path(ring):
    # The display is only about 250 px wide. Drop redundant subpixel vertices.
    pts = [projection(c[0], c[1]) for c in ring]
    if len(set(pts)) < 3 or ring_area(pts) < 0.08:
        return ""
    small = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - small[-1][0], p[1] - small[-1][1]) >= 0.3:
            small.append(p)
    if len(set(small)) < 3:
        small = pts
    return "M" + "L".join(f"{x:g},{y:g}" for x, y in small) + "Z"


def point_for(feature, polygons):
    props = feature.get("properties", {})
    # Natural Earth provides cartographic label coordinates for countries.
    lon, lat = props.get("LABEL_X"), props.get("LABEL_Y")
    if valid_label(lon, lat):
        return projection(lon, lat)
    # Fallback: representative vertex on the largest polygon for missing labels.
    rings = [p[0] for p in polygons if p and p[0]]
    if not rings:
        return None
    largest = max(rings, key=ring_area)
    xx = sorted(p[0] for p in largest)
    yy = sorted(p[1] for p in largest)
    lon, lat = xx[len(xx)//2], yy[len(yy)//2]
    return projection(lon, lat) if valid_label(lon, lat) else None


def make_geography(data):
    paths, countries, aliases = [], {}, {}
    features = data.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("Natural Earth geometry is missing.")
    for feature in features:
        p = feature.get("properties", {})
        polygons = get_polygons(feature)
        path = "".join(ring_path(ring) for polygon in polygons for ring in polygon)
        if path:
            paths.append(path)
        # ISO_A2_EH fixes Natural Earth's -99 values (e.g. France and Norway).
        code = next((str(p.get(k, "")).upper() for k in ("ISO_A2_EH", "ISO_A2", "WB_A2")
                     if re.fullmatch("[A-Za-z]{2}", str(p.get(k, "")))), None)
        point = point_for(feature, polygons)
        if not code or not point:
            continue
        name = str(p.get("NAME_EN") or p.get("ADMIN") or p.get("NAME") or code)
        countries[code] = {"name": name, "x": point[0], "y": point[1]}
        for key in ("NAME_EN", "ADMIN", "NAME", "NAME_LONG", "FORMAL_EN", "BRK_NAME"):
            if p.get(key):
                aliases[clean_name(p[key])] = code
    if not paths or not countries:
        raise ValueError("Could not construct the world map.")
    # Names used by GoatCounter may differ from Natural Earth's labels.
    aliases.update({"unitedstatesofamerica": "US", "unitedstates": "US",
                    "southkorea": "KR", "republicofkorea": "KR", "korearepublicof": "KR",
                    "northkorea": "KP", "unitedkingdom": "GB", "russianfederation": "RU",
                    "czechrepublic": "CZ", "vietnam": "VN", "turkiye": "TR",
                    "taiwanprovinceofchina": "TW", "hongkong": "HK"})
    return paths, countries, aliases


def aggregate(rows, countries, aliases):
    counts, unmapped = Counter(), 0
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid country statistics row.")
        raw_count = row.get("count")
        if not isinstance(raw_count, int) or isinstance(raw_count, bool) or raw_count < 0:
            raise ValueError("Invalid visit count.")
        if not raw_count:
            continue
        # The top-level location endpoint usually returns two-letter country IDs.
        # Accept region IDs defensively but aggregate them into the country.
        ident = str(row.get("id") or "").strip().upper().replace("_", "-")
        match = re.fullmatch(r"([A-Z]{2})(?:-[A-Z0-9]+)?", ident)
        code = match.group(1) if match else aliases.get(clean_name(row.get("name", "")))
        if code not in countries:
            code = aliases.get(clean_name(row.get("name", "")))
        if code in countries:
            counts[code] += raw_count
        else:
            unmapped += raw_count
    dots = [dict(code=code, count=count, **countries[code]) for code, count in sorted(counts.items())]
    return dots, unmapped


def make_map(geography, rows, updated_at):
    paths, countries, aliases = make_geography(geography)
    dots, unmapped = aggregate(rows, countries, aliases)
    return {"schema": 1, "source": SOURCE, "updated_at": updated_at,
            "paths": paths, "country_catalog": countries, "country_aliases": aliases,
            "countries": dots, "unmapped_visits": unmapped}


def write_map(data):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(OUT)


def main():
    token = os.environ.get("GOATCOUNTER_API_KEY", "").strip()
    now = datetime.now(timezone.utc)
    end = (now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    if not token:
        # A new installation can still show a geographic basemap without a key.
        # Never replace a previously successful map with an empty map.
        if OUT.exists():
            print("Visitor map: no API key; keeping the previous map.")
            return
        write_map(make_map(get_json(GEOGRAPHY), [], None))
        print("Visitor map: basemap prepared; add GOATCOUNTER_API_KEY to show visits.")
        return
    rows = all_stats(token, end)
    geography = get_json(GEOGRAPHY)
    result = make_map(geography, rows, now.isoformat().replace("+00:00", "Z"))
    write_map(result)
    print(f"Visitor map: {len(result['countries'])} mapped countries/areas; "
          f"{result['unmapped_visits']} unmapped visits.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Never print request headers, tokens, or raw API payloads.
        print(f"Visitor map could not be refreshed ({type(exc).__name__}). "
              "The previous map is retained, if available.")
        raise SystemExit(1)
