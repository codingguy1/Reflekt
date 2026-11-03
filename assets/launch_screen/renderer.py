"""Compiles the scene shader and draws it into an offscreen buffer."""

from pathlib import Path

from OpenGL import GL as gl
from OpenGL.GL import shaders

from . import geometry
from .logos import render_logo

_VERTEX = """#version 330 core
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


def _fragment_source():
    source = (Path(__file__).parent / "scene.frag").read_text(encoding="utf-8")
    constants, letters, map_block = geometry.glsl_defines()
    return (
        source.replace("//@@CONSTANTS@@", constants)
        .replace("//@@LETTERS@@", letters)
        .replace("//@@MAP@@", map_block)
    )


class Renderer:
    def __init__(self):
        self.program = shaders.compileProgram(
            shaders.compileShader(_VERTEX, gl.GL_VERTEX_SHADER),
            shaders.compileShader(_fragment_source(), gl.GL_FRAGMENT_SHADER),
            validate=False,
        )
        self.vao = gl.glGenVertexArrays(1)
        self.fbo = gl.glGenFramebuffers(1)
        self.tex = gl.glGenTextures(1)
        self.size = (0, 0)
        self._locations = {}
        self.logo_textures = {}
        # Logos are drawn as vectors, so a taller canvas keeps them sharp at 4K.
        self.logo_height = 1440
        self.gpu_name = gl.glGetString(gl.GL_RENDERER).decode()

    def _resize(self, w, h):
        if (w, h) == self.size:
            return
        self.size = (w, h)
        gl.glBindTexture(gl.GL_TEXTURE_2D, self.tex)
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA8, w, h, 0, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, None)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0, gl.GL_TEXTURE_2D, self.tex, 0)

    def _loc(self, name):
        loc = self._locations.get(name)
        if loc is None:
            loc = gl.glGetUniformLocation(self.program, name)
            self._locations[name] = loc
        return loc

    def _set(self, name, value):
        loc = self._loc(name)
        if loc < 0:
            return
        if isinstance(value, int):
            gl.glUniform1i(loc, value)
        elif isinstance(value, float):
            gl.glUniform1f(loc, value)
        elif len(value) == 0:
            return
        elif isinstance(value[0], (tuple, list)):
            flat = [c for v in value for c in v]
            {2: gl.glUniform2fv, 3: gl.glUniform3fv, 4: gl.glUniform4fv}[len(value[0])](loc, len(value), flat)
        elif name in ("uLit", "uLZ"):
            gl.glUniform1fv(loc, len(value), list(value))
        else:
            {2: gl.glUniform2f, 3: gl.glUniform3f, 4: gl.glUniform4f}[len(value)](loc, *value)

    def _bind_logo(self, key):
        """Upload a logo the first time it's needed, and bind it for this frame."""
        gl.glActiveTexture(gl.GL_TEXTURE0)
        if key is None:
            gl.glBindTexture(gl.GL_TEXTURE_2D, 0)
            return
        tex = self.logo_textures.get((key, self.logo_height))
        if tex is None:
            image = render_logo(key, self.logo_height)
            data = image.bits()
            data.setsize(image.sizeInBytes())
            tex = gl.glGenTextures(1)
            gl.glBindTexture(gl.GL_TEXTURE_2D, tex)
            gl.glPixelStorei(gl.GL_UNPACK_ALIGNMENT, 4)
            gl.glTexImage2D(
                gl.GL_TEXTURE_2D, 0, gl.GL_RGBA8, image.width(), image.height(), 0,
                gl.GL_RGBA, gl.GL_UNSIGNED_BYTE, bytes(data),
            )
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MAG_FILTER, gl.GL_LINEAR)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_S, gl.GL_CLAMP_TO_EDGE)
            gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_WRAP_T, gl.GL_CLAMP_TO_EDGE)
            self.logo_textures[(key, self.logo_height)] = tex
        gl.glBindTexture(gl.GL_TEXTURE_2D, tex)

    def render(self, w, h, state, aa=1):
        """Draw `state` into the internal buffer, leaving it bound for reading."""
        self._resize(w, h)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, self.fbo)
        gl.glViewport(0, 0, w, h)
        gl.glDisable(gl.GL_DEPTH_TEST)
        gl.glDisable(gl.GL_BLEND)
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao)
        self._bind_logo(state.get("logo"))
        self._set("uRes", (float(w), float(h)))
        self._set("uAA", int(aa))
        for name, value in state.items():
            if name != "logo":
                self._set(name, value)
        gl.glDrawArrays(gl.GL_TRIANGLES, 0, 3)

    def blit_to(self, target_fbo, w, h):
        src_w, src_h = self.size
        gl.glBindFramebuffer(gl.GL_READ_FRAMEBUFFER, self.fbo)
        gl.glBindFramebuffer(gl.GL_DRAW_FRAMEBUFFER, target_fbo)
        gl.glBlitFramebuffer(0, 0, src_w, src_h, 0, 0, w, h, gl.GL_COLOR_BUFFER_BIT, gl.GL_LINEAR)
        gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, target_fbo)
