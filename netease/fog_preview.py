"""Offline preview of the layered fog approximation (surface and cave)."""
from pathlib import Path
import sys
from PIL import Image, ImageDraw, ImageFont
_PACK = Path(__file__).resolve().parent / 'behavior_pack'
if str(_PACK) not in sys.path:
    sys.path.insert(0, str(_PACK))
from DioramaScripts import fog

ROOT = Path(__file__).resolve().parent


def _font(size):
    path = '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'
    try:
        return ImageFont.truetype(path, size, index=2)
    except Exception:
        return ImageFont.load_default()


def _surface_mask(w, h):
    mask = set()
    for y in range(h):
        for x in range(w):
            # An explored island with bays and a convex corner for rounding.
            dx, dy = (x - 26) / 19.0, (y - 23) / 13.0
            if dx * dx + dy * dy < 1.0 or (18 <= x <= 32 and 28 <= y <= 34):
                mask.add((x, y))
            elif 40 <= x <= 52 and 8 <= y <= 16:  # small detached islet
                mask.add((x, y))
    return mask


def _cave_mask(w, h):
    mask = set()
    # Narrow explored tunnels: the cave fog must keep them readable.
    for x in range(8, 56):
        mask.add((x, 24))
    for y in range(10, 39):
        mask.add((30, y))
    for x in range(18, 43):
        mask.add((x, 14))
    for y in range(26, 42):
        mask.add((45, y))
    return mask


def render(out=None, cell=4, label=True):
    w, h = 64, 48
    panels = []
    for title, cave, seconds, fast in [
            ('地表雾 · 时间 0s', False, 0.0, False),
            ('地表雾 · 300s 漂移', False, 300.0, False),
            ('洞穴雾（窄通道保持清晰）', True, 0.0, False),
            ('关闭雾效（中性暗底）', False, 0.0, True)]:
        field = fog.FogField(w, h, 0, 0, 4.0, cave, fast, seconds, unit=4,
                             rounded=not cave)
        mask = _cave_mask(w, h) if cave else _surface_mask(w, h)
        for x, y in mask:
            field.mark(x, y)
        pixels = []
        for y in range(h):
            for x in range(w):
                if (x, y) in mask:
                    # Known terrain placeholder (unrelated to fog colour).
                    pixels.append((92, 122, 86) if not cave else (80, 76, 72))
                elif title.startswith('关闭'):
                    pixels.append(fog.DARK)
                else:
                    # Map absolute cell coordinates: FogField x0=0/y0=0.
                    pixels.append(field.color(x, y))
        panels.append((title, pixels))
    sw, sh = w * cell, h * cell
    pad = 8
    label_h = 22 if label else 0
    out_w = (sw + pad) * 2 + pad
    out_h = (label_h + sh + pad) * 2 + pad
    canvas = Image.new('RGBA', (out_w, out_h), (12, 24, 31, 255))
    draw = ImageDraw.Draw(canvas)
    font = _font(12) if label else None
    for i, (title, pixels) in enumerate(panels):
        ox = pad + (i % 2) * (sw + pad)
        oy = pad + (i // 2) * (label_h + sh + pad)
        img = Image.new('RGB', (w, h))
        img.putdata(pixels)
        img = img.resize((sw, sh), Image.NEAREST)
        canvas.paste(img, (ox, oy + label_h))
        if label:
            draw.text((ox + 2, oy + 3), title, fill=(230, 245, 245, 255), font=font)
    target = Path(out) if out else ROOT / 'v06-fog.png'
    canvas.save(target)
    return target


if __name__ == '__main__':
    print(render())
