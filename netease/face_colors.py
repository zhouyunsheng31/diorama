"""Build-time Java resource tables: block face averages, models and biome tints.

Usage: python3 face_colors.py /path/to/client-26.3.jar

Generates behavior_pack/DioramaScripts/face_table.py with:
  FACES       texture name -> average RGB (linear-light weighted, alpha >= 26)
  BLOCK_FACES block name -> (top_face, side_face, tint_kind)
              a face is (base_rgb, tinted_rgb, tint_weight) as BlockLooks stores it
  BIOMES      biome short name -> (grass, foliage, dry_foliage, water) RGB

The target is the Java 26.3 client resource pack (not a Bedrock phone pack).
"""
from pathlib import Path
import io, sys, zipfile, re, json
from PIL import Image


def _linear(c):
    c /= 255.0
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def _encode(v):
    return int(.5 + 255 * (12.92 * v if v <= .0031308 else 1.055 * v ** (1 / 2.4) - .055))


LINEAR = [_linear(i) for i in range(256)]
DISPLAY = [_encode(i / 4095.0) for i in range(4096)]


def average(im):
    """Return (rgb, coverage) matching BlockLooks.spriteAverage (linear light)."""
    im = im.convert('RGBA')
    w, h = im.size
    weight = 0.0
    values = [0.0, 0.0, 0.0]
    visible = 0
    pixels = im.load()
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a < 26:
                continue
            wa = a / 255.0
            values[0] += LINEAR[r] * wa
            values[1] += LINEAR[g] * wa
            values[2] += LINEAR[b] * wa
            weight += wa
            visible += 1
    if weight == 0:
        return None, 0.0
    coverage = visible / float(w * h)
    return tuple(DISPLAY[min(4095, int(.5 + 4095 * v / weight))] for v in values), coverage


def avg(im):
    return average(im)[0]


def extract_tables(filename):
    with zipfile.ZipFile(filename) as z:
        names = set(z.namelist())
        textures = {}
        for entry in z.infolist():
            m = re.fullmatch(r'assets/minecraft/textures/block/([a-z0-9_]+)\.png', entry.filename)
            if not m or entry.file_size > 16777216:
                continue
            try:
                with Image.open(io.BytesIO(z.read(entry))) as image:
                    if max(image.size) > 4096:
                        continue
                    color, coverage = average(image)
                    if color:
                        textures[m[1]] = (color, coverage)
            except Exception:
                continue
        faces = dict((k, v[0]) for k, v in textures.items())
        blocks = parse_block_models(z, textures)
        biomes = parse_biomes(z)
    return faces, blocks, biomes


def extract(filename):
    return extract_tables(filename)[0]


# ---- block models -------------------------------------------------------

def _load_json(z, name):
    try:
        raw = z.read(name)
    except KeyError:
        return None
    try:
        return json.loads(raw.decode('utf8'))
    except Exception:
        return None


def _clean_id(value):
    if not isinstance(value, str):
        return None
    for prefix in ('minecraft:', 'block/', 'minecraft:block/'):
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value


def _resolve_model(z, model, cache):
    if not isinstance(model, str):
        return None
    key = _clean_id(model)
    if key in cache:
        return cache[key]
    cache[key] = None
    data = _load_json(z, 'assets/minecraft/models/block/%s.json' % key)
    if data is None:
        return None
    parent = _resolve_model(z, data.get('parent'), cache) if data.get('parent') else None
    out = {'textures': {}}
    if parent:
        out['textures'].update(parent.get('textures', {}))
        if 'elements' in parent:
            out['elements'] = parent['elements']
    for tex_name, tex in (data.get('textures') or {}).items():
        if isinstance(tex, str):
            out['textures'][tex_name] = tex
        elif isinstance(tex, dict) and isinstance(tex.get('sprite'), str):
            out['textures'][tex_name] = tex['sprite']
    if 'elements' in data:
        out['elements'] = data['elements']
    cache[key] = out
    return out


def _texture_name(model, ref):
    textures = model.get('textures', {})
    depth = 0
    while isinstance(ref, str) and ref.startswith('#') and depth < 16:
        ref = textures.get(ref[1:], '')
        depth += 1
    if isinstance(ref, dict):
        ref = ref.get('sprite')
    if not isinstance(ref, str) or not ref:
        return None
    return _clean_id(ref)


def _default_model(z, block):
    states = _load_json(z, 'assets/minecraft/blockstates/%s.json' % block)
    if states is None:
        # Most simple full-cube blocks have no blockstate file in 26.3: the
        # model manager falls back to block/<name>.
        if ('assets/minecraft/models/block/%s.json' % block) in z.namelist():
            return 'block/' + block
        return None
    if not isinstance(states, dict):
        return None
    variants = states.get('variants')
    if isinstance(variants, dict) and variants:
        keys = list(variants.keys())
        # Prefer an unrotated / plain variant; rotations do not change brick averages.
        def rank(key):
            if key in ('', 'normal'):
                return (0, key)
            if 'axis=y' in key or 'snowy=false' in key or 'half=bottom' in key:
                return (1, key)
            return (2, key)
        keys.sort(key=rank)
        entry = variants[keys[0]]
        if isinstance(entry, list):
            entry = entry[0] if entry else None
        if isinstance(entry, dict):
            model = entry.get('model')
            if model:
                return model
        return None
    parts = states.get('multipart')
    if isinstance(parts, list) and parts:
        # Only take the first unconditional part; fences etc. remain approximate.
        for part in parts:
            if isinstance(part, dict) and 'when' not in part:
                app = part.get('apply')
                if isinstance(app, list):
                    app = app[0] if app else None
                if isinstance(app, dict) and app.get('model'):
                    return app['model']
    return None


