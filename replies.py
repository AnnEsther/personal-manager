"""Finds the part of a reply that you typed."""
import re


def own_text(body):
    """The part the user typed, without the quoted digest or signature."""
    kept = []
    lines = body.replace("\r\n", "\n").replace("\xa0", " ").split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith(">"):
            # Drop the "On <date>, <name> wrote:" line above the quote, in any language.
            while kept and not kept[-1].strip():
                kept.pop()
            if kept and kept[-1].strip().endswith(":"):
                kept.pop()
            break
        # The attribution line may wrap over two or three lines.
        joined = " ".join(x.strip() for x in lines[i:i + 3])
        if re.match(r"On\b.{5,300}?\bwrote:", joined):
            break
        if line.rstrip() == "--" or re.match(r"(-{2,}\s*Original Message|_{10,}|From:\s)", s, re.I):
            break
        if re.match(r"(Sent from my \w+|Get Outlook for \w+)", s, re.I):
            break
        kept.append(line)
    return "\n".join(kept).strip()
