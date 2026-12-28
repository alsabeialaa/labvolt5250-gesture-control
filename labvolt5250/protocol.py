"""RACU wire format: building commands and classifying reply lines.

Commands are ASCII ending in CR; replies end in LF (OSRI, CIT2017, Section II).
Reply spellings marked "observed" were captured from a real RACU on 2026-11-15.
"""
from dataclasses import dataclass

from .units import JOINTS

_WORDS = {
    '>OK': 'ok',        # observed
    '>ESTOP': 'estop',  # observed: sent for every command while the e-stop is latched
    '>BUSY': 'busy',    # observed: sent while the hand-held terminal is jogging
    '>END': 'end',      # observed: end of hardhome
    '>ERR': 'err', '>LIMIT': 'limit', '>GRIP_OBJECT': 'grip_object',  # handled by the OSRI Matlab library, not yet observed
    'BSY': 'busy', '>BSY': 'busy', 'ERR': 'err',  # spellings in the OSRI paper text
}


@dataclass(frozen=True)
class Reply:
    kind: str  # ok | estop | busy | err | limit | grip_object | end | step | status | position | unknown
    values: tuple = ()
    text: str = ''


def parse_line(line: str) -> Reply:
    text = line.strip()
    if text in _WORDS:
        return Reply(_WORDS[text], text=text)
    head, _, rest = text.partition(' ')
    kind = {'>STEP': 'step', '?': 'status', 'P': 'position'}.get(head)
    if kind:
        try:
            return Reply(kind, tuple(int(x) for x in rest.split()), text)
        except ValueError:
            pass
    return Reply('unknown', text=text)


def run_command(counts: dict, gripper: int) -> str:
    """Move all joints at once to the given counts.

    Same string as Go_Robot.m in the OSRI Matlab library ('run 50 0 %d %d %d %d %d %5d 0 1'),
    without its space padding of the base field. The OSRI paper's Table III prints a
    trailing "0 0 1" instead; the Matlab code is taken as authoritative.
    The leading 50 is called a "separator" by OSRI; its meaning is not established.
    """
    fields = [gripper] + [counts[j] for j in reversed(JOINTS)]
    if not all(type(v) is int for v in fields):
        raise ValueError(f"RACU accepts integers only, got {fields}")
    return 'run 50 0 ' + ' '.join(map(str, fields)) + ' 0 1'
