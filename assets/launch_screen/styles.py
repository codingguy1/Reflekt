"""The launch animations.

The K is drawn as a mirror diagram. Its stem is on screen from the start. Light strikes
the stem's side and reflects, and those two rays of pure light form the arm and leg.
After a moment the K fades into solid 3D and comes forward. The styles differ in what
carries the light and where it enters from.

Each style turns (elapsed time, pointer, clicks) into shader uniforms. Time always
advances through `update`, so the same inputs replay identically for video capture.
"""

import math
from collections import deque

from . import geometry as g

N = len(g.WORD)
KI = g.K_INDEX
FLOOR_Y = -0.72
CAM_Z = 8.2
FOCAL = 2.9
K_FORWARD = 0.62
K_FACE_Z = 0.16


def clamp01(x):
    return max(0.0, min(1.0, x))


def smooth(a, b, x):
    if a == b:
        return 1.0 if x >= b else 0.0
    u = clamp01((x - a) / (b - a))
    return u * u * (3 - 2 * u)


def overshoot(x):
    """Settles at 1 after a springy overshoot."""
    x = max(0.0, x)
    return 1 - math.exp(-5.5 * x) * math.cos(10.0 * x)


def add(a, b):
    return tuple(p + q for p, q in zip(a, b))


def sub(a, b):
    return tuple(p - q for p, q in zip(a, b))


def scale(a, s):
    return tuple(p * s for p in a)


def mix3(a, b, s):
    return tuple(p + (q - p) * s for p, q in zip(a, b))


def path_position(keys, t):
    """Position along arcs. Each key is (time, x, y, z, arc height on arrival).

    An arc of None means a fall from the previous key, accelerating under gravity.
    """
    if t <= keys[0][0]:
        return keys[0][1:4]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= t < b[0]:
            s = (t - a[0]) / (b[0] - a[0])
            x = a[1] + (b[1] - a[1]) * s
            z = a[3] + (b[3] - a[3]) * s
            if b[4] is None:
                y = a[2] + (b[2] - a[2]) * s * s
            else:
                y = a[2] + (b[2] - a[2]) * s + 4 * b[4] * s * (1 - s)
            return (x, y, z)
    return keys[-1][1:4]


class KReveal:
    """The light's route over the K, and the timing of the fade to solid.

    mode "arm":   light arrives along the arm's line and reflects down the leg.
    mode "leg":   light skims the floor, climbs the leg's line and reflects up the arm.
    mode "burst": light strikes head-on from the front and both rays leave together.
    """

    def __init__(self, hit, radius, mode="arm", arrive_arc=0.0):
        kx = g.OFFSETS[KI]
        floor = FLOOR_Y + radius
        unit = 1 / math.hypot(g.K_RAY_X, g.K_RAY_Y)
        ux, uy = g.K_RAY_X * unit, g.K_RAY_Y * unit
        jx = kx + g.K_JUNCTION[0]

        def on_ray(y, sign):
            """Point on the arm (+1) or leg (-1) line at height y."""
            return (jx + g.K_RAY_X * abs(y) / g.K_RAY_Y, sign * abs(y), 0.0)

        self.mode = mode
        self.hit = hit
        self.junction = (jx, 0.0, 0.0)
        self.arm_tip = on_ray(g.TOP, 1)
        self.leg_foot = on_ray(FLOOR_Y, -1)
        self.far = (jx + ux * 9.0, uy * 9.0, 0.0)
        self.orb_far = (self.far[0] + radius, self.far[1], 0.0)
        orb_j = (jx + radius, 0.0, 0.0)
        orb_foot = on_ray(floor, -1)
        orb_tip = on_ray(g.TOP, 1)

        if mode == "arm":
            self.finish = hit + 0.4
            keys = [(hit, *orb_j, arrive_arc), (self.finish, *orb_foot, 0.0)]
            landing_arc = 0.12
        elif mode == "leg":
            self.foot_time = hit - 0.35
            self.finish = hit + 0.35
            keys = [(self.foot_time, *orb_foot, arrive_arc), (hit, *orb_j, 0.0), (self.finish, *orb_tip, 0.0)]
            landing_arc = None
        else:
            self.finish = hit + 0.4
            keys = [(hit, *orb_j, arrive_arc), (self.finish, *orb_tip, 0.0)]
            landing_arc = None

        f = self.finish
        keys += [
            (f + 0.38, kx + 1.05, floor, 0.5, landing_arc),
            (f + 0.88, kx + 0.75, floor, 0.9, 0.22),
            (f + 1.28, kx + 0.55, floor, 1.1, 0.11),
            (f + 1.53, kx + 0.45, floor, 1.2, 0.05),
        ]
        self.keys = keys
        self.rest = f + 1.53
        self.rest_position = keys[-1][1:4]
        self.floor_times = [k[0] for k in keys if k[2] == floor]
        self.trim_end = f + 0.5  # the rays shrink back to the K's own size
        self.solid_start = f + 1.05  # the K of light holds on its own until here
        self.solid_end = self.solid_start + 0.95

    def rays(self, t, orb):
        """Each ray as (start, end, strength) at time t."""
        trim = smooth(self.finish, self.trim_end, t)
        out_end = mix3(self.far, self.arm_tip, trim)
        j, foot = self.junction, self.leg_foot
        grow = clamp01((t - self.hit) / (self.finish - self.hit))
        rays = []
        if self.mode == "arm":
            rays.append((out_end, orb if t < self.hit else j, 1.0))
            if t >= self.hit:
                rays.append((j, mix3(j, foot, grow), 1.0))
        elif self.mode == "leg":
            if t < self.hit and t >= self.foot_time:
                rays.append((foot, orb, 1.0))
            elif t >= self.hit:
                rays.append((foot, j, 1.0))
                rays.append((j, mix3(j, self.far, grow * 0.35) if t < self.finish else out_end, 1.0))
        elif t >= self.hit:
            rays.append((j, mix3(j, self.arm_tip, grow), 1.0))
            rays.append((j, mix3(j, foot, grow), 1.0))
        return rays

    def hits(self):
        """(time, position) of each flash along the way."""
        end = self.leg_foot if self.mode == "arm" else self.arm_tip
        return [(self.hit, self.junction), (self.finish, end)]

    def surface_hit_times(self):
        return [self.hit]


