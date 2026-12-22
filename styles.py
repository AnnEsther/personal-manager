"""Each manager's look, shared by his emails and his board page. The pictures are in art.py.

ink, soft and accent are text colours on `panel`; title, body, meta and late are text colours on `card`.
A manager without a style here (one you add yourself) uses the plain mood designs in layout.py.
"""
import art
import me

PET = me.P['pet'].get('name') or 'Your pet'

BOOK = "'Palatino Linotype',Palatino,'Book Antiqua',Georgia,serif"
GARAMOND = "Garamond,'EB Garamond','Palatino Linotype',Georgia,serif"
DIDOT = "Didot,'Bodoni MT','Palatino Linotype',Garamond,Georgia,serif"

# How a mood shows in a themed email: the colour of its strip, and the light in the picture. A slow spell is soft
# rain on the window, never a storm: the words say how things are, the picture stays kind.
MOOD_STRIP = {"fresh": ("#3f5a36", "calm"), "proud": ("#7a5a2a", "golden"), "steady": ("#4a2140", "calm"),
              "stuck": ("#2d3a5a", "rain"), "reset": ("#2d3a5a", "rain"),
              "glowing": ("#7a5a2a", "night"), "gentle": ("#4a2140", "night"), "quiet": ("#2d3a5a", "night")}

# The shared finish: italic serif headings with a thin gold rule, soft parchment texture.
_BASE = """
h1{font-style:italic;font-weight:400;letter-spacing:.3px}
h2{font-family:var(--head);font-style:italic;font-weight:400;font-size:22px;letter-spacing:.3px;border-bottom:1px solid color-mix(in srgb,var(--accent) 55%,transparent);padding-bottom:5px}
h2::before{content:"\\2766  ";font-style:normal;font-size:16px;color:var(--accent)}
.bar{height:7px;border-radius:4px}
details.task,.box{box-shadow:0 1px 0 color-mix(in srgb,var(--edge) 60%,transparent)}
nav a,button{letter-spacing:.3px}"""
_PAPER = "body{background-image:radial-gradient(color-mix(in srgb,var(--edge) 22%,transparent) 1px,transparent 1.5px);background-size:22px 22px}"


def _dark(**colours):
    """A page set on a dark ground, with parchment cards."""
    return {"font": BOOK, "head": GARAMOND, "card": "#f5eedd", "body": "#2b2420", "meta": "#5e5246", "late": "#8e1f2f", "button_ink": "#ffffff", "radius": "6px"} | colours


def _light(**colours):
    """A page set on ivory, with white cards."""
    return {"font": BOOK, "head": GARAMOND, "panel": "#faf5ea", "ink": "#2b2420", "soft": "#5e5246", "card": "#ffffff", "body": "#2b2420", "meta": "#5e5246",
            "late": "#8e1f2f", "button_ink": "#ffffff", "radius": "6px"} | colours


