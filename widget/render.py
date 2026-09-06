"""Pillow rendering of the widget surface.

The whole widget is one image with a real alpha channel, handed straight to
UpdateLayeredWindow. That means the rounded corners, the soft shadow and the
translucency are genuine pixels rather than a rectangle faking it, which is the
only way this sits convincingly on a black wallpaper.

Layers, bottom to top:
    drop shadow -> card material -> ambient light -> fold -> edge highlight
    -> caption + unit -> the number
"""

import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from . import theme

_FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_VARIABLE = os.path.join(_FONT_DIR, "SegUIVar.ttf")
_STATIC = {
    300: os.path.join(_FONT_DIR, "segoeuil.ttf"),
    350: os.path.join(_FONT_DIR, "segoeuisl.ttf"),
    400: os.path.join(_FONT_DIR, "segoeui.ttf"),
    600: os.path.join(_FONT_DIR, "segoeuib.ttf"),
    700: os.path.join(_FONT_DIR, "segoeuib.ttf"),
}

_font_cache = {}


def _font(px, weight, opsz):
    """Segoe UI Variable at a given weight and optical size, with fallbacks.

    Using the real optical-size axis is what makes the big number look like
    Windows 11 display type rather than body text blown up.
    """
    px = max(1, int(round(px)))
    key = (px, weight, opsz)
    hit = _font_cache.get(key)
    if hit is not None:
        return hit
    font = None
    if os.path.exists(_VARIABLE):
        try:
            font = ImageFont.truetype(_VARIABLE, px)
            font.set_variation_by_axes([float(weight), float(opsz)])
        except Exception:
            font = None
    if font is None:
        path = _STATIC.get(weight)
        if not path or not os.path.exists(path):
            path = _STATIC[400]
        try:
            font = ImageFont.truetype(path, px)
        except Exception:
            font = ImageFont.load_default()
    _font_cache[key] = font
    return font


# --- primitive helpers -------------------------------------------------------

def _linear_l(size, top, bottom):
    """Vertical L-mode ramp from `top` at y=0 to `bottom` at y=h."""
    ramp = Image.linear_gradient("L")
    if top != 0 or bottom != 255:
        ramp = ramp.point(lambda v: int(top + (bottom - top) * v / 255.0))
    return ramp.resize(size, Image.BILINEAR)


def _horizontal_l(size, left, right):
    """Horizontal L-mode ramp from `left` at x=0 to `right` at x=w."""
    strip = Image.new("L", (256, 1))
    px = strip.load()
    for x in range(256):
        px[x, 0] = int(round(left + (right - left) * x / 255.0))
    return strip.resize(size, Image.BILINEAR)


def _vertical_rgb(size, top_rgb, bottom_rgb):
    strip = Image.new("RGB", (1, 256))
    px = strip.load()
    for y in range(256):
        t = y / 255.0
        px[0, y] = tuple(int(round(top_rgb[i] + (bottom_rgb[i] - top_rgb[i]) * t))
                         for i in range(3))
    return strip.resize(size, Image.BILINEAR)


def _blob(diameter, peak, softness=1.9):
    """A soft round falloff, peak in the middle, zero at the rim."""
    d = max(2, int(diameter))
    g = Image.radial_gradient("L").resize((d, d), Image.BILINEAR)
    inv = g.point(lambda v: 255 - v)
    return inv.point(lambda v: int(peak * (v / 255.0) ** softness))


_SS = 4  # supersampling for shape edges


def _rounded_mask(size, radius):
    """Antialiased rounded-rectangle coverage mask."""
    w, h = size
    big = Image.new("L", (w * _SS, h * _SS), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, w * _SS - 1, h * _SS - 1), radius=radius * _SS, fill=255)
    return big.resize((w, h), Image.LANCZOS)


def _rounded_outline(size, radius, width):
    w, h = size
    big = Image.new("L", (w * _SS, h * _SS), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, w * _SS - 1, h * _SS - 1), radius=radius * _SS,
        outline=255, width=max(1, int(round(width * _SS))))
    return big.resize((w, h), Image.LANCZOS)