class Style:
    name = ""
    base = (0.02, 0.02, 0.022)
    gloss = 1.0
    env_tint = (1.0, 1.0, 1.0)
    env_i = 0.5
    floor = (0.012, 0.012, 0.014)
    floor_mirror = 0.55
    bg = (0.0, 0.0, 0.0)
    light_pos = (-3.0, 4.0, 4.0)
    light_col = (1.0, 1.0, 1.0)
    pointer_col = (0.0, 0.0, 0.0)
    camera_sway = 0.6
    orb_col = (1.0, 1.0, 1.0)
    orb_bright = 1.0
    orb_radius = 0.05
    resting_lit = 0.32
    spark_strength = 0.34
    route_hit = 1.05
    route_mode = "arm"
    arrive_arc = 0.0
    ray_strength = 1.1

    def __init__(self):
        self.t = 0.0
        self.pointer = (0.0, 0.0)
        self.smooth_pointer = (0.0, 0.0)
        self.aspect = 16 / 9
        self.lz = [0.0] * N
        self.lz_v = [0.0] * N
        self.lit = [self.resting_lit] * N
        self.lit[KI] = 1.0
        self.tints = [(1.0, 1.0, 1.0)] * N
        self.k_solid = 0.0
        self.kz = 0.0
        self.ball = (0.0, 0.0, 0.0, 0.0)
        self.ball_radii = (1.0, 1.0, 1.0)
        self.rings = []
        self.beams = []
        self.spark = (0.0, 0.0, 0.0, 0.0)
        self.spark_col = self.orb_col
        self.k_hide = 0.0
        self.k_holo = 0.0
        self.k_scan = 1.0
        self.route = KReveal(self.route_hit, self.orb_radius, self.route_mode, self.arrive_arc)
        self.duration = max(self.route.rest, self.route.solid_end)
        self.keys = self.entry_keys() + self.route.keys
        self.orb_pos = self.keys[0][1:4]
        self.detour = None  # a click-triggered flight for the light
        self.detour_hit = None

    def entry_keys(self):
        """Where the light starts. By default, far out along the arm's line."""
        return [(0.0, *self.route.orb_far, 0.0)]

    def pointer_world(self, z=0.0):
        mx, my = self.smooth_pointer
        reach = (CAM_Z - z) / FOCAL
        return (mx * self.aspect * reach, my * reach + 0.05, z)

    def k_rotation(self):
        mx, my = self.smooth_pointer
        settled = smooth(self.duration - 1.5, self.duration, self.t)
        return (-mx * 0.38 * settled, my * 0.26 * settled)

    def k_centre(self):
        return (g.OFFSETS[KI] + g.K_WIDTH / 2, 0.0, self.kz)

    def k_point(self, local, z=K_FACE_Z):
        """K-local (x, y) to world, including lunge and tilt."""
        q = (local[0] - g.K_WIDTH / 2, local[1], z)
        yaw, pitch = self.k_rotation()
        cp, sp = math.cos(pitch), math.sin(pitch)
        y1 = cp * q[1] - sp * q[2]
        z1 = sp * q[1] + cp * q[2]
        cy, sy = math.cos(yaw), math.sin(yaw)
        x2 = cy * q[0] - sy * z1
        z2 = sy * q[0] + cy * z1
        return add(self.k_centre(), (x2, y1, z2))

    def letter_at(self, x):
        """Index of the letter nearest world x."""
        return min(range(N), key=lambda i: abs(g.CENTERS[i] - x))

    def kick_letter(self, i, amount):
        self.lz_v[i] += amount

    def _step_letter_springs(self, dt):
        for i in range(N):
            acceleration = -60.0 * self.lz[i] - 9.0 * self.lz_v[i]
            self.lz_v[i] += acceleration * dt
            self.lz[i] += self.lz_v[i] * dt

    def finished(self):
        return self.t >= self.duration

    def click(self, mx, my):
        """After the intro, the light flies to the clicked letter and comes home."""
        if not self.finished():
            return
        reach = CAM_Z / FOCAL
        x = mx * self.aspect * reach
        i = self.letter_at(x)
        target = (g.CENTERS[i], max(min(my * reach + 0.05, 0.6), -0.55), K_FACE_Z + self.orb_radius + 0.03)
        rest = self.route.rest_position
        start = self.t
        self.detour = [
            (start, *self.orb_pos, 0.0),
            (start + 0.42, *target, 0.28),
            (start + 0.98, *rest, 0.3),
        ]
        self.detour_hit = (start + 0.42, i, target)

    def _idle_position(self):
        """Once home, the light keeps making small, slow bounces."""
        x, y, z = self.route.rest_position
        return (x, y + abs(math.sin((self.t - self.duration) * 2.1)) * 0.13, z)

    def _orb_position(self):
        if self.detour:
            if self.t < self.detour[-1][0]:
                return path_position(self.detour, self.t)
            self.detour = None
        if self.finished():
            return self._idle_position()
        return path_position(self.keys, self.t)

    def _step_detour_hit(self):
        if self.detour_hit and self.t >= self.detour_hit[0]:
            _, i, target = self.detour_hit
            self.kick_letter(i, -2.6)
            self.detour_flash = (self.t, target)
            self.detour_hit = None

    detour_flash = None

    def _light_the_k(self):
        """The rays stay pure light, then give way as the K fades in solid."""
        r = self.route
        t = self.t
        self.k_solid = smooth(r.solid_start, r.solid_end, t)
        fade = 1 - smooth(r.solid_start, r.solid_start + 0.75, t)
        self.beams = []
        if fade > 0:
            z = (0.0, 0.0, self.kz)
            for i, (a, b, strength) in enumerate(r.rays(t, self.orb_pos)):
                shimmer = 0.86 + 0.14 * math.sin(t * 6.0 + i * 2.1)
                self.beams.append((add(a, z), add(b, z), scale(self.orb_col, self.ray_strength * strength * shimmer * fade)))

    def _lunge(self, start):
        self.kz = K_FORWARD * overshoot((self.t - start) * 1.1) if self.t > start else 0.0

    def _wake_word(self, start):
        """Light spreads out from the K to both ends of the word."""
        for i in range(N):
            if i != KI:
                delay = abs(i - KI) * 0.08
                self.lit[i] = self.resting_lit + (1 - self.resting_lit) * smooth(start + delay, start + delay + 0.5, self.t)

    def _sparks(self):
        hits = [(t, p, self.spark_strength) for t, p in self.route.hits()]
        if self.detour_flash:
            hits.append((self.detour_flash[0], self.detour_flash[1], self.spark_strength))
        self._set_spark(hits, self.orb_col)

    def _set_spark(self, hits, col=None):
        """hits: list of (time, position, strength). The latest one wins."""
        for hit_t, pos, strength in reversed(hits):
            if self.t >= hit_t:
                self.spark = (*pos, strength * math.exp(-(self.t - hit_t) * 6.0))
                break
        else:
            self.spark = (0.0, 0.0, 0.0, 0.0)
        if col:
            self.spark_col = col

    def _come_forward(self):
        self._lunge(self.route.solid_start + 0.45)
        self._wake_word(self.route.solid_start + 0.4)

    def sequence(self, dt):
        self._light_the_k()
        self._come_forward()
        self.lit[KI] = 1.0
        self._sparks()

    def update(self, dt, pointer, aspect):
        self.t += dt
        self.aspect = aspect
        self.pointer = pointer
        follow = 1 - math.exp(-dt * 7.0)
        self.smooth_pointer = (
            self.smooth_pointer[0] + (pointer[0] - self.smooth_pointer[0]) * follow,
            self.smooth_pointer[1] + (pointer[1] - self.smooth_pointer[1]) * follow,
        )
        self._step_letter_springs(dt)
        self.orb_pos = self._orb_position()
        self._step_detour_hit()
        self.sequence(dt)
        return self.uniforms()

    def sweep(self):
        """The bright band reflected in the letters drifts back and forth forever."""
        return math.sin(self.t * 0.45)

    def uniforms(self):
        mx, my = self.smooth_pointer
        cam = (mx * self.camera_sway, 0.32 + my * self.camera_sway * 0.4, CAM_Z)
        beams = self.beams[:10]
        pad = [(0.0, 0.0, 0.0)] * max(0, 1 - len(beams))
        yaw, pitch = self.k_rotation()
        return {
            "uTime": self.t,
            "uSweep": float(self.sweep()),
            "uLogoMix": 0.0,
            "uCam": cam,
            "uTarget": (0.0, 0.02, 0.0),
            "uFocal": FOCAL,
            "uLit": [float(v) for v in self.lit],
            "uTint": [tuple(map(float, v)) for v in self.tints],
            "uLZ": [float(v) for v in self.lz],
            "uOrb": (*map(float, self.orb_pos), float(self.orb_bright)),
            "uOrbC": tuple(map(float, self.orb_col)),
            "uKSolid": float(self.k_solid),
            "uKZ": float(self.kz + self.lz[KI]),
            "uKRot": (float(yaw), float(pitch)),
            "uKHide": float(self.k_hide),
            "uKHolo": float(self.k_holo),
            "uKScan": float(self.k_scan),
            "uBall": tuple(map(float, self.ball)),
            "uBallR": tuple(map(float, self.ball_radii)),
            "uRing": [tuple(map(float, r)) for r in (self.rings + [(0.0, 0.0, 0.0, 0.0)] * 3)[:3]],
            "uBeamN": len(beams),
            "uBeamA": [tuple(map(float, b[0])) for b in beams] + pad,
            "uBeamB": [tuple(map(float, b[1])) for b in beams] + pad,
            "uBeamC": [tuple(map(float, b[2])) for b in beams] + pad,
            "uSpark": tuple(map(float, self.spark)),
            "uSparkC": tuple(map(float, self.spark_col)),
            "uLightPos": self.light_pos,
            "uLightCol": self.light_col,
            "uPointerPos": self.pointer_world(1.3),
            "uPointerCol": self.pointer_col,
            "uBase": self.base,
            "uEnvTint": self.env_tint,
            "uEnvI": float(self.env_i),
            "uGloss": float(self.gloss),
            "uFloorCol": self.floor,
            "uFloorMirror": float(self.floor_mirror),
            "uBg": self.bg,
            "uFade": float(smooth(0.0, 0.5, self.t) * 0.999 + 0.001),
        }


