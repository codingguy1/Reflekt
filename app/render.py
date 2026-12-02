"""Draws a model as a solid, lit volume into an image the widgets can paint.

Everything is drawn on the graphics card into a hidden buffer, so nothing here
opens a window. The camera matches the panel's simple one: the model turns by
yaw then pitch and is seen from 3.2 units away.
"""

import math

import numpy as np
from OpenGL import GL as gl
from OpenGL.GL import shaders
from PyQt6.QtGui import QColor, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
from PyQt6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat

_VERTEX = """#version 330 core
layout(location = 0) in vec3 aPos;
layout(location = 1) in vec3 aNormal;
uniform vec2 uView;     // buffer size, pixels
uniform vec2 uOrigin;   // where the model's floor point lands, pixels from top left
uniform float uUnit;    // pixels per model unit
uniform vec4 uTurn;     // cos yaw, sin yaw, cos pitch, sin pitch
uniform float uLift;    // added to y before anything else
uniform float uSink;    // how far the model is still below the floor, while it rises
uniform float uMirror;  // -1 draws the image in the floor
out vec3 vNormal;
out vec3 vPos;
out float vHeight;   // height above the floor; below zero is under it and not drawn

vec3 turn(vec3 p) {
  p = vec3(p.x * uTurn.x - p.z * uTurn.y, p.y, p.x * uTurn.y + p.z * uTurn.x);
  return vec3(p.x, p.y * uTurn.z - p.z * uTurn.w, p.y * uTurn.w + p.z * uTurn.z);
}

void main() {
  vec3 p = aPos;
  p.y -= uSink;
  vHeight = p.y;
  p.y = p.y * uMirror + uLift;
  p = turn(p);
  vPos = p;
  vNormal = turn(vec3(aNormal.x, aNormal.y * uMirror, aNormal.z));
  float w = (3.2 + p.z) / 3.2;
  vec2 px = uOrigin + vec2(p.x, -p.y) * uUnit / w;
  vec2 ndc = vec2(px.x / uView.x * 2.0 - 1.0, 1.0 - px.y / uView.y * 2.0);
  gl_Position = vec4(ndc * w, p.z / 3.0 * w, w);
}
"""

# Polished metal in a dark studio: one soft light overhead, a thin strip to the
# side, and the glow of the floor underneath. Same room as the intro film.
_FRAGMENT = """#version 330 core
in vec3 vNormal;
in vec3 vPos;
in float vHeight;
uniform vec3 uTint;
uniform float uGain;
uniform float uMirror;
uniform vec4 uTurn;
uniform float uReach;   // model units over which the mirror image fades out
uniform float uBelow;   // pixels of buffer under the floor; the mirror image is gone by the bottom
out vec4 colour;

float room(vec3 r) {
  float overhead = smoothstep(0.35, 0.95, r.y) * 1.15;
  float strip = smoothstep(0.55, 0.9, -r.x) * smoothstep(0.75, 0.2, abs(r.y - 0.15)) * 0.8;
  float back = smoothstep(0.5, 0.95, r.x) * 0.22;
  float floor_glow = smoothstep(-0.05, -0.6, r.y) * 0.16;
  float wall = 0.07 + 0.10 * smoothstep(-0.3, 0.6, r.y);
  return wall + overhead + strip + back + floor_glow;
}

void main() {
  if (vHeight < 0.0) discard;
  vec3 n = normalize(vNormal);
  vec3 view = normalize(vec3(vPos.xy, vPos.z + 3.2));   // from the camera to the surface
  if (dot(n, view) > 0.0) n = -n;
  if (uMirror < 0.0) {
    // A mirror shows the real surface from below, lit by the real lights. Fold the
    // image back up through the floor so it is shaded as the thing it reflects.
    vec3 up = vec3(0.0, uTurn.z, uTurn.w);
    n = reflect(n, up);
    view = reflect(view, up);
  }
  vec3 r = reflect(view, n);
  float facing = max(dot(n, -view), 0.0);
  float key = max(dot(n, normalize(vec3(-0.5, 0.75, -0.45))), 0.0);
  float edge = pow(1.0 - facing, 3.0);
  float lit = 0.08 + 0.85 * key * key + room(r) * (0.45 + 0.55 * edge);
  vec3 c = uTint * lit * uGain * 1.25;
  c = c / (1.0 + c * 0.22);                 // keep the highlights from clipping flat
  float a = 1.0;
  if (uMirror < 0.0) a = 0.5 * clamp(1.0 - vHeight / uReach, 0.0, 1.0) * clamp(gl_FragCoord.y / uBelow, 0.0, 1.0);
  colour = vec4(c * a, a);
}
"""


