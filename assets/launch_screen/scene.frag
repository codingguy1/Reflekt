#version 330 core
// Ray-marched REFLEKT wordmark on a mirror floor.
// Python fills in the three markers below from geometry.py.

out vec4 fragColor;

uniform vec2  uRes;
uniform float uTime;
uniform float uSweep;   // where the bright band on the stage panel sits, -1 to 1
uniform sampler2D uLogo;
uniform float uLogoMix; // 0 = the 3D scene, 1 = the flat logo
uniform vec3  uCam;
uniform vec3  uTarget;
uniform float uFocal;
uniform int   uAA;

uniform float uLit[7];
uniform vec3  uTint[7];
uniform float uLZ[7];

uniform vec4  uOrb;     // the small bouncing light: xyz, brightness
uniform vec3  uOrbC;
uniform float uKSolid;  // 0 = arm and leg are only light, 1 = they are solid 3D
uniform float uKZ;      // how far the K has come forward
uniform vec2  uKRot;    // K yaw, pitch
uniform float uKHide;   // 1 = arm and leg only exist in reflections
uniform float uKHolo;   // 1 = arm and leg shown as a light projection, 0 = solid
uniform float uKScan;   // projection build height

uniform vec4  uBall;    // xyz, radius
uniform vec3  uBallR;   // squash and stretch radii
uniform vec4  uRing[3]; // light rings on the floor: x, z, radius, strength
#define MAX_BEAMS 10
uniform int   uBeamN;
uniform vec3  uBeamA[MAX_BEAMS];
uniform vec3  uBeamB[MAX_BEAMS];
uniform vec3  uBeamC[MAX_BEAMS];
uniform vec4  uSpark;   // xyz, intensity
uniform vec3  uSparkC;

uniform vec3  uLightPos;
uniform vec3  uLightCol;
uniform vec3  uPointerPos;
uniform vec3  uPointerCol;

uniform vec3  uBase;
uniform vec3  uEnvTint;
uniform float uEnvI;
uniform float uGloss;
uniform vec3  uFloorCol;
uniform float uFloorMirror;
uniform vec3  uBg;
uniform float uFade;

const float DEPTH = 0.16;
const float ROUND = 0.016;
const float FLOOR_Y = -0.72;
const float BALL_ID = 10.0;
const float K_ID = 5.0;
//@@CONSTANTS@@

bool gInReflection = false;

float sdBox(vec3 p, vec3 b) {
  vec3 q = abs(p) - b;
  return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0);
}

float stroke(vec2 p, vec2 a, vec2 b) {
  float l = length(b - a);
  if (l < 1e-4) return 1e5;
  vec2 d = (b - a) / l;
  vec2 q = p - (a + b) * 0.5;
  q = vec2(d.x * q.x + d.y * q.y, -d.y * q.x + d.x * q.y);
  q = abs(q) - vec2(l * 0.5, STROKE);
  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0);
}

float extrude(float d2, float z) {
  vec2 w = vec2(d2 + ROUND, abs(z) - DEPTH + ROUND);
  return min(max(w.x, w.y), 0.0) + length(max(w, 0.0)) - ROUND;
}

//@@LETTERS@@

mat2 rot(float a) { float c = cos(a), s = sin(a); return mat2(c, -s, s, c); }

vec3 kLocal(vec3 p) {
  vec3 q = p - vec3(K_X + K_W * 0.5, 0.0, uKZ);
  q.xz = rot(uKRot.x) * q.xz;
  q.yz = rot(uKRot.y) * q.yz;
  q.x += K_W * 0.5;
  return q;
}

bool gHideKParts = false;

float kStem(vec2 q) { return stroke(q, vec2(K_STEM_X, K_J.y + 0.8), vec2(K_STEM_X, K_J.y - 0.8)); }

float kShape(vec3 q) {
  float stem = kStem(q.xy);
  float rest = 1e5;
  if (!gHideKParts && uKSolid > 0.001 && (gInReflection || uKHide < 0.5)) {
    rest = min(stroke(q.xy, K_ARM_A, K_ARM_B), stroke(q.xy, K_LEG_A, K_LEG_B));
    if (!gInReflection && uKHolo > 0.001) rest = max(rest, q.y - (uKScan * 1.5 - 0.75));
  }
  return extrude(max(min(stem, rest), abs(q.y) - TOP), q.z);
}

// True when a point on the K belongs to the always-present stem.
bool onKStem(vec2 q) {
  return kStem(q) <= min(stroke(q, K_ARM_A, K_ARM_B), stroke(q, K_LEG_A, K_LEG_B)) + 0.002;
}