class Beam(Style):
    """A warm spark on polished metal, drawing thin rays of light behind it."""

    base = (0.018, 0.018, 0.02)
    env_tint = (1.0, 0.82, 0.62)
    env_i = 0.55
    floor = (0.015, 0.012, 0.01)
    light_pos = (-2.0, 3.2, 3.6)
    light_col = (0.38, 0.3, 0.23)
    pointer_col = (0.32, 0.25, 0.18)
    orb_col = (1.0, 0.68, 0.36)


class BeamTopRight(Beam):
    """Arrives down the arm's line from the top right and reflects along the leg."""

    name = "Beam top right"
    route_mode = "arm"


class BeamBlue(BeamTopRight):
    """The top-right route as a light blue beam alone, with no spark or ball on it."""

    name = "Beam blue"
    orb_col = (0.42, 0.76, 1.0)
    orb_bright = 0.0  # the moving light itself stays invisible; only its ray shows
    spark_strength = 0.22
    env_tint = (0.84, 0.91, 1.0)
    floor = (0.011, 0.013, 0.016)
    light_col = (0.28, 0.32, 0.38)
    pointer_col = (0.2, 0.25, 0.32)

    def __init__(self):
        super().__init__()
        self.pulse_t = None

    BEAM_LENGTH = 1.4
    ENTRY_DISTANCE = 4.05  # from just past the top of the screen down to the stem

    def _lunge(self, start):
        """The K glides forward and stops, with no spring or bounce."""
        self.kz = K_FORWARD * smooth(start, start + 0.9, self.t)

    def _beam_span(self):
        """Ends of the short beam: its tail on the arm's line, its head past the bounce.

        The tail stops at the arm's tip and the head stops at the floor, so the beam
        comes to rest as the K's two rays.
        """
        r = self.route
        j, tip, foot = r.junction, r.arm_tip, r.leg_foot
        arm_length = math.dist(j, tip)
        leg_length = math.dist(j, foot)
        speed = self.ENTRY_DISTANCE / r.hit
        head = speed * self.t
        tail = min(head - self.BEAM_LENGTH, self.ENTRY_DISTANCE - arm_length)
        arm_dir = scale(sub(tip, j), 1 / arm_length)
        leg_dir = scale(sub(foot, j), 1 / leg_length)
        return arm_dir, leg_dir, head, tail, leg_length

    def _light_the_k(self):
        r = self.route
        t = self.t
        self.k_solid = smooth(r.solid_start, r.solid_end, t)
        fade = 1 - smooth(r.solid_start, r.solid_start + 0.75, t)
        self.beams = []
        if fade <= 0:
            return
        arm_dir, leg_dir, head, tail, leg_length = self._beam_span()
        entry = self.ENTRY_DISTANCE
        j = r.junction
        shift = (0.0, 0.0, self.kz)
        tail_point = add(j, scale(arm_dir, entry - tail))
        spans = [(tail_point, add(j, scale(arm_dir, max(entry - head, 0.0))))]
        if head > entry:
            spans.append((j, add(j, scale(leg_dir, min(head - entry, leg_length)))))
        for i, (a, b) in enumerate(spans):
            shimmer = 0.86 + 0.14 * math.sin(t * 6.0 + i * 2.1)
            colour = scale(self.orb_col, self.ray_strength * shimmer * fade)
            self.beams.append((add(a, shift), add(b, shift), colour))

    def _sparks(self):
        """Flashes timed to the beam: when it strikes the stem and when it reaches the floor."""
        r = self.route
        speed = self.ENTRY_DISTANCE / r.hit
        floor_time = r.hit + math.dist(r.junction, r.leg_foot) / speed
        self._set_spark(
            [(r.hit, r.junction, self.spark_strength), (floor_time, r.leg_foot, self.spark_strength)],
            self.orb_col,
        )

    def sweep(self):
        """One pass across the word as the K turns solid, then it stays put."""
        r = self.route
        return -1.0 + 1.35 * smooth(r.solid_start, r.solid_end + 0.8, self.t)

    def click(self, mx, my):
        """With no ball to throw, a click sends light back through the K's two rays."""
        if self.finished():
            self.pulse_t = self.t
            self.kick_letter(KI, -2.0)

    def sequence(self, dt):
        super().sequence(dt)
        if self.pulse_t is None:
            return
        age = self.t - self.pulse_t
        if age < 0.9:
            reach = g.K_RAY_X / g.K_RAY_Y
            joint = self.k_point(g.K_JUNCTION, z=K_FACE_Z + 0.02)
            ends = [
                self.k_point((g.K_JUNCTION[0] + reach * g.TOP, g.TOP), z=K_FACE_Z + 0.02),
                self.k_point((g.K_JUNCTION[0] + reach * g.TOP, -g.TOP), z=K_FACE_Z + 0.02),
            ]
            grow = clamp01(age / 0.28)
            strength = self.ray_strength * (1 - age / 0.9) ** 2
            for end in ends:
                self.beams.append((joint, mix3(joint, end, grow), scale(self.orb_col, strength)))


