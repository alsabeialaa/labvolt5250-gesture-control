"""Chapter 5 figure: the three IK methods on one target the level pitch cannot reach (no arm, no serial port).

    python tools/plot_one_target.py      -> thesis/figures/ik_one_target.pdf

The target is the T3 drop-off point (docs/lab-run-sheet.md), x 210, y 0, z 790 mm, asked for with the tool level.
Each method is the real Follower._solve, started from a hard home, against a pretend arm with settings.LIMITS.
"""
import sys
from math import dist
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Wedge

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tools'))
import settings  # noqa: E402
from compare_ik import COLOURS, HOME, HOME_POSE, NAMES, ReplayArm  # noqa: E402
from following import Follower  # noqa: E402
from labvolt5250.arm import limit_problem  # noqa: E402
from labvolt5250.kinematics import OSRI_LINKS, forward, geometric_to_racu, inverse, racu_to_geometric  # noqa: E402
from plot_kinematics import joints  # noqa: E402

TARGET, ASKED = (210.0, 0.0, 790.0), 0.0
METAL, CAUTION = '#9A9A9A', '#B26A00'


def solve(method):
    """(RACU angles sent, pitch sent), or None if the arm refuses them and holds."""
    f = Follower(ReplayArm(settings.LIMITS), settings.WORKSPACE, settings.HAND_TO_ARM, settings.PITCH,
                 wrist_range=settings.LIMITS.get('wrist_vs_forearm'), ik_method=method)
    f.start((0.0, 0.0, 0.0), 0.0)
    angles, pitch = f._solve(TARGET, ASKED)
    return None if limit_problem({**angles, 'gripper_rotate': 0}, settings.LIMITS) else (angles, pitch)


def main():
    plt.style.use(ROOT / 'assets' / 'brand' / 'labvolt.mplstyle')
    level = geometric_to_racu(inverse(*TARGET, pitch=ASKED))
    problem = limit_problem({**level, 'gripper_rotate': 0}, settings.LIMITS)
    results = {m: solve(m) for m in ('hold', 'search', 'sqp')}
    # self-check: the figure's story holds for the current settings
    assert problem and results['hold'] is None, (problem, results['hold'])
    for m in ('search', 'sqp'):
        assert results[m] and dist(forward(racu_to_geometric(results[m][0])), TARGET) < 0.5, results[m]

    fig, axes = plt.subplots(1, 3, figsize=(7.2, 3.3), sharex=True, sharey=True, constrained_layout=True)
    ghost = joints(racu_to_geometric(level), OSRI_LINKS)
    shoulder_axis = ghost[2]
    high = settings.LIMITS['shoulder'][1]
    for ax, (method, result) in zip(axes, results.items()):
        colour = COLOURS[method]
        ax.plot(ghost[:, 0], ghost[:, 1], '--', color=METAL, lw=1.4,
                label=f'level pose asked: shoulder {level["shoulder"]:.1f}°')
        ax.add_patch(Wedge(shoulder_axis, 380, high, 180, color=CAUTION, alpha=0.14, lw=0,
                           label=f'upper arm past the shoulder limit ({high:.1f}°)'))
        if result is None:
            pose, title = HOME_POSE, f'{NAMES[method]}, arm held'
            note = f'held {dist(HOME, TARGET):.0f} mm\nfrom the target'
        else:
            pose, title = result[0], f'{NAMES[method]}, pitch {result[1]:.1f}°'
            note = f'on the target,\nshoulder {result[0]["shoulder"]:.1f}°'
        arm = joints(racu_to_geometric(pose), OSRI_LINKS)
        ax.plot(arm[:, 0], arm[:, 1], '-o', color=colour, lw=2.4, ms=4)
        ax.plot(TARGET[0], TARGET[2], 'x', color='#0C0306', ms=9, mew=2, label='target')
        ax.annotate(note, xy=arm[-1], xytext=(70, 470), fontsize=8, color='#0C0306',
                    arrowprops={'arrowstyle': '->', 'color': '#555555', 'lw': 0.8})
        ax.set_title(title, fontsize=10, color=colour)
        ax.set_aspect('equal')
        ax.set_xlim(-200, 480)
        ax.set_xticks([-200, 0, 200, 400])
        ax.set_ylim(0, 1000)
        ax.grid(alpha=0.3)
        ax.spines[['top', 'right']].set_visible(False)
    axes[0].set_ylabel('height (mm)')
    axes[1].set_xlabel('reach from the base axis (mm)')
    fig.legend(*axes[0].get_legend_handles_labels(), loc='outside lower center', ncol=3, fontsize=8, frameon=False)
    out = ROOT / 'thesis' / 'figures' / 'ik_one_target.pdf'
    fig.savefig(out)
    print(f'level: {problem}')
    for m, r in results.items():
        print(m, 'holds' if r is None else f'pitch {r[1]:.2f}, ' + ', '.join(f'{k} {v:.1f}' for k, v in r[0].items()))
    print('saved', out)


if __name__ == '__main__':
    main()
