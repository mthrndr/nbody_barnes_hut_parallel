"""Input generators. Every generator writes the simulation's input format,
one body per line, whitespace separated:
    x y z vx vy vz mass
plus a sidecar .json next to it recording the parameters and the eps/dt the
input was designed for (`run` offers those as its defaults).

All inputs use simulation units with G = 1.
"""

import json
import math
import random
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from .common import INPUTS, non_negative, positive, rel, write_sidecar


def write_bodies(path, rows, fmt):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for row in rows:
            f.write(" ".join(fmt.format(v) for v in row) + "\n")


# ---------------------------------------------------------------- cloud ----

def cloud(p, args):
    """Uniform random cube of bodies with random velocities and masses."""
    count = p.ask(args.count, "number of bodies", 5000, int, positive)
    box = p.ask(args.box, "half-width of the cube", 100.0, float, positive)
    max_vel = p.ask(args.max_vel, "max speed per axis", 1.0, float, non_negative)
    min_mass = p.ask(args.min_mass, "min mass", 1.0, float, positive)
    max_mass = p.ask(args.max_mass, "max mass", 100.0, float, positive)
    seed = p.ask(args.seed, "random seed", 42, int)
    out = p.ask(args.output, "output file", rel(INPUTS / "cloud.txt"))
    if max_mass < min_mass:
        raise SystemExit("error: max mass is smaller than min mass")

    # Same generator and draw order as the original generate_bodies.py, so a
    # given seed and count reproduce the same file
    rng = random.Random(seed)
    rows = []
    for _ in range(count):
        x, y, z = (rng.uniform(-box, box) for _ in range(3))
        vx, vy, vz = (rng.uniform(-max_vel, max_vel) for _ in range(3))
        rows.append((x, y, z, vx, vy, vz, rng.uniform(min_mass, max_mass)))
    write_bodies(out, rows, "{:.6f}")
    write_sidecar(out, {
        "kind": "cloud",
        "parameters": {"count": count, "box": box, "max_vel": max_vel,
                       "min_mass": min_mass, "max_mass": max_mass, "seed": seed},
        "suggested": {"eps": 1.0, "dt": 0.01},
    })
    print(f"Wrote {count} bodies to {out}")


# ---------------------------------------------------------------- solar ----

# Gaussian gravitational constant: sqrt(G * M_sun) in AU^(3/2) / day.
# With G = 1, AU and solar masses, one time unit is 1/K days (58.13 days).
GAUSS_K = 0.01720209895

# (JPL Horizons id, name, Sun mass / body mass). Planets are system
# barycenters (planet plus moons) with the system's total mass; mass ratios
# from the IAU / JPL DE440 constants.
SOLAR_BODIES = [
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
DAYS_PER_TIME_UNIT = 1 / GAUSS_K
HORIZONS_API = "https://ssd.jpl.nasa.gov/api/horizons.api"


def fetch_state(body_id, start):
    """(x, y, z, vx, vy, vz) in AU and AU/day relative to the solar system
    barycenter, ecliptic J2000 frame, from the JPL Horizons API."""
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
    url = HORIZONS_API + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as response:
        result = json.load(response)["result"]
    # Data rows sit between $$SOE and $$EOE; the first one is the start date
    rows = result.split("$$SOE")[1].split("$$EOE")[0].strip().splitlines()
    fields = [f.strip() for f in rows[0].split(",")]
    # fields: JDTDB, calendar date, X, Y, Z, VX, VY, VZ, (trailing empty)
    return [float(v) for v in fields[2:8]]


def check_date(value):
    try:
        date.fromisoformat(value)
    except ValueError:
        return "use the format YYYY-MM-DD"
    return None


def solar(p, args):
    """The Sun and the 8 planet systems from real ephemeris data.

    Units: length 1 AU, mass 1 solar mass, time 1/K days = 58.13 days, so
    G = 1 and one year is about 2*pi time units. With dt = 0.01 a step is
    about 0.58 days (about 150 steps per Mercury orbit).
    """
    start = p.ask(args.date, "date (YYYY-MM-DD)", "2026-01-01", str, check_date)
    out = p.ask(args.output, "output file", rel(INPUTS / "solar.txt"))

    rows = []
    for body_id, name, mass_ratio in SOLAR_BODIES:
        x, y, z, vx, vy, vz = fetch_state(body_id, start)
        # AU/day -> AU per time unit
        vx, vy, vz = (v * DAYS_PER_TIME_UNIT for v in (vx, vy, vz))
        mass = 1.0 / mass_ratio
        rows.append((x, y, z, vx, vy, vz, mass))
        print(f"  {name:<11} r = {math.sqrt(x*x + y*y + z*z):7.3f} AU   m = {mass:.3e}")
    write_bodies(out, rows, "{:.17g}")
    write_sidecar(out, {
        "kind": "solar",
        "parameters": {"date": start},
        "units": "G = 1, length AU, mass solar masses, time 58.13 days",
        "source": "JPL Horizons (DE441), barycentric, ecliptic J2000",
        # Small softening: planets must feel nearly exact 1/r^2 gravity.
        # Depth 0 and a tiny chunk: with 9 bodies parallelism only adds overhead
        "suggested": {"eps": 1e-4, "dt": 0.01, "steps": 25, "snapshots": 300,
                      "depth": 0, "chunk": 4},
    })
    print(f"Wrote {len(rows)} bodies ({start}) to {out}")


# --------------------------------------------------------------- galaxy ----

def rotation_matrix(axis, angle):
    """Rotation by `angle` radians around the unit vector `axis` (Rodrigues)."""
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)