class LogoEnding(BeamBlue):
    """Beam blue's opening, then a crossfade to a flat logo that holds still."""

    logo_key = ""
    # First the camera levels out, so the word's front face exactly matches the logo.
    SETTLE_START = 4.0
    SETTLE_END = 4.7
    FADE_START = 4.3
    FADE_END = 5.4

    def click(self, mx, my):
        pass

    def update(self, dt, pointer, aspect):
        return super().update(dt, (0.0, 0.0), aspect)  # the ending doesn't follow the mouse

    def _settle(self):
        return smooth(self.SETTLE_START, self.SETTLE_END, self.t)

    def _lunge(self, start):
        self.kz = 0.0  # the K stays in line with the word throughout

    def uniforms(self):
        state = super().uniforms()
        level = 1 - self._settle()
        state["uCam"] = (0.0, 0.32 * level, CAM_Z)
        state["uTarget"] = (0.0, 0.02 * level, 0.0)
        state["logo"] = self.logo_key
        state["uLogoMix"] = float(smooth(self.FADE_START, self.FADE_END, self.t))
        return state


class LogoFlat(LogoEnding):
    name = "Logo flat"
    logo_key = "flat"


class LogoLine(LogoEnding):
    name = "Logo line"
    logo_key = "line"


class LogoMirror(LogoEnding):
    name = "Logo mirror"
    logo_key = "mirror"


