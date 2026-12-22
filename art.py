"""Draws each manager's banner. The board uses the drawings; emails use the picture copies in assets/managers.

After changing a drawing, run this file to make the picture copies again: .venv\\Scripts\\python.exe art.py
"""
import math
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

W, H = 960, 300
FOLDER = Path(__file__).resolve().parent / "assets" / "managers"



def rect(x, y, w, h, fill, r=0, more=""):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"' + (f' rx="{r}"' if r else "") + f' {more}/>'


def oval(x, y, rx, ry, fill, more=""):
    return f'<ellipse cx="{x}" cy="{y}" rx="{rx}" ry="{ry}" fill="{fill}" {more}/>'


def dot(x, y, r, fill, more=""):
    return oval(x, y, r, r, fill, more)


def path(d, fill="none", stroke="", width=0, more=""):
    line = f' stroke="{stroke}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"' if stroke else ""
    return f'<path d="{d}" fill="{fill}"{line} {more}/>'


def at(x, y, inner, scale=1, turn=0):
    return f'<g transform="translate({x} {y}) rotate({turn}) scale({scale})">{inner}</g>'


def sky(*stops, name="sky"):
    marks = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return f'<linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">{marks}</linearGradient>'


def words(x, y, text, size, fill, font="Tahoma,Verdana,sans-serif", more=""):
    return f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" fill="{fill}" {more}>{text}</text>'


def heart(fill, more=""):
    """About 40 wide, centred."""
    return path("M0 18C-30 -2 -20 -22 -8 -20C-3 -19 0 -15 0 -11C0 -15 3 -19 8 -20C20 -22 30 -2 0 18Z", fill, more=more)


def sparkle(fill):
    return path("M0 -14Q2 -2 14 0Q2 2 0 14Q-2 2 -14 0Q-2 -2 0 -14Z", fill)


def face(ink="#4a3550", blush="#ff9fb8"):
    return (dot(-14, 0, 4, ink) + dot(14, 0, 4, ink) + dot(-13, -1.5, 1.4, "#fff") + dot(15, -1.5, 1.4, "#fff")
            + path("M-5 4Q0 10 5 4", stroke=ink, width=2.6) + oval(-23, 7, 5, 3.4, blush) + oval(23, 7, 5, 3.4, blush))


def _pine(h, fill):
    return rect(-h * .03, -h * .12, h * .06, h * .14, "#3a2a1e") + "".join(
        path(f"M0 {-h * (1 - n * .2):.0f}L{h * (.13 + n * .055):.0f} {-h * (.62 - n * .18):.0f}H{-h * (.13 + n * .055):.0f}Z", fill) for n in range(4))


def _lab():
    fur, light, ink = "#16171b", "#2b2d34", "#08090b"
    return (path("M62 8Q104 6 110 -30Q116 -36 120 -26Q118 26 60 28Z", fur)
            + path("M-40 -96C-66 -60 -78 -20 -72 22H72C78 -20 66 -60 40 -96Z", fur) + oval(-56, 8, 30, 26, fur) + oval(56, 8, 30, 26, fur)
            + oval(0, -50, 25, 38, light, 'opacity=".55"') + rect(-34, -40, 28, 66, fur, 13) + rect(6, -40, 28, 66, fur, 13)
            + path("M-34 -14V14M34 -14V14M0 -20V20", stroke=light, width=3) + oval(-20, 24, 21, 10, fur) + oval(20, 24, 21, 10, fur)
            + path("M-28 25V29M-20 26V31M-12 25V29M12 25V29M20 26V31M28 25V29", stroke=light, width=2.4)
            + path("M-42 -98Q0 -74 42 -98L34 -78Q14 -70 4 -42Q0 -38 -4 -42Q-14 -70 -34 -78Z", "#5e1a2c") + path("M-30 -84Q0 -70 30 -84", stroke="#f3d9b0", width=2.5, more='stroke-dasharray="5 6"')
            + path("M-44 -164C-44 -196 44 -196 44 -164C50 -134 36 -100 0 -98C-36 -100 -50 -134 -44 -164Z", fur)
            + path("M-38 -180C-62 -184 -72 -158 -66 -124C-60 -108 -46 -114 -42 -134C-40 -150 -32 -164 -26 -176Z", ink) + path("M38 -180C62 -184 72 -158 66 -124C60 -108 46 -114 42 -134C40 -150 32 -164 26 -176Z", ink)
            + path("M-9 -100Q-11 -80 0 -79Q11 -80 9 -100Z", "#ef8796", "#b9505f", 2) + path("M-14 -40Q0 -20 14 -40Q8 -10 0 -6Q-8 -10 -14 -40Z", "#f3ede2") + oval(0, -120, 27, 21, "#8a5a32", 'opacity=".75"')
            + path("M0 -124V-112M0 -112Q-10 -100 -20 -108M0 -112Q10 -100 20 -108", stroke=ink, width=3) + oval(0, -130, 11, 8, ink) + oval(-3, -133, 3.4, 2, "#6b6f7a")
            + "".join(dot(x, -154, 7.6, "#7a4a22") + dot(x, -154, 4.6, "#120a05") + dot(x + 2, -156.5, 2, "#fff") + oval(x, -168, 6, 3.4, "#9a6a3a") for x in (-18, 18)))


