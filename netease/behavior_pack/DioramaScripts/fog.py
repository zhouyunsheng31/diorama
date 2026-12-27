"""World-anchored visual approximation of Diorama's layered fog shader.

The original Fabric mod draws fog with a GLSL shader over unexplored map
areas: a tiling 3-channel noise field drifts along fixed directions, a height
field is marched in layers, and the known/unknown mask is blurred to soften
the edge. ModSDK UI images cannot run that shader, so this module reproduces
its look with per-pixel Python functions and a small deterministic noise LUT.
No engine imports; Python 2.7/3 compatible.
"""
from __future__ import division
from math import floor, log

C = 0.6427876097          # cos(50 deg) camera pitch
NOISE_PERIOD = 512.0
LUT_SIZE = 64

SURFACE_HEIGHT = 10.0
SURFACE_BLUR = 7.0
SURFACE_LIT = (247, 247, 252)
SURFACE_SHADE = (122, 140, 171)
CAVE_HEIGHT = 4.0
CAVE_BLUR = 2.5
CAVE_LIT = (61, 66, 84)
CAVE_SHADE = (9, 10, 14)
DARK = (16, 23, 30)

# Noise channels: coarse/medium/fine, matching FogTextures' 6/12/24 cells at
# 256px scaled to our 64px lookup table with a deterministic value lattice.
CHANNEL_CELLS = (6, 12, 24)
CHANNEL_SEEDS = (1, 31, 961)
CHANNEL_DRIFT = ((5.0, 2.0), (-8.0, 3.0), (13.0, -9.0))


def _hash01(x, y, seed):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    n = n ^ (n >> 16)
    return (n & 0xffffffff) / 4294967295.0


