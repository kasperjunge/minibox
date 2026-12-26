"""A tiny, terminal-native Mochi. Two square pixels fit in each character cell."""

import math
import time
from itertools import count

from rich.console import Console
from rich.live import Live
from rich.text import Text

FRAMES = 16
FPS = 12

# Gold coat, cream blaze and cheeks, pink ears and paws.
MOCHI = (
    "        ####   ##",
    "       #oooo# #oo#",
    "       #opp#o#oooc#",
    "      ##opp#oooccro#",
    "    ##oo##ooooccooo#",
    "   #oooooooooocoo###",
    "  #oooooooooooooo#w##",
    "  #ooooooooooccoo###c#",
    " #ooooooooocccppcccccp",
    "##ooooooooccccppcccc#",
    "c#ooooooccccccccccc#",
    "##ooooccccccccc####",
    "  #rrrccccc####",
    "   ########",
)
COLORS = {
    "#": "#512c29",
    "o": "#ffae42",
    "r": "#ef802b",
    "c": "#fff0ce",
    "p": "#ff8691",
    "w": "#ffffff",
    "t": "#299b9f",
    "m": "#93f6dd",
    "s": "#b7bfce",
    "d": "#586079",
    "g": "#39e790",
}


def pixels(step: int) -> list[list[str]]:
    grid = [[" "] * 33 for _ in range(36)]

    def draw(x: int, y: int, row: str):
        for i, pixel in enumerate(row):
            if pixel != " ":
                grid[y][x + i] = pixel

    draw(4, 30, "wwwwwwwwwwwwwwwwwwwwwwwww")
    draw(3, 31, "sssssssssssssssssssssssssss")
    draw(3, 32, "sssdddssdddssssssssssssgsss")
    draw(4, 33, "ddddddddddddddddddddddddd")
    draw(7, 34, "ddddddddddddddddddd")

    # The bottom of the wheel travels left under the runner.
    for y in range(31):
        for x in range(33):
            radius = math.hypot(x - 16, y - 15)
            if 13.5 <= radius < 15.5:
                grid[y][x] = "t"
    for tick in range(8):
        angle = math.tau * (tick / 8 + step / FRAMES / 4)
        x = round(16 + 14.5 * math.cos(angle))
        y = round(15 + 14.5 * math.sin(angle))
        grid[y][x] = "m" if tick % 2 else "w"

    stride = step % 8
    lift = (stride // 2) % 2
    draw(7 - step % 4, 14 - lift, "mmm")
    draw(7 - step % 4, 16 - lift, "mm")
    for i, row in enumerate(MOCHI):
        draw(5, 11 - lift + i, row)
    # Opposite paws reach forward and push back in alternating half-strides.
    reach = (2, 1, 0, -1, -2, -1, 0, 1)[stride]
    for x, offset in ((10, reach), (18, -reach)):
        foot = x + offset
        floor = round(15 + math.sqrt(13**2 - (foot + 1 - 16) ** 2))
        y = floor - lift
        draw(x + offset // 2, 23 - lift, "#oo#")
        for leg in range(24 - lift, y):
            draw(foot, leg, "#oo#")
        draw(foot, y - 1, "#pp#")
        draw(foot, y, " ##")
    return grid


def frame(step: int) -> Text:
    grid = pixels(step)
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
        out.print("Mochi is running the wheel. (='.'=)")
        return
    frames = [frame(step) for step in range(FRAMES)]
    try:
        with Live(console=out, auto_refresh=False, transient=True) as live:
            for step in range(FRAMES) if once else count():
                if out.width < 33 or out.height < 19 or not out.color_system or out.no_color:
                    wheel = "|/-\\"[step % 4]
                    art = Text(f"{wheel} (='.'=)  Mochi"[: out.width])
                else:
                    art = frames[step % FRAMES]
                live.update(art, refresh=True)
                time.sleep(1 / FPS)
    except KeyboardInterrupt:
        return