def _ink(text, font, tracking_px):
    """Render text (with letter tracking) to a tight L mask.

    Cropping to real ink bounds - instead of trusting font metrics - is what
    keeps the number optically centred whatever digits it contains.
    """
    if not text:
        return None
    advances = [font.getlength(ch) for ch in text]
    width = int(math.ceil(sum(advances) + tracking_px * (len(text) - 1))) + 8
    height = int(math.ceil(font.size * 2.2)) + 8
    img = Image.new("L", (max(width, 2), max(height, 2)), 0)
    draw = ImageDraw.Draw(img)
    x = 4.0
    y = font.size * 0.5
    for ch, adv in zip(text, advances):
        draw.text((x, y), ch, font=font, fill=255)
        x += adv + tracking_px
    box = img.getbbox()
    return img.crop(box) if box else None


def _tint(mask, colour):
    """Colour an L mask into an RGBA layer."""
    layer = Image.new("RGBA", mask.size, colour + (0,))
    layer.putalpha(mask)
    return layer


def _gradient_text(mask, top_rgb, bottom_rgb):
    """Fill a text mask with a top-lit vertical gradient, like the card."""
    layer = _vertical_rgb(mask.size, top_rgb, bottom_rgb).convert("RGBA")
    layer.putalpha(mask)
    return layer


# --- the renderer ------------------------------------------------------------