vec2 map(vec3 p) {
  vec2 m = vec2(1e5, -1.0);
  //@@MAP@@
  {
    vec3 c = p - vec3(K_X + K_W * 0.5, 0.0, uKZ);
    float bound = length(c) - 1.05;
    if (bound < m.x) {
      float d = kShape(kLocal(p));
      if (d < m.x) m = vec2(d, K_ID);
    }
  }
  if (uBall.w > 0.0) {
    vec3 b = p - uBall.xyz;
    float k0 = length(b / uBallR);
    float k1 = length(b / (uBallR * uBallR));
    float d = k1 > 1e-5 ? k0 * (k0 - 1.0) / k1 : -uBall.w;
    if (d < m.x) m = vec2(d, BALL_ID);
  }
  return m;
}

vec3 normalAt(vec3 p) {
  const vec2 e = vec2(1.0, -1.0) * 0.0012;
  return normalize(e.xyy * map(p + e.xyy).x + e.yyx * map(p + e.yyx).x +
                   e.yxy * map(p + e.yxy).x + e.xxx * map(p + e.xxx).x);
}

// Everything solid sits in this box, so rays that miss it skip the march.
bool sceneRange(vec3 ro, vec3 rd, out float tNear, out float tFar) {
  vec3 mn = vec3(-6.5, -0.8, -1.2), mx = vec3(6.5, 1.5, 1.6);
  if (uBall.w > 0.0) {
    mn = min(mn, uBall.xyz - uBall.w * 1.3);
    mx = max(mx, uBall.xyz + uBall.w * 1.3);
  }
  vec3 inv = 1.0 / rd;
  vec3 a = (mn - ro) * inv, b = (mx - ro) * inv;
  vec3 lo = min(a, b), hi = max(a, b);
  tNear = max(max(lo.x, max(lo.y, lo.z)), 0.0);
  tFar = min(hi.x, min(hi.y, hi.z));
  return tFar > tNear;
}

float march(vec3 ro, vec3 rd, int steps, out float id) {
  id = -1.0;
  float t, tEnd;
  if (!sceneRange(ro, rd, t, tEnd)) return -1.0;
  for (int i = 0; i < steps && t < tEnd; i++) {
    vec2 h = map(ro + rd * t);
    // Tight enough that letter outlines stay within a fraction of a pixel of true size.
    if (h.x < 0.00012 * max(t, 1.0)) { id = h.y; return t; }
    t += h.x;
  }
  return -1.0;
}

float softShadow(vec3 p, vec3 l, float maxT) {
  float res = 1.0, t = 0.03;
  for (int i = 0; i < 18 && t < maxT; i++) {
    float h = map(p + l * t).x;
    res = min(res, 9.0 * h / t);
    if (res < 0.01) break;
    t += clamp(h, 0.02, 0.4);
  }
  return clamp(res, 0.0, 1.0);
}

vec3 closestOnSegment(vec3 p, vec3 a, vec3 b) {
  vec3 ab = b - a;
  float d = dot(ab, ab);
  if (d < 1e-6) return a;
  return a + ab * clamp(dot(p - a, ab) / d, 0.0, 1.0);
}

// Softboxes hung around the stage. These are what the polished letters mirror.
vec3 environment(vec3 rd) {
  vec3 c = uBg;
  float top = smoothstep(0.25, 0.75, rd.y) * (0.55 + 0.45 * smoothstep(0.0, 0.5, sin(rd.x * 7.0 + 1.0)));
  float rim = smoothstep(0.9, 1.0, abs(rd.x)) * 0.55;
  float low = smoothstep(-0.05, -0.55, rd.y) * 0.05;
  // A big panel behind the camera, so faces pointing at the viewer have something
  // to mirror, with a slow bright band that sweeps across the word.
  float sweep = smoothstep(0.34, 0.0, abs(rd.x - 0.42 * uSweep));
  float panel = smoothstep(0.3, 0.9, rd.z) * smoothstep(-0.55, 0.05, rd.y) * (0.5 + 1.9 * sweep);
  return c + uEnvTint * uEnvI * (top + rim + low + panel);
}

vec3 beamLight(vec3 p, vec3 n) {
  vec3 sum = vec3(0.0);
  for (int i = 0; i < uBeamN; i++) {
    vec3 q = closestOnSegment(p, uBeamA[i], uBeamB[i]);
    vec3 v = q - p;
    float d2 = dot(v, v);
    float nl = max(dot(n, v / max(sqrt(d2), 1e-3)), 0.0);
    sum += uBeamC[i] * (0.18 + 0.82 * nl) * 0.42 / (1.0 + 26.0 * d2);
  }
  return sum;
}