class LogoSymbol(LogoEnding):
    name = "Logo symbol"
    logo_key = "symbol"


class BeamBottomRight(Beam):
    """Skims the floor from the bottom right, climbs the leg's line, reflects up the arm."""

    name = "Beam bottom right"
    route_mode = "leg"
    route_hit = 1.2

    def entry_keys(self):
        kx = g.OFFSETS[KI]
        floor = FLOOR_Y + self.orb_radius
        return [(0.0, kx + 1.7, floor + 0.02, 5.4, 0.0)]


class Ball(Style):
    """A chrome ball with some weight to it. Click to throw it at a letter."""

    base = (0.86, 0.84, 0.8)
    gloss = 0.34
    env_tint = (0.85, 0.9, 1.0)
    env_i = 0.95
    floor = (0.17, 0.18, 0.205)
    floor_mirror = 0.34
    bg = (0.022, 0.024, 0.03)
    light_pos = (-4.5, 5.0, 5.5)
    light_col = (1.0, 0.95, 0.88)
    pointer_col = (0.1, 0.12, 0.16)
    orb_col = (0.86, 0.93, 1.0)
    orb_bright = 0.22
    orb_radius = 0.13
    resting_lit = 0.3
    spark_strength = 0.26
    ray_strength = 0.85
    hop_letters = ()  # (key index within entry_keys, letter it lands on)

    def __init__(self):
        super().__init__()
        entry = self.entry_keys()
        self.hop_times = [(entry[key][0], letter) for key, letter in self.hop_letters]
        self._fired = set()
        self.thrown = None
        floor = FLOOR_Y + self.orb_radius
        tail = self.route.floor_times
        self.floor_hits = [k[0] for k in entry if abs(k[2] - floor) < 1e-6 and k[0] > 0] + tail
        self.floor_hit_at = {k[0]: k for k in self.keys}
        k_hits = self.route.surface_hit_times()
        self.impacts = sorted(
            [(t, "y", 1.0) for t in self.floor_hits]
            + [(t, "y", 0.7) for t, _ in self.hop_times]
            + [(t, "z", 0.9) for t in k_hits]
        )
        self.k_hits = k_hits

    def click(self, mx, my):
        if not self.finished():
            return
        reach = CAM_Z / FOCAL
        target = (mx * self.aspect * reach, my * reach + 0.05, 0.25)
        start = (target[0] * 0.5, 1.5, 8.6)
        flight = 0.6
        velocity = (
            (target[0] - start[0]) / flight,
            (target[1] - start[1]) / flight + 0.5 * 9.5 * flight,
            (target[2] - start[2]) / flight,
        )
        self.thrown = {"pos": start, "vel": velocity, "spark": None, "impact": None, "rings": []}

    def _step_thrown(self, dt):
        ball = self.thrown
        x, y, z = ball["pos"]
        vx, vy, vz = ball["vel"]
        vy -= 9.5 * dt
        x, y, z = x + vx * dt, y + vy * dt, z + vz * dt
        rest = FLOOR_Y + self.orb_radius
        face = K_FACE_Z + self.orb_radius
        if vz < 0 and z < face and abs(y) < g.TOP + 0.1:
            i = self.letter_at(x)
            if abs(x - g.CENTERS[i]) < g.WIDTHS[i] / 2 + 0.1:
                z = face
                vz = -vz * 0.72
                vx *= 0.8
                vy += 1.2
                self.kick_letter(i, -6.5)
                ball["spark"] = (self.t, (x, y, K_FACE_Z), 0.6)
                ball["impact"] = (self.t, "z", 1.0)
        if y < rest and vy < 0:
            strength = min(abs(vy) / 5.0, 1.0)
            y = rest
            vy = -vy * 0.68
            vx *= 0.86
            vz *= 0.86
            if strength > 0.08:
                ball["impact"] = (self.t, "y", strength)
                ball["rings"].append((self.t, x, z, strength))
        ball["pos"], ball["vel"] = (x, y, z), (vx, vy, vz)

    def _idle_position(self):
        """Unlike the sparks, a real ball loses energy and comes to rest."""
        x, y, z = self.route.rest_position
        age = self.t - self.duration
        return (x, y + abs(math.sin(age * 5.2)) * 0.09 * math.exp(-age * 2.4), z)

    def _squash(self):
        """Compress along the direction of the most recent impact, then spring back."""
        latest = self.thrown["impact"] if self.thrown else None
        if not self.thrown:
            for impact in reversed(self.impacts):
                if impact[0] <= self.t:
                    latest = impact
                    break
        r = self.orb_radius
        if not latest:
            return (r, r, r)
        hit_t, axis, strength = latest
        age = self.t - hit_t
        amount = 0.3 * strength * math.exp(-age * 15.0) * math.cos(age * 30.0)
        flat, wide = r * (1 - amount), r * (1 + amount * 0.5)
        return (wide, flat, wide) if axis == "y" else (wide, wide, flat)

    def _floor_rings(self):
        """A faint ring of light spreads across the floor from each bounce."""
        life = 0.85
        rings = []
        if self.thrown:
            sources = [(t, x, z, s) for t, x, z, s in self.thrown["rings"]]
        else:
            sources = []
            for hit_t in self.floor_hits:
                key = self.floor_hit_at.get(hit_t)
                if key:
                    sources.append((hit_t, key[1], key[3], 1.0))
        for hit_t, x, z, strength in sources:
            age = self.t - hit_t
            if 0 <= age < life:
                fade = (1 - age / life) ** 2
                rings.append((x, z, 0.05 + age * 1.5, 0.5 * strength * fade))
        return rings[-3:]

    def sequence(self, dt):
        t = self.t
        self._light_the_k()
        self._come_forward()
        for hit_t, i in self.hop_times:
            self.lit[i] = max(self.lit[i], self.resting_lit + 0.5 * smooth(hit_t - 0.02, hit_t + 0.2, t))
            if t >= hit_t and hit_t not in self._fired:
                self._fired.add(hit_t)
                self.kick_letter(i, -1.6)
        for hit_t in self.k_hits:
            if t >= hit_t and hit_t not in self._fired:
                self._fired.add(hit_t)
                self.kick_letter(KI, -1.3)
        self.lit[KI] = 1.0

        if self.thrown:
            self._step_thrown(dt)
            self.orb_pos = self.thrown["pos"]
            self._set_spark([self.thrown["spark"]] if self.thrown["spark"] else [], self.orb_col)
        else:
            self._sparks()
        self.ball = (*self.orb_pos, self.orb_radius)
        self.ball_radii = self._squash()
        self.rings = self._floor_rings()


