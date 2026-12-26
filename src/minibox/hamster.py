"""A tiny, terminal-native Mochi. Two square pixels fit in each character cell."""

import time
from itertools import count

from rich.console import Console
from rich.live import Live
from rich.text import Text

FRAMES = 24
FPS = 8

# Adapted from docs/assets/mochi.png. Dots show the terminal background.
MOCHI = (
    "..........####....................####..........",
    "........##oooo##................##oooo##........",
    ".......#oooooooo#..............#oooooooo#.......",
    "......#ooo###oooo#...######...#oooo###ooo#......",
    "......#oo#ppp#ooo####oooccc####ooo#ppp#oo#......",
    ".....#oo#ppppp#oo#oooooocccoooo#oo#pppp#oo#.....",
    ".....#oopppppp#o#oooooocccoooooo#o#pppppoo#.....",
    ".....#oopppppp##ooooooccccooooooo##pppppoo#.....",
    ".....#ooppppp#oooooooccccooooooooo#pppppoo#.....",
    "......#ooppp#ooooooooccccccccoooooo#pppoo#......",
    "......#ooppp#oooooooccccccccooooooo#pppoo#......",
    ".......#oo##oooooooooooocccooooooooo##oo#.......",
    "........###oooooooooooocccooooooooooo###........",
    ".......##oooooooooooooocccooooooooooooo##.......",
    ".......#oooooooo###ooooccoooo###oooooooo#.......",
    "......#oooooooo##w#ooocoooooo##w#oooooooo#......",
    ".....#ooooccooo####oooooooooo####oooccoooo#.....",
    "....#occcccccco####ooooccoooo####occcccccco#....",
    "...#ooccccccccc####ooccccccoo####cccccccccoo#...",
    "...#occccccccccc##oocccppcccoo##ccccccccccco#...",
    "..#occccccppppcccccccccc#cccccccccppppcccccco#..",
    "..#ccccccppcpccccccc#ccc#cc#cccccpccpcccccccc#..",
    "..#cccccccccccccccccc###c##cccccccccccccccccc#..",
    "..#cccccccccccccccccccccccccccccccccccccccccc#..",
    "..#cccccccccccccccccccccccccccccccccccccccccc#..",
    "...#cccccccccccccccccccccccccccccccccccccccc#...",
    "...#cccccccccccccccccccccccccccccccccccccccc#...",
    "..#s#tcccccccc####cccccccccccc####cccccccct#s#..",
    ".#s###ctccccc#pppp#cccccccccc#pppp#cccccct###s#.",
    "#s#####ttttt#pppppp#tcccccct#pppppp#ttttt#####s#",
    "#l######tttt#pppppp#tttttttt#pppppp#tttt######l#",
    "#lls#########prpprp##########prpprp#########sll#",
    "#slllllllllll#rppr#ssssssssss#rppr#llllllllllls#",
    "#sssllllllllll####llllllllllll####llllllllllsss#",
    "#ssssssssssssssssssssssssssssssssssssssssssssss#",
    "#ssssssssssssssssssssssssssssssssssssssssssssss#",
    "#ssssssssssssssssssssssssssssssssssssssssssssss#",
    "#ssssssssssssssssssssssssssssssssssssssssssssss#",
    "#ssssss####ss#####ssssssssssssssssssssgggssssss#",
    "#ssssss####ss#####sssssssssssssssssssssgsssssss#",
    "##ssssssssssssssssssssssssssssssssssssssssssss##",
    ".##ssssssssssssssssssssssssssssssssssssssssss##.",
    "...#ssssssssssssssssssssssssssssssssssssssss#...",
    "....########################################....",
    ".....######################################.....",
)
COLORS = {
    "#": "#36190f",
    "o": "#ffa93e",
    "c": "#ffedce",
    "t": "#ffcf85",
    "p": "#ff8691",
    "r": "#b45148",
    "w": "#ffffff",
    "s": "#b6b8c2",
    "l": "#ededf5",
    "g": "#39e790",
    "h": "#ff5476",
}
WIDTH = len(MOCHI[0])
HEIGHT = (len(MOCHI) + 1) // 2


def pixels(step: int) -> list[list[str]]:
    step %= FRAMES
    grid = [list(row.replace(".", " ")) for row in MOCHI]
    if step in (7, 8):
        for x in (15, 29):
            for y, row in enumerate(("oooo", "oooo", "o##o", "#oo#", "cccc", "cccc"), 14):
                grid[y][x : x + 4] = row

    # Breathe through the cheeks while the paws stay on the rim.
    if 5 <= step < 16:
        grid.insert(24, grid[24].copy())
    else:
        grid.insert(0, [" "] * WIDTH)

    # A little heart rises beside the ear.
    if 9 <= step <= 20:
        heart = (" h h ", "hhhhh", "hhhhh", " hhh ", "  h  ")
        if step in (9, 10, 19, 20):
            heart = (" h h ", " hhh ", "  h  ")
        for y, row in enumerate(heart, (20 - step) // 2):
            grid[y][-5:] = row
    return grid


# Drop low-detail rows and columns to keep the highlights, nose and ports legible.
SKIP_X = {2, 5, 8, 11, 14, 16, 19, 22, 25, 28, 30, 33, 36, 39, 42}
SKIP_Y = {2, 6, 9, 12, 14, 24, 26, 30, 36, 38}


def frame(step: int, compact: bool = False) -> Text:
    grid = pixels(step)
    if compact:
        grid = [
            [pixel for x, pixel in enumerate(row) if x not in SKIP_X]
            for y, row in enumerate(grid)
            if y not in SKIP_Y
        ]
    result = Text(no_wrap=True)
    for y in range(0, len(grid), 2):
        if y:
            result.append("\n")
        for top, bottom in zip(grid[y], grid[y + 1], strict=True):
            if top == bottom == " ":
                result.append(" ")
            elif top == " ":
                result.append("▄", COLORS[bottom])
            elif bottom == " ":
                result.append("▀", COLORS[top])
            else:
                result.append("▀", f"{COLORS[top]} on {COLORS[bottom]}")
    return result


def play(out: Console, once: bool) -> None:
    if not out.is_terminal or out.is_dumb_terminal:
        out.print("Mochi is peeking out of the Mac mini. (='.'=)")
        return
    frames = {}
    try:
        with Live(console=out, auto_refresh=False, transient=True) as live:
            for step in range(FRAMES) if once else count():
                compact = out.width < WIDTH or out.height <= HEIGHT
                if (
                    out.width < WIDTH - len(SKIP_X)
                    or out.height <= HEIGHT - len(SKIP_Y) // 2
                    or not out.color_system
                    or out.no_color
                ):
                    face = "(=^.^=)" if step % FRAMES in (7, 8) else "(='.'=)"
                    art = Text(f"{face}  Mochi"[: out.width])
                else:
                    index = (step % FRAMES, compact)
                    if index not in frames:
                        frames[index] = frame(*index)
                    art = frames[index]
                live.update(art, refresh=True)
                time.sleep(1 / FPS)
    except KeyboardInterrupt:
        return
