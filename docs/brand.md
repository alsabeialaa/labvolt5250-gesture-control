# Visual identity

One look for everything this project shows: the web app, plots, block diagrams, the thesis figures and the slides. Every colour is sampled from the arm illustration (`assets/arm/`, drawn by Alaa Alsabei), so the illustration and every visual around it belong together.

The style is **technical, minimal, formal**: a calm grey-and-white surface where colour means something. It follows the rule of high-performance industrial screens (ISA-101): normal things are neutral, and colour is kept for what needs attention.

## Palette

| Token | Hex | Sampled from | Role |
|---|---|---|---|
| `ink` | `#0C0306` | the black strip on the CAUTION label | Text, strokes, axes |
| `arm-white` | `#F8F8F8` | the arm's lit faces | Panels, slide background, paper |
| `arm-grey` | `#E0E0E0` | the arm's side faces | Secondary fills |
| `shadow` | `#D0D0D0` | the base's shaded face | Rules, borders, grid lines |
| `metal` | `#B8B8B8` | the gripper | Reference or comparison series, inactive items |
| `joint` | `#2A251F` | the joint bolts | Dark panels in light layouts (rarely) |
| `signal` | `#0252B4` | the Lab-Volt logo blue | **Live and measured data**: the hand target, the active step, the main plot series, links |
| `caution` | `#F8AD2B` | the CAUTION label | **Safety and abnormal states only**: STOP, e-stop, tracking lost, limits, thresholds |

On dark backgrounds, `signal` becomes `#4D8FE6` so it stays readable. `caution` and `ink` do not change.

### Three rules

1. **Blue means live or touchable.** If it is blue, it is measured, moving or active right now, or it is a control under your pointer. Nothing purely decorative is blue (the dot field below is the one sanctioned exception).
2. **Amber means safety.** If it is amber, a person must pay attention. Amber never decorates, and nothing safe is amber. There is no red: the e-stop takes its colours from the CAUTION label on the arm.
3. **Everything else is neutral.** Ink on white, with greys for structure.

## The illustration

Five poses, cropped to the same frame so they can replace each other without jumping (`assets/arm/*.png` for LaTeX and slides, `*.webp` for the web):

| File | Pose | Used for |
|---|---|---|
| `arm-upright-closed` | Upright, gripper closed | Off, disconnected, not homed |
| `arm-high-open` / `arm-high-closed` | Reaching up | Ready, gripper open / closed |
| `arm-forward-open` / `arm-forward-closed` | Reaching forward | Following, gripper open / closed |

- Do not recolour, stretch, crop through, or add effects to it. Keep the CAUTION label.
- Place it on `arm-white`, or on `ink` for a spotlight panel. Do not put it on blue or amber.
- Leave clear space around it of at least the width of its base.

## The dot field

The project's second motif, after the illustration: a cloud of small dots in the brand hues, brightened, with a little hue jitter so it shimmers like a point cloud. It stands for what the cameras see: the hand becomes points, the points become a target.

- **Colours:** mostly blues (`#0252B4`, `#2F7AD8`, `#4D8FE6`, `#8CC0FF`, `#C9E0FF`), with a few amber (`#F8AD2B`, `#FFD27A`) and white sparks. The weights are in `webapp/js/dots.js`.
- **Ground:** always `ink`, so the dots glow.
- **Where it appears:**
  - the pointer trail in the web app;
  - the swarm that flows in waves in each camera box until the first picture arrives, then dissolves into it;
  - slide backgrounds and chapter openers.
- **Motion:** the swarm rides two travelling waves and its spread breathes, like a flock of drones. It never flashes. It is switched off under reduced motion.

## Type

- **Text:** Outfit (web app and slides; SIL Open Font Licence, the typeface of openarm.dev; Segoe UI when offline), Times New Roman (thesis, required by the department).
- **Numbers, units and labels:** a monospace face (Cascadia Mono or Consolas), with tabular figures so values don't shift as they change.
- Labels are small capitals with wide letter spacing, as on an instrument panel.

## Buttons (web app)

After openarm.dev, recoloured in Lab-Volt blue:
- **Primary at rest:** a 114 degree gradient from near-black to a glowing blue far corner, with a thin white outline at 40 %.
- **Any button on hover:** fades into the glow, dark at the top and brightening to a light-blue band at the bottom edge. It has fine grain and a light line along the top edge, and the text turns white.
- **STOP and the e-stop banner never take the blue.** They stay amber and ink.

## Motion (web app and slides)

Motion is used only when it carries meaning: a state changed, a step finished, the arm is moving.
- Fades and slides of 200 to 260 ms, easing out. No bounce or parallax, and nothing loops unless the hardware is actually busy.
- A pose change crossfades between illustrations.
- The scan line over the illustration runs only while the arm is homing.
- The pulse on the next bring-up step shows what to do next.
- Everything is switched off when the system asks for reduced motion.

## Plots

Use `assets/brand/labvolt.mplstyle` with `plt.style.use('assets/brand/labvolt.mplstyle')`:
- the first series is `signal`, then `ink`, then `metal`;
- thresholds and limits are dashed `caution` lines;
- light grid in `shadow`, no top or right spines;
- no 3D charts, gradients or shadows. Save as PDF for the thesis, PNG at 200 dpi for slides.

## Block diagrams

- Boxes are `arm-white` fill with a 1 pt `ink` outline. Text is ink.
- The data path (cameras to arm) is drawn in `signal`; safety paths (STOP, limits) are drawn in `caution`; everything else is ink.
- Right angles only, with arrows on the line ends. The thesis defines the same colours in `thesis/main.tex` (`signal`, `caution`, `ink`, `metal`).

## Sources for the design choices

- High-performance HMI: grey background, colour only for abnormal states (ANSI/ISA-101.01-2015, as summarised by ISA Interchange, "The High Performance HMI"; the standard itself was not read).
- Restraint, monospace labels, short quiet motion: Teenage Engineering's product site, as analysed by B. Crosley, "Teenage Engineering: constraints as aesthetic". This is third-party commentary, not the company's own guide.
- Grouping controls by task and keeping the camera and robot state prominent: arXiv 2510.13594 (a GUI for non-expert teleoperation).