def _smooth(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def _value_noise(size, cells, seed):
    lattice = [_hash01(x, y, seed) for y in range(cells) for x in range(cells)]
    out = [0.0] * (size * size)
    inv = cells / float(size)
    for y in range(size):
        fy = y * inv
        y0 = int(fy)
        ty = _smooth(fy - y0)
        r0 = (y0 % cells) * cells
        r1 = ((y0 + 1) % cells) * cells
        for x in range(size):
            fx = x * inv
            x0 = int(fx)
            tx = _smooth(fx - x0)
            x1 = (x0 + 1) % cells
            x0 %= cells
            top = lattice[r0 + x0] + (lattice[r0 + x1] - lattice[r0 + x0]) * tx
            bot = lattice[r1 + x0] + (lattice[r1 + x1] - lattice[r1 + x0]) * tx
            out[y * size + x] = top + (bot - top) * ty
    return out


def _build_noise():
    channels = []
    for cells, seed in zip(CHANNEL_CELLS, CHANNEL_SEEDS):
        a = _value_noise(LUT_SIZE, cells, seed)
        b = _value_noise(LUT_SIZE, cells * 2, seed * 31 + 7)
        channels.append([a[i] * 0.7 + b[i] * 0.3 for i in range(LUT_SIZE * LUT_SIZE)])
    return tuple(channels)


NOISE = _build_noise()
# Last few blurred knownness masks, keyed by the exact mask bytes and blur
# parameters. A stationary fog refresh or repeated mask reuses the soft grid.
_SOFT_CACHE = {}


def _channel(ch, x, y):
    lut = NOISE[ch]
    fx = (x % 1.0) * LUT_SIZE
    fy = (y % 1.0) * LUT_SIZE
    x0 = int(fx) % LUT_SIZE
    y0 = int(fy) % LUT_SIZE
    x1 = (x0 + 1) % LUT_SIZE
    y1 = (y0 + 1) % LUT_SIZE
    tx = fx - int(fx)
    ty = fy - int(fy)
    r0 = y0 * LUT_SIZE
    r1 = y1 * LUT_SIZE
    top = lut[r0 + x0] + (lut[r0 + x1] - lut[r0 + x0]) * tx
    bot = lut[r1 + x0] + (lut[r1 + x1] - lut[r1 + x0]) * tx
    return top + (bot - top) * ty


def layer_noise(u, v, period, seconds):
    """Noise in 0..1 at map point (u,v) for one map-unit period."""
    x = u / period
    y = v / period
    t = seconds / 1200.0
    r = _channel(0, x + CHANNEL_DRIFT[0][0] * t, y + CHANNEL_DRIFT[0][1] * t)
    g = _channel(1, x + CHANNEL_DRIFT[1][0] * t, y + CHANNEL_DRIFT[1][1] * t)
    b = _channel(2, x + CHANNEL_DRIFT[2][0] * t, y + CHANNEL_DRIFT[2][1] * t)
    return r * 0.55 + g * 0.30 + b * 0.15


def noise_at(u, v, steps, frac, seconds):
    # Shader: coarse period = NOISE_PERIOD * 2^(steps+1); mix with the
    # half-period (n*2) fine noise by the fractional zoom step.
    base = NOISE_PERIOD * (2.0 ** (steps + 1))
    n_u = u / base
    n_v = v / base
    if frac <= 0.0:
        return _layer_sub(n_u * 2.0, n_v * 2.0, seconds)
    fine = _layer_sub(n_u * 2.0, n_v * 2.0, seconds)
    coarse = _layer_sub(n_u, n_v, seconds)
    return fine + (coarse - fine) * frac


def _layer_sub(x, y, seconds):
    t = seconds / 1200.0
    r = _channel(0, x + CHANNEL_DRIFT[0][0] * t, y + CHANNEL_DRIFT[0][1] * t)
    g = _channel(1, x + CHANNEL_DRIFT[1][0] * t, y + CHANNEL_DRIFT[1][1] * t)
    b = _channel(2, x + CHANNEL_DRIFT[2][0] * t, y + CHANNEL_DRIFT[2][1] * t)
    return r * 0.55 + g * 0.30 + b * 0.15


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def smoothstep(a, b, x):
    if a == b:
        return 0.0 if x < a else 1.0
    t = clamp((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def mix(a, b, w):
    return (int(a[0] + (b[0] - a[0]) * w + .5),
            int(a[1] + (b[1] - a[1]) * w + .5),
            int(a[2] + (b[2] - a[2]) * w + .5))


def thickness_from(known, n, height):
    unknown = 1.0 - known
    edge = smoothstep(0.0, 0.35, unknown)
    amount = smoothstep(0.12, 0.75, unknown + (n - 0.5) * 1.5 * edge)
    return height * amount * (0.45 + 0.75 * n)


def scale_params(scale, unit):
    """Return (steps, fraction, fog_scale) matching MapViewport's scaleLog."""
    zoom = max(1e-9, unit / float(scale))
    ratio = max(1.0, 2.0 / zoom)
    value = min(7.99, log(ratio, 2))
    steps = floor(value)
    frac = int(floor((value - steps) * 16.0)) / 16.0
    return steps, frac, 2.0 ** (steps + frac)


def _shade_layers(thickness, height, fast, fog_scale, probe_thickness=None):
    """Return a list of thicknesses? no: kept simple; core loop is in FogField."""
    raise NotImplementedError


def _composite(alpha, color, shade, lit):
    if alpha > 0.02:
        return (int(clamp(color[0] / alpha, 0, 255) + .5),
                int(clamp(color[1] / alpha, 0, 255) + .5),
                int(clamp(color[2] / alpha, 0, 255) + .5))
    return mix(shade, lit, 0.7)


class FogField(object):
    """Per-frame screen-cell fog field over a view grid.

    The grid marks which view cells contain map data. It is blurred once
    (lazily, after the known tiles are filled) into a soft knownness field,
    then each unknown cell evaluates the layer model in constant time.
    """
    def __init__(self, w, h, x0, y0, scale, cave, fast, seconds, unit=4,
                 rounded=True):
        self.w, self.h = w, h
        self.x0, self.y0 = x0, y0
        self.scale = float(scale)
        self.cave = bool(cave)
        self.fast = bool(fast)
        self.seconds = seconds
        self.rounded = rounded and not cave
        self.grid = bytearray(w * h)
        self.soft = None
        self.steps, self.frac, self.fog_scale = scale_params(scale, unit)
        self.height = CAVE_HEIGHT if cave else SURFACE_HEIGHT
        self.blur = CAVE_BLUR if cave else SURFACE_BLUR
        self.lit = CAVE_LIT if cave else SURFACE_LIT
        self.shade = CAVE_SHADE if cave else SURFACE_SHADE
        self.th = {}
        self.noise_base = NOISE_PERIOD * (2.0 ** (self.steps + 1))
        t = seconds / 1200.0
        self.drift = tuple((dx2 * t, dy2 * t) for dx2, dy2 in CHANNEL_DRIFT)

    def mark(self, gx, gy):
        cx = gx - self.x0
        cy = gy - self.y0
        if 0 <= cx < self.w and 0 <= cy < self.h:
            self.grid[cy * self.w + cx] = 1

    def mark_abs(self, gx, gy, known=True):
        if known:
            self.mark(gx, gy)

    def mark_tile(self, tx, ty, data, edge=4):
        # data order: i outer, j inner (see Board.fill)
        w, h = self.w, self.h
        grid = self.grid
        gx0 = tx * edge - self.x0
        gy0 = ty * edge - self.y0
        if gx0 >= w or gy0 >= h or gx0 + edge <= 0 or gy0 + edge <= 0:
            return
        # Fast path: completely known tile (the common case). Use row slice
        # assignments instead of 16 method calls per tile.
        all_known = True
        for p in data:
            if p[1] is None:
                all_known = False
                break
        if all_known and gx0 >= 0 and gy0 >= 0 and gx0 + edge <= w and gy0 + edge <= h:
            row = b'\x01' * edge
            for j in range(edge):
                at = (gy0 + j) * w + gx0
                grid[at:at + edge] = row
            return
        n = 0
        for i in range(edge):
            cx = gx0 + i
            if cx < 0 or cx >= w:
                n += edge
                continue
            for j in range(edge):
                p = data[n]
                n += 1
                if p[1] is not None:
                    cy = gy0 + j
                    if 0 <= cy < h:
                        grid[cy * w + cx] = 1

    @staticmethod
    def _blur(data, w, h, radius):
        if radius < 1:
            return [v / 255.0 for v in data]
        span = 2 * radius + 1
        lead = [0.0] * radius
        tail = [0.0] * (radius + 1)
        # Same adds and drops in the same order as the window slide, with
        # zero padding replacing per-cell bounds checks and contiguous rows
        # for both passes (column vectors via transpose).
        hrows = []
        for y in range(h):
            base = y * w
            row = lead + data[base:base + w] + tail
            total = 0.0
            for k in range(span):
                total += row[k]
            outrow = [0.0] * w
            for x in range(w):
                outrow[x] = total / span
                total += row[x + span]
                total -= row[x]
            hrows.append(outrow)
        cols = list(zip(*hrows))
        vcols = []
        for col in cols:
            row = lead + list(col) + tail
            total = 0.0
            for k in range(span):
                total += row[k]
            outcol = [0.0] * h
            for y in range(h):
                outcol[y] = total / span
                total += row[y + span]
                total -= row[y]
            vcols.append(outcol)
        out = []
        for tup in zip(*vcols):
            out.extend(tup)
        return out

    def _build_soft(self):
        w, h = self.w, self.h
        mask = self.grid
        if not any(mask):
            # Both blur passes are exactly zero on an unexplored screen.
            self.soft = [0.0] * (w * h)
            return
        if not mask.count(0):
            # Uniform known mask blurs to exactly 1.0 at every cell.
            self.soft = [1.0] * (w * h)
            return
        cache_key = (w, h, bytes(mask), bool(self.rounded), self.cave,
                     self.fast, self.blur, self.scale)
        cached = _SOFT_CACHE.get(cache_key)
        if cached is not None:
            self.soft = cached
            return
        if self.rounded and w > 2 and h > 2:
            # Round known corners off: a known cell with fewer than three
            # known 4-neighbours becomes a corner pixel; fog may grow there.
            rounded = bytearray(mask)
            for y in range(1, h - 1):
                row = y * w
                for x in range(1, w - 1):
                    idx = row + x
                    if mask[idx]:
                        n = mask[idx - 1] + mask[idx + 1] + mask[idx - w] + mask[idx + w]
                        if n < 3:
                            rounded[idx] = 0
            mask = rounded
        scaled = [v * 255.0 for v in mask]
        r = max(1, int(round(self.blur / max(1e-9, self.scale))))
        base = self._blur(scaled, w, h, r)
        if not self.cave and not self.fast:
            wide = self._blur(scaled, w, h, max(1, round(self.blur * 2.4 / self.scale)))
            soft = [0.5 * (a + b) / 255.0 for a, b in zip(base, wide)]
        else:
            soft = [a / 255.0 for a in base]
        if len(_SOFT_CACHE) >= 16:
            _SOFT_CACHE.clear()
        _SOFT_CACHE[cache_key] = soft
        self.soft = soft

    def _soft_at(self, cx, cy):
        if 0 <= cx < self.w and 0 <= cy < self.h:
            return self.soft[cy * self.w + cx]
        return 0.0

    def thickness_cell(self, gx, gy):
        key = (gx, gy)
        cached = self.th.get(key)
        if cached is not None:
            return cached
        if self.soft is None:
            self._build_soft()
        cx = gx - self.x0
        cy = gy - self.y0
        known = self._soft_at(cx, cy)
        u = (gx + 0.5) * self.scale
        v = (gy + 0.5) * self.scale
        n = noise_at(u, v, self.steps, self.frac, self.seconds)
        value = thickness_from(known, n, self.height)
        self.th[key] = value
        return value

    def color(self, gx, gy):
        """Fast world-anchored fog colour for an unknown cell.

        The full shader layer model is far too slow to run per cell on a
        phone every time the map refreshes. Use a two-channel noise lookup
        for the drifting fog banks and tint it toward the lit mist near the
        explored edge; O(1) per cell.
        """
        if self.soft is None:
            self._build_soft()
        cx = gx - self.x0
        cy = gy - self.y0
        known = self.soft[cy * self.w + cx] if 0 <= cx < self.w and 0 <= cy < self.h else 0.0
        scale = self.scale
        base = self.noise_base
        x = (gx + 0.5) * scale / base
        y = (gy + 0.5) * scale / base
        d0x, d0y = self.drift[0]
        fx = (x + d0x) % 1.0 * LUT_SIZE
        fy = (y + d0y) % 1.0 * LUT_SIZE
        x0 = int(fx) % LUT_SIZE
        y0 = int(fy) % LUT_SIZE
        tx = fx - int(fx)
        ty = fy - int(fy)
        lut = NOISE[0]
        r0 = y0 * LUT_SIZE
        r1 = ((y0 + 1) % LUT_SIZE) * LUT_SIZE
        x1 = (x0 + 1) % LUT_SIZE
        top = lut[r0 + x0] + (lut[r0 + x1] - lut[r0 + x0]) * tx
        bot = lut[r1 + x0] + (lut[r1 + x1] - lut[r1 + x0]) * tx
        n1 = top + (bot - top) * ty
        d1x, d1y = self.drift[1]
        fx = (x + d1x) % 1.0 * LUT_SIZE
        fy = (y + d1y) % 1.0 * LUT_SIZE
        x0 = int(fx) % LUT_SIZE
        y0 = int(fy) % LUT_SIZE
        tx = fx - int(fx)
        ty = fy - int(fy)
        lut = NOISE[1]
        r0 = y0 * LUT_SIZE
        r1 = ((y0 + 1) % LUT_SIZE) * LUT_SIZE
        x1 = (x0 + 1) % LUT_SIZE
        top = lut[r0 + x0] + (lut[r0 + x1] - lut[r0 + x0]) * tx
        bot = lut[r1 + x0] + (lut[r1 + x1] - lut[r1 + x0]) * tx
        n2 = top + (bot - top) * ty
        n = n1 * 0.62 + n2 * 0.38
        if self.fast:
            n = n * 0.85 + 0.075
        w = clamp(0.42 + 0.58 * n - known * 0.45)
        shade, lit = self.shade, self.lit
        r = int(shade[0] + (lit[0] - shade[0]) * w + .5)
        g = int(shade[1] + (lit[1] - shade[1]) * w + .5)
        b = int(shade[2] + (lit[2] - shade[2]) * w + .5)
        # Clamp to valid byte range (palette already inside, keep defensive).
        return (0 if r < 0 else 255 if r > 255 else r,
                0 if g < 0 else 255 if g > 255 else g,
                0 if b < 0 else 255 if b > 255 else b)


def sample_point(u, v, scale, cave, fast, seconds, unit=4, known=0.0):
    """Standalone fog colour for a map point with fixed knownness (coarse cover)."""
    steps, frac, fog_scale = scale_params(scale, unit)
    height = CAVE_HEIGHT if cave else SURFACE_HEIGHT
    lit = CAVE_LIT if cave else SURFACE_LIT
    shade = CAVE_SHADE if cave else SURFACE_SHADE
    layers = 2 if fast else 4

    def th_at(uu, vv):
        n = noise_at(uu, vv, steps, frac, seconds)
        return thickness_from(known, n, height)

    th_here = th_at(u, v)
    r = g = b = 0.0
    alpha = 0.0
    probe_u = -9.0 * fog_scale
    probe_v = -3.6 * fog_scale
    for i in range(layers):
        h = height * (1.0 - (i + 0.5) / layers)
        gv = v + h * C
        th = th_at(u, gv)
        a = smoothstep(h - 1.4, h + 1.4, th)
        if a <= 0.002:
            continue
        occ = 0.0
        if not fast:
            toward = th_at(u + probe_u, gv + probe_v)
            occ = clamp((toward - th) / height * 2.2)
        light = clamp(0.2 + 0.7 * (h / height) + 0.3 - occ * 0.7)
        lc = (shade[0] + (lit[0] - shade[0]) * light,
              shade[1] + (lit[1] - shade[1]) * light,
              shade[2] + (lit[2] - shade[2]) * light)
        la = a * (0.85 if fast else 0.62)
        inv = 1.0 - alpha
        r += inv * la * lc[0]
        g += inv * la * lc[1]
        b += inv * la * lc[2]
        alpha += inv * la
        if alpha > 0.985:
            break
    floor_fog = smoothstep(0.5, 2.5, th_here)
    if floor_fog > 0.0:
        inv = 1.0 - alpha
        r += inv * floor_fog * shade[0]
        g += inv * floor_fog * shade[1]
        b += inv * floor_fog * shade[2]
        alpha += inv * floor_fog
    return _composite(alpha, (r, g, b), shade, lit)