class BallRight(Ball):
    """Falls in from the upper right along the arm's line and rebounds along the leg."""

    name = "Ball from right"
    route_mode = "arm"
    route_hit = 1.0


class BallForeground(Ball):
    """Comes from behind the viewer, bounces, and strikes the stem head-on."""

    name = "Ball from foreground"
    route_mode = "burst"
    route_hit = 1.55
    arrive_arc = 0.4

    def entry_keys(self):
        kx = g.OFFSETS[KI]
        floor = FLOOR_Y + self.orb_radius
        return [
            # Starts close to the camera and on screen, so it reads as large.
            (0.0, kx - 0.9, 0.95, 6.9, 0.0),
            (0.55, kx + 0.45, floor, 3.7, None),
            (1.08, kx + 0.5, floor, 1.6, 0.75),
        ]


class Prism(Style):
    """A white spark. Once the K is solid, it fans colour across the word."""

    name = "Prism"
    base = (0.012, 0.012, 0.016)
    env_tint = (0.7, 0.72, 0.85)
    env_i = 0.28
    floor = (0.01, 0.01, 0.014)
    floor_mirror = 0.62
    light_pos = (0.0, 3.0, 5.0)
    light_col = (0.34, 0.34, 0.4)
    pointer_col = (0.28, 0.28, 0.34)
    orb_col = (1.0, 0.98, 0.95)
    resting_lit = 0.22

    SPECTRUM = [
        (1.0, 0.14, 0.2),
        (1.0, 0.5, 0.08),
        (1.0, 0.9, 0.18),
        (0.15, 1.0, 0.5),
        (0.15, 0.5, 1.0),
        (0.68, 0.22, 1.0),
    ]
    FAN_HEIGHTS = [0.56, 0.3, 0.06, -0.2, -0.46, 0.28]

    def __init__(self):
        super().__init__()
        self.pulse_t = None
        self.duration = self.route.solid_end + 1.2

    def click(self, mx, my):
        if self.finished():
            self.pulse_t = self.t

    def sequence(self, dt):
        super().sequence(dt)
        t = self.t
        mx, my = self.smooth_pointer
        start = self.route.solid_end - 0.2
        settled = smooth(self.duration - 1.0, self.duration, t)
        pulse = 1.0 + 1.5 * math.exp(-(t - self.pulse_t) * 3.0) if self.pulse_t else 1.0
        origin = self.k_point(g.K_JUNCTION, z=0.0)
        targets = [i for i in range(N) if i != KI]
        for order, i in enumerate(targets):
            begin = start + 0.07 * abs(i - KI)
            grow = smooth(begin, begin + 0.42, t)
            colour = self.SPECTRUM[order]
            self.tints[i] = tuple(0.3 + 0.7 * v for v in colour)
            if grow > 0:
                target = (g.CENTERS[i] + mx * 1.1 * settled, self.FAN_HEIGHTS[order] + my * 0.45 * settled, 0.18)
                drift = 0.9 + 0.1 * math.sin(t * 1.7 + order)
                strength = (0.9 - 0.45 * settled) * drift * pulse
                self.beams.append((origin, mix3(origin, target, grow), scale(colour, strength)))


