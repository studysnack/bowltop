"""Dots that split a character cell 2 wide and 4 high (3 in iTerm). One dot is nearly square."""
import os

# Bit order: 1 2 / 4 8 / 16 32 / 64 128 (from the top left)
SOLID = (
    " \U0001cea8\U0001ceab\U0001fb82\U0001cd00▘\U0001cd01\U0001cd02"
    "\U0001cd03\U0001cd04▝\U0001cd05\U0001cd06\U0001cd07\U0001cd08▀"
    "\U0001cd09\U0001cd0a\U0001cd0b\U0001cd0c\U0001fbe6\U0001cd0d\U0001cd0e\U0001cd0f"
    "\U0001cd10\U0001cd11\U0001cd12\U0001cd13\U0001cd14\U0001cd15\U0001cd16\U0001cd17"
    "\U0001cd18\U0001cd19\U0001cd1a\U0001cd1b\U0001cd1c\U0001cd1d\U0001cd1e\U0001cd1f"
    "\U0001fbe7\U0001cd20\U0001cd21\U0001cd22\U0001cd23\U0001cd24\U0001cd25\U0001cd26"
    "\U0001cd27\U0001cd28\U0001cd29\U0001cd2a\U0001cd2b\U0001cd2c\U0001cd2d\U0001cd2e"
    "\U0001cd2f\U0001cd30\U0001cd31\U0001cd32\U0001cd33\U0001cd34\U0001cd35\U0001fb85"
    "\U0001cea3\U0001cd36\U0001cd37\U0001cd38\U0001cd39\U0001cd3a\U0001cd3b\U0001cd3c"
    "\U0001cd3d\U0001cd3e\U0001cd3f\U0001cd40\U0001cd41\U0001cd42\U0001cd43\U0001cd44"
    "▖\U0001cd45\U0001cd46\U0001cd47\U0001cd48▌\U0001cd49\U0001cd4a"
    "\U0001cd4b\U0001cd4c▞\U0001cd4d\U0001cd4e\U0001cd4f\U0001cd50▛"
    "\U0001cd51\U0001cd52\U0001cd53\U0001cd54\U0001cd55\U0001cd56\U0001cd57\U0001cd58"
    "\U0001cd59\U0001cd5a\U0001cd5b\U0001cd5c\U0001cd5d\U0001cd5e\U0001cd5f\U0001cd60"
    "\U0001cd61\U0001cd62\U0001cd63\U0001cd64\U0001cd65\U0001cd66\U0001cd67\U0001cd68"
    "\U0001cd69\U0001cd6a\U0001cd6b\U0001cd6c\U0001cd6d\U0001cd6e\U0001cd6f\U0001cd70"
    "\U0001cea0\U0001cd71\U0001cd72\U0001cd73\U0001cd74\U0001cd75\U0001cd76\U0001cd77"
    "\U0001cd78\U0001cd79\U0001cd7a\U0001cd7b\U0001cd7c\U0001cd7d\U0001cd7e\U0001cd7f"
    "\U0001cd80\U0001cd81\U0001cd82\U0001cd83\U0001cd84\U0001cd85\U0001cd86\U0001cd87"
    "\U0001cd88\U0001cd89\U0001cd8a\U0001cd8b\U0001cd8c\U0001cd8d\U0001cd8e\U0001cd8f"
    "▗\U0001cd90\U0001cd91\U0001cd92\U0001cd93▚\U0001cd94\U0001cd95"
    "\U0001cd96\U0001cd97▐\U0001cd98\U0001cd99\U0001cd9a\U0001cd9b▜"
    "\U0001cd9c\U0001cd9d\U0001cd9e\U0001cd9f\U0001cda0\U0001cda1\U0001cda2\U0001cda3"
    "\U0001cda4\U0001cda5\U0001cda6\U0001cda7\U0001cda8\U0001cda9\U0001cdaa\U0001cdab"
    "▂\U0001cdac\U0001cdad\U0001cdae\U0001cdaf\U0001cdb0\U0001cdb1\U0001cdb2"
    "\U0001cdb3\U0001cdb4\U0001cdb5\U0001cdb6\U0001cdb7\U0001cdb8\U0001cdb9\U0001cdba"
    "\U0001cdbb\U0001cdbc\U0001cdbd\U0001cdbe\U0001cdbf\U0001cdc0\U0001cdc1\U0001cdc2"
    "\U0001cdc3\U0001cdc4\U0001cdc5\U0001cdc6\U0001cdc7\U0001cdc8\U0001cdc9\U0001cdca"
    "\U0001cdcb\U0001cdcc\U0001cdcd\U0001cdce\U0001cdcf\U0001cdd0\U0001cdd1\U0001cdd2"
    "\U0001cdd3\U0001cdd4\U0001cdd5\U0001cdd6\U0001cdd7\U0001cdd8\U0001cdd9\U0001cdda"
    "▄\U0001cddb\U0001cddc\U0001cddd\U0001cdde▙\U0001cddf\U0001cde0"
    "\U0001cde1\U0001cde2▟\U0001cde3▆\U0001cde4\U0001cde5█"
)
_BRAILLE_BITS = (0x01, 0x08, 0x02, 0x10, 0x04, 0x20, 0x40, 0x80)
BRAILLE = "".join(chr(0x2800 + sum(b for i, b in enumerate(_BRAILLE_BITS) if n >> i & 1)) if n else " " for n in range(256))


# iTerm can't draw the characters above, but it fills thirds of a cell completely. Braille shimmers with every movement and hurts the eyes
SIXTH = " " + "".join({21: "▌", 42: "▐", 63: "█"}.get(n) or chr(0x1FB00 + n - 1 - (n > 21) - (n > 42)) for n in range(1, 64))


# Nearly every font has quarter blocks. Dots are taken in vertical pairs, and a block is filled if either one is set
QUARTER = "".join(" ▘▝▀▖▌▞▛▗▚▐▜▄▙▟█"[bool(n & 5) | bool(n & 10) << 1 | bool(n & 80) << 2 | bool(n & 160) << 3] for n in range(256))


def pick() -> str:
    """The finest kind this terminal can draw without gaps."""
    name = os.environ.get("TERM_PROGRAM", "").lower()
    try:
        version = tuple(int(v) for v in os.environ.get("TERM_PROGRAM_VERSION", "0").split("-")[0].split(".")[:2])
    except ValueError:
        version = (0,)
    return SOLID if name == "ghostty" and version >= (1, 2) else SIXTH if name == "iterm.app" and version >= (3, 7) else QUARTER


GLYPHS, TALL, COARSE = SOLID, 4, False      # With COARSE, dots are always set in vertical pairs
_drawn = []             # What must be redrawn when the kind of dot changes


def redraw(cached):
    """Put this on functions that cache pictures tied to the kind of dot."""
    _drawn.append(cached)
    return cached


def use(glyphs: str) -> None:
    global GLYPHS, TALL, COARSE
    was, GLYPHS, TALL, COARSE = (TALL, COARSE), glyphs, 3 if glyphs is SIXTH else 4, glyphs is QUARTER
    if was != (TALL, COARSE):
        for cached in _drawn:
            cached.cache_clear()


def even(y: int) -> int:
    """Snaps to where two dots are set together."""
    return y // 2 * 2 if COARSE else y


use(pick())