GRASS_TINTED = set(('grass_block', 'short_grass', 'tall_grass', 'fern', 'large_fern',
                    'bush', 'potted_fern', 'sugar_cane', 'pink_petals', 'wildflowers',
                    'tallgrass', 'grass_plant', 'grass'))
FOLIAGE_TINTED = set(('oak_leaves', 'jungle_leaves', 'acacia_leaves', 'dark_oak_leaves',
                      'vine', 'mangrove_leaves'))
DRY_TINTED = set(('leaf_litter',))
WATER_TINTED = set(('water', 'flowing_water', 'bubble_column', 'water_cauldron'))
# BlockColors constant tint sources (26.3): spruce/birch leaves, lily pad and stems.
CONSTANT_TINTS = {
    'spruce_leaves': (97, 153, 97),
    'birch_leaves': (128, 167, 85),
    'lily_pad': (32, 128, 48),
    'attached_melon_stem': (224, 199, 28),
    'attached_pumpkin_stem': (224, 199, 28),
}


def _add_face(face, texture_avg, tinted):
    if not texture_avg:
        return
    rgb, coverage = texture_avg
    if coverage <= 0:
        return
    # Accumulate in display space weighted by coverage like FaceColor.add (it
    # averages already encoded sprite averages).
    slot = 1 if tinted else 0
    bucket = face[slot]
    w = coverage
    for i in range(3):
        bucket[i] += rgb[i] * w
    bucket[3] += w
    if coverage > face[2]:
        face[2] = coverage


def _finish_face(face):
    base, tint, max_cov = face
    base_rgb = tuple(int(.5 + c / base[3]) for c in base[:3]) if base[3] else (0, 0, 0)
    tint_rgb = tuple(int(.5 + c / tint[3]) for c in tint[:3]) if tint[3] else (0, 0, 0)
    total = base[3] + tint[3]
    weight = round(tint[3] / total, 3) if total else 0.0
    return (base_rgb, tint_rgb, weight)


def parse_block_models(z, textures):
    blocks = {}
    cache = {}
    for entry in z.namelist():
        m = re.fullmatch(r'assets/minecraft/blockstates/([a-z0-9_]+)\.json', entry)
        if not m:
            continue
        name = m[1]
        model_name = _default_model(z, name)
        if not model_name:
            continue
        model = _resolve_model(z, model_name, cache)
        if not model:
            continue
        top = [[0., 0., 0., 0.], [0., 0., 0., 0.], 0.]
        side = [[0., 0., 0., 0.], [0., 0., 0., 0.], 0.]
        top_count = side_count = 0
        if not model.get('elements'):
            # Block entities and fluids have no geometry: BlockLooks uses the
            # particle sprite for both faces.
            particle = None
            for tex_name in ('particle',):
                texture_name = _texture_name(model, model.get('textures', {}).get(tex_name))
                if texture_name:
                    particle = textures.get(texture_name)
                    break
            if not particle:
                continue
            _add_face(top, particle, False)
            side = [list(top[0]), list(top[1]), top[2]]
            top_count = side_count = 1
            if name in WATER_TINTED:
                top[1] = list(top[0])
                side[1] = list(side[0])
                top_weight = 1.0
                tint_kind = 'water'
                blocks[name] = (_finish_face(top), _finish_face(side), tint_kind)
                # _finish_face computes weight from tint/base buckets; force 1.
                t, s_face, _ = blocks[name]
                blocks[name] = ((t[0], t[1], 1.0), (s_face[0], s_face[1], 1.0), tint_kind)
                continue
        for element in (model.get('elements') or []):
            if not isinstance(element, dict):
                continue
            faces = element.get('faces') or {}
            for direction, face in faces.items():
                if not isinstance(face, dict):
                    continue
                tex_ref = face.get('texture')
                if not isinstance(tex_ref, str):
                    continue
                texture_name = _texture_name(model, tex_ref)
                if not texture_name:
                    continue
                texture_avg = textures.get(texture_name)
                if not texture_avg:
                    continue
                tinted = face.get('tintindex') is not None
                if direction == 'up':
                    _add_face(top, texture_avg, tinted)
                    top_count += 1
                elif direction in ('south', 'north'):
                    # BlockLooks prefers SOUTH, else NORTH. Both share the
                    # same texture on cube-like models; add them once.
                    _add_face(side, texture_avg, tinted)
                    side_count += 1
        if not top_count and not side_count:
            continue
        if not top_count:
            top = [list(side[0]), list(side[1]), side[2]]
        if not side_count:
            side = [list(top[0]), list(top[1]), top[2]]
        if name in GRASS_TINTED:
            tint_kind = 'grass'
        elif name in FOLIAGE_TINTED:
            tint_kind = 'foliage'
        elif name in DRY_TINTED:
            tint_kind = 'dry_foliage'
        elif name in WATER_TINTED:
            tint_kind = 'water'
        elif name in CONSTANT_TINTS:
            tint_kind = ('const', CONSTANT_TINTS[name])
        else:
            tint_kind = None
        blocks[name] = (_finish_face(top), _finish_face(side), tint_kind)
    # Legacy Bedrock / test-world names that differ from Java 26.3 block ids.
    for alias, source in (('brick', 'bricks'), ('grass', 'grass_block')):
        if alias not in blocks and source in blocks:
            blocks[alias] = blocks[source]
    return blocks


