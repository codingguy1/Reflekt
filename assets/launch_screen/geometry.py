"""Wordmark geometry: the angular REFLEKT letterforms, as GLSL distance functions.

Each letter is a list of straight strokes (centre-line start, end), so the shader
stays cheap and the K can be drawn stroke by stroke.
"""

STROKE = 0.1  # half thickness
TOP = 0.7
GAP = 0.27

_LETTERS = {
    "R": (0.98, [
        ((0.1, -0.8), (0.1, 0.8)),
        ((0.0, 0.6), (0.98, 0.6)),
        ((0.88, 0.7), (0.88, -0.18)),
        ((0.0, -0.08), (0.98, -0.08)),
        ((0.46, -0.08), (0.92, -0.86)),
    ]),
    "E": (0.82, [
        ((0.1, -0.8), (0.1, 0.8)),
        ((0.0, 0.6), (0.82, 0.6)),
        ((0.0, 0.0), (0.7, 0.0)),
        ((0.0, -0.6), (0.82, -0.6)),
    ]),
    "F": (0.78, [
        ((0.1, -0.8), (0.1, 0.8)),
        ((0.0, 0.6), (0.78, 0.6)),
        ((0.0, 0.0), (0.66, 0.0)),
    ]),
    "L": (0.72, [
        ((0.1, -0.8), (0.1, 0.8)),
        ((0.0, -0.6), (0.72, -0.6)),
    ]),
    "K": (1.02, []),  # drawn live in the shader
    "T": (0.92, [
        ((0.0, 0.6), (0.92, 0.6)),
        ((0.46, -0.8), (0.46, 0.8)),
    ]),
}

LETTERS = _LETTERS
WORD = "REFLEKT"
K_INDEX = WORD.index("K")

# K stroke anchors, in the K's own coordinates. Strokes grow out of the junction.
K_WIDTH = _LETTERS["K"][0]
K_STEM_X = 0.1
# The K is a mirror diagram: the stem is the mirror, and the arm and leg are the two
# rays meeting at one point on its right side, at equal angles.
K_JUNCTION = (0.2, 0.0)
K_ARM_START = (0.14, -0.0644)
K_ARM_END = (1.02, 0.88)
K_LEG_START = (0.14, 0.0644)
K_LEG_END = (1.02, -0.88)
K_RAY_X = 0.82  # ray direction away from the junction
K_RAY_Y = 0.88

_total = sum(_LETTERS[c][0] for c in WORD) + GAP * (len(WORD) - 1)
OFFSETS = []
_x = -_total / 2
for _c in WORD:
    OFFSETS.append(_x)
    _x += _LETTERS[_c][0] + GAP
WIDTHS = [_LETTERS[c][0] for c in WORD]
CENTERS = [o + w / 2 for o, w in zip(OFFSETS, WIDTHS)]
HALF_WIDTH = _total / 2


def k_world(local, z=0.0):
    """Map a point in K-local coordinates to world space (before lunge and tilt)."""
    return (OFFSETS[K_INDEX] + local[0], local[1], z)


def _glsl_letter_fn(index, char):
    width, strokes = _LETTERS[char]
    lines = [f"float letter{index}(vec2 p) {{", "  float d = 1e5;"]
    for a, b in strokes:
        lines.append(
            f"  d = min(d, stroke(p, vec2({a[0]:.3f},{a[1]:.3f}), vec2({b[0]:.3f},{b[1]:.3f})));"
        )
    lines += ["  return max(d, abs(p.y) - TOP);", "}"]
    return "\n".join(lines)


def _glsl_map_block():
    lines = []
    for i, char in enumerate(WORD):
        if i == K_INDEX:
            continue
        width = WIDTHS[i]
        lines.append(f"""
  {{
    vec3 q = p - vec3({OFFSETS[i]:.4f}, 0.0, uLZ[{i}]);
    float bound = sdBox(q - vec3({width / 2:.4f}, 0.0, 0.0), vec3({width / 2 + 0.03:.4f}, TOP + 0.03, DEPTH + 0.03));
    if (bound < m.x) {{
      float d = extrude(letter{i}(q.xy), q.z);
      if (d < m.x) m = vec2(d, {i}.0);
    }}
  }}""")
    return "\n".join(lines)


def glsl_defines():
    fns = "\n".join(
        _glsl_letter_fn(i, c) for i, c in enumerate(WORD) if i != K_INDEX
    )
    constants = f"""
const float STROKE = {STROKE};
const float TOP = {TOP};
const float K_X = {OFFSETS[K_INDEX]:.4f};
const float K_W = {K_WIDTH:.4f};
const vec2 K_J = vec2({K_JUNCTION[0]}, {K_JUNCTION[1]});
const vec2 K_ARM_A = vec2({K_ARM_START[0]}, {K_ARM_START[1]});
const vec2 K_ARM_B = vec2({K_ARM_END[0]}, {K_ARM_END[1]});
const vec2 K_LEG_A = vec2({K_LEG_START[0]}, {K_LEG_START[1]});
const vec2 K_LEG_B = vec2({K_LEG_END[0]}, {K_LEG_END[1]});
const float K_STEM_X = {K_STEM_X};
"""
    return constants, fns, _glsl_map_block()
