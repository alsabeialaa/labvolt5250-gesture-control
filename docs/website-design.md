# Website design: the home page's language on every page (27 Nov 2026)

## What the home page decided (kept everywhere)

- Glass: frosted white over two soft colour glows, hairline border (`glass` in `webapp/ui/src/index.css`).
- Outfit, set huge and tight for headings; mono for numbers (`01`, timers, counts).
- Blue means live; amber means safety, and nothing else.
- Dots: the pointer is a dot with a trail; the hover art is made of dots (now round, they were squares).
- Under the pointer, glass gets brighter and its edge turns blue (`glass-hover`).

## Each page's own moving part (not copies of the home page's)

| Page | What moves | What it means |
|---|---|---|
| Setup | A rail fills blue through the unbroken run of finished steps; the step to do breathes; a finished step's tick draws itself; the hard home shows its 18 steps as dots | where you are in the checklist |
| Setup, step 1 | Amber edge and amber ticks | the safety checks, the only amber on the page |
| Session | The backdrop glow turns blue while following, amber while holding (hand lost), quiet otherwise; the Start button breathes once every check passes | what the arm is doing, at a glance |
| Session, Setup | A camera that is off is a field of dots; the pointer lights the dots it passes | there is no picture here |
| History | Each row's bar is that session's length against the longest; pointing at a row fills it blue; rows arrive one after another | how long each session ran |

Every animation stops under "reduce motion" (`motion-safe:` / `motion-reduce:`).

## Small fixes after the user's check (27 Nov)

- Session page: its title and the top bar sit at the same place as Setup's and History's (an 80rem column); only the
  cameras, controls and events use the wider 110rem.
- Dark mode: native parts are dark (`color-scheme: dark`), and every `<option>` has the popover colours, because
  Chrome on Windows drew History's option list white on white.
- History's "what went wrong" dropdown has its own arrow, 16 px from the right edge like the text from the left.
- History lists a demo session (`webapp/demo/`, marked "demo" in amber) that stays when the recordings are cleared.

## Why the cameras are 4:3 now

The cameras capture 640 x 480 (4:3): the lens calibrations in `calibration/front.npz` and `overhead.npz` were made at
that size, and their numbers are only right at that size. The page used to show each picture in a 16:9 box (a
default, never a decision), so a 4:3 picture had grey bars on both sides. The boxes are now 4:3, the picture fills them,
and the session page is wider (110rem instead of 80rem). This is display only: the browser scales the same JPEG, so
tracking, calibration and the recorded data are unchanged. The picture's own overlay (camera name, fps, gripper bar,
pinch) is drawn by the backend (`tools/overlay.py`), so the page's readings sit in a strip under the picture, not on it.

## What people called creative before 2021 (short research)

- Interaction that is the content, not decoration: Paper Planes (Active Theory, Awwwards Developer Site of the Year
  2016), where you throw a paper plane; the Netflix guide to DARK (Users' Choice 2020), explored rather than read.
- One signature move used everywhere: e.g. a portfolio whose cursor is a spray can; custom cursors that also guide.
  Watson's is the dots.
- Typography and layout that break the template (brutalist sites, collected since 2014).
- What reads as generic: the same hero, three equal cards and pills on every page, built from the same templates.

Sources: [Awwwards annual awards 2020](https://www.awwwards.com/annual-awards-2020),
[Awwwards (Wikipedia mirror)](https://kwx.liehendr.com/content/wikipedia_en_all_maxi_2024-01/A/Awwwards),
[Webflow: brutalist websites](https://webflow.com/blog/10-brutalist-websites),
[Wix: custom cursor examples](https://www.wix.com/blog/custom-cursor-examples),
[Prototypr: why everything looks the same](https://prototypr.io/post/why-everything-looks-the-same),
[Startupik: why startup websites feel identical](https://startupik.com/why-most-startup-websites-feel-identical-today/).

## Security of the web server (same night)

See the lab notebook, 27 Nov: only pages on this computer may command the arm (Host and Origin checks, JSON only,
64 KB cap, no framing), tested in `tests/test_serve.py`.
