"""Create solar_bodies.csv: the Sun and the 8 planets, from JPL Horizons.

Positions and velocities are real ephemeris data (DE441), relative to the
solar system barycenter, in the ecliptic J2000 frame. The output uses the
simulation's input format, one body per line:
    x y z vx vy vz m

Units are chosen so that G = 1, matching the simulation's constants:
    length: 1 AU
    mass:   1 solar mass
    time:   1 / k days = 58.13 days, where k is the Gaussian gravitational
            constant (so one year is about 2*pi time units)
With dt = 0.01, one simulation step is about 0.58 days.

Planets are the barycenters of each planet's system (planet plus moons), with
the system's total mass, so leaving the moons out keeps the dynamics accurate.

Usage:
    python make_solar_bodies.py [date] [output file]
    python make_solar_bodies.py 2026-01-01 solar_bodies.csv
"""

import json
import sys
import urllib.parse
import urllib.request
from datetime import date, timedelta

# Gaussian gravitational constant: sqrt(G * M_sun) in AU^(3/2) / day
K = 0.01720209895
DAYS_PER_TIME_UNIT = 1 / K

# (Horizons id, name, Sun mass / body mass); system mass ratios from the
# IAU / JPL DE440 constants. The Sun's ratio is 1.
BODIES = [
    ("10", "Sun", 1.0),
    ("1", "Mercury", 6023657.33),
    ("2", "Venus", 408523.7187),
    ("3", "Earth-Moon", 328900.5596),
    ("4", "Mars", 3098703.59),
    ("5", "Jupiter", 1047.348625),
    ("6", "Saturn", 3497.901768),
    ("7", "Uranus", 22902.951),
    ("8", "Neptune", 19412.25978),
]

API = "https://ssd.jpl.nasa.gov/api/horizons.api"


def fetch_state(body_id, start):
    """Returns (x, y, z, vx, vy, vz) in AU and AU/day at the start date."""
    stop = (date.fromisoformat(start) + timedelta(days=1)).isoformat()
    params = {
        "format": "json",
        "COMMAND": f"'{body_id}'",
        "OBJ_DATA": "'NO'",
        "MAKE_EPHEM": "'YES'",
        "EPHEM_TYPE": "'VECTORS'",
        "CENTER": "'500@0'",          # solar system barycenter
        "START_TIME": f"'{start}'",
        "STOP_TIME": f"'{stop}'",
        "STEP_SIZE": "'1d'",
        "VEC_TABLE": "'2'",           # position and velocity
        "OUT_UNITS": "'AU-D'",
        "REF_PLANE": "'ECLIPTIC'",
        "CSV_FORMAT": "'YES'",
    }
    url = API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as response:
        result = json.load(response)["result"]
    # The data rows are between $$SOE and $$EOE; take the first one
    rows = result.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines()
    fields = [f.strip() for f in rows[0].split(",")]
    # fields: JDTDB, calendar date, X, Y, Z, VX, VY, VZ, (trailing empty)
    return [float(v) for v in fields[2:8]]


def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "2026-01-01"
    out_file = sys.argv[2] if len(sys.argv) > 2 else "solar_bodies.csv"

    lines = []
    for body_id, name, mass_ratio in BODIES:
        x, y, z, vx, vy, vz = fetch_state(body_id, start)
        # AU/day -> AU per time unit
        vx, vy, vz = (v * DAYS_PER_TIME_UNIT for v in (vx, vy, vz))
        mass = 1.0 / mass_ratio
        lines.append(" ".join(f"{v:.17g}" for v in (x, y, z, vx, vy, vz, mass)))
        print(f"{name:<11} r = {(x*x + y*y + z*z) ** 0.5:7.3f} AU   m = {mass:.3e}")

    with open(out_file, "w", newline="") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote {len(lines)} bodies ({start}) to {out_file}")


if __name__ == "__main__":
    main()
