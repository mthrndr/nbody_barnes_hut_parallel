"""Animate n-body output from nbody_barnes_hut.

Input file format: one line per body per output frame, space separated:
    frame x y z mass

Usage:
    python visualize.py frames.txt                # interactive window
    python visualize.py frames.txt --save out.mp4 # or out.gif
"""

import argparse

import numpy as np
import matplotlib

parser = argparse.ArgumentParser(description="Animate n-body frames")
parser.add_argument("file", help="frames file written by the simulation")
parser.add_argument("--save", help="save to .mp4 or .gif instead of showing a window")
parser.add_argument("--fps", type=int, default=20)
parser.add_argument("--max-points", type=int, default=5000,
                    help="draw at most this many bodies per frame (subsampled)")
parser.add_argument("--follow", action="store_true",
                    help="re-center axes on each frame's center of mass")
parser.add_argument("--min-size", type=float, default=2,
                    help="marker area of the lightest body (points^2)")
parser.add_argument("--max-size", type=float, default=40,
                    help="marker area of the heaviest body (points^2)")
parser.add_argument("--trails", action="store_true",
                    help="draw each body's path so far (best with few bodies)")
args = parser.parse_args()

if args.save:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation

data = np.loadtxt(args.file)
if data.ndim == 1:
    data = data[np.newaxis, :]

frame_ids = data[:, 0].astype(int)
order = np.argsort(frame_ids, kind="stable")
data, frame_ids = data[order], frame_ids[order]
unique_frames, starts = np.unique(frame_ids, return_index=True)
frames = np.split(data[:, 1:], starts[1:])  # each: (n_bodies, 4) -> x y z mass

n_bodies = len(frames[0])
rng = np.random.default_rng(0)
if n_bodies > args.max_points:
    keep = np.sort(rng.choice(n_bodies, args.max_points, replace=False))
else:
    keep = np.arange(n_bodies)

masses = frames[0][keep, 3]
# Marker size from mass on a log scale, so bodies whose masses differ by many
# orders of magnitude (e.g. the Sun and the planets) are all visible
log_m = np.log10(masses)
log_range = log_m.max() - log_m.min()
scale = (log_m - log_m.min()) / log_range if log_range > 0 else np.ones_like(log_m)
sizes = args.min_size + (args.max_size - args.min_size) * scale

# Fixed axis limits covering every frame. With many bodies, use the
# 2nd-98th percentile to ignore stragglers; with few bodies (e.g. a solar
# system) every body matters, so use the full extent.
all_pos = data[:, 1:4]
clip = 2 if n_bodies > 100 else 0
lo = np.percentile(all_pos, clip, axis=0)
hi = np.percentile(all_pos, 100 - clip, axis=0)
half = (hi - lo).max() / 2 * 1.1
mid = (hi + lo) / 2

fig = plt.figure(figsize=(7, 7))
ax = fig.add_subplot(projection="3d")
ax.set_xlabel("x")
ax.set_ylabel("y")
ax.set_zlabel("z")

first = frames[0][keep]
# Color also on the log-mass scale, for the same reason as the sizes
scatter = ax.scatter(first[:, 0], first[:, 1], first[:, 2], s=sizes,
                     c=log_m, cmap="viridis", depthshade=False, linewidths=0)
title = ax.set_title("")

# Optional trails: one line per body through all its positions so far
MAX_TRAILS = 50
trails = []
if args.trails:
    if len(keep) > MAX_TRAILS:
        print(f"--trails ignored: {len(keep)} bodies (limit {MAX_TRAILS})")
    else:
        paths = np.stack([f[keep, :3] for f in frames])  # (frames, bodies, 3)
        trails = [ax.plot([], [], [], lw=0.8, alpha=0.6)[0] for _ in keep]


def set_limits(center):
    ax.set_xlim(center[0] - half, center[0] + half)
    ax.set_ylim(center[1] - half, center[1] + half)
    ax.set_zlim(center[2] - half, center[2] + half)


set_limits(mid)


def update(i):
    f = frames[i]
    pts = f[keep]
    scatter._offsets3d = (pts[:, 0], pts[:, 1], pts[:, 2])
    for b, line in enumerate(trails):
        path = paths[: i + 1, b]
        line.set_data_3d(path[:, 0], path[:, 1], path[:, 2])
    if args.follow:
        com = (f[:, :3] * f[:, 3:4]).sum(axis=0) / f[:, 3].sum()
        set_limits(com)
    title.set_text(f"frame {unique_frames[i]}  ({len(f)} bodies)")
    return (scatter, title, *trails)


anim = FuncAnimation(fig, update, frames=len(frames), interval=1000 / args.fps, blit=False)

if args.save:
    if args.save.endswith(".gif"):
        anim.save(args.save, writer="pillow", fps=args.fps)
    else:
        anim.save(args.save, writer="ffmpeg", fps=args.fps)
    print(f"Saved {len(frames)} frames to {args.save}")
else:
    plt.show()