def money():
    gold, deep = "#f2c14e", "#9a6a12"
    out = rect(0, 0, W, H, "url(#sky)") + rect(0, 0, W, H, "url(#glow)")
    for n in range(28):
        a = math.pi * 2 * n / 28
        out += path(f"M{480 + 128 * math.cos(a):.0f} {138 + 128 * math.sin(a):.0f}L{480 + (166 if n % 2 else 152) * math.cos(a):.0f} {138 + (166 if n % 2 else 152) * math.sin(a):.0f}", stroke=gold, width=4)
    out += dot(480, 138, 118, "none", f'stroke="{gold}" stroke-width="4"') + dot(480, 138, 108, "none", f'stroke="{gold}" stroke-width="2" stroke-dasharray="2 9" stroke-linecap="round"')
    # the pot of plenty on a lotus
    coin = dot(0, 0, 13, gold, f'stroke="{deep}" stroke-width="2.5"') + dot(0, 0, 8, "none", f'stroke="{deep}" stroke-width="1.6"') + path("M0 -4V4M-3 0H3", stroke=deep, width=2)
    out += "".join(at(x, y, coin) for x, y in ((446, 92), (470, 84), (494, 84), (516, 92), (458, 74), (482, 64), (505, 74)))
    out += at(480, 150, path("M-34 -54H34L28 -42Q66 -24 60 10Q52 46 0 48Q-52 46 -60 10Q-66 -24 -28 -42Z", "#c98a1b", gold, 4) + path("M-60 -2Q0 18 60 -2M-58 14Q0 34 58 14", stroke=gold, width=3) + "".join(dot(-40 + n * 16, 15 - abs(n - 2.5) * 1.6, 3, "#c8372d") for n in range(6)) + rect(-40, -62, 80, 10, gold, 5))
    petal = lambda w, h, c: path(f"M0 0C{-w} {-h * .35:.0f} {-w * .7:.0f} {-h * .8:.0f} 0 {-h}C{w * .7:.0f} {-h * .8:.0f} {w} {-h * .35:.0f} 0 0Z", c, "#a82a5c", 2)
    for turns, w, h, c in (((-80, -58, 58, 80), 26, 104, "#f48fb1"), ((-68, -38, 38, 68), 26, 88, "#f8aac4"), ((-50, -20, 20, 50), 24, 66, "#fcc7d8"), ((0,), 24, 56, "#ffe0ea")):
        out += "".join(at(480, 246, petal(w, h, c), 1, t) for t in turns)
    out += path("M330 250Q480 284 630 250Q560 276 480 274T330 250Z", "#2f8f5b")
    # elephants, for luck and plenty
    skin, line = "#e9dcc0", "#8a744c"
    elephant = (path("M-78 -60Q-92 -40 -88 -10", stroke=line, width=4) + rect(-70, -36, 24, 62, skin, 8, f'stroke="{line}" stroke-width="2.5"') + rect(0, -36, 24, 62, skin, 8, f'stroke="{line}" stroke-width="2.5"')
                + path("M-80 -44C-84 -98 -20 -104 10 -92Q36 -84 34 -44Q30 -18 -20 -18T-80 -44Z", skin, line, 2.5) + path("M48 -86Q96 -70 84 -112Q78 -134 94 -140", stroke=line, width=21) + path("M48 -86Q96 -70 84 -112Q78 -134 94 -140", stroke=skin, width=16)
                + dot(38, -92, 32, skin, f'stroke="{line}" stroke-width="2.5"') + dot(48, -84, 16, skin) + path("M20 -116Q-18 -120 -12 -84Q-6 -56 18 -70Q30 -90 20 -116Z", "#f3e9d3", line, 2.5) + path("M50 -70Q66 -60 74 -68", stroke="#fff", width=6)
                + dot(50, -98, 3.4, "#3b2c14") + path("M28 -123Q44 -126 58 -116L50 -104Q42 -112 30 -110Z", "#c8372d", gold, 2.5) + path("M-60 -96Q-26 -106 4 -94L0 -46Q-28 -38 -58 -48Z", "#c8372d", gold, 4) + dot(-28, -72, 9, gold)
                + "".join(dot(-54 + n * 13, -42 + abs(2 - n), 3, gold) for n in range(5)) + rect(-70, 14, 24, 6, gold) + rect(0, 14, 24, 6, gold))
    out += at(196, 232, elephant, 1.18) + f'<g transform="translate(764 232) scale(-1.18 1.18)">{elephant}</g>'
    for x, y, s in ((60, 60, 1), (120, 110, .8), (330, 46, .9), (366, 96, .7), (626, 44, .9), (598, 98, .7), (846, 104, .8), (904, 58, 1), (40, 150, .7), (924, 150, .7)):
        out += at(x, y, coin, s)
    lamp = path("M-24 0Q0 30 24 0Z", "#c98a1b", gold, 2.5) + path("M0 -4C-11 -14 -2 -24 0 -34C5 -24 11 -14 0 -4Z", "#ffb627") + path("M0 -5C-5 -11 -1 -16 0 -21C3 -16 5 -11 0 -5Z", "#fff6cf")
    out += "".join(at(x, 272, lamp, .9) for x in (40, 320, 640, 920)) + "".join(dot(12 + n * 24, 294, 4, gold) for n in range(40))
    return out, sky((0, "#0b3d2b"), (1, "#14633f")) + '<radialGradient id="glow" cx=".5" cy=".46" r=".45"><stop offset="0" stop-color="#ffe59a" stop-opacity=".75"/><stop offset="1" stop-color="#ffe59a" stop-opacity="0"/></radialGradient>'


PERSON = """........HHHH
......HHHHHH
.....HHHHHHH
.....HHHHHHH
....HHHHHSSS
....HHHSSSSG
....HHSSSSSS
....HHSEEESS
....HHSSSSSS
....HHBBSSSM
....HHHSSSSS
....HHHHDSSS
....HHHTTDDD
....HTTTTTTT
....TTTTTTTT
...TTUTTTTTT
...TTUTTTTTG
..TTT.UTTTTT
..SS..UTTTTT
.SSS.PPUTTTT
SSSPPPPPPPPP
PPPPPPQQPPPP
.PPPPPPQQQSS
..PPPPPPSSSS""".split("\n")


# --- shared pieces of the woodland world ---
MOSS, FOREST, OLIVE, WINE, PLUM, MIDNIGHT, CHAR = "#3f5a36", "#1f3527", "#6b6b3a", "#5e1a2c", "#4a2140", "#141a2e", "#26262b"
WOOD, DARKWOOD, PARCH, IVORY, GOLD, SILVER = "#5a3b26", "#3a2618", "#efe6d2", "#faf5ea", "#b08d4a", "#a9adb0"
EMBER = "#e8a23c"


BLUR = '<filter id="glow-blur" x="-1" y="-1" width="3" height="3"><feGaussianBlur stdDeviation="4"/></filter>'


