"""`visualize`: animate a frames file in 3D.

Input format: one line per body per frame, whitespace separated:
    frame x y z mass
Marker size and colour follow log10(mass), so bodies whose masses differ by
many orders of magnitude (e.g. the Sun and the planets) are all visible.
"""

import numpy as np

from .common import OUTPUTS, existing_file, newest, rel

MAX_TRAILS = 50


def visualize(p, args):
    default_file = newest(OUTPUTS)
    path = p.ask(args.file, "frames file", rel(default_file) if default_file else "",
                 str, existing_file)
    trails = p.ask_bool(args.trails, "draw trails (best with few bodies)", False)
    follow = p.ask_bool(args.follow, "follow the centre of mass", False)
    save = p.ask(args.save, "save to .mp4/.gif instead of a window (blank = window)", "")

    import matplotlib
    if save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    data = np.loadtxt(path)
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

    log_m = np.log10(frames[0][keep, 3])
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
    scatter = ax.scatter(first[:, 0], first[:, 1], first[:, 2], s=sizes,
                         c=log_m, cmap="viridis", depthshade=False, linewidths=0)
    title = ax.set_title("")

    trail_lines = []
    if trails:
        if len(keep) > MAX_TRAILS:
            print(f"trails skipped: {len(keep)} bodies (limit {MAX_TRAILS})")
        else:
            paths = np.stack([f[keep, :3] for f in frames])  # (frames, bodies, 3)
            trail_lines = [ax.plot([], [], [], lw=0.8, alpha=0.6)[0] for _ in keep]

    def set_limits(center):
        ax.set_xlim(center[0] - half, center[0] + half)
        ax.set_ylim(center[1] - half, center[1] + half)
        ax.set_zlim(center[2] - half, center[2] + half)

    set_limits(mid)

    def update(i):
        f = frames[i]
        pts = f[keep]
        scatter._offsets3d = (pts[:, 0], pts[:, 1], pts[:, 2])
        for b, line in enumerate(trail_lines):
            path_so_far = paths[: i + 1, b]
            line.set_data_3d(path_so_far[:, 0], path_so_far[:, 1], path_so_far[:, 2])
        if follow:
            com = (f[:, :3] * f[:, 3:4]).sum(axis=0) / f[:, 3].sum()
            set_limits(com)
        title.set_text(f"frame {unique_frames[i]}  ({len(f)} bodies)")
        return (scatter, title, *trail_lines)

    anim = FuncAnimation(fig, update, frames=len(frames), interval=1000 / args.fps,
                         blit=False)
    if save:
        writer = "pillow" if save.endswith(".gif") else "ffmpeg"
        anim.save(save, writer=writer, fps=args.fps)
        print(f"Saved {len(frames)} frames to {save}")
    else:
        plt.show()


def add_arguments(subparsers, common):
    v = subparsers.add_parser("visualize", parents=[common], help="animate a frames file")
    v.add_argument("file", nargs="?", help="frames file written by the simulation")
    v.add_argument("--trails", action="store_true", default=None,
                   help="draw each body's path so far (up to 50 bodies)")
    v.add_argument("--follow", action="store_true", default=None,
                   help="re-centre the axes on each frame's centre of mass")
    v.add_argument("--save", help="save to .mp4 or .gif instead of showing a window")
    v.add_argument("--fps", type=int, default=20)
    v.add_argument("--max-points", type=int, default=5000,
                   help="draw at most this many bodies per frame (subsampled)")
    v.add_argument("--min-size", type=float, default=2,
                   help="marker area of the lightest body (points^2)")
    v.add_argument("--max-size", type=float, default=40,
                   help="marker area of the heaviest body (points^2)")
    return v