class Renderer:
    """Renders one size variant at one DPI. Caches everything expensive."""

    def __init__(self, size_name, dpi, layout="editorial"):
        self.layout = layout if layout in theme.LAYOUT_GEOMETRY else "editorial"
        geom = theme.LAYOUT_GEOMETRY[self.layout]
        self.size_name = size_name if size_name in geom else "standard"
        self.dpi = dpi
        m = geom[self.size_name]
        self.metrics = m
        # Render at >=2x logical so type stays smooth even at 100% scaling,
        # then downsample once. Costs nothing after the first render (cached).
        self.scale = dpi / 96.0
        self.ss = 2 if self.scale < 1.5 else 1
        self.rs = self.scale * self.ss              # render scale

        self.card_w = int(round(m["w"] * self.scale))
        self.card_h = int(round(m["h"] * self.scale))
        self.margin = int(round(theme.SHADOW_MARGIN * self.scale))
        self.width = self.card_w + self.margin * 2
        self.height = self.card_h + self.margin * 2

        self._chrome = {}       # (key, hover_bucket) -> RGBA without the number
        self._rest = {}         # (key, hover_bucket) -> RGBA, number baked in
        self._hero = {}         # key -> (tight RGBA, cx, cy)
        self._clip = None
        self._glow_sprite = None

    # -- geometry ------------------------------------------------------------
    def _r(self, logical):
        return logical * self.rs

    def _rw(self):
        return int(round(self.metrics["w"] * self.rs))

    def _rh(self):
        return int(round(self.metrics["h"] * self.rs))

    # -- card material -------------------------------------------------------
    def _build_card(self, hover):
        """The graphite slab: gradient body, ambient light, one soft fold, edge."""
        w, h = self._rw(), self._rh()
        radius = self._r(self.metrics["radius"])

        lift = int(round(theme.HOVER_FILL_BOOST * hover))
        top = tuple(min(255, c + lift) for c in theme.CARD_TOP)
        bottom = tuple(min(255, c + lift) for c in theme.CARD_BOTTOM)
        rgb = _vertical_rgb((w, h), top, bottom)

        # Broad ambient light, thrown from above and slightly left the way the
        # wallpaper's ribbons are lit. Off-centre is what stops it reading flat.
        d = int(w * 1.85)
        blob = _blob(d, theme.AMBIENT_PEAK, softness=2.1)
        halo = Image.new("L", (w, h), 0)
        halo.paste(blob, (int(w * 0.40 - d / 2), int(-d * 0.44)))
        rgb.paste(Image.new("RGB", (w, h), theme.AMBIENT_LIGHT), (0, 0), halo)

        # One gentle fold low in the body, echoing the wallpaper's layered
        # ribbons. Sits deep enough that it reads as material, not as a line.
        cx, cy = w * 0.46, h * 1.95
        rx, ry = w * 1.35, h * 1.24
        ell = (cx - rx, cy - ry, cx + rx, cy + ry)
        soft = max(1.0, self._r(1.2))

        below = Image.new("L", (w, h), 0)
        ImageDraw.Draw(below).ellipse(ell, fill=255)
        below = below.filter(ImageFilter.GaussianBlur(soft))
        rgb.paste(Image.new("RGB", (w, h), (0, 0, 0)),
                  (0, 0), below.point(lambda v: v * theme.FOLD_SHADE // 255))

        edge = Image.new("L", (w, h), 0)
        ImageDraw.Draw(edge).ellipse(ell, outline=255,
                                     width=max(1, int(round(self._r(1.0)))))
        edge = edge.filter(ImageFilter.GaussianBlur(soft * 0.8))
        rgb.paste(Image.new("RGB", (w, h), theme.AMBIENT_LIGHT),
                  (0, 0), edge.point(lambda v: v * theme.FOLD_EDGE // 255))

        # Alpha: translucent, a touch more solid towards the base.
        shape = _rounded_mask((w, h), radius)
        body_alpha = _linear_l((w, h), theme.ALPHA_TOP, theme.ALPHA_BOTTOM)
        card = rgb.convert("RGBA")
        card.putalpha(ImageChops.multiply(body_alpha, shape))

        # Specular edge: bright along the top, gone by the bottom.
        boost = theme.HOVER_EDGE_BOOST * hover
        ring = _rounded_outline((w, h), radius, self._r(theme.EDGE_WIDTH))
        ring = ImageChops.multiply(ring, shape)
        falloff = _linear_l((w, h), min(255, theme.EDGE_TOP + boost),
                            min(255, theme.EDGE_BOTTOM + boost * 0.4))
        card = Image.alpha_composite(
            card, _tint(ImageChops.multiply(ring, falloff), theme.EDGE_LIGHT))
        return card

    # -- decorations ---------------------------------------------------------
    def _draw_decor(self, card, cd, placed):
        """Everything drawn onto the card that is not type.

        Composited onto the card itself (not the shadow canvas) and clipped by
        the card's own rounded silhouette, so nothing can spill past the edge.
        """
        if self.layout == "editorial":
            self._draw_rule(card, placed)
            self._draw_rail(card, cd.progress)
        elif self.layout == "dial":
            self._draw_dial(card, cd.progress)

    def _clip_to_card(self, card, layer):
        w, h = self._rw(), self._rh()
        shape = _rounded_mask((w, h), self._r(self.metrics["radius"]))
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), shape))
        card.alpha_composite(layer)

    def _draw_rail(self, card, progress):
        """The elapsed hairline, flush along the card's lower edge."""
        w, h = self._rw(), self._rh()
        inset = self._r(self.metrics.get("rail_inset", theme.RAIL_INSET))
        thick = max(1, int(round(self._r(theme.RAIL_HEIGHT))))
        x0, x1 = int(inset), int(w - inset)
        y0 = h - thick
        if x1 <= x0:
            return

        mask = Image.new("L", (w, h), 0)
        draw = ImageDraw.Draw(mask)
        draw.rectangle((x0, y0, x1, h - 1), fill=theme.RAIL_TRACK)

        filled = int(round((x1 - x0) * max(0.0, min(1.0, progress))))
        if filled > 0:
            mask.paste(_horizontal_l((filled, thick),
                                     theme.RAIL_FILL_FROM, theme.RAIL_FILL_TO),
                       (x0, y0))
        self._clip_to_card(card, _tint(mask, theme.EDGE_LIGHT))

    def _draw_rule(self, card, placed):
        """The vertical hairline between the number and the readout."""
        m = self.metrics
        w, h = self._rw(), self._rh()
        hero_w = next((b.width for r, b, _, _ in placed if r == "hero"), 0)
        x = int(self._r(m["pad"]) + hero_w + self._r(m["gap"]))
        inset = int(self._r(theme.RULE_INSET))
        if x <= 0 or x >= w or h - inset * 2 <= 2:
            return
        thick = max(1, int(round(self._r(1.0))))
        # Fade out at both ends so it reads as a seam, not a drawn line.
        column = _linear_l((thick, h - inset * 2), 0, 255)
        column = column.point(
            lambda v: int(theme.RULE_ALPHA * (1 - abs(v - 127.5) / 127.5) ** 0.7))
        mask = Image.new("L", (w, h), 0)
        mask.paste(column, (x, inset))
        self._clip_to_card(card, _tint(mask, theme.EDGE_LIGHT))

    def _draw_dial(self, card, progress):
        """The ring: a full faint track plus an arc for the part behind you."""
        m = self.metrics
        w, h = self._rw(), self._rh()
        ss = 3                                   # arcs are not antialiased
        r = self._r(m["ring_r"]) * ss
        width = max(1, int(round(self._r(m["ring_w"]) * ss)))
        big = Image.new("L", (w * ss, h * ss), 0)
        draw = ImageDraw.Draw(big)
        cx, cy = w * ss / 2.0, h * ss / 2.0
        box = (cx - r, cy - r, cx + r, cy + r)
        draw.ellipse(box, outline=theme.DIAL_TRACK, width=width)

        sweep = 360.0 * max(0.0, min(1.0, progress))
        if sweep > 0.4:
            # Stepped so the arc can carry a gradient the way the number does.
            steps = max(2, int(sweep / 2))
            for i in range(steps):
                a0 = -90 + sweep * i / steps
                a1 = -90 + sweep * (i + 1) / steps + 0.6
                t = i / max(1, steps - 1)
                val = int(round(theme.DIAL_FILL_FROM
                                + (theme.DIAL_FILL_TO - theme.DIAL_FILL_FROM) * t))
                draw.arc(box, a0, a1, fill=val, width=width)
            # Round the leading cap; the tail fades out on its own.
            cap = width / 2.0
            ax = cx + r * math.cos(math.radians(-90))
            ay = cy + r * math.sin(math.radians(-90))
            draw.ellipse((ax - cap, ay - cap, ax + cap, ay + cap),
                         fill=theme.DIAL_FILL_FROM)
        mask = big.resize((w, h), Image.LANCZOS)
        self._clip_to_card(card, _tint(mask, theme.EDGE_LIGHT))

    def _shadow(self):
        w, h = self._rw(), self._rh()
        radius = self._r(self.metrics["radius"])
        m = int(round(theme.SHADOW_MARGIN * self.rs))
        full = (w + m * 2, h + m * 2)
        sil = _rounded_mask((w, h), radius)

        out = Image.new("RGBA", full, (0, 0, 0, 0))
        for blur, off, alpha in (
                (theme.SHADOW_BLUR, theme.SHADOW_OFFSET, theme.SHADOW_ALPHA),
                (theme.CONTACT_BLUR, theme.CONTACT_OFFSET, theme.CONTACT_ALPHA)):
            layer = Image.new("L", full, 0)
            layer.paste(sil, (m, m + int(round(self._r(off)))))
            layer = layer.filter(ImageFilter.GaussianBlur(self._r(blur)))
            layer = layer.point(lambda v, a=alpha: v * a // 255)
            out = Image.alpha_composite(out, _tint(layer, (0, 0, 0)))
        return out

    # -- text ----------------------------------------------------------------
    def _text_layers(self, cd):
        m = self.metrics
        w = self._rw()
        avail = w - self._r(28) * 2

        # A word hero ("TODAY") is set smaller than a numeric one: five wide
        # letters at the number's size would swamp the card.
        px = self._r(m["num"]) * (1.0 if cd.hero.isdigit() else 0.60)
        # ...then shrink further if it still would not fit (e.g. 4-digit counts).
        while px > 8:
            f = _font(px, theme.NUM_WEIGHT, theme.NUM_OPSZ)
            hero = _ink(cd.hero, f, px * theme.NUM_TRACKING)
            if hero is None or hero.width <= avail:
                break
            px *= 0.94
        # Same softened DAYS as the other two layouts: at semibold/0.42em it
        # was nearly as wide as the number and competed with it.
        unit = _ink(cd.unit, _font(self._r(m["unit"]), theme.UNIT_WEIGHT_SOFT,
                                   theme.UNIT_OPSZ),
                    self._r(m["unit"]) * theme.UNIT_TRACKING_SOFT) if cd.unit else None
        caption = _ink(cd.caption, _font(self._r(m["caption"]),
                                         theme.CAPTION_WEIGHT, theme.CAPTION_OPSZ),
                       self._r(m["caption"]) * theme.CAPTION_TRACKING)
        return hero, unit, caption

    def _layout(self, cd):
        """Place every text block for the active layout.

        Returns [(role, mask, x, y), ...] in card-local render pixels; the
        role picks the colour and identifies the hero for animation.
        """
        if self.layout == "editorial":
            return self._layout_editorial(cd)
        if self.layout == "dial":
            return self._layout_dial(cd)
        return self._layout_stacked(cd)

    # -- C: editorial --------------------------------------------------------
    def _layout_editorial(self, cd):
        """Number flush left, a hairline rule, then the readout column.

        Reads left to right like a masthead rather than as a centred stack.
        """
        m = self.metrics
        w, h = self._rw(), self._rh()
        pad, gap = self._r(m["pad"]), self._r(m["gap"])
        col_gap = self._r(m["col_gap"])

        # The number may not eat more than its share of the width, or the
        # readout column has nowhere to go.
        max_hero = w * 0.46
        px = self._r(m["num"]) * (1.0 if cd.hero.isdigit() else 0.62)
        while px > 8:
            hero = _ink(cd.hero, _font(px, theme.NUM_WEIGHT, theme.NUM_OPSZ),
                        px * theme.NUM_TRACKING)
            if hero is None or hero.width <= max_hero:
                break
            px *= 0.94

        hero_w = hero.width if hero is not None else 0
        col_x = pad + hero_w + gap * 2
        col_w = max(1, w - col_x - pad)

        label = _ink(cd.label, _font(self._r(m["label"]), theme.LABEL_WEIGHT, 10),
                     self._r(m["label"]) * theme.LABEL_TRACKING)
        date = _ink(cd.date_line, _font(self._r(m["date"]), theme.DATE_WEIGHT, 12),
                    self._r(m["date"]) * theme.DATE_TRACKING)

        # Drop detail from the secondary line until it fits the column; the
        # compact card drops it entirely rather than setting it below 12px.
        meta = None
        meta_font = _font(self._r(m["meta"]), theme.META_WEIGHT, 9)
        for variant in (cd.meta_variants() if m.get("show_meta", True) else []):
            if not variant:
                meta = None
                break
            candidate = _ink(variant, meta_font,
                             self._r(m["meta"]) * theme.META_TRACKING)
            if candidate is None or candidate.width <= col_w:
                meta = candidate
                break

        column = [("label", label), ("date", date), ("meta", meta)]
        column = [(r, b) for r, b in column if b is not None]
        total = (sum(b.height for _, b in column)
                 + col_gap * max(0, len(column) - 1))

        placed = []
        if hero is not None:
            placed.append(("hero", hero, int(pad),
                           int(round((h - hero.height) / 2.0))))
        y = (h - total) / 2.0
        for role, block in column:
            placed.append((role, block, int(col_x), int(round(y))))
            y += block.height + col_gap
        return placed

    # -- D: dial -------------------------------------------------------------
    def _layout_dial(self, cd):
        """Count, unit and date centred inside the ring."""
        m = self.metrics
        w, h = self._rw(), self._rh()
        inner = (self._r(m["ring_r"]) - self._r(m["ring_w"]) * 3) * 2 * 0.88

        px = self._r(m["num"]) * (1.0 if cd.hero.isdigit() else 0.60)
        while px > 8:
            hero = _ink(cd.hero, _font(px, theme.NUM_WEIGHT, theme.NUM_OPSZ),
                        px * theme.NUM_TRACKING)
            if hero is None or hero.width <= inner:
                break
            px *= 0.94

        unit = _ink(cd.unit, _font(self._r(m["unit"]), theme.UNIT_WEIGHT_SOFT, 10),
                    self._r(m["unit"]) * theme.UNIT_TRACKING_SOFT) if cd.unit else None
        tail = cd.short_date if cd.state != "after" else f"SINCE {cd.short_date}"
        date = _ink(tail, _font(self._r(m["date"]), theme.CAPTION_WEIGHT, 9),
                    self._r(m["date"]) * theme.CAPTION_TRACKING)

        blocks = [("hero", hero, 0)]
        if unit is not None:
            blocks.append(("unit", unit, self._r(m["gap_num_unit"])))
        if date is not None:
            gap = m["gap_unit_date"] if unit is not None else m["gap_num_unit"]
            blocks.append(("caption", date, self._r(gap)))
        blocks = [(r, b, g) for r, b, g in blocks if b is not None]

        total = sum(b.height for _, b, _ in blocks) + sum(g for _, _, g in blocks)
        y = (h - total) / 2.0
        placed = []
        for role, block, gap in blocks:
            y += gap
            placed.append((role, block, int(round((w - block.width) / 2.0)),
                           int(round(y))))
            y += block.height
        return placed

    # -- the original centred stack ------------------------------------------
    def _layout_stacked(self, cd):
        """Stack hero / unit / caption, optically centred in the card.

        Returns [(role, mask, x, y), ...] in card-local render pixels.
        """
        m = self.metrics
        w, h = self._rw(), self._rh()
        hero, unit, caption = self._text_layers(cd)

        blocks = []
        if hero is not None:
            blocks.append(("hero", hero, 0))
        if unit is not None:
            blocks.append(("unit", unit, self._r(m["gap_num_unit"])))
        if caption is not None:
            # With no unit line between them, the caption needs more air or it
            # crowds the hero.
            gap = m["gap_unit_caption"] if unit is not None else \
                m["gap_num_unit"] + m["gap_unit_caption"] * 0.8
            blocks.append(("caption", caption, self._r(gap)))

        total = sum(b.height for _, b, _ in blocks) + sum(g for _, _, g in blocks)
        y = (h - total) / 2.0 - self._r(m["optical_lift"])
        placed = []
        for role, block, gap in blocks:
            y += gap
            placed.append((role, block, int(round((w - block.width) / 2.0)),
                           int(round(y))))
            y += block.height
        return placed

    # -- assembly ------------------------------------------------------------
    def _chrome_for(self, cd, hover_bucket):
        """Everything except the number, so the number can animate on its own."""
        key = (cd.key(), hover_bucket)
        hit = self._chrome.get(key)
        if hit is not None:
            return hit

        hover = hover_bucket / 4.0
        w, h = self._rw(), self._rh()
        m = int(round(theme.SHADOW_MARGIN * self.rs))
        placed = self._layout(cd)
        canvas = self._shadow()
        card = self._build_card(hover)
        self._draw_decor(card, cd, placed)
        canvas.alpha_composite(card, (m, m))

        colours = {"unit": theme.UNIT_COLOR, "caption": theme.CAPTION_COLOR,
                   "label": theme.LABEL_COLOR, "date": theme.DATE_COLOR,
                   "meta": theme.META_COLOR}
        for role, block, x, y in placed:
            if role == "hero":
                continue
            canvas.alpha_composite(_tint(block, colours[role]), (m + x, m + y))

        if self.ss > 1:
            canvas = canvas.resize((self.width, self.height), Image.LANCZOS)
        self._chrome[key] = canvas
        return canvas

    def _hero_for(self, cd):
        """The number as its own sprite, plus the centre it should animate about."""
        hit = self._hero.get(cd.key())
        if hit is not None:
            return hit
        found = [(b, bx, by) for role, b, bx, by in self._layout(cd)
                 if role == "hero"]
        if not found:
            result = (None, 0, 0)
        else:
            hero, bx, by = found[0]
            m = int(round(theme.SHADOW_MARGIN * self.rs))
            x, y = m + bx, m + by
            layer = _gradient_text(hero, theme.NUM_TOP, theme.NUM_BOTTOM)
            if self.ss > 1:
                layer = layer.resize(
                    (max(1, layer.width // self.ss), max(1, layer.height // self.ss)),
                    Image.LANCZOS)
                x //= self.ss
                y //= self.ss
            result = (layer, x + layer.width / 2.0, y + layer.height / 2.0)
        self._hero[cd.key()] = result
        return result

    def _resting(self, cd, hover_bucket):
        """Chrome with the number already baked in - the steady-state frame."""
        key = (cd.key(), hover_bucket)
        hit = self._rest.get(key)
        if hit is not None:
            return hit
        out = self._chrome_for(cd, hover_bucket).copy()
        hero, cx, cy = self._hero_for(cd)
        if hero is not None:
            out.alpha_composite(hero, (int(round(cx - hero.width / 2.0)),
                                       int(round(cy - hero.height / 2.0))))
        self._rest[key] = out
        return out

    def _clip_mask(self):
        if self._clip is None:
            mask = Image.new("L", (self.width, self.height), 0)
            mask.paste(_rounded_mask((self.card_w, self.card_h),
                                     self.metrics["radius"] * self.scale),
                       (self.margin, self.margin))
            self._clip = mask
        return self._clip

    def _glow(self):
        """The drifting highlight sprite.

        A soft blob at this peak is numerically zero well before its nominal
        rim, so it gets cropped to the pixels that actually contribute - which
        roughly halves the per-frame composite.
        """
        if self._glow_sprite is None:
            d = int(self.card_w * 1.15)
            blob = _blob(d, theme.DRIFT_PEAK, softness=2.4)
            box = blob.getbbox()
            if box:
                # Keep the crop centred so the drift path stays true.
                side = max(box[2] - box[0], box[3] - box[1])
                cx, cy = d // 2, d // 2
                half = side // 2 + 1
                blob = blob.crop((cx - half, cy - half, cx + half, cy + half))
            self._glow_sprite = _tint(blob, theme.DRIFT_LIGHT)
        return self._glow_sprite

    # -- public --------------------------------------------------------------
    def frame(self, cd, hover=0.0, hero_alpha=1.0, hero_scale=1.0, hero_dy=0.0,
              drift=None, opacity=1.0):
        """Compose one displayable frame."""
        bucket = max(0, min(4, int(round(hover * 4))))
        at_rest = (hero_alpha > 0.996 and abs(hero_scale - 1.0) <= 0.002
                   and abs(hero_dy) < 0.01)

        if at_rest:
            # Overwhelmingly the common case: serve a fully baked frame.
            out = self._resting(cd, bucket)
            owned = False
            if drift is not None:
                out, owned = out.copy(), True
                self._apply_drift(out, drift)
            if opacity < 0.996:
                if not owned:
                    out = out.copy()
                out.putalpha(out.getchannel("A").point(
                    lambda v: int(v * opacity)))
            return out

        out = self._chrome_for(cd, bucket)
        owned = False                      # have we copied off the cached chrome?

        if drift is not None:
            out, owned = out.copy(), True
            self._apply_drift(out, drift)

        hero, cx, cy = self._hero_for(cd)
        if hero is not None and hero_alpha > 0.004:
            layer = hero
            if abs(hero_scale - 1.0) > 0.002:
                nw = max(1, int(round(layer.width * hero_scale)))
                nh = max(1, int(round(layer.height * hero_scale)))
                layer = layer.resize((nw, nh), Image.BICUBIC)
            if hero_alpha < 0.996:
                layer = layer.copy()
                layer.putalpha(layer.getchannel("A").point(
                    lambda v: int(v * hero_alpha)))
            if not owned:
                out, owned = out.copy(), True
            out.alpha_composite(
                layer,
                (int(round(cx - layer.width / 2.0)),
                 int(round(cy - layer.height / 2.0 + hero_dy * self.scale))))

        if opacity < 0.996:
            if not owned:
                out, owned = out.copy(), True
            out.putalpha(out.getchannel("A").point(lambda v: int(v * opacity)))
        return out

    def _apply_drift(self, canvas, t):
        """Slow wander of a soft highlight across the upper card. Very subtle."""
        sprite = self._glow()
        p = 2 * math.pi * t / theme.DRIFT_PERIOD
        gx = self.margin + self.card_w * (0.5 + 0.30 * math.sin(p)) - sprite.width / 2
        gy = self.margin + self.card_h * (0.20 + 0.13 * math.sin(p * 1.7 + 1.1)) \
            - sprite.height / 2
        gx, gy = int(round(gx)), int(round(gy))

        x0, y0 = max(0, gx), max(0, gy)
        x1 = min(self.width, gx + sprite.width)
        y1 = min(self.height, gy + sprite.height)
        if x1 <= x0 or y1 <= y0:
            return
        piece = sprite.crop((x0 - gx, y0 - gy, x1 - gx, y1 - gy))
        clip = self._clip_mask().crop((x0, y0, x1, y1))
        piece = piece.copy()
        piece.putalpha(ImageChops.multiply(piece.getchannel("A"), clip))
        canvas.alpha_composite(piece, (x0, y0))

    def tray_icon(self, cd, px=32):
        """A miniature of the widget for the notification area."""
        img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
        r = int(px * 0.28)
        mask = _rounded_mask((px, px), r)
        body = _vertical_rgb((px, px), (52, 54, 60), (16, 16, 19)).convert("RGBA")
        body.putalpha(mask)
        img = Image.alpha_composite(img, body)
        ring = ImageChops.multiply(_rounded_outline((px, px), r, 1.0), mask)
        img = Image.alpha_composite(img, _tint(ring.point(lambda v: v * 70 // 255),
                                               (255, 255, 255)))
        text = cd.hero if cd.state != "today" else "0"
        if len(text) > 3:
            text = text[:3]
        size = px * (0.62 if len(text) <= 2 else 0.46)
        ink = _ink(text, _font(size, 400, 10), 0)
        if ink is not None:
            img.alpha_composite(_tint(ink, (238, 240, 244)),
                                ((px - ink.width) // 2, (px - ink.height) // 2))
        return img