def halo(x, y, r, color, strength=1.0):
    """Soft light: a blurred disc, scaled so the blur grows with it."""
    return at(x, y, dot(0, 0, 7, color, f'filter="url(#glow-blur)" opacity="{min(1, .32 * strength):.2f}"'), r / 12)


def flame(x, y, s=1):
    return at(x, y, path("M0 0C-7 -6 -5 -16 0 -26C5 -16 7 -6 0 0Z", EMBER) + path("M0 -2C-3 -6 -2 -11 0 -16C2 -11 3 -6 0 -2Z", "#fff2c4"), s)


def candle(x, y, h=40, wax=IVORY):
    return halo(x, y - h - 10, 46, "#ffd98a", 1.3) + rect(x - 7, y - h, 14, h, wax, 3) + path(f"M{x - 7} {y - h + 6}q4 6 0 12", stroke="#e2d6bd", width=2) + flame(x, y - h - 1)


def fireflies(rng, n, x0, y0, x1, y1):
    out = ""
    for _ in range(n):
        x, y = rng.randint(x0, x1), rng.randint(y0, y1)
        out += halo(x, y, 14, "#e9f59a", 1.4) + dot(x, y, 2.4, "#f6ffc4")
    return out


def moon(x, y, r):
    return halo(x, y, r * 2.6, "#f3ecd2", 1.2) + dot(x, y, r, "#f3ecd2") + dot(x - r * .3, y - r * .2, r * .18, "#ddd3b4") + dot(x + r * .32, y + r * .28, r * .12, "#ddd3b4")


def leafy(x, base, h, rng, leaf=MOSS, trunk=DARKWOOD):
    """A broad-leaved tree."""
    out = path(f"M{x - h * .05} {base}Q{x - h * .02} {base - h * .45} {x - h * .09} {base - h * .62}L{x + h * .09} {base - h * .62}Q{x + h * .02} {base - h * .45} {x + h * .05} {base}Z", trunk)
    for _ in range(9):
        out += oval(x + rng.uniform(-.28, .28) * h, base - h * rng.uniform(.6, .95), h * rng.uniform(.14, .22), h * rng.uniform(.11, .17), leaf)
    return out


def books(x0, x1, base, rng, tall=(44, 62)):
    """A shelf of books, standing and leaning, in her colours."""
    out, x = "", x0
    shades = (WINE, FOREST, OLIVE, PLUM, "#2d3a5a", "#7a4a2a", "#4d2a1e", "#3c4a3a", "#6b2a3a")
    while x < x1 - 10:
        w, h = rng.randint(9, 17), rng.randint(*tall)
        c = rng.choice(shades)
        out += rect(x, base - h, w, h, c, 1.5) + rect(x, base - h + 6, w, 2.5, GOLD, more='opacity=".7"') + rect(x, base - 10, w, 2, GOLD, more='opacity=".5"')
        x += w + rng.choice((0, 1, 1, 2))
    return out


def butterfly(c="#e8892e"):
    wing = path("M0 0C-10 -14 -22 -14 -20 -4C-19 4 -8 4 0 0Z", c, "#1a1210", 1.4) + path("M0 0C-8 6 -16 12 -12 16C-6 18 -2 8 0 0Z", c, "#1a1210", 1.4)
    return (wing + f'<g transform="scale(-1 1)">{wing}</g>' + rect(-1.4, -6, 2.8, 14, "#1a1210", 1.4)
            + "".join(dot(x, y, 1.1, "#fff") for x, y in ((-17, -6), (-15, -10), (17, -6), (15, -10), (-11, 14), (11, 14))))


def person(hair="#2a1a14", skin="#b9805a", top=OLIVE, legs=CHAR):
    """A woman with short hair, seen from the side, about 110 tall, standing at 0."""
    return (path("M-8 -46L-12 0M8 -46L14 0", stroke=legs, width=11) + path("M-13 -52Q0 -98 13 -52Z", top) + path("M-16 -94Q0 -100 16 -94L13 -52H-13Z", top)
            + path("M10 -88Q24 -70 20 -52", stroke=top, width=8) + dot(0, -108, 12, skin) + path("M-13 -108Q-14 -126 2 -124Q16 -124 14 -110Q8 -118 -2 -114Q-8 -110 -13 -100Z", hair))


# --- the banners ---

def main():
    """A candlelit library window onto the forest. The main manager, the overview and the night email."""
    rng = random.Random(11)
    out = rect(0, 0, W, H, "#2a1d14") + "".join(rect(x, 0, 3, H, "#1f150e") for x in range(0, W, 64))
    out += path("M330 300V120Q330 30 480 30Q630 30 630 120V300Z", "url(#sky)")
    out += moon(565, 92, 22) + "".join(at(x, 300, _pine(h, "#0f1d14")) for x, h in ((350, 170), (395, 120), (440, 150), (515, 110), (560, 160), (610, 130)))
    out += fireflies(rng, 10, 350, 160, 610, 270)
    out += path("M330 300V120Q330 30 480 30Q630 30 630 120V300", stroke="#6b4a2e", width=16) + path("M480 34V258M334 150H626", stroke="#6b4a2e", width=7)
    for side in ((0, 300), (660, 960)):
        for y in (95, 175, 255):
            out += books(side[0] + 12, side[1] - 12, y, rng) + rect(side[0], y, side[1] - side[0], 9, "#4a3020")
    out += rect(316, 258, 328, 16, "#4a3020") + candle(372, 258, 44) + candle(398, 258, 28, PARCH)
    out += rect(540, 244, 70, 14, WINE, 2) + rect(546, 230, 62, 14, FOREST, 2) + rect(552, 218, 50, 12, PLUM, 2)
    out += rect(0, 274, W, 26, "#1f150e")
    return out, sky((0, "#0d1226"), (.6, "#1f2c4a"), (1, "#2f3f4f"))