// The small light illuminates only what is right next to it.
vec3 orbLight(vec3 p, vec3 n) {
  if (uOrb.w <= 0.001) return vec3(0.0);
  vec3 v = uOrb.xyz - p;
  float d2 = dot(v, v);
  float nl = 0.25 + 0.75 * max(dot(n, v / max(sqrt(d2), 1e-3)), 0.0);
  return uOrbC * uOrb.w * nl * 0.34 / (0.06 + d2 * 3.2);
}

vec3 orbGlow(vec3 ro, vec3 rd, vec3 pos, float tHit) {
  vec3 v = pos - ro;
  float t = dot(v, rd);
  if (t < 0.0 || (tHit > 0.0 && t > tHit + 0.05)) return vec3(0.0);
  float d = length(ro + rd * t - pos);
  return uOrbC * uOrb.w * (0.0016 / (d * d + 0.0011) + 0.009 / (d * d * 7.0 + 0.04));
}

vec3 pointLight(vec3 p, vec3 n, vec3 rd, vec3 pos, vec3 col, float shadow) {
  vec3 l = pos - p;
  float d2 = dot(l, l);
  l /= sqrt(d2);
  float nl = max(dot(n, l), 0.0);
  vec3 h = normalize(l - rd);
  float spec = pow(max(dot(n, h), 0.0), mix(20.0, 240.0, uGloss)) * mix(0.3, 3.4, uGloss);
  return col * (uBase * nl + spec) * shadow * 9.0 / (4.0 + d2);
}

// Shade a hit without following any further reflection.
vec3 shadeDirect(vec3 p, vec3 n, vec3 rd, float id, bool withShadow) {
  float nv = max(dot(n, -rd), 0.0);
  float fres = pow(1.0 - nv, 4.0);
  vec3 r = reflect(rd, n);

  if (id == BALL_ID) {
    float up = 0.5 + 0.5 * n.y;
    return environment(r) * 1.25 + uLightCol * pow(max(dot(r, normalize(uLightPos - p)), 0.0), 90.0) * 2.4 + uBg * up * 0.4;
  }

  int li = int(id + 0.5);
  float lit = uLit[li];
  vec3 tint = uTint[li];

  float sh = withShadow ? softShadow(p + n * 0.01, normalize(uLightPos - p), 6.0) : 1.0;
  vec3 c = pointLight(p, n, rd, uLightPos, uLightCol, sh);
  c += pointLight(p, n, rd, uPointerPos, uPointerCol, 1.0);
  c *= tint;
  c += environment(r) * tint * mix(0.04, 0.85, uGloss) * mix(0.25, 1.0, fres);
  c += uBase * tint * 0.05;
  c *= mix(0.02, 1.0, lit);
  c += beamLight(p, n) * (0.35 + 0.65 * uGloss + uBase * 0.6);
  c += orbLight(p, n);
  if (gInReflection && li == int(K_ID) && !onKStem(kLocal(p).xy)) c = mix(uBg, c, uKSolid);
  return c;
}

// Follow a reflected ray one bounce: letters and ball only, then the stage.
vec3 traceReflection(vec3 ro, vec3 rd) {
  bool prior = gInReflection;
  gInReflection = true;
  float id;
  float t = march(ro, rd, 44, id);
  vec3 col;
  float tFloor = rd.y < 0.0 ? (FLOOR_Y - ro.y) / rd.y : 1e5;
  if (t > 0.0 && t < tFloor) {
    vec3 p = ro + rd * t;
    col = shadeDirect(p, normalAt(p), rd, id, false);
  } else if (tFloor < 1e4) {
    vec3 p = ro + rd * tFloor;
    col = uFloorCol * 0.5 + beamLight(p, vec3(0, 1, 0)) * 0.5 + orbLight(p, vec3(0, 1, 0)) * 0.5;
  } else {
    col = environment(rd);
  }
  gInReflection = prior;
  return col;
}

