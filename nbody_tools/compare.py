"""`compare`: how far apart two runs are, e.g. Barnes-Hut against the direct
reference.

Both files use the simulation's output format, one line per body per frame:
    frame x y z mass
Bodies are matched by their order within each frame, so both runs must use the
same input file, steps per snapshot and number of snapshots. If both outputs
have sidecar settings files, mismatched settings are reported first.

For every frame it reports:
  max / median    Euclidean distance between the same body in both files
  relative        max distance divided by the reference's RMS displacement
                  since frame 0 (error compared to how far the bodies moved)
"""

import sys

import numpy as np

from .common import OUTPUTS, existing_file, newest, read_sidecar, rel

# Settings that must match for a body-by-body comparison to make sense.
# theta, depth, chunk and cores may differ: comparing them is the point.
MUST_MATCH = ["input", "eps", "dt", "steps", "snapshots"]


def load_frames(path):
    """Returns (frame ids, list of (n_bodies, 3) position arrays)."""
    data = np.loadtxt(path)
    if data.ndim == 1:
        data = data[np.newaxis, :]
    frame_ids = data[:, 0].astype(int)
    # Stable sort keeps the body order within each frame
    order = np.argsort(frame_ids, kind="stable")
    data, frame_ids = data[order], frame_ids[order]
    ids, starts = np.unique(frame_ids, return_index=True)
    return ids, np.split(data[:, 1:4], starts[1:])


def check_settings(reference, test):
    ref, tst = read_sidecar(reference), read_sidecar(test)
    if ref is None or tst is None:
        print("note: no settings file for one or both runs; cannot check they match")
        return
    for key in ("implementation", "theta"):
        print(f"  {key:<15} {str(ref.get(key, '-')):<20} {str(tst.get(key, '-'))}")
    mismatched = [k for k in MUST_MATCH if ref.get(k) != tst.get(k)]
    for k in mismatched:
        print(f"warning: {k} differs: {ref.get(k)} vs {tst.get(k)}", file=sys.stderr)
    if mismatched:
        print("warning: the runs are not comparable body by body; "
              "differences below are not errors", file=sys.stderr)


