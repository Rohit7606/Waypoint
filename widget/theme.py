"""Visual language for the widget.

Derived from the wallpaper it sits on: a pure-black ground, graphite ribbon
forms that shade from near-black to charcoal, and thin specular highlights
catching the top edge of each fold. Neutral with a faint cool cast - never
saturated, never bright.

All lengths here are *logical* pixels; the renderer multiplies by the monitor's
DPI scale.
"""

# --- material ---------------------------------------------------------------
# Card body: a vertical fall from lit charcoal at the top to near-black at the
# base, the way each ribbon in the wallpaper is lit from above.
CARD_TOP = (33, 34, 39)
CARD_BOTTOM = (8, 8, 10)

# Slightly translucent so the wallpaper genuinely shows through the material
# rather than the card being an opaque rectangle pasted on top.
ALPHA_TOP = 238
ALPHA_BOTTOM = 248

# Broad, soft ambient light hitting the upper part of the card.
AMBIENT_LIGHT = (214, 222, 236)
AMBIENT_PEAK = 20          # 0-255 at the brightest point

# The slow drifting highlight (the "Ambient glow" menu toggle).
# Off by default: with it off the widget repaints only when something actually
# changes and measures 0.00% CPU at rest; with it on it costs ~0.5% of a
# 14-core machine to keep the wash moving.
DRIFT_LIGHT = (208, 218, 236)
DRIFT_PEAK = 15
DRIFT_PERIOD = 52.0        # seconds for one full cycle
DRIFT_FPS = 6          # the wash is soft and slow; 6 fps reads as continuous

# A single soft fold across the lower body, echoing the wallpaper's layered
# ribbons. Deliberately at the edge of perception.
FOLD_SHADE = 12            # how much darker the underside of the fold is
FOLD_EDGE = 7             # brightness of the hairline along the fold

# --- edge -------------------------------------------------------------------
# Windows 11 surfaces catch light on their top edge and fade to nothing at the
# base; that vertical falloff is what stops a rounded rect looking flat.
EDGE_LIGHT = (255, 255, 255)
EDGE_TOP = 42
EDGE_BOTTOM = 9
EDGE_WIDTH = 1.1

# --- shadow -----------------------------------------------------------------
SHADOW_BLUR = 17
SHADOW_OFFSET = 9
SHADOW_ALPHA = 132
CONTACT_BLUR = 5
CONTACT_OFFSET = 2
CONTACT_ALPHA = 78
SHADOW_MARGIN = 30         # transparent padding around the card, for the blur

# --- type -------------------------------------------------------------------
# The number is filled with a top-lit vertical gradient, same logic as the card.
NUM_TOP = (250, 251, 253)
NUM_BOTTOM = (197, 202, 211)
UNIT_COLOR = (132, 139, 150)
CAPTION_COLOR = (94, 99, 108)

NUM_WEIGHT = 300           # Segoe UI Variable "Light"
NUM_OPSZ = 36              # ...at Display optical size
UNIT_WEIGHT = 600
UNIT_OPSZ = 10
CAPTION_WEIGHT = 400
CAPTION_OPSZ = 9

NUM_TRACKING = -0.022      # em; large display type wants to tighten up
UNIT_TRACKING = 0.42
CAPTION_TRACKING = 0.20

# --- hover ------------------------------------------------------------------
# Barely there: the edge picks up a little more light, nothing moves.
HOVER_EDGE_BOOST = 26
HOVER_FILL_BOOST = 7
HOVER_MS = 160

# --- day-change animation ---------------------------------------------------
CHANGE_MS = 620
CHANGE_RISE = 9            # how far the incoming number drifts up, logical px
CHANGE_SCALE = 0.965       # incoming number starts fractionally small
INTRO_MS = 480             # fade-in when the widget first appears