def work():
    rng = random.Random(3)
    out = rect(0, 0, W, H, FOREST) + rect(0, 168, W, 70, "#18291e") + "".join(rect(x, 172, 2, 62, "#13221a") for x in range(30, W, 90))
    out += rect(690, 26, 200, 130, "#0d1226") + moon(840, 66, 14) + "".join(path(f"M{rng.randint(700, 880)} {rng.randint(30, 140)}l-5 14", stroke="#7d8aa8", width=1.6, more='opacity=".6"') for _ in range(30))
    out += rect(690, 26, 200, 130, "none", more=f'stroke="{WOOD}" stroke-width="10"') + path("M790 26V156M690 90H890", stroke=WOOD, width=6)
    out += rect(0, 226, W, 16, "#6b4428") + rect(0, 242, W, 58, DARKWOOD)
    out += halo(250, 200, 150, "#ffd98a", 1.6) + path("M206 92L150 226H330L276 92Z", "#ffe6a8", more='opacity=".16"')
    out += oval(240, 224, 36, 8, "#8a6a32") + path("M240 222L262 140L226 96", stroke="#a5813e", width=6) + path("M196 100Q226 58 262 92Z", "#2f4a33") + path("M200 98L258 94", stroke=GOLD, width=3)
    out += path("M370 226L390 120H590L610 226Z", "#2a2a30") + rect(396, 126, 188, 92, "#0e1420", 3) + rect(352, 224, 276, 8, "#3a3a42", 3)
    shades = (GOLD, "#9db193", "#d98a8a", "#a9adb0", "#c9a2d6")
    for n in range(9):
        x = 408 + rng.choice((0, 0, 14, 28))
        out += rect(x, 136 + n * 9, rng.randint(40, 140), 4, rng.choice(shades), 2, 'opacity=".9"')
    out += halo(490, 172, 90, "#9db1ff", .5)
    out += rect(660, 196, 120, 14, WINE, 2) + rect(668, 182, 108, 14, OLIVE, 2) + rect(664, 170, 96, 12, PLUM, 2)
    out += rect(800, 186, 34, 40, IVORY, 5) + path("M834 196q14 0 14 12t-14 12", stroke=IVORY, width=5) + "".join(path(f"M{x} 176q-6 -10 0 -20t0 -20", stroke="#e9e0d2", width=2.2, more='opacity=".5"') for x in (810, 822))
    out += rect(110, 210, 70, 14, PARCH, 2, 'transform="rotate(-6 145 217)"') + path("M120 214l50 -4", stroke="#7a6a4a", width=1.4)
    return out, ""


def health():
    rng = random.Random(9)
    out = rect(0, 0, W, H, "url(#sky)") + halo(700, 196, 160, "#ffe2a6", 1.8) + dot(700, 196, 44, "#ffe9b8")
    out += path("M0 196L130 110L240 170L380 70L520 176L640 120L780 190L880 104L960 150V300H0Z", "#5a4660")
    out += path("M380 70L416 104L392 100L378 112L362 98L344 98ZM880 104L908 124L888 122L874 132L860 120Z", "#f1dfe0")
    out += path("M0 236L170 156L300 214L460 150L620 226L780 170L960 232V300H0Z", MOSS)
    for x in range(-20, W + 20, 38):
        out += at(x + rng.randint(-8, 8), 262 + rng.randint(-6, 6), _pine(rng.randint(70, 120), FOREST))
    out += path("M440 300Q500 266 470 246Q456 228 520 214Q580 202 560 190", stroke="#c9a77a", width=22, more='opacity=".9"')
    out += path("M0 290C200 272 380 266 480 270C620 276 780 286 960 280V300H0Z", "#162a1c")
    out += at(546, 200, person(top=WINE, legs=CHAR), .62)
    out += at(546, 200, rect(-14, -62, 14, 24, "#4a3020", 4), .62)
    out += rect(160, 196, 10, 78, WOOD) + rect(118, 192, 98, 30, "#7a5232", 4) + words(167, 213, "TRAIL", 15, PARCH, "Georgia,serif", 'text-anchor="middle" font-weight="bold" letter-spacing="2"')
    out += at(236, 266, path("M-16 0Q-20 -20 -8 -24H8Q20 -20 16 0Z", "#22252b") + path("M-9 -24Q-9 -40 0 -40Q9 -40 9 -24", stroke="#22252b", width=6))
    out += at(86, 270, path("M-26 0Q-30 -26 0 -26Q30 -26 26 0Q0 14 -26 0", stroke=WINE, width=3) + rect(-34, -4, 10, 18, "#c9a77a", 3) + rect(24, -4, 10, 18, "#c9a77a", 3))
    out += "".join(path(f"M{x} {y}q7 -9 14 0q7 -9 14 0", stroke="#3b2a3a", width=2.6) for x, y in ((150, 60), (196, 44), (236, 70)))
    return out, sky((0, "#3b2140"), (.5, "#a65a5a"), (.8, "#e3a46a"), (1, "#f3d29a"))


def housekeeping():
    rng = random.Random(4)
    out = rect(0, 0, W, H, "#e9dcc2") + rect(0, 0, W, 26, DARKWOOD) + "".join(rect(x, 0, 18, H, "#6b4a2e") for x in (300, 640))
    out += dot(150, 190, 104, "#6b4a2e") + dot(150, 190, 94, MOSS) + "".join(path(f"M{x} 100V284", stroke="#334a2c", width=3) for x in range(66, 240, 22))
    out += rect(46, 190, 208, 110, MOSS) + "".join(rect(x, 190, 3, 110, "#334a2c") for x in range(66, 240, 22)) + dot(150, 190, 12, GOLD) + dot(150, 190, 6, "#8a6a32")
    for n, x in enumerate(range(40, 280, 34)):
        out += path(f"M{x} 26v{22 + n % 3 * 8}", stroke="#7a5a3a", width=1.6) + oval(x, 54 + n % 3 * 8, 9, 15, rng.choice(("#6b7a3a", "#8a9a5a", "#a08a4a")))
    out += path("M380 300V130Q380 84 480 84Q580 84 580 130V300Z", "#8a7a6a") + "".join(rect(x, y, 30, 16, "#7a6a5a", 3) for x in range(384, 576, 34) for y in range(90, 300, 20))
    out += path("M410 300V150Q410 118 480 118Q550 118 550 150V300Z", "#1a120c")
    out += halo(480, 250, 110, "#ffb85a", 2) + path("M440 290Q446 240 470 220Q462 250 482 258Q478 226 500 206Q500 244 520 290Z", EMBER) + path("M458 290Q470 256 486 244Q484 268 500 290Z", "#ffe08a")
    out += rect(444, 286, 72, 10, "#3a2618", 3) + rect(360, 72, 240, 14, "#4a3020", 2) + candle(392, 72, 30) + candle(568, 72, 38, PARCH) + rect(470, 44, 22, 28, "#6b6b3a", 4)
    out += rect(700, 170, 170, 110, WINE, 22) + rect(690, 120, 40, 150, WINE, 18) + rect(840, 120, 40, 150, WINE, 18) + rect(714, 100, 142, 90, "#6e2234", 24)
    out += path("M730 120L836 120L850 250L720 250Z", PARCH) + "".join(path(f"M{720 + 4 * k} {140 + 18 * k}" + "".join(f"l{13} 10l{13} -10" for _ in range(4)), stroke=OLIVE, width=3) for k in range(5))
    out += oval(480, 296, 300, 10, "#7a3a2a", 'opacity=".55"')
    return out, ""