def galaxy_disk(rng, count, central_mass, disk_mass, scale_radius, max_radius,
                thickness, dispersion, eps):
    """One disk galaxy centred on the origin, rotating around +z.

    Returns (positions, velocities, masses); row 0 is the central mass.
    - Radii follow an exponential surface density, Sigma(r) ~ exp(-r / R_d),
      cut off at max_radius. The radius distribution r * exp(-r / R_d) is a
      Gamma(2, R_d) distribution.
    - Heights are Gaussian with standard deviation `thickness`.
    - Each body gets the circular speed for the mass inside its radius
      (central mass plus disk bodies further in), softened like the
      simulation: v^2 = G M(<r) r^2 / (r^2 + eps^2)^(3/2).
    - `dispersion` adds random motion, as a fraction of the circular speed.
    """
    radii = rng.gamma(2.0, scale_radius, count)
    while (too_far := radii > max_radius).any():
        radii[too_far] = rng.gamma(2.0, scale_radius, too_far.sum())
    angles = rng.uniform(0, 2 * math.pi, count)
    heights = rng.normal(0, thickness, count)

    body_mass = disk_mass / count
    rank = np.empty(count)
    rank[np.argsort(radii)] = np.arange(count)
    enclosed = central_mass + body_mass * rank
    speed = np.sqrt(enclosed * radii**2 / (radii**2 + eps**2) ** 1.5)  # G = 1

    cos, sin = np.cos(angles), np.sin(angles)
    pos = np.column_stack([radii * cos, radii * sin, heights])
    vel = np.column_stack([-speed * sin, speed * cos, np.zeros(count)])
    vel += dispersion * speed[:, None] * rng.normal(0, 1, (count, 3))

    pos = np.vstack([np.zeros(3), pos])
    vel = np.vstack([np.zeros(3), vel])
    masses = np.concatenate([[central_mass], np.full(count, body_mass)])
    return pos, vel, masses