STYLES = {
    "main": _dark(bg="#120d0a", panel="#1d1510", edge="#6b4a2e", ink="#efe6d2", soft="#cbbda4", accent="#d4b36a", title="#4a2140", button="#7a5a2a",
                  fresh="A clean page", proud="That was well done", steady="Good morning", stuck="Let's look at what's stuck", reset="A gentler start",
                  glowing="Well done today", gentle="Today counted", quiet="Thinking of you tonight",
                  css=_BASE + "\nmain{border-left:1px solid #3a2a1c;border-right:1px solid #3a2a1c}"),
    "work": _dark(bg="#0f1912", panel="#1f3527", edge="#7a8a5a", ink="#efe6d2", soft="#c8c6ae", accent="#d4b36a", title="#1f3527", button="#3f5a36",
                  fresh="The desk is clear", proud="Good work, delivered", steady="Steady at the desk", stuck="A few things are waiting", reset="One small piece today",
                  css=_BASE + "\nh1{font-family:var(--head)}\ndetails.task{border-left:5px solid #3f5a36}"),
    "health": _light(bg="#3b2140", edge="#a65a5a", accent="#7a2a3a", title="#5e1a2c", button="#5e1a2c", first="#7a2a3a", second="#3f5a36",
                     fresh="The trail starts here", proud="Stronger than last week", steady="Keeping your pace", stuck="The trail is still there", reset="A short walk counts",
                     css=_BASE + "\n" + _PAPER + "\ndetails.task{border-left:5px solid #a65a5a}"),
    "housekeeping": _light(bg="#5a3b26", edge="#8a7a5a", accent="#3f5a36", title="#3f5a36", button="#3f5a36",
                           fresh="Kettle on, door open", proud="The cottage glows", steady="A tidy hearth", stuck="A few corners are waiting", reset="One room is enough",
                           css=_BASE + "\n" + _PAPER + "\ndetails.task{border-style:dashed}"),
    "kitchen": _light(bg="#3f5a36", panel="#f7f0e1", edge="#9db193", accent="#7a3a1e", title="#5e1a2c", button="#5e1a2c",
                      fresh="Bread, herbs and a plan", proud="A table worth gathering at", steady="Something good simmering", stuck="The pantry has questions", reset="One simple meal",
                      css=_BASE + "\nbody{background-image:linear-gradient(90deg,rgba(250,245,234,.08) 50%,transparent 50%),linear-gradient(rgba(250,245,234,.08) 50%,transparent 50%);background-size:36px 36px}"),
    "pets": _dark(bg="#0b140e", panel="#18271d", edge="#5a7a4a", ink="#efe6d2", soft="#c4cbb2", accent="#d9e58a", title="#1f3527", button="#3f5a36", first="#d9e58a", second="#c9a2d6",
                  fresh="Leash on, let's explore", proud=f"{PET} is thriving", steady="Good walks, good company", stuck=f"{PET}'s day could use you", reset="One walk together",
                  css=_BASE + "\nh2::before{content:\"\\1F43E  \"}\ndetails.task{border-left:5px solid #5a7a4a}"),
    "relationships": _dark(bg="#1a0c12", panel="#2a1220", edge="#7a3a4e", ink="#f6eadf", soft="#d8c0c4", accent="#e9c58a", title="#5e1a2c", button="#7a2a3a",
                           fresh="Who's on your mind?", proud="You made people feel loved", steady="Love in small things", stuck="Someone would love to hear from you", reset="One message is enough",
                           css=_BASE + "\nh2::before{content:\"\\2665  \"}"),
    "marriage": _dark(bg="#160a16", panel="#2a1328", edge="#b08d4a", ink="#f6eadf", soft="#dcc6c8", accent="#e3c57a", title="#5e1a2c", button="#7a2a3a", first="#e3c57a", second="#c9a2d6",
                      fresh="Something for the two of you", proud="Love, made visible", steady="Small kindnesses, kept", stuck="A small gesture would land well", reset="One kind word is enough",
                      css=_BASE + "\nh2::before{content:\"\\2661  \"}\nmain{border:1px solid #b08d4a;outline:1px solid #b08d4a;outline-offset:-7px}"),
    "money": _dark(bg="#0a1d14", panel="#0f2a1d", edge="#a5813e", ink="#f3ead2", soft="#d3cbad", accent="#e3c57a", title="#0f2a1d", button="#7a5a2a", first="#e3c57a", second="#9db193",
                   fresh="Open the ledger", proud="Abundance, by design", steady="Small coins fill the pot", stuck="A few bills are waiting", reset="One bill, then breathe",
                   css=_BASE + "\nmain{border:1px solid #a5813e;outline:1px solid #a5813e;outline-offset:-7px}"),
    "growth": _dark(bg="#0d1226", panel="#1a1f36", edge="#6a5a8a", ink="#efe6d2", soft="#cbc3d6", accent="#f0a95a", title="#4a2140", button="#4a2140", first="#f0a95a", second="#9db193",
                    fresh="A new chapter", proud="Wings unfolding", steady="Page by page", stuck="The book is still open", reset="Ten quiet minutes",
                    css=_BASE + "\nbody{background-image:radial-gradient(#efe6d2 1px,transparent 1.5px);background-size:90px 90px}"),
    "errands": _light(bg="#26262b", panel="#efe6d2", edge="#8a7a5a", accent="#4a2140", title="#4a2140", button="#4a2140", card="#faf5ea",
                      fresh="Letters to seal", proud="Every drawer in order", steady="Ticking along", stuck="A few letters unsent", reset="Just one errand",
                      css=_BASE + "\ndetails.task{border-left:5px solid #8a7a5a}"),
    "outfit": _light(bg="#1c1518", edge="#a9adb0", accent="#5e1a2c", title="#5e1a2c", button="#5e1a2c", head=DIDOT,
                     fresh="Let's build your wardrobe", proud="Dressed like yourself", steady="Ready for the day", stuck="The wardrobe needs a word", reset="Something simple today",
                     css=_BASE + "\nh1{text-align:center;letter-spacing:2px}\nh1+.soft{text-align:center}\n.stats{justify-content:center;text-align:center}"),
}


def for_email(key, mood):
    """The manager's look for one mood, or None if he has no style of his own."""
    style = STYLES.get(key)
    if not style:
        return None
    strip, air = MOOD_STRIP[mood]
    return style | {"headline": style[mood], "strip": strip, "banner": f"{key}-{air}", "about": art.ABOUT[key], "lace": True}


def for_board(key):
    """What the board page needs: colours, extra rules and the drawing. It travels inside the locked part of the page."""
    style = STYLES.get(key)
    if not style:
        return None
    names = ("font", "head", "bg", "panel", "edge", "ink", "soft", "accent", "card", "title", "body", "meta", "late", "button", "button_ink", "radius")
    return {"vars": {n.replace("_", "-"): style[n] for n in names} | {"first": style.get("first", style["accent"]), "second": style.get("second", style["ink"])}, "css": style["css"], "art": art.svg(key), "about": art.ABOUT[key]}