# Nothing in the Windows 11 type ramp is smaller than Caption at 12px, and the
# first cut of these layouts set the readout at 8.5-9.5 - legible in a 2x
# mockup, too small on the real card. 12 is the floor here too; where a size is
# genuinely tight (compact editorial) the secondary line is dropped rather than
# shrunk below it.
#
# --- secondary elements introduced by the editorial and dial layouts --------
# The elapsed rail: a hairline along the card's lower edge answering "how far
# through the wait am I?", which the day count alone never says.
RAIL_TRACK = 16            # white alpha of the unfilled track
RAIL_FILL_FROM = 26        # ...and of the filled part, left to right
RAIL_FILL_TO = 100
RAIL_HEIGHT = 1.5          # logical px
RAIL_INSET = 28            # from each side of the card

# The vertical hairline dividing number from readout in the editorial layout.
RULE_ALPHA = 33            # peak white alpha; fades out top and bottom
RULE_INSET = 26

# The dial layout's ring.
DIAL_TRACK = 15
DIAL_FILL_FROM = 158       # top of the arc, brightest
DIAL_FILL_TO = 41          # ...falling off around the sweep

# Type colours specific to the new layouts.
LABEL_COLOR = (132, 139, 150)     # "DAYS REMAINING"
DATE_COLOR = (197, 202, 211)      # "30 June 2027" - the one sentence-case line
META_COLOR = (94, 99, 108)        # "42 WEEKS · 9 MONTHS · 36% DONE"

LABEL_WEIGHT = 500
LABEL_TRACKING = 0.28
DATE_WEIGHT = 400
DATE_TRACKING = 0.01
META_WEIGHT = 400
META_TRACKING = 0.10

# The stacked layout set DAYS in semibold at 0.42em, where it was nearly as
# wide as the number and competed with it. The new layouts pull it back.
UNIT_WEIGHT_SOFT = 500
UNIT_TRACKING_SOFT = 0.30

# --- geometry per size variant ----------------------------------------------
# optical_lift shifts the text stack relative to the card's geometric centre.
# It is negative: the number is large and bright while the caption underneath is
# small and dim, so a geometrically centred stack still reads as though it is
# floating, with a void beneath it. Nudging the block down closes that gap.
SIZES = {
    "compact": dict(w=288, h=166, radius=24, num=70, unit=12.0, caption=12.0,
                    gap_num_unit=11, gap_unit_caption=12, optical_lift=-2),
    "standard": dict(w=344, h=196, radius=28, num=86, unit=12.0, caption=12.0,
                     gap_num_unit=14, gap_unit_caption=14, optical_lift=-2),
    "large": dict(w=408, h=230, radius=32, num=102, unit=13.5, caption=13.5,
                  gap_num_unit=16, gap_unit_caption=16, optical_lift=-3),
}

# C - editorial: wide and short, number flush left, readout on the right.
EDITORIAL = {
    "compact": dict(w=312, h=125, radius=24, num=56, pad=26, gap=20,
                    label=12.0, date=16.0, meta=12.0, col_gap=9, rail_inset=24,
                    show_meta=False),
    "standard": dict(w=452, h=150, radius=28, num=68, pad=32, gap=24,
                     label=12.0, date=18.0, meta=12.0, col_gap=11, rail_inset=28,
                     show_meta=True),
    "large": dict(w=524, h=175, radius=32, num=84, pad=38, gap=28,
                  label=13.5, date=21.0, meta=13.5, col_gap=13, rail_inset=33,
                  show_meta=True),
}

# D - dial: square, the count inside a ring that closes as the date nears.
DIAL = {
    "compact": dict(w=214, h=214, radius=28, num=52, unit=11.0, date=11.0,
                    ring_r=80, ring_w=1.8, gap_num_unit=8, gap_unit_date=6),
    "standard": dict(w=248, h=248, radius=32, num=62, unit=12.0, date=12.0,
                     ring_r=94, ring_w=2.1, gap_num_unit=9, gap_unit_date=7),
    "large": dict(w=292, h=292, radius=38, num=74, unit=13.5, date=13.5,
                  ring_r=111, ring_w=2.5, gap_num_unit=11, gap_unit_date=8),
}

LAYOUT_GEOMETRY = {"stacked": SIZES, "editorial": EDITORIAL, "dial": DIAL}

# Default resting place: right side of the desktop, optically balanced.
DEFAULT_MARGIN_RIGHT = 72
DEFAULT_TOP_FRACTION = 0.30