// Closest approach between the view ray and a beam, for the glow in the air.
vec3 beamGlow(vec3 ro, vec3 rd, float tHit, bool mirrored) {
  vec3 sum = vec3(0.0);
  for (int i = 0; i < uBeamN; i++) {
    vec3 a = uBeamA[i], b = uBeamB[i];
    if (mirrored) {
      a.y = 2.0 * FLOOR_Y - a.y;
      b.y = 2.0 * FLOOR_Y - b.y;
    }
    vec3 u = b - a;
    float len2 = dot(u, u);
    if (len2 < 1e-5) continue;
    vec3 w = ro - a;
    float ud = dot(u, rd);
    float denom = len2 - ud * ud;
    float s = denom > 1e-6 ? clamp((dot(u, w) - ud * dot(rd, w)) / denom, 0.0, 1.0) : 0.0;
    vec3 q = a + u * s;
    float t = dot(q - ro, rd);
    if (t < 0.0) continue;
    float d = length(ro + rd * t - q);
    float occl = (tHit > 0.0 && t > tHit + 0.05) ? 0.1 : 1.0;
    float core = 0.00045 / (d * d + 0.00007);
    float halo = 0.0035 / (d * d * 5.0 + 0.009);
    float dust = 0.85 + 0.15 * sin(s * 36.0 + uTime * 1.6) * sin(s * 13.0 - uTime);
    sum += uBeamC[i] * (core + halo * dust) * occl;
  }
  return sum;
}

vec3 sparkGlow(vec3 ro, vec3 rd, float tHit) {
  if (uSpark.w <= 0.001) return vec3(0.0);
  vec3 v = uSpark.xyz - ro;
  float t = dot(v, rd);
  if (tHit > 0.0 && t > tHit + 0.4) return vec3(0.0);
  vec3 off = ro + rd * t - uSpark.xyz;
  float d = length(off);
  float star = 0.003 / (abs(off.x * off.y) * 22.0 + 0.0035) * exp(-d * 3.0);
  return uSparkC * uSpark.w * (0.018 / (d * d + 0.004) + star * 0.45);
}

// Everything along one view ray. kEdge > 0 means the ray hit the K's arm or leg.
vec3 scene(vec3 ro, vec3 rd, out float kEdge) {
  kEdge = -1.0;
  float id;
  gInReflection = false;
  float t = march(ro, rd, 90, id);
  float tFloor = rd.y < 0.0 ? (FLOOR_Y - ro.y) / rd.y : 1e5;

  vec3 col;
  float tHit = -1.0;

  if (t > 0.0 && t < tFloor) {
    tHit = t;
    vec3 p = ro + rd * t;
    vec3 n = normalAt(p);
    float nv = max(dot(n, -rd), 0.0);
    bool isPart = id == K_ID && !onKStem(kLocal(p).xy);
    if (isPart) kEdge = pow(1.0 - nv, 2.0);
    if (isPart && uKHolo > 0.001) {
      // Projected arm and leg: light only, brightest at their grazing edges.
      float edge = pow(1.0 - nv, 2.2);
      float lines = 0.72 + 0.28 * sin(p.y * 62.0 - uTime * 7.0);
      vec3 holo = uTint[5] * uLightCol * (0.14 + edge * 2.0) * lines;
      vec3 solid = shadeDirect(p, n, rd, id, true) + traceReflection(p + n * 0.01, reflect(rd, n)) * mix(0.03, 0.95, uGloss) * mix(0.25, 1.0, pow(1.0 - nv, 4.0));
      col = mix(solid, holo, uKHolo);
    } else {
      col = shadeDirect(p, n, rd, id, true);
      float kr = mix(0.03, 0.95, uGloss) * mix(0.22, 1.0, pow(1.0 - nv, 4.0));
      float lit = id == BALL_ID ? 1.0 : uLit[int(id + 0.5)];
      if (id == BALL_ID) kr = 0.95;
      if (kr * lit > 0.02) col += traceReflection(p + n * 0.01, reflect(rd, n)) * kr * mix(0.1, 1.0, lit);
    }
  } else if (tFloor < 1e4) {
    tHit = tFloor;
    vec3 p = ro + rd * tFloor;
    vec3 n = vec3(0, 1, 0);
    float fall = exp(-max(length(p.xz) - 3.0, 0.0) * 0.28) * smoothstep(9.0, -1.5, p.z);
    float fres = mix(0.3, 1.0, pow(1.0 - max(dot(n, -rd), 0.0), 3.0));
    vec3 l = uLightPos - p;
    float d2 = dot(l, l);
    float nl = max(l.y / sqrt(d2), 0.0);
    float sh = softShadow(p + n * 0.01, l / sqrt(d2), 5.0);
    col = uFloorCol * (nl * uLightCol * 7.0 / (5.0 + d2) * sh + 0.22);
    if (uBall.w > 0.0) {
      // The soft dark patch under the ball, tightest when it touches down.
      vec2 off = p.xz - uBall.xz;
      float h = max(uBall.y - uBall.w - FLOOR_Y, 0.0);
      col *= 1.0 - 0.8 * exp(-dot(off, off) / (uBall.w * uBall.w * 1.6 + h * 0.5)) * exp(-h * 1.7);
    }
    for (int i = 0; i < 3; i++) {
      if (uRing[i].w > 0.001) {
        float e = length(p.xz - uRing[i].xy) - uRing[i].z;
        col += uOrbC * uRing[i].w * exp(-e * e * 260.0) * 0.5;
      }
    }
    col += uFloorCol * uPointerCol * 3.2 / (1.5 + dot(uPointerPos - p, uPointerPos - p));
    col += traceReflection(p + n * 0.002, reflect(rd, n)) * uFloorMirror * fres;
    col += beamLight(p, n) * 0.4;
    col += orbLight(p, n) * 0.7;
    col = mix(uBg, col, fall);
    if (uOrb.w > 0.001) {
      vec3 mirrored = vec3(uOrb.x, 2.0 * FLOOR_Y - uOrb.y, uOrb.z);
      col += orbGlow(ro, rd, mirrored, -1.0) * uFloorMirror * 0.8;
    }
    // The floor mirrors the rays of light too, so the K of light has a reflection.
    col += beamGlow(ro, rd, -1.0, true) * uFloorMirror * 0.7;
  } else {
    col = uBg * (1.0 + 0.5 * smoothstep(-0.2, 0.9, rd.y));
  }

  col += beamGlow(ro, rd, tHit, false);
  col += sparkGlow(ro, rd, tHit);
  if (uOrb.w > 0.001) col += orbGlow(ro, rd, uOrb.xyz, tHit);
  return col;
}