class MeshRenderer:
    def __init__(self):
        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
        self.surface = QOffscreenSurface()
        self.surface.setFormat(fmt)
        self.surface.create()
        self.context = QOpenGLContext()
        self.context.setFormat(fmt)
        if not self.context.create():
            raise RuntimeError("Reflekt needs OpenGL 3.3 to draw models, and couldn't start it.")
        self.context.makeCurrent(self.surface)
        self.program = shaders.compileProgram(
            shaders.compileShader(_VERTEX, gl.GL_VERTEX_SHADER),
            shaders.compileShader(_FRAGMENT, gl.GL_FRAGMENT_SHADER),
            validate=False,
        )
        self.uniforms = {name: gl.glGetUniformLocation(self.program, name) for name in
                         ("uView", "uOrigin", "uUnit", "uTurn", "uLift", "uSink", "uMirror", "uTint", "uGain", "uReach",
                          "uBelow")}
        self.uploaded = {}   # model id -> (vertex array, corner count)
        self.buffers = {}    # (w, h) -> framebuffer

    def _mesh(self, model):
        entry = self.uploaded.get(model.id)
        if entry is None:
            data = np.concatenate([model.tris.reshape(-1, 3), model.normals.reshape(-1, 3)], axis=1)
            data = np.ascontiguousarray(data, np.float32)
            vao = gl.glGenVertexArrays(1)
            gl.glBindVertexArray(vao)
            gl.glBindBuffer(gl.GL_ARRAY_BUFFER, gl.glGenBuffers(1))
            gl.glBufferData(gl.GL_ARRAY_BUFFER, data.nbytes, data, gl.GL_STATIC_DRAW)
            for slot in (0, 1):
                gl.glEnableVertexAttribArray(slot)
                gl.glVertexAttribPointer(slot, 3, gl.GL_FLOAT, False, 24, gl.ctypes.c_void_p(slot * 12))
            entry = self.uploaded[model.id] = (vao, len(data))
        return entry

    def _buffer(self, w, h):
        fbo = self.buffers.get((w, h))
        if fbo is None:
            if len(self.buffers) > 12:   # sizes change while the window is dragged
                self.buffers.clear()
            fmt = QOpenGLFramebufferObjectFormat()
            fmt.setSamples(4)
            fmt.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
            fbo = self.buffers[(w, h)] = QOpenGLFramebufferObject(w, h, fmt)
        return fbo

    def render(self, model, w, h, origin, unit, yaw, pitch, tint, *,
               gain=1.0, standing=True, reach=0.0, ratio=1.0, rise=1.0):
        """Return a w x h image (in widget pixels) with a clear background.

        `origin` is where the model stands (or its centre, without `standing`).
        `reach` is how far below the floor its mirror image shows, in pixels;
        0 draws no mirror image. `ratio` is the screen's device pixel ratio.
        `rise` below 1 shows the model part-way up out of the floor.
        """
        pw, ph = max(1, round(w * ratio)), max(1, round(h * ratio))
        self.context.makeCurrent(self.surface)
        fbo = self._buffer(pw, ph)
        fbo.bind()
        vao, count = self._mesh(model)
        gl.glViewport(0, 0, pw, ph)
        gl.glClearColor(0, 0, 0, 0)
        gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
        gl.glEnable(gl.GL_DEPTH_TEST)
        gl.glDisable(gl.GL_CULL_FACE)
        gl.glDisable(gl.GL_BLEND)
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(vao)
        u = self.uniforms
        c = QColor(tint)
        gl.glUniform2f(u["uView"], pw, ph)
        gl.glUniform2f(u["uOrigin"], origin[0] * ratio, origin[1] * ratio)
        gl.glUniform1f(u["uUnit"], unit * ratio)
        gl.glUniform4f(u["uTurn"], math.cos(yaw), math.sin(yaw), math.cos(pitch), -math.sin(pitch))  # seen from above
        gl.glUniform3f(u["uTint"], c.redF(), c.greenF(), c.blueF())
        gl.glUniform1f(u["uGain"], gain)
        gl.glUniform1f(u["uLift"], 0.0 if standing else -model.height / 2)
        gl.glUniform1f(u["uSink"], (1.0 - rise) * model.height if standing else 0.0)
        if reach > 0 and standing:
            gl.glUniform1f(u["uMirror"], -1.0)
            gl.glUniform1f(u["uReach"], reach / unit)
            gl.glUniform1f(u["uBelow"], max(1.0, ph - origin[1] * ratio))
            gl.glDrawArrays(gl.GL_TRIANGLES, 0, count)
            gl.glClear(gl.GL_DEPTH_BUFFER_BIT)
        gl.glUniform1f(u["uMirror"], 1.0)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, count)
        fbo.release()
        image = fbo.toImage()
        image.setDevicePixelRatio(ratio)
        self.context.doneCurrent()
        return image


_shared = None


def renderer():
    """The one renderer the whole panel shares. Made on first use."""
    global _shared
    if _shared is None:
        _shared = MeshRenderer()
    return _shared