def galaxy(p, args):
    """One or more disk galaxies; with several, they are placed on a circle
    and sent towards each other slightly off-centre, so they collide."""
    galaxies = p.ask(args.galaxies, "number of galaxies", 1, int, positive)
    count = p.ask(args.count, "disk bodies per galaxy", 5000, int, positive)
    central_mass = p.ask(args.central_mass, "central mass", 1000.0, float, positive)
    disk_mass = p.ask(args.disk_mass, "total disk mass", 100.0, float, positive)
    scale_radius = p.ask(args.scale_radius, "disk scale radius", 8.0, float, positive)
    max_radius = p.ask(args.max_radius, "disk max radius", 30.0, float, positive)
    thickness = p.ask(args.thickness, "disk thickness", 0.5, float, non_negative)
    dispersion = p.ask(args.dispersion, "velocity dispersion (fraction of circular)",
                       0.05, float, non_negative)
    eps = p.ask(args.eps, "softening the run will use (eps)", 1.0, float, positive)
    if galaxies > 1:
        separation = p.ask(args.separation, "distance between galaxy centres",
                           100.0, float, positive)
        approach = p.ask(args.approach, "closing speed between galaxies",
                         6.0, float, non_negative)
        impact = p.ask(args.impact, "impact offset (0 = head-on)", 20.0, float, non_negative)
        tilt = p.ask(args.tilt, "max random disk tilt (degrees)", 30.0, float, non_negative)
    seed = p.ask(args.seed, "random seed", 42, int)
    out = p.ask(args.output, "output file", rel(INPUTS / "galaxy.txt"))

    rng = np.random.default_rng(seed)
    parts = []
    for g in range(galaxies):
        pos, vel, masses = galaxy_disk(rng, count, central_mass, disk_mass,
                                       scale_radius, max_radius, thickness,
                                       dispersion, eps)
        if galaxies > 1:
            # Random tilt so the disks are not all in one plane
            axis = rng.normal(0, 1, 3)
            axis /= np.linalg.norm(axis)
            rot = rotation_matrix(axis, math.radians(rng.uniform(0, tilt)))
            pos, vel = pos @ rot.T, vel @ rot.T
            # Centres on a circle; each moves towards a point `impact` to the
            # side of the middle, so the encounter is not head-on
            a = 2 * math.pi * g / galaxies
            radial = np.array([math.cos(a), math.sin(a), 0.0])
            tangent = np.array([-math.sin(a), math.cos(a), 0.0])
            centre = radial * separation / 2
            aim = tangent * impact / 2 - centre
            pos = pos + centre
            vel = vel + aim / np.linalg.norm(aim) * approach / 2
        parts.append((pos, vel, masses))

    pos = np.vstack([q[0] for q in parts])
    vel = np.vstack([q[1] for q in parts])
    masses = np.concatenate([q[2] for q in parts])
    # Put the centre of mass at rest at the origin, so the system stays in view
    total = masses.sum()
    pos -= (masses[:, None] * pos).sum(axis=0) / total
    vel -= (masses[:, None] * vel).sum(axis=0) / total

    rows = np.column_stack([pos, vel, masses])
    write_bodies(out, rows, "{:.10g}")
    parameters = {"galaxies": galaxies, "count": count, "central_mass": central_mass,
                  "disk_mass": disk_mass, "scale_radius": scale_radius,
                  "max_radius": max_radius, "thickness": thickness,
                  "dispersion": dispersion, "eps": eps, "seed": seed}
    if galaxies > 1:
        parameters.update(separation=separation, approach=approach,
                          impact=impact, tilt=tilt)
    write_sidecar(out, {"kind": "galaxy", "parameters": parameters,
                        "suggested": {"eps": eps, "dt": 0.01}})
    print(f"Wrote {len(rows)} bodies ({galaxies} galaxies) to {out}")


GENERATORS = {"cloud": cloud, "solar": solar, "galaxy": galaxy}


def add_arguments(subparsers, common):
    """Registers `generate <kind>` and its options."""
    gen = subparsers.add_parser("generate", help="create an input file")
    kinds = gen.add_subparsers(dest="kind", metavar="KIND")

    c = kinds.add_parser("cloud", parents=[common], help="uniform random cube")
    c.add_argument("--count", type=int)
    c.add_argument("--box", type=float, help="half-width of the cube")
    c.add_argument("--max-vel", type=float, help="max speed per axis")
    c.add_argument("--min-mass", type=float)
    c.add_argument("--max-mass", type=float)
    c.add_argument("--seed", type=int)
    c.add_argument("-o", "--output")

    s = kinds.add_parser("solar", parents=[common], help="Sun and planets (JPL Horizons)")
    s.add_argument("--date", help="YYYY-MM-DD")
    s.add_argument("-o", "--output")

    g = kinds.add_parser("galaxy", parents=[common], help="disk galaxies, optionally colliding")
    g.add_argument("--galaxies", type=int)
    g.add_argument("--count", type=int, help="disk bodies per galaxy")
    g.add_argument("--central-mass", type=float)
    g.add_argument("--disk-mass", type=float)
    g.add_argument("--scale-radius", type=float)
    g.add_argument("--max-radius", type=float)
    g.add_argument("--thickness", type=float)
    g.add_argument("--dispersion", type=float, help="fraction of the circular speed")
    g.add_argument("--eps", type=float, help="softening the simulation will use")
    g.add_argument("--separation", type=float)
    g.add_argument("--approach", type=float, help="closing speed")
    g.add_argument("--impact", type=float, help="offset from head-on")
    g.add_argument("--tilt", type=float, help="max random tilt in degrees")
    g.add_argument("--seed", type=int)
    g.add_argument("-o", "--output")
    return gen