# ---- biomes -------------------------------------------------------------

def _color(value, default=None):
    if value is None:
        return default
    if isinstance(value, int):
        return ((value >> 16) & 255, (value >> 8) & 255, value & 255)
    s = str(value).strip()
    if s.startswith('#'):
        s = s[1:]
    if len(s) == 6:
        try:
            n = int(s, 16)
            return ((n >> 16) & 255, (n >> 8) & 255, n & 255)
        except ValueError:
            pass
    return default


def _colormap(z, name):
    path = 'assets/minecraft/textures/colormap/%s.png' % name
    try:
        with Image.open(io.BytesIO(z.read(path))) as im:
            return im.convert('RGB').load()
    except Exception:
        return None


def _map_color(pixels, temp, downfall):
    """ColorMapColorUtil.get: humidity is multiplied by temperature."""
    t = max(0.0, min(1.0, float(temp)))
    h = max(0.0, min(1.0, float(downfall)))
    h *= t
    x = int((1.0 - t) * 255.0)
    y = int((1.0 - h) * 255.0)
    r, g, b = pixels[x, y]
    return (r, g, b)


def _dark_forest(color):
    r = (((color[0] & 0xFE) + 0x28) >> 1)
    g = (((color[1] & 0xFE) + 0x34) >> 1)
    b = (((color[2] & 0xFE) + 0x0A) >> 1)
    return (r, g, b)


def parse_biomes(z):
    maps = {}
    for name in ('grass', 'foliage', 'dry_foliage'):
        m = _colormap(z, name)
        if m is not None:
            maps[name] = m
    # Defaults when a colormap or biome file is missing (vanilla values).
    defaults = {'grass': (124, 189, 107), 'foliage': (91, 171, 71),
                'dry_foliage': (163, 113, 70), 'water': (0x3F, 0x76, 0xE4)}
    biomes = {}
    for entry in z.namelist():
        m = re.fullmatch(r'data/minecraft/worldgen/biome/([a-z0-9_]+)\.json', entry)
        if not m:
            continue
        data = _load_json(z, entry)
        if not isinstance(data, dict):
            continue
        temp = data.get('temperature', 0.8)
        downfall = data.get('downfall', 0.4)
        effects = data.get('effects') or {}
        grass = _color(effects.get('grass_color'))
        if grass is None:
            grass = _map_color(maps['grass'], temp, downfall) if 'grass' in maps else defaults['grass']
        modifier = str(effects.get('grass_color_modifier') or '').lower()
        if modifier == 'dark_forest':
            grass = _dark_forest(grass)
        elif modifier == 'swamp':
            # Vanilla picks one of two colours with a 2D noise field; use the
            # common bright swamp colour here.
            grass = (106, 112, 57)
        foliage = _color(effects.get('foliage_color'))
        if foliage is None:
            foliage = _map_color(maps['foliage'], temp, downfall) if 'foliage' in maps else defaults['foliage']
        dry = _color(effects.get('dry_foliage_color'))
        if dry is None:
            dry = _map_color(maps['dry_foliage'], temp, downfall) if 'dry_foliage' in maps else defaults['dry_foliage']
        water = _color(effects.get('water_color'), defaults['water'])
        biomes[m[1]] = (grass, foliage, dry, water)
    return biomes


def _write_table(path, faces, blocks, biomes):
    lines = ['# Generated from a Java 26.3 client JAR, no images.',
             '# FACES: texture averages; BLOCK_FACES: top/side model faces; BIOMES: tints.',
             'FACES = ' + repr(dict(sorted(faces.items()))),
             'BLOCK_FACES = ' + repr(dict(sorted(blocks.items()))),
             'BIOMES = ' + repr(dict(sorted(biomes.items()))),
             '']
    Path(path).write_text('\n'.join(lines), encoding='utf8')


if __name__ == '__main__':
    faces, blocks, biomes = extract_tables(sys.argv[1])
    if not faces:
        raise SystemExit('No Java block textures found')
    out = Path(__file__).parent / 'behavior_pack/DioramaScripts/face_table.py'
    _write_table(out, faces, blocks, biomes)
    print(len(faces), 'face averages;', len(blocks), 'block models;', len(biomes), 'biomes ->', out)