def kitchen():
    rng = random.Random(2)
    out = rect(0, 0, W, H, PARCH) + rect(0, 0, W, 22, DARKWOOD)
    for n, x in enumerate(range(60, 340, 40)):
        out += path(f"M{x} 22v{18 + n % 2 * 10}", stroke="#6b4a2e", width=1.6) + path(f"M{x} {40 + n % 2 * 10}l-10 34h20Z", rng.choice(("#6b7a3a", "#8a9a5a", "#5a6a2e")))
    out += rect(600, 40, 250, 150, "#cfe0c2") + path("M600 150Q680 110 760 140T850 120V190H600Z", "#8aa66a") + path("M600 172Q700 150 850 170V190H600Z", MOSS)
    out += rect(600, 40, 250, 150, "none", more=f'stroke="{WOOD}" stroke-width="10"') + path("M725 40V190M600 115H850", stroke=WOOD, width=6) + rect(590, 188, 270, 10, "#6b4428")
    out += rect(380, 92, 180, 10, "#6b4428")
    for x, h, c in ((392, 40, "#d9c49a"), (430, 52, "#b55a3a"), (470, 34, "#e8d8a8"), (506, 46, "#8a9a5a")):
        out += rect(x, 92 - h, 30, h, c, 5, 'opacity=".9"') + rect(x - 2, 92 - h - 6, 34, 8, "#7a5a3a", 2)
    out += rect(0, 216, W, 14, "#7a5232") + rect(0, 230, W, 70, "#efe6d2")
    out += "".join(rect(x, y, 30, 18, "#9db193" if (x // 30 + y // 18) % 2 else IVORY) for x in range(0, W, 30) for y in (230, 248, 266, 284))
    out += rect(60, 150, 170, 66, "#22252b", 6) + dot(110, 150, 16, "#33363d") + dot(180, 150, 16, "#33363d")
    out += at(146, 146, path("M-34 0Q-40 -44 0 -48Q40 -44 34 0Z", "#b0663a") + oval(0, -50, 12, 5, "#8a4a2a") + path("M34 -20Q54 -30 52 -52", stroke="#b0663a", width=6) + path("M-26 -40Q0 -72 26 -40", stroke="#8a4a2a", width=4)
                + halo(-8, -24, 20, "#fff", 1))
    out += "".join(path(f"M{x} 92q-6 -10 0 -18t0 -18", stroke="#d8cdb8", width=2.2) for x in (190, 202))
    out += oval(430, 212, 90, 10, "#8a5a32") + path("M366 208Q370 160 430 158Q490 160 494 208Z", "#c88a4a") + "".join(path(f"M{x} 172q10 8 20 0", stroke="#a8682e", width=3) for x in (390, 420, 450))
    out += oval(640, 208, 48, 14, "#e9e0d2", 'stroke="#b0a080" stroke-width="2"') + "".join(dot(x, y, 12, c) for x, y, c in ((622, 196, "#a8322e"), (648, 192, "#c8462e"), (664, 200, "#7a8a2e")))
    return out, ""


def pets():
    rng, out = random.Random(7), rect(0, 0, W, H, "url(#sky)")
    out += moon(760, 70, 20) + path("M0 170L140 104L270 160L420 92L580 168L740 110L960 172V300H0Z", "#2f4a3a")
    for color, base, size, step in (("#24402e", 222, 120, 34), (FOREST, 254, 160, 46)):
        x = -10
        while x < W + 20:
            out += at(x, base + rng.randint(-8, 8), _pine(size + rng.randint(-26, 26), color))
            x += step + rng.randint(-8, 14)
    out += path("M0 254Q240 226 480 248T960 240V300H0Z", MOSS) + path("M380 300Q470 268 452 250Q520 250 520 262Q560 280 640 300Z", "#8a7a52")
    for x, h in ((36, 260), (128, 216), (842, 226), (930, 266)):
        out += at(x, 286, _pine(h, "#13241a"))
    out += at(306, 262, _lab(), 1.12) + path("M0 284Q200 268 420 286T960 280V300H0Z", "#33482a")
    out += at(600, 272, dot(0, 0, 14, "#c9dc4a") + path("M-12 -6Q0 2 12 -6M-12 6Q0 -2 12 6", stroke="#fff", width=2.2))
    for x, s in ((676, 1), (700, .7), (230, .8)):
        out += at(x, 276, rect(-5, -16, 10, 18, PARCH, 4) + path("M-18 -14Q0 -42 18 -14Z", WINE) + dot(-6, -22, 3, PARCH) + dot(6, -20, 2.4, PARCH), s)
    out += fireflies(rng, 16, 40, 60, 920, 250)
    return out, sky((0, "#141a2e"), (.55, "#2a3a3a"), (1, "#5a6a4a"))


def relationships():
    rng = random.Random(14)
    out = rect(0, 0, W, H, "url(#sky)") + moon(150, 70, 26)
    out += path("M60 40Q480 120 900 40", stroke="#3a2a2a", width=2) + "".join(halo(60 + 840 * t, 40 + 80 * (1 - (2 * t - 1) ** 2), 14, "#ffd98a", 1.4) + dot(60 + 840 * t, 40 + 80 * (1 - (2 * t - 1) ** 2) + 4, 4, "#ffe3a0") for t in [n / 14 for n in range(15)])
    for x in range(-20, W + 40, 70):
        out += leafy(x, 230, rng.randint(110, 160), rng, "#1e1420", "#140d16")
    out += rect(0, 228, W, 72, "#1a1014")
    out += path("M300 300L310 214M420 300L410 214", stroke="#3a2a2a", width=5) + path("M540 300L550 214M660 300L650 214", stroke="#3a2a2a", width=5)
    out += oval(480, 212, 170, 26, IVORY) + path("M310 212Q300 262 330 290H630Q660 262 650 212Z", PARCH) + path("M330 290Q480 270 630 290", stroke="#d8cdb8", width=2)
    out += candle(410, 210, 46) + candle(552, 210, 56)
    glass = path("M-12 -40Q-14 -18 0 -14Q14 -18 12 -40Z", "#e9d8e0", "#c8b8c0", 1.4) + path("M-11 -30Q0 -26 11 -30Q10 -18 0 -16Q-10 -18 -11 -30Z", WINE) + path("M0 -14V0M-10 0H10", stroke="#c8b8c0", width=2)
    out += at(450, 214, glass) + at(512, 214, glass)
    out += rect(470, 170, 20, 34, "#8aa6b0", 6, 'opacity=".8"')
    for _ in range(14):
        x, y = 480 + rng.randint(-34, 34), 150 + rng.randint(-26, 10)
        out += path(f"M480 176L{x} {y}", stroke="#4a6a3a", width=1.6) + dot(x, y, rng.uniform(4, 7), rng.choice((PLUM, IVORY, GOLD, "#d98aa0", "#c9a2d6")))
    out += fireflies(rng, 8, 80, 140, 900, 240)
    return out, sky((0, "#0d1226"), (.6, "#2a1530"), (1, "#3a1424"))


def marriage():
    rng = random.Random(33)
    out = rect(0, 0, W, H, "url(#sky)") + moon(800, 64, 22) + "".join(dot(rng.randint(0, W), rng.randint(0, 120), rng.uniform(.8, 1.6), "#f3ecd2", 'opacity=".7"') for _ in range(36))
    out += path("M0 190Q160 150 330 178T660 166T960 176V300H0Z", "#2a1530") + path("M0 214Q240 192 480 210T960 204V300H0Z", "#1e1020")
    out += rect(0, 236, W, 64, DARKWOOD) + rect(0, 236, W, 5, WOOD)
    # an open book, with two gold rings resting on it
    out += path("M330 262Q400 242 478 254V276Q400 266 330 284Z", PARCH, "#c8b89a", 1.2) + path("M630 262Q560 242 482 254V276Q560 266 630 284Z", IVORY, "#c8b89a", 1.2)
    out += "".join(path(f"M{350 + 18 * n} {266 - 3 * n}Q{400 + 10 * n} {254 - n} 466 {258 + n * .2}", stroke="#d8cdb8", width=1.2) for n in range(4))
    out += halo(480, 210, 60, "#ffd98a", 1)
    ring = lambda x: path(f"M{x - 26} 229a26 26 0 1 0 52 0a26 26 0 1 0 -52 0", stroke=GOLD, width=7) + path(f"M{x - 22} 219a24 24 0 0 1 16 -13", stroke="#f3dc9a", width=2.4)
    out += ring(462) + ring(498) + path("M472 205a26 26 0 0 1 16 2", stroke=GOLD, width=7) + at(522, 192, sparkle("#fff2c4"), .8)
    out += candle(270, 262, 62) + candle(700, 266, 40)
    # lavender in a small vase
    out += path("M790 268Q776 240 790 226H818Q832 240 818 268Z", PLUM) + rect(788, 222, 32, 6, "#6a3a5a", 3)
    for n in range(7):
        top = (776 + n * 9, 150 + rng.randint(0, 24))
        out += path(f"M804 224Q{top[0]} {top[1] + 40} {top[0]} {top[1]}", stroke="#5a7a4a", width=1.6)
        out += "".join(oval(top[0] + rng.uniform(-1.5, 1.5), top[1] + k * 6, 3, 4, rng.choice(("#9a7ac0", "#b79ad6", "#7a5aa0"))) for k in range(5))
    out += fireflies(rng, 10, 40, 60, 920, 200)
    return out, sky((0, "#120c24"), (.6, "#3a1834"), (1, "#5e1a2c"))


def growth():
    rng = random.Random(21)
    out = rect(0, 0, W, H, "url(#sky)") + moon(820, 66, 22) + "".join(dot(rng.randint(0, W), rng.randint(0, 130), rng.uniform(.8, 1.8), "#f3ecd2", 'opacity=".8"') for _ in range(50))
    out += path("M0 250Q300 226 600 246T960 236V300H0Z", "#1f3527")
    out += path("M330 270Q350 200 330 150Q310 100 280 70M430 270Q410 200 440 150Q470 100 520 80M350 270Q380 160 380 100Q382 60 400 30", stroke=DARKWOOD, width=46)
    out += path("M300 280Q340 250 360 270Q380 240 400 270Q420 250 460 280Z", DARKWOOD)
    for _ in range(26):
        out += oval(380 + rng.randint(-260, 260), rng.randint(10, 120), rng.randint(40, 80), rng.randint(26, 44), rng.choice(("#24402e", "#2f4a33", MOSS, "#1c3324")), 'opacity=".95"')
    out += path("M0 284Q240 266 480 280T960 274V300H0Z", "#2a3f26")
    hair, skin = "#2a1a14", "#b9805a"
    reader = (path("M-40 0Q-36 -20 -10 -22L30 -22Q40 -10 44 0Z", CHAR) + path("M-18 -22Q-24 -60 -4 -70Q14 -72 18 -50L20 -22Z", OLIVE)
              + path("M-8 -46L26 -34L40 -40", stroke=OLIVE, width=9) + path("M20 -46L52 -52L54 -30L22 -26Z", PARCH, "#c8b896", 1.4) + path("M37 -50V-28", stroke="#c8b896", width=1.4)
              + dot(0, -86, 15, skin) + path("M-16 -86Q-18 -108 2 -106Q18 -106 16 -90Q8 -100 -2 -96Q-10 -92 -16 -78Z", hair))
    out += at(470, 282, reader, 1.05)
    for a in range(-80, 81, 32):
        out += at(470 + 34 * math.sin(math.radians(a)), 182 - 22 * math.cos(math.radians(a)), butterfly(), .55, a / 3)
    for x, y, s, t in ((560, 150, .7, 20), (610, 110, .5, -10), (380, 130, .6, -25), (680, 180, .45, 15)):
        out += at(x, y, butterfly(), s, t)
    out += fireflies(rng, 12, 60, 150, 900, 270) + "".join(at(x, 284, rect(-3, -10, 6, 10, PARCH, 2) + path("M-11 -8Q0 -24 11 -8Z", "#c8703a"), s) for x, s in ((250, 1), (270, .7), (650, .9)))
    return out, sky((0, "#141a2e"), (.6, "#3a2a4a"), (1, "#6a4a5a"))


def errands():
    rng = random.Random(6)
    out = rect(0, 0, W, H, "#2a1d14") + rect(60, 20, 480, 250, "#4a3020", 6)
    for col in range(6):
        for row in range(4):
            x, y = 74 + col * 77, 34 + row * 58
            out += rect(x, y, 70, 50, "#6b4428", 3) + rect(x + 18, y + 10, 34, 14, PARCH, 2) + dot(x + 35, y + 36, 5, GOLD)
    out += rect(0, 268, W, 32, "#3a2618") + rect(560, 256, 400, 14, "#6b4428")
    for x, h, c in ((590, 70, "#8a5a1e"), (632, 96, "#3f5a36"), (676, 60, "#6a2a3a"), (712, 84, "#8a5a1e")):
        out += rect(x, 256 - h, 30, h, c, 6, 'opacity=".85"') + rect(x + 8, 256 - h - 14, 14, 16, c, 2) + rect(x + 6, 256 - h - 20, 18, 7, "#c8a878", 2) + rect(x + 6, 256 - h * .6, 18, 16, PARCH, 1)
    for n in range(3):
        out += at(820 + n * 4, 238 - n * 10, rect(-50, -26, 100, 52, PARCH, 2, 'stroke="#c8b896" stroke-width="1.5"') + path("M-50 -26L0 6L50 -26", stroke="#c8b896", width=1.5) + dot(0, 6, 10, WINE) + dot(0, 6, 5, "#7a2a3a"), 1, -6 + n * 5)
    out += path("M760 256Q770 220 800 190", stroke="#d8cdb8", width=3) + path("M800 190Q784 160 800 130Q812 168 800 190Z", PARCH) + oval(760, 254, 12, 6, "#1a1210")
    return out, ""


def outfit():
    out = rect(0, 0, W, H, "#e3d8c6") + rect(0, 210, W, 90, "#d3c6b0") + rect(0, 206, W, 6, WOOD)
    out += rect(110, 18, 460, 282, DARKWOOD, 8) + rect(130, 36, 420, 230, "#24170f", 4) + path("M140 62H540", stroke=SILVER, width=5)
    def hung(x, cloth):
        return path(f"M{x} 62v8q-12 6 -22 16h44q-10 -10 -22 -16", stroke=SILVER, width=2.4) + cloth
    out += hung(190, path("M166 86h48l8 120h-64Z", "#e9e4da") + path("M190 86v120", stroke="#cfc8bb", width=1.6) + path("M166 86l-16 60l12 4", "#e9e4da"))
    out += hung(270, path("M248 86h44l-4 110h-36Z", CHAR) + path("M270 86l-10 40l10 30l10 -30Z", "#e9e4da") + "".join(dot(270, y, 2.6, GOLD) for y in (150, 168, 186)))
    out += hung(350, path("M330 86h40l4 170h-20l-4 -120l-4 120h-20Z", OLIVE))
    out += hung(440, path("M410 86h60l10 110h-80Z", PARCH) + "".join(path(f"M{x} 92v100", stroke="#d8ccb0", width=4, more='stroke-dasharray="6 4"') for x in range(420, 470, 12)))
    out += hung(510, path("M490 86h40l6 160h-52Z", WINE))
    out += "".join(oval(x, 262, 26, 9, "#6b4428") + rect(x - 22, 252, 30, 10, "#6b4428", 4) for x in (200, 250))
    out += oval(720, 140, 70, 104, "#a9adb0") + oval(720, 140, 60, 94, "#cfd8dc") + path("M690 80Q700 150 680 210", stroke="#fff", width=6, more='opacity=".5"')
    out += rect(716, 244, 8, 50, WOOD) + rect(690, 288, 60, 8, WOOD, 3)
    out += rect(820, 200, 110, 10, WOOD) + path("M840 210V290M910 210V290", stroke=WOOD, width=6)
    out += path("M875 120V170M860 120H890", stroke=SILVER, width=3) + path("M860 122Q875 176 890 122", stroke=SILVER, width=1.6) + halo(875, 178, 26, "#dfe9ff", 1.4) + oval(875, 180, 9, 12, "#e4ecf4", f'stroke="{SILVER}" stroke-width="2.4"')
    out += "".join(dot(x, 194, 6, "none", f'stroke="{SILVER}" stroke-width="2.4"') for x in (846, 902))
    return out, ""


money_old = money


def money():
    body, defs = money_old()
    for old, new in (("#f2c14e", "#d4b36a"), ("#9a6a12", "#7a5a2a"), ("#c98a1b", "#a5813e"), ("#f48fb1", "#d99aa5"), ("#f8aac4", "#e6b3bb"), ("#fcc7d8", "#f0cdd2"),
                     ("#ffe0ea", "#f8e4e6"), ("#a82a5c", "#8a3a4e"), ("#c8372d", WINE), ("#0b3d2b", "#0f2a1d"), ("#14633f", "#1c4a33"), ("#2f8f5b", MOSS), ("#ffe59a", "#e9d39a")):
        body, defs = body.replace(old, new), defs.replace(old, new)
    return body, defs


BANNERS = {f.__name__: f for f in (main, work, health, housekeeping, kitchen, pets, relationships, marriage, money, growth, errands, outfit)}
ABOUT = {"main": "A candlelit library window looking out on a moonlit forest", "work": "A dark wooden desk with a laptop, a brass lamp and books, rain on the window",
         "health": "A woman hiking a mountain trail at dawn, with a kettlebell and jump rope by the trail sign",
         "housekeeping": "A cottage room with a round green door, a fire in the hearth and a knitted throw on an armchair",
         "kitchen": "A rustic kitchen with drying herbs, a copper kettle, fresh bread and a window onto green hills",
         "pets": "A black dog sitting on a mossy forest path at dusk among fireflies, with her ball",
         "relationships": "A moonlit table for two with candles, wine and wildflowers under string lights",
         "marriage": "Two gold wedding rings resting on an open book, by candlelight, with a sprig of lavender",
         "money": "A lotus with aged-gold coins between two elephants, on deep green",
         "growth": "A woman with short hair reading under an ancient tree, crowned with monarch butterflies",
         "errands": "An apothecary cabinet, glass bottles and wax-sealed letters",
         "outfit": "An open wardrobe with a white shirt, waistcoat, olive trousers, cable knit and loafers, a mirror and a moonstone pendant"}


def svg(key, air="calm"):
    """air: calm, golden (when things go well), rain (a slow spell) or night (the night email)."""
    body, defs = BANNERS[key]()
    rng = random.Random(5)
    if air == "rain":
        body += rect(0, 0, W, H, "#2d3a5a", more='opacity=".22"') + "".join(path(f"M{x} {y}l-4 22", stroke="#e6ecf5", width=1.8, more='opacity=".45"') for x, y in ((rng.randint(0, W), rng.randint(-10, H)) for _ in range(70)))
    elif air == "golden":
        body += rect(0, 0, W, H, "#ffcf7a", more='opacity=".12"') + "".join(at(rng.randint(20, W - 20), rng.randint(12, H - 30), sparkle(rng.choice(("#fff2c4", "#e9d39a"))), rng.uniform(.4, 1)) for _ in range(18))
    elif air == "night":
        body += rect(0, 0, W, H, "#0d1226", more='opacity=".45"') + fireflies(rng, 18, 20, 40, W - 20, H - 20)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><defs>{BLUR}{defs}</defs>{body}</svg>'


AIRS = ("calm", "golden", "rain")


def save_pictures():
    edge = next((p for p in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if p and Path(p).exists()), None)
    if not edge:
        sys.exit("Microsoft Edge is needed to make the pictures.")
    FOLDER.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for key in BANNERS:
            for air in AIRS + (("night",) if key == "main" else ()):
                page, out = Path(temp) / "page.html", FOLDER / f"{key}-{air}.png"
                page.write_text(f'<!DOCTYPE html><meta charset="utf-8"><body style="margin:0;overflow:hidden">{svg(key, air).replace("<svg ", "<svg style=display:block ", 1)}', "utf-8")
                subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={temp}\\profile", f"--window-size={W},{H}",
                                "--hide-scrollbars", f"--screenshot={out}", page.as_uri()], capture_output=True, timeout=60, check=True)
                for _ in range(50):  # Edge can finish writing a moment after it returns
                    if out.exists() and out.stat().st_mtime >= page.stat().st_mtime:
                        break
                    time.sleep(.2)
                print(out.name, out.stat().st_size // 1024, "KB")


# --- the app icon for a phone's home screen ---

def icon():
    """A gold moon over pines on midnight. Everything that matters sits in the middle 70%, so phones can crop it to any shape."""
    trees = "".join(f'<path d="M{x} {y}L{x - w} 412H{x + w}Z" fill="{c}"/>' for x, y, w, c in
                    ((150, 230, 62, "#1f3527"), (362, 210, 66, "#1f3527"), (256, 168, 84, "#3f5a36"), (205, 270, 50, "#2c4630"), (312, 262, 52, "#2c4630")))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">'
            '<defs><radialGradient id="sky" cx=".62" cy=".3" r=".9"><stop offset="0" stop-color="#2d3a5a"/><stop offset=".55" stop-color="#141a2e"/>'
            '<stop offset="1" stop-color="#0c1020"/></radialGradient></defs>'
            '<rect width="512" height="512" fill="url(#sky)"/>'
            '<circle cx="318" cy="150" r="58" fill="#b08d4a" opacity=".22"/><circle cx="318" cy="150" r="42" fill="#e3c57a"/>'
            + "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#efe6d2" opacity=".8"/>' for x, y, r in ((150, 130, 3), (200, 96, 2), (410, 230, 2.5), (110, 200, 2), (400, 110, 2)))
            + trees + '<path d="M0 404Q256 376 512 404V512H0Z" fill="#1f3527"/><path d="M60 420H452" stroke="#b08d4a" stroke-width="6" stroke-linecap="round"/></svg>')


def save_icons(folder):
    """Writes the icon at the sizes phones ask for."""
    edge = next((p for p in (shutil.which("msedge"), r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                             r"C:\Program Files\Microsoft\Edge\Application\msedge.exe") if p and Path(p).exists()), None)
    if not edge:
        sys.exit("Microsoft Edge is needed to make the icons.")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        for size in (512, 192, 180):
            page, out = Path(temp) / "icon.html", folder / f"icon-{size}.png"
            page.write_text(f'<!DOCTYPE html><body style="margin:0;overflow:hidden">{icon().replace("<svg ", f"<svg style=display:block;width:{size}px;height:{size}px ", 1)}', "utf-8")
            subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={temp}\\profile", f"--window-size={size},{size}",
                            "--hide-scrollbars", "--force-device-scale-factor=1", f"--screenshot={out}", page.as_uri()], capture_output=True, timeout=60, check=True)
            for _ in range(50):
                if out.exists() and out.stat().st_mtime >= page.stat().st_mtime:
                    break
                time.sleep(.2)
            print(out.name, out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    save_pictures()
    save_icons(Path(__file__).resolve().parent / "pwa")