def compare(p, args):
    default_ref = newest(OUTPUTS, contains="simple")
    default_test = newest(OUTPUTS, contains="barnes-hut")
    reference = p.ask(args.reference, "reference frames",
                      rel(default_ref) if default_ref else "", str, existing_file)
    test = p.ask(args.test, "test frames",
                 rel(default_test) if default_test else "", str, existing_file)
    animate = p.ask_bool(args.animate, "animate both runs instead of plotting the difference",
                         False)
    save = p.ask(args.save, "save to file instead of a window (blank = window)", "")

    import matplotlib
    if save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation
    from matplotlib.ticker import MaxNLocator

    check_settings(reference, test)
    ref_ids, ref_frames = load_frames(reference)
    test_ids, test_frames = load_frames(test)
    if not np.array_equal(ref_ids, test_ids):
        common = np.intersect1d(ref_ids, test_ids)
        print(f"warning: frame ids differ ({len(ref_ids)} vs {len(test_ids)} frames); "
              f"comparing the {len(common)} frames both files have", file=sys.stderr)
        ref_frames = [f for i, f in zip(ref_ids, ref_frames) if i in common]
        test_frames = [f for i, f in zip(test_ids, test_frames) if i in common]
        frame_ids = common
    else:
        frame_ids = ref_ids
    for i, r, t in zip(frame_ids, ref_frames, test_frames):
        if len(r) != len(t):
            sys.exit(f"error: frame {i} has {len(r)} bodies in the reference "
                     f"but {len(t)} in the test file")

    start = ref_frames[0]
    max_diff, median_diff, relative = [], [], []
    for r, t in zip(ref_frames, test_frames):
        dist = np.linalg.norm(r - t, axis=1)
        rms_disp = np.sqrt(np.mean(np.sum((r - start) ** 2, axis=1)))
        max_diff.append(dist.max())
        median_diff.append(np.median(dist))
        relative.append(dist.max() / rms_disp if rms_disp > 0 else np.nan)
    max_diff, median_diff, relative = map(np.array, (max_diff, median_diff, relative))

    print(f"{'frame':>6} {'max':>12} {'median':>12} {'relative':>12}")
    for i, mx, md, rl in zip(frame_ids, max_diff, median_diff, relative):
        rel_str = "-" if np.isnan(rl) else f"{rl:.3e}"
        print(f"{i:>6} {mx:>12.3e} {md:>12.3e} {rel_str:>12}")

    def show_or_save(fig_or_anim, is_anim=False):
        if save:
            if is_anim:
                writer = "pillow" if save.endswith(".gif") else "ffmpeg"
                fig_or_anim.save(save, writer=writer, fps=args.fps)
            else:
                fig_or_anim.savefig(save, dpi=150, bbox_inches="tight")
            print(f"Saved to {save}")
        else:
            plt.show()

    if not animate:
        # Log scale: rounding-level differences are ~1e-13 and real errors can
        # be many orders of magnitude larger. Exact zeros (e.g. frame 0, the
        # shared input) cannot be drawn on a log axis, so they are left out of
        # the plot; the table above still lists them
        def positive_only(values):
            return np.where(values > 0, values, np.nan)

        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 7), sharex=True)
        ax1.semilogy(frame_ids, positive_only(max_diff), "o-", label="max")
        ax1.semilogy(frame_ids, positive_only(median_diff), "s-", label="median")
        ax1.set_ylabel("position difference")
        ax1.set_title("Same body, reference vs test")
        ax1.legend()
        ax1.grid(True, which="both", alpha=0.3)
        ax2.semilogy(frame_ids, relative, "o-", color="C2")
        ax2.set_ylabel("max difference / RMS displacement")
        ax2.set_xlabel("frame")
        ax2.xaxis.set_major_locator(MaxNLocator(integer=True))
        ax2.grid(True, which="both", alpha=0.3)
        fig.tight_layout()
        show_or_save(fig)
        return

    # Overlay animation: reference and test drawn on the same axes
    n_bodies = len(ref_frames[0])
    rng = np.random.default_rng(0)
    if n_bodies > args.max_points:
        keep = np.sort(rng.choice(n_bodies, args.max_points, replace=False))
    else:
        keep = np.arange(n_bodies)
    all_pos = np.concatenate(ref_frames + test_frames)
    clip = 2 if n_bodies > 100 else 0
    lo = np.percentile(all_pos, clip, axis=0)
    hi = np.percentile(all_pos, 100 - clip, axis=0)
    half = (hi - lo).max() / 2 * 1.1
    mid = (hi + lo) / 2

    fig = plt.figure(figsize=(7, 7))
    ax = fig.add_subplot(projection="3d")
    for set_lim, c in zip((ax.set_xlim, ax.set_ylim, ax.set_zlim), mid):
        set_lim(c - half, c + half)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    ax.set_zlabel("z")
    r0, t0 = ref_frames[0][keep], test_frames[0][keep]
    ref_plot = ax.scatter(r0[:, 0], r0[:, 1], r0[:, 2], s=6, c="C0",
                          depthshade=False, linewidths=0, label="reference")
    test_plot = ax.scatter(t0[:, 0], t0[:, 1], t0[:, 2], s=6, c="C3",
                           marker="x", depthshade=False, label="test")
    ax.legend(loc="upper left")
    title = ax.set_title("")

    def update(i):
        r, t = ref_frames[i][keep], test_frames[i][keep]
        ref_plot._offsets3d = (r[:, 0], r[:, 1], r[:, 2])
        test_plot._offsets3d = (t[:, 0], t[:, 1], t[:, 2])
        title.set_text(f"frame {frame_ids[i]}   max diff {max_diff[i]:.2e}")
        return ref_plot, test_plot, title

    anim = FuncAnimation(fig, update, frames=len(ref_frames),
                         interval=1000 / args.fps, blit=False)
    show_or_save(anim, is_anim=True)


def add_arguments(subparsers, common):
    c = subparsers.add_parser("compare", parents=[common],
                              help="compare two runs body by body")
    c.add_argument("reference", nargs="?", help="frames from the reference run")
    c.add_argument("test", nargs="?", help="frames from the run being checked")
    c.add_argument("--animate", action="store_true", default=None,
                   help="animate both runs overlaid instead of plotting the difference")
    c.add_argument("--save", help=".png for the plot; .mp4 or .gif with --animate")
    c.add_argument("--fps", type=int, default=20)
    c.add_argument("--max-points", type=int, default=2000,
                   help="animation: draw at most this many bodies per run")
    return c