vec3 render(vec2 frag) {
  vec2 uv = (frag - 0.5 * uRes) / uRes.y * 2.0;
  vec3 fw = normalize(uTarget - uCam);
  vec3 rt = normalize(cross(fw, vec3(0, 1, 0)));
  vec3 up = cross(rt, fw);
  vec3 ro = uCam;
  vec3 rd = normalize(uv.x * rt + uv.y * up + uFocal * fw);

  float kEdge;
  vec3 col = scene(ro, rd, kEdge);
  if (kEdge >= 0.0 && uKSolid < 0.999 && uKHolo < 0.001) {
    // Mid-fade the arm and leg are see-through: blend with what is behind them,
    // and let their edges catch the light first.
    float unused;
    gHideKParts = true;
    vec3 behind = scene(ro, rd, unused);
    gHideKParts = false;
    col = mix(behind, col, uKSolid) + uOrbC * kEdge * sin(uKSolid * 3.14159) * 1.3;
  }

  float vig = 1.0 - 0.22 * dot(uv * vec2(0.55, 0.8), uv * vec2(0.55, 0.8));
  return col * vig;
}

vec3 aces(vec3 x) {
  return clamp(x * (2.51 * x + 0.03) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);
}

void main() {
  vec3 c = vec3(0.0);
  if (uAA >= 4) {
    // Rotated grid, for final renders.
    c += render(gl_FragCoord.xy + vec2(-0.375, -0.125));
    c += render(gl_FragCoord.xy + vec2(0.125, -0.375));
    c += render(gl_FragCoord.xy + vec2(0.375, 0.125));
    c += render(gl_FragCoord.xy + vec2(-0.125, 0.375));
    c *= 0.25;
  } else if (uAA >= 2) {
    c += render(gl_FragCoord.xy + vec2(-0.25, -0.125));
    c += render(gl_FragCoord.xy + vec2(0.25, 0.125));
    c *= 0.5;
  } else {
    c = render(gl_FragCoord.xy);
  }
  c = pow(aces(c * uFade), vec3(1.0 / 2.2));
  if (uLogoMix > 0.0) {
    // The logo is 16:9 and keeps its proportions, centred, at any window shape.
    vec2 uv = (gl_FragCoord.xy - 0.5 * uRes) / vec2(uRes.y * 16.0 / 9.0, uRes.y) + 0.5;
    bool inside = uv.x >= 0.0 && uv.x <= 1.0;
    vec3 logo = inside ? texture(uLogo, vec2(uv.x, 1.0 - uv.y)).rgb : vec3(0.0);
    c = mix(c, logo, uLogoMix);
  }
  float dither = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453) / 255.0;
  fragColor = vec4(c + dither, 1.0);
}
