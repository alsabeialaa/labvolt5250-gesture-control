"""Thesis figures computed from the kinematic model alone (no arm, no serial port).

    python tools/plot_kinematics.py      -> thesis/figures/workspace.pdf, link_sets.pdf

Joint ranges are the ones the OSRI authors used in Go_Cart_Robot.m (docs/knowledge-base/
08-osri-matlab-port.md): shoulder -29..120 deg, elbow -120..118 deg relative to the shoulder,
wrist -78..78 deg relative to the elbow. They are a sourced starting point, not measured limits.
"""
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from labvolt5250.kinematics import OSRI_LINKS, PAPER_2014_LINKS, forward, inverse, racu_to_geometric

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'thesis' / 'figures'
plt.style.use(ROOT / 'assets' / 'brand' / 'labvolt.mplstyle')
SIGNAL, INK, METAL, CAUTION = '#0252B4', '#0C0306', '#B8B8B8', '#F8AD2B'
HOME_RACU = {'base': 0, 'shoulder': 105, 'elbow': 0, 'wrist': 0}

grid = [{'base': 0, 'shoulder': s, 'elbow': e, 'wrist': w}
        for s in np.linspace(-29, 120, 60) for e in np.linspace(-120, 118, 60) for w in np.linspace(-78, 78, 15)]


def side(angles, links):
    x, _, z = forward(angles, links)
    return x, z


def joints(angles, links):
    """Base top, shoulder, elbow, wrist and tool points in the side view, for drawing the arm."""
    h, a2, a3, d5, c = links
    s = np.radians(angles['shoulder'])
    se = s + np.radians(angles['elbow'])
    sew = se + np.radians(angles['wrist'])
    pts = [(0, 0), (0, h), (c, h)]
    for length, a in ((a2, s), (a3, se), (d5, sew)):
        x, z = pts[-1]
        pts.append((x + length * np.cos(a), z + length * np.sin(a)))
    return np.array(pts)


def workspace():
    xz = np.array([side(a, OSRI_LINKS) for a in grid])
    fig, ax = plt.subplots(figsize=(5.2, 4.2))
    ax.scatter(xz[:, 0], xz[:, 1], s=0.6, color=SIGNAL, alpha=.4, linewidths=0, rasterized=True,
               label='Reachable tool points')
    arm = joints(racu_to_geometric(HOME_RACU), OSRI_LINKS)
    ax.plot(arm[:, 0], arm[:, 1], '-o', color=INK, ms=3.5, lw=2.2, label='Home pose (105°, 0°, 0°)')
    ax.axhline(0, color=CAUTION, ls='--', lw=1, label='Bottom of the base')
    ax.set_aspect('equal')
    ax.set_xlabel('Reach from the base axis (mm)')
    ax.set_ylabel('Height above the bottom of the base (mm)')
    legend = ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.16), ncol=3, fontsize=8)
    legend.legend_handles[0].set_sizes([20])  # the cloud's dots are too small to read in the key
    legend.legend_handles[0].set_alpha(1)
    fig.savefig(OUT / 'workspace.pdf')
    plt.close(fig)
    return xz


def link_sets():
    diff = np.array([np.subtract(forward(a, OSRI_LINKS), forward(a, PAPER_2014_LINKS)) for a in grid])
    dist = np.linalg.norm(diff, axis=1)
    fig, ax = plt.subplots(figsize=(5.2, 2.8))
    ax.hist(dist, bins=50, color=SIGNAL)
    ax.axvline(np.median(dist), color=INK, lw=1.2, label=f'Median {np.median(dist):.1f} mm')
    ax.set_xlabel('Tool-point difference between the two link sets (mm)')
    ax.set_ylabel('Joint configurations')
    ax.legend(fontsize=8)
    fig.savefig(OUT / 'link_sets.pdf')
    plt.close(fig)
    return dist


def round_trip():
    """Largest error of forward(inverse(p)) over reachable points; checks the solver, not the arm.

    Only points in front of the base axis (x > 0): inverse() takes the base angle from atan2(y, x),
    so a pose reaching back over the top comes out as the base turned 180 deg instead.
    """
    worst, n = 0.0, 0
    for a in grid[::7]:
        x, y, z = forward(a, OSRI_LINKS)
        if x <= 0:
            continue
        n += 1
        pitch = a['shoulder'] + a['elbow'] + a['wrist']
        back = forward(inverse(x, y, z, pitch, elbow_up=a['elbow'] <= 0), OSRI_LINKS)
        worst = max(worst, float(np.linalg.norm(np.subtract(back, (x, y, z)))))
    return worst, n


if __name__ == '__main__':
    OUT.mkdir(exist_ok=True)
    xz = workspace()
    dist = link_sets()
    worst, n = round_trip()
    assert worst < 1e-6, worst  # self-check: the solver inverts forward() on every tested point
    print(f'configurations {len(grid)}, behind the base axis {int((xz[:, 0] <= 0).sum())}, round-trip tested {n}')
    print(f'reach x {xz[:, 0].min():.0f}..{xz[:, 0].max():.0f} mm, z {xz[:, 1].min():.0f}..{xz[:, 1].max():.0f} mm')
    print(f'link-set difference: median {np.median(dist):.1f} mm, max {dist.max():.1f} mm')
    print(f'IK round trip worst error {worst:.2e} mm')