class Ghost(Style):
    """Pepper's ghost: the K of light rises as a projection before turning solid."""

    name = "Ghost"
    base = (0.02, 0.022, 0.026)
    env_tint = (0.62, 0.86, 1.0)
    env_i = 0.62
    floor = (0.012, 0.016, 0.02)
    floor_mirror = 0.9
    light_pos = (0.0, 3.4, 3.0)
    light_col = (0.38, 0.62, 0.82)
    pointer_col = (0.14, 0.26, 0.36)
    camera_sway = 1.25
    orb_col = (0.5, 0.84, 1.0)

    def __init__(self):
        super().__init__()
        self.click_t = None
        self.t_rise = self.route.solid_start
        self.t_solid = self.t_rise + 1.1
        self.duration = max(self.duration, self.t_solid + 0.6)

    def click(self, mx, my):
        if self.finished():
            self.click_t = self.t

    def sequence(self, dt):
        t = self.t
        self._light_the_k()
        self.k_solid = 1.0 if t >= self.t_rise else 0.0
        self.k_scan = smooth(self.t_rise, self.t_rise + 0.7, t)
        holo = 1.0 - smooth(self.t_solid - 0.25, self.t_solid + 0.35, t)
        ripple = max(0.0, 1.0 - (t - self.click_t) * 0.95) if self.click_t is not None else 0.0
        self.k_holo = max(holo, min(1.0, ripple * 1.8))
        self._lunge(self.t_solid - 0.2)
        self._wake_word(self.t_solid - 0.1)
        self.lit[KI] = 1.0
        self.tints[KI] = (0.8, 0.95, 1.0)
        self._sparks()


STYLES = [LogoFlat, LogoLine, LogoMirror, LogoSymbol, BeamBlue, BeamTopRight, BeamBottomRight, BallRight, Ghost]
