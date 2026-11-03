"""Procedural soundtrack generator for the 8-second Reflekt animated logo intro.

Synthesizes a minimal, modern tech-brand soundscape synchronized to the
LogoFlat 4K60 animation, writes the master mix and individual stems as WAVs,
renders a diagnostic waveform + loudness chart with Pillow, and muxes the
soundtrack onto the rendered 4K video via ffmpeg.

Usage (from the assets folder):
  ..\\.venv\\Scripts\\python.exe -m launch_screen.sound
"""

from __future__ import annotations

import json
import math
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Paths & Audio Format Constants
# ---------------------------------------------------------------------------
HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "out"
VIDEO_IN = OUT_DIR / "logo_flat_hq_2160p60.mp4"
VIDEO_OUT = OUT_DIR / "logo_flat_hq_2160p60_sound.mp4"
MIX_WAV = OUT_DIR / "intro_sound.wav"
WAVEFORM_PNG = OUT_DIR / "intro_sound_waveform.png"

SAMPLE_RATE = 48_000
DURATION = 8.0
NUM_SAMPLES = int(round(SAMPLE_RATE * DURATION))
CHANNELS = 2
SAMPLE_WIDTH_BYTES = 3  # 24-bit PCM WAV
TARGET_PEAK_DBFS = -1.05  # Targets ~ -1.0 dBFS true peak with inter-sample margin
RNG_SEED = 20261103

# ---------------------------------------------------------------------------
# Animation Event Timeline Constants (seconds)
# ---------------------------------------------------------------------------
T_START = 0.00
T_BEAM_VISIBLE = 0.43      # Incoming light beam is fully on screen
T_HIT = 1.05               # KEY MOMENT: Beam strikes the K's stem and reflects
T_LEG_FLOOR = 1.305        # Reflected beam reaches the mirror floor
T_LEG_DONE = 1.45          # Reflected beam finishes drawing the K's lower leg
T_FLARE_END = 1.82         # Impact star flare at the K junction lingers and fades
T_SOLID_START = 2.50       # Glowing K rays begin solidifying into 3D dark chrome
T_WAKE_WORD = 2.90         # Specular light begins spreading across REFLEKT letters
T_SOLID_END = 3.45         # K is fully solid 3D chrome
T_SETTLE_START = 4.00      # Camera begins gently leveling out
T_FADE_START = 4.30        # 3D scene begins crossfading to flat 2D white logo
T_SETTLE_END = 4.70        # Camera finishes settling
T_FADE_END = 5.40          # Crossfade to flat 2D white logo is complete
T_SILENCE_START = 7.55     # Everything has decayed to true digital silence by here
T_END = 8.00               # Exact end of file

# Stereo positions (-1.0 = full left, 0.0 = center, +1.0 = full right)
PAN_BEAM_ENTRY = 0.72      # Enters from top-right
PAN_K_STEM = 0.22          # K sits slightly right of center in the word REFLEKT
PAN_K_LEG_END = 0.36       # Lower leg extends down-right from K stem


# ---------------------------------------------------------------------------
# Core DSP Utilities
# ---------------------------------------------------------------------------
def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    """Cubic Hermite smoothstep interpolation on a time array."""
    if edge1 <= edge0:
        return (x >= edge1).astype(np.float64)
    u = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def raised_cosine_env(
    t: np.ndarray,
    t_on: float,
    attack: float,
    hold: float,
    release: float,
) -> np.ndarray:
    """Smooth raised-cosine attack-hold-release envelope."""
    env = np.zeros_like(t, dtype=np.float64)
    t_peak = t_on + attack
    t_rel = t_peak + hold
    t_off = t_rel + release

    if attack > 0.0:
        mask_a = (t >= t_on) & (t < t_peak)
        u = (t[mask_a] - t_on) / attack
        env[mask_a] = 0.5 * (1.0 - np.cos(math.pi * u))

    mask_h = (t >= t_peak) & (t < t_rel)
    env[mask_h] = 1.0

    if release > 0.0:
        mask_r = (t >= t_rel) & (t < t_off)
        u = (t[mask_r] - t_rel) / release
        env[mask_r] = 0.5 * (1.0 + np.cos(math.pi * u))

    return env


def exp_attack_decay(
    t: np.ndarray,
    t0: float,
    attack_s: float,
    decay_tau: float,
    max_len: float = 4.5,
) -> np.ndarray:
    """Fast smooth attack followed by exponential decay."""
    env = np.zeros_like(t, dtype=np.float64)
    mask = (t >= t0) & (t < t0 + max_len)
    dt = t[mask] - t0
    att = 1.0 - np.exp(-dt / max(attack_s, 1e-5))
    dec = np.exp(-dt / max(decay_tau, 1e-4))
    # Cosine taper over final 50 ms of window to avoid any truncation step
    tail_fade = 1.0 - smoothstep(max_len - 0.05, max_len, dt)
    env[mask] = att * dec * tail_fade
    return env


def constant_power_pan(mono: np.ndarray, pan: float | np.ndarray) -> np.ndarray:
    """Pan a 1D signal into (N, 2) stereo using constant-power sine/cosine law."""
    p = np.clip(pan, -1.0, 1.0)
    angle = (p + 1.0) * (math.pi / 4.0)
    left = mono * np.cos(angle)
    right = mono * np.sin(angle)
    return np.column_stack((left, right))


def one_pole_lowpass(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    """Simple zero-click one-pole lowpass filter along axis 0."""
    rc = 1.0 / (2.0 * math.pi * max(cutoff_hz, 1.0))
    dt = 1.0 / SAMPLE_RATE
    alpha = dt / (rc + dt)
    out = np.zeros_like(x, dtype=np.float64)
    acc = np.zeros(x.shape[1:], dtype=np.float64)
    b = 1.0 - alpha
    for i in range(len(x)):
        acc = alpha * x[i] + b * acc
        out[i] = acc
    return out


def one_pole_highpass(x: np.ndarray, cutoff_hz: float) -> np.ndarray:
    """Simple one-pole highpass via subtraction of lowpass."""
    return x - one_pole_lowpass(x, cutoff_hz)


def time_varying_svf(
    x: np.ndarray,
    cutoff_hz: np.ndarray,
    q: float = 2.0,
    mode: str = "bp",
) -> np.ndarray:
    """Chamberlin / Cytomic trapezoidal state-variable filter with time-varying cutoff."""
    out = np.zeros_like(x, dtype=np.float64)
    ic1eq = 0.0
    ic2eq = 0.0
    k = 1.0 / max(q, 0.25)
    g_arr = np.tan(math.pi * np.clip(cutoff_hz, 20.0, SAMPLE_RATE * 0.45) / SAMPLE_RATE)
    a1_arr = 1.0 / (1.0 + g_arr * (g_arr + k))
    a2_arr = g_arr * a1_arr
    a3_arr = g_arr * a2_arr

    for i in range(len(x)):
        v0 = float(x[i])
        a1 = float(a1_arr[i])
        a2 = float(a2_arr[i])
        a3 = float(a3_arr[i])
        v3 = v0 - ic2eq
        v1 = a1 * ic1eq + a2 * v3
        v2 = ic2eq + a2 * ic1eq + a3 * v3
        ic1eq = 2.0 * v1 - ic1eq
        ic2eq = 2.0 * v2 - ic2eq
        if mode == "lp":
            out[i] = v2
        elif mode == "hp":
            out[i] = v0 - k * v1 - v2
        else:  # bandpass
            out[i] = v1
    return out


def build_stereo_reverb_ir(
    rng: np.random.Generator,
    rt60: float = 1.85,
    ir_seconds: float = 2.4,
) -> np.ndarray:
    """Synthesize a studio-style stereo impulse response (early taps + diffuse tail)."""
    n_ir = int(round(ir_seconds * SAMPLE_RATE))
    t_ir = np.arange(n_ir, dtype=np.float64) / SAMPLE_RATE
    ir = np.zeros((n_ir, 2), dtype=np.float64)

    # 1. Discrete early reflections (Schroeder/chamber geometry on a reflective stage)
    early_taps = [
        (0.0083, 0.34, -0.35),
        (0.0137, 0.29, +0.42),
        (0.0191, 0.24, -0.52),
        (0.0269, 0.21, +0.28),
        (0.0343, 0.18, -0.22),
        (0.0431, 0.15, +0.48),
        (0.0547, 0.13, -0.40),
        (0.0683, 0.11, +0.30),
    ]
    for delay_s, gain, pan in early_taps:
        idx = int(round(delay_s * SAMPLE_RATE))
        if idx < n_ir:
            angle = (pan + 1.0) * (math.pi / 4.0)
            ir[idx, 0] += gain * math.cos(angle)
            ir[idx, 1] += gain * math.sin(angle)

    # Soften early taps slightly so transients bloom rather than rattle
    ir = one_pole_lowpass(ir, 7200.0)

    # 2. Diffuse late reverberation with frequency-dependent decay (air absorption)
    decay_rate = math.log(1000.0) / max(rt60, 0.2)
    late_onset = smoothstep(0.006, 0.042, t_ir)
    env_mid = late_onset * np.exp(-decay_rate * t_ir)
    env_hi = late_onset * np.exp(-decay_rate * 2.15 * t_ir)

    noise_mid = rng.standard_normal((n_ir, 2))
    noise_hi = rng.standard_normal((n_ir, 2))
    diffuse_mid = one_pole_lowpass(noise_mid, 2400.0) * env_mid[:, None]
    diffuse_hi = one_pole_highpass(one_pole_lowpass(noise_hi, 8500.0), 2400.0) * env_hi[:, None]

    diffuse = 0.020 * diffuse_mid + 0.011 * diffuse_hi
    diffuse = one_pole_highpass(diffuse, 125.0)

    ir += diffuse
    # Smooth fade at end of IR
    tail_taper = 1.0 - smoothstep(ir_seconds - 0.15, ir_seconds, t_ir)
    ir *= tail_taper[:, None]
    return ir


def apply_stereo_reverb(
    stereo: np.ndarray,
    ir: np.ndarray,
    wet: float = 0.22,
    cross_mix: float = 0.35,
) -> np.ndarray:
    """Convolve a stereo signal with the stereo IR via fast FFT and return wet + dry."""
    if wet <= 0.0:
        return stereo.copy()
    n = len(stereo)
    n_fft = 1 << (n + len(ir) - 1).bit_length()

    # Cross-feed input slightly into the reverb so panned sources bloom across both channels
    rev_in = np.column_stack((
        (1.0 - cross_mix) * stereo[:, 0] + cross_mix * stereo[:, 1],
        (1.0 - cross_mix) * stereo[:, 1] + cross_mix * stereo[:, 0],
    ))

    S = np.fft.rfft(rev_in, n=n_fft, axis=0)
    H = np.fft.rfft(ir, n=n_fft, axis=0)
    wet_sig = np.fft.irfft(S * H, n=n_fft, axis=0)[:n]
    return stereo + wet * wet_sig


# ---------------------------------------------------------------------------
# Layer 1: Incoming Light Beam Whoosh & Photonic Filament (0.00 - 1.45s)
# ---------------------------------------------------------------------------
def synth_beam_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Soft airy whoosh and photonic hum panning top-right to the K stem."""
    # Envelope builds as the beam enters from top-right (visible ~0.43s) to impact at 1.05s
    env_in = smoothstep(0.03, T_BEAM_VISIBLE, t) * (
        0.38 + 0.62 * smoothstep(T_BEAM_VISIBLE, T_HIT - 0.012, t)
    )
    # Crisp energy transfer right at impact (1.05s), with a soft reflection trace to 1.45s
    cut_at_hit = 1.0 - smoothstep(T_HIT - 0.005, T_HIT + 0.010, t)
    env_approach = env_in * cut_at_hit

    # 1. Silky dual-formant filtered noise whoosh (optical air movement)
    raw_noise = rng.standard_normal(len(t))
    pinkish = one_pole_lowpass(raw_noise, 1900.0)
    sweep_progress = smoothstep(0.12, T_HIT, t) ** 1.60
    f_low = 320.0 + 1950.0 * sweep_progress
    f_high = 950.0 + 4400.0 * sweep_progress

    whoosh_body = time_varying_svf(pinkish, f_low, q=2.5, mode="bp")
    whoosh_air = time_varying_svf(raw_noise, f_high, q=3.2, mode="bp")
    whoosh_in = (0.115 * whoosh_body + 0.048 * whoosh_air) * env_approach

    # 2. Photonic harmonic filament (delicate glassy carrier rising subtly into impact)
    doppler = 1.0 + 0.082 * (smoothstep(0.42, T_HIT, t) ** 2.1)
    f_carrier = 587.33 * doppler  # D5 rising into the A5/E6 impact reflection
    phase1 = 2.0 * math.pi * np.cumsum(f_carrier) / SAMPLE_RATE
    phase2 = 2.0 * math.pi * np.cumsum(f_carrier * 1.501) / SAMPLE_RATE
    filament = (
        0.046 * np.sin(phase1 + 0.35 * np.sin(phase2))
        + 0.024 * np.sin(2.0 * phase1 + 0.6)
    ) * env_approach

    # 3. Reflected ray drawing the lower leg (1.05s - 1.45s)
    env_leg = (
        smoothstep(T_HIT, T_HIT + 0.016, t)
        * (1.0 - smoothstep(T_LEG_FLOOR, T_LEG_DONE + 0.06, t))
    )
    leg_progress = smoothstep(T_HIT, T_LEG_DONE, t)
    f_leg = 2200.0 - 1250.0 * leg_progress
    leg_whoosh = time_varying_svf(pinkish, f_leg, q=2.8, mode="bp") * env_leg * 0.068

    f_leg_tone = 880.0 * (1.0 - 0.12 * leg_progress)
    leg_phase = 2.0 * math.pi * np.cumsum(f_leg_tone) / SAMPLE_RATE
    leg_filament = 0.028 * np.sin(leg_phase) * env_leg

    # Dynamic stereo trajectory: top-right (+0.72) -> K stem (+0.22) -> lower leg (+0.36)
    pan_curve = np.where(
        t <= T_HIT,
        PAN_BEAM_ENTRY + (PAN_K_STEM - PAN_BEAM_ENTRY) * smoothstep(0.10, T_HIT, t),
        PAN_K_STEM + (PAN_K_LEG_END - PAN_K_STEM) * smoothstep(T_HIT, T_LEG_DONE, t),
    )

    mono = whoosh_in + filament + leg_whoosh + leg_filament
    stereo = constant_power_pan(mono, pan_curve)
    return apply_stereo_reverb(stereo, ir, wet=0.22)


# ---------------------------------------------------------------------------
# Layer 2: Priority 1 - The 1.05s Crystalline Mirror Impact Ping
# ---------------------------------------------------------------------------
def synth_ping_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Crisp, glassy/crystalline ping at 1.05s with bright transient, detuned modal tail, and sub thump."""
    n = len(t)
    stereo_dry = np.zeros((n, 2), dtype=np.float64)

    mask = (t >= T_HIT) & (t < T_HIT + 4.2)
    dt = t[mask] - T_HIT

    # 1. Optical glass micro-transient (0 - 14 ms) + brushed-chrome stem body tap
    click_env = np.exp(-dt / 0.0020)
    chirp_phase = 2.0 * math.pi * (3300.0 * dt + 24.0 * (1.0 - np.exp(-dt / 0.0014)))
    glass_snap = (
        0.16 * np.sin(chirp_phase + 0.4) * click_env
        + 0.09 * np.sin(2.0 * math.pi * 6900.0 * dt + 1.1) * np.exp(-dt / 0.0012)
    )

    # Brushed-chrome stem knock (solid physical authority behind the glass snap)
    knock_phase = 2.0 * math.pi * (195.0 * dt + 1.7 * (1.0 - np.exp(-dt / 0.009)))
    chrome_knock = 0.13 * np.sin(knock_phase + 0.25) * (1.0 - np.exp(-dt / 0.0008)) * np.exp(-dt / 0.026)

    transient_stereo = constant_power_pan(glass_snap + chrome_knock, PAN_K_STEM)
    stereo_dry[mask] += transient_stereo

    # 2. Crystalline modal resonator bank (A5 = 880 Hz & E6 = 1318.5 Hz crystal modes)
    # Subtle pitch-envelope micro-drop (+16 cents settling in 5.5 ms) for authentic glass strike
    pitch_bend = 0.0093 * (1.0 - np.exp(-dt / 0.0055))
    att_fast = 1.0 - np.exp(-dt / 0.0008)

    # Each mode: (freq_hz, amp, decay_tau_s, stereo_detune_hz, pan_offset)
    crystal_modes = [
        (880.00, 0.245, 1.22, 1.45, +0.00),   # A5 fundamental crystal body
        (1318.51, 0.195, 1.02, -1.90, +0.06),  # E6 open fifth luminous ring
        (1760.00, 0.140, 0.86, 2.35, -0.05),   # A6 octave clarity
        (2217.46, 0.098, 0.72, -2.80, +0.08),  # C#7 major-9th harmonic sheen
        (2637.02, 0.082, 0.60, 3.20, -0.07),   # E7 upper bell partial
        (3682.50, 0.050, 0.38, -4.10, +0.10),  # Inharmonic crystal mode (f0 * 4.185)
        (4668.00, 0.032, 0.25, 4.90, -0.09),   # Inharmonic glass brilliance (f0 * 5.305)
        (6195.00, 0.018, 0.15, -5.60, +0.05),  # Ultra-crisp optical air partial
    ]

    modal_l = np.zeros_like(dt)
    modal_r = np.zeros_like(dt)
    tail_fade = 1.0 - smoothstep(3.8, 4.2, dt)
    golden_angle = 2.39996322972865332  # Disperses initial modal phases naturally

    for idx, (freq, amp, tau, detune_hz, pan_off) in enumerate(crystal_modes):
        env_m = att_fast * np.exp(-dt / tau) * tail_fade
        phi0 = (idx * golden_angle) % (2.0 * math.pi)
        # Subtle FM glass index that decays rapidly over the first 45 ms
        fm_mod = 0.38 * np.exp(-dt / 0.042) * np.sin(2.0 * math.pi * (freq * 2.003) * dt + phi0)

        ph_l = 2.0 * math.pi * ((freq - 0.5 * detune_hz) * dt + freq * pitch_bend) + fm_mod + phi0
        ph_r = 2.0 * math.pi * ((freq + 0.5 * detune_hz) * dt + freq * pitch_bend) + fm_mod + phi0 + 0.36

        pan_m = np.clip(PAN_K_STEM + pan_off, -1.0, 1.0)
        angle = (pan_m + 1.0) * (math.pi / 4.0)
        modal_l += amp * math.cos(angle) * np.sin(ph_l) * env_m
        modal_r += amp * math.sin(angle) * np.sin(ph_r) * env_m

    stereo_dry[mask, 0] += modal_l
    stereo_dry[mask, 1] += modal_r

    # 3. Tight, tactile sub-bass thump underneath (centered for clean low-end weight)
    sub_env = (1.0 - np.exp(-dt / 0.0030)) * np.exp(-dt / 0.115)
    # Instantaneous frequency drops from ~118 Hz down to 55 Hz (A1)
    sub_phase = 2.0 * math.pi * (55.0 * dt + 0.063 * (1.0 - np.exp(-dt / 0.028)))
    sub_thump = 0.255 * np.sin(sub_phase) * sub_env
    stereo_dry[mask] += constant_power_pan(sub_thump, 0.05)

    # Gentle soft-knee saturation on the dry impact so the transient is punchy without spiky crest
    stereo_dry[mask] = np.tanh(stereo_dry[mask] * 1.18) / 1.18

    # 4. Delicate floor-kiss harmonic tap at T_LEG_FLOOR (1.305s) when reflected ray touches the floor
    mask_fl = (t >= T_LEG_FLOOR) & (t < T_LEG_FLOOR + 1.4)
    dt_fl = t[mask_fl] - T_LEG_FLOOR
    fl_env = (1.0 - np.exp(-dt_fl / 0.0012)) * np.exp(-dt_fl / 0.34)
    fl_sig = (
        0.048 * np.sin(2.0 * math.pi * 1318.51 * dt_fl)
        + 0.028 * np.sin(2.0 * math.pi * 2637.02 * dt_fl + 0.5)
        + 0.015 * np.sin(2.0 * math.pi * 3955.53 * dt_fl + 1.2) * np.exp(-dt_fl / 0.12)
    ) * fl_env
    stereo_dry[mask_fl] += constant_power_pan(fl_sig, PAN_K_LEG_END)

    # Apply lush stereo shimmer reverb (keeping sub tight by highpassing reverb send)
    rev_send = one_pole_highpass(stereo_dry, 180.0)
    wet_only = apply_stereo_reverb(rev_send, ir, wet=1.0) - rev_send
    return stereo_dry + 0.36 * wet_only


# ---------------------------------------------------------------------------
# Layer 3: Star Flare Sparkle & Ethereal Ray Shimmer (1.05 - 2.50s)
# ---------------------------------------------------------------------------
def synth_sparkle_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Delicate crystalline scintillation for the impact flare (1.05-1.82s) and glowing K rays."""
    n = len(t)
    stereo = np.zeros((n, 2), dtype=np.float64)

    # 1. Micro-crystalline harmonic droplets during the star flare (1.06s - 1.82s)
    sparkle_notes = [
        1174.66,  # D6
        1318.51,  # E6
        1479.98,  # F#6
        1760.00,  # A6
        2217.46,  # C#7
        2637.02,  # E7
        2959.96,  # F#7
        3520.00,  # A7
    ]
    n_grains = 24
    for idx in range(n_grains):
        u = idx / (n_grains - 1)
        t_grain = T_HIT + 0.018 + 0.68 * (u ** 1.35) + float(rng.uniform(-0.006, 0.006))
        freq = sparkle_notes[(idx * 3 + int(rng.integers(0, 2))) % len(sparkle_notes)]
        amp = 0.045 * math.exp(-2.1 * u) * float(rng.uniform(0.80, 1.15))
        tau = 0.080 + 0.055 * (1.0 - u)
        pan_g = PAN_K_STEM + float(rng.uniform(-0.28, 0.30))

        g_mask = (t >= t_grain) & (t < t_grain + 0.45)
        dt_g = t[g_mask] - t_grain
        env_g = (0.5 * (1.0 - np.cos(math.pi * np.clip(dt_g / 0.0035, 0.0, 1.0)))) * np.exp(-dt_g / tau)
        sig_g = amp * (
            np.sin(2.0 * math.pi * freq * dt_g)
            + 0.35 * np.sin(2.0 * math.pi * (freq * 2.002) * dt_g) * np.exp(-dt_g / (tau * 0.5))
        ) * env_g
        stereo[g_mask] += constant_power_pan(sig_g, pan_g)

    # 2. Ethereal light-ray sustain (1.08s - 2.65s) while the K's arm and leg stand as pure light
    ray_env = raised_cosine_env(t, T_HIT + 0.04, attack=0.22, hold=1.10, release=0.55)
    ray_mod = 0.88 + 0.12 * np.sin(2.0 * math.pi * 0.95 * t)
    shimmer_l = (
        0.022 * np.sin(2.0 * math.pi * 880.0 * t + 0.25 * np.sin(2.0 * math.pi * 2.4 * t))
        + 0.015 * np.sin(2.0 * math.pi * 1318.51 * t)
        + 0.010 * np.sin(2.0 * math.pi * 1760.0 * t)
    ) * ray_env * ray_mod
    shimmer_r = (
        0.022 * np.sin(2.0 * math.pi * 881.2 * t - 0.25 * np.sin(2.0 * math.pi * 2.1 * t))
        + 0.015 * np.sin(2.0 * math.pi * 1319.9 * t + 0.6)
        + 0.010 * np.sin(2.0 * math.pi * 1761.5 * t + 1.1)
    ) * ray_env * ray_mod

    stereo[:, 0] += shimmer_l * 0.78
    stereo[:, 1] += shimmer_r * 1.05

    return apply_stereo_reverb(stereo, ir, wet=0.38)


# ---------------------------------------------------------------------------
# Layer 4: Materialize Swell & Chrome Edge Glint (2.50 - 3.45s)
# ---------------------------------------------------------------------------
def synth_materialize_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Gentle tonal materialize swell (2.50-3.45s) with a brushed-chrome edge glint."""
    n = len(t)
    stereo = np.zeros((n, 2), dtype=np.float64)

    # 1. Warm-to-crystalline tonal swell following k_solid = smooth(2.50, 3.45, t)
    swell_env = raised_cosine_env(t, T_SOLID_START - 0.08, attack=0.58, hold=0.22, release=0.65)
    solid_curve = smoothstep(T_SOLID_START, T_SOLID_END, t)

    # Subtle harmonic condensation: slight upward focus that locks cleanly into A3/D4/E4/A4/C#5
    condense = 1.0 - 0.012 * (1.0 - solid_curve) * np.exp(-np.maximum(0.0, t - T_SOLID_START) / 0.35)

    # Voicing: A3 (220), D4 (293.66), E4 (329.63), A4 (440), C#5 (554.37), E5 (659.25)
    swell_freqs = [
        (220.00, 0.048, -0.10),
        (293.66, 0.042, +0.18),
        (329.63, 0.036, -0.22),
        (440.00, 0.032, +0.26),
        (554.37, 0.022, -0.15),
        (659.25, 0.019, +0.20),
    ]
    for idx, (freq, amp, pan_v) in enumerate(swell_freqs):
        inst_f = freq * condense
        phi0 = idx * 1.1
        ph_l = 2.0 * math.pi * np.cumsum(inst_f * 0.9992) / SAMPLE_RATE + phi0
        ph_r = 2.0 * math.pi * np.cumsum(inst_f * 1.0008) / SAMPLE_RATE + phi0 + 0.4
        voice_l = (np.sin(ph_l) + 0.25 * solid_curve * np.sin(2.0 * ph_l)) * amp * swell_env
        voice_r = (np.sin(ph_r) + 0.25 * solid_curve * np.sin(2.0 * ph_r)) * amp * swell_env
        angle = (pan_v + 1.0) * (math.pi / 4.0)
        stereo[:, 0] += voice_l * math.cos(angle)
        stereo[:, 1] += voice_r * math.sin(angle)

    # Subtle tactile "chrome lock" sub-mid pulse around 3.05s when solid mass settles
    lock_env = raised_cosine_env(t, 2.72, attack=0.28, hold=0.08, release=0.38)
    lock_tone = 0.055 * np.sin(2.0 * math.pi * 110.0 * t) * lock_env
    stereo += constant_power_pan(lock_tone, PAN_K_STEM * 0.6)

    # 2. Chrome Edge Glint (2.82s - 3.50s): specular highlight sweeping across the letters
    glint_env = raised_cosine_env(t, T_WAKE_WORD - 0.10, attack=0.24, hold=0.12, release=0.38)
    glint_sweep = smoothstep(T_WAKE_WORD - 0.10, T_SOLID_END + 0.10, t)

    # Silky metallic sheen (filtered breath + crystalline high harmonic arc)
    fine_noise = rng.standard_normal(n)
    f_glint = 1800.0 + 2600.0 * np.sin(math.pi * glint_sweep)
    glint_air = time_varying_svf(fine_noise, f_glint, q=4.2, mode="bp") * glint_env * 0.028

    # Delicate glassy edge harmonics (C#6 -> E6 -> A6 -> C#7 soft specular shimmer)
    glint_tones = [
        (2.86, 1108.73, 0.024, +0.24),  # C#6
        (2.96, 1318.51, 0.028, +0.10),  # E6
        (3.06, 1760.00, 0.030, -0.06),  # A6
        (3.16, 2217.46, 0.022, -0.22),  # C#7
    ]
    glint_bell = np.zeros((n, 2), dtype=np.float64)
    for t_g, f_g, a_g, p_g in glint_tones:
        env_g = exp_attack_decay(t, t_g, attack_s=0.012, decay_tau=0.22, max_len=0.85)
        dt_g = np.maximum(0.0, t - t_g)
        tone_g = a_g * (
            np.sin(2.0 * math.pi * f_g * dt_g)
            + 0.3 * np.sin(2.0 * math.pi * (f_g * 2.0) * dt_g) * np.exp(-dt_g / 0.09)
        ) * env_g
        glint_bell += constant_power_pan(tone_g, p_g)

    glint_pan = 0.25 - 0.50 * glint_sweep
    stereo += constant_power_pan(glint_air, glint_pan) + glint_bell

    return apply_stereo_reverb(stereo, ir, wet=0.30)


# ---------------------------------------------------------------------------
# Layer 5: Camera Settle & Warm 2D Logo Resolution Chord (4.00 - 7.55s)
# ---------------------------------------------------------------------------
def synth_resolve_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Warm, resolved Dadd9/Dmaj9 logo chord blooming with the 2D crossfade and decaying to silence."""
    n = len(t)
    stereo = np.zeros((n, 2), dtype=np.float64)

    # 1. Gentle camera settle breath (4.00 - 4.70s)
    settle_env = raised_cosine_env(t, T_SETTLE_START, attack=0.25, hold=0.15, release=0.40)
    settle_noise = one_pole_lowpass(rng.standard_normal(n), 280.0)
    settle_glide = 1.0 - 0.08 * smoothstep(T_SETTLE_START, T_SETTLE_END, t)
    settle_hum = 0.028 * np.sin(2.0 * math.pi * np.cumsum(146.83 * settle_glide) / SAMPLE_RATE)
    stereo += constant_power_pan((0.014 * settle_noise + settle_hum) * settle_env, 0.0)

    # 2. Warm, resolved Dadd9 / Dmaj9 Logo Bloom (4.25s -> decays naturally into silence well before 8.0s)
    mask = (t >= T_FADE_START - 0.08) & (t < T_SILENCE_START)
    dt = t[mask] - (T_FADE_START - 0.08)

    bloom_attack = smoothstep(0.0, 0.62, dt)
    silence_taper = 1.0 - smoothstep(T_SILENCE_START - 0.55, T_SILENCE_START - 0.05, t[mask])

    # Noble, open Dadd9 / Dmaj9 voicing:
    # (freq_hz, amplitude, decay_mult, stereo_detune_hz, pan)
    chord_voices = [
        (73.416, 0.135, 1.05, 0.00, 0.00),    # D2 warm sub-bass foundation (mono-centered)
        (110.000, 0.075, 1.00, 0.18, -0.12),  # A2 fifth warmth
        (146.832, 0.095, 1.02, -0.22, +0.14), # D3 warm body root
        (220.000, 0.068, 0.95, 0.31, -0.28),  # A3 open fifth
        (277.183, 0.038, 0.88, -0.38, +0.32), # C#4 major 7th (velvet modern halo)
        (293.665, 0.052, 0.92, 0.42, -0.18),  # D4 octave core
        (329.628, 0.060, 0.90, -0.48, +0.26), # E4 major 9th (signature modern tech interval)
        (369.994, 0.045, 0.86, 0.52, -0.35),  # F#4 warm major 3rd
        (440.000, 0.038, 0.82, -0.60, +0.38), # A4 upper fifth glow
        (659.255, 0.022, 0.68, 0.75, -0.22),  # E5 crystalline top air
    ]

    harmonic_warmth = smoothstep(0.05, 0.55, dt) * np.exp(-dt / 1.15)

    chord_l = np.zeros_like(dt)
    chord_r = np.zeros_like(dt)
    for idx, (freq, amp, dec_m, detune, pan_v) in enumerate(chord_voices):
        v_env = bloom_attack * np.exp(-np.maximum(0.0, dt - 0.32) / (0.80 * dec_m)) * silence_taper
        phi0 = idx * 1.6180339887
        ph_l = 2.0 * math.pi * (freq - 0.5 * detune) * dt + phi0
        ph_r = 2.0 * math.pi * (freq + 0.5 * detune) * dt + phi0 + 0.28

        sig_l = (
            np.sin(ph_l)
            + 0.28 * harmonic_warmth * np.sin(2.0 * ph_l + 0.2)
            + 0.08 * (harmonic_warmth ** 2) * np.sin(3.0 * ph_l)
        ) * amp * v_env
        sig_r = (
            np.sin(ph_r)
            + 0.28 * harmonic_warmth * np.sin(2.0 * ph_r + 0.2)
            + 0.08 * (harmonic_warmth ** 2) * np.sin(3.0 * ph_r)
        ) * amp * v_env

        angle = (pan_v + 1.0) * (math.pi / 4.0)
        chord_l += sig_l * math.cos(angle)
        chord_r += sig_r * math.sin(angle)

    stereo[mask, 0] += np.tanh(chord_l * 1.15) / 1.15
    stereo[mask, 1] += np.tanh(chord_r * 1.15) / 1.15

    wet_chord = apply_stereo_reverb(stereo, ir, wet=0.28)
    master_fade = 1.0 - smoothstep(T_SILENCE_START - 0.45, T_SILENCE_START, t)
    wet_chord *= master_fade[:, None]
    wet_chord[t >= T_SILENCE_START] = 0.0
    return wet_chord


# ---------------------------------------------------------------------------
# Layer 6: Restrained Spatial Room Tone / Sub-Air Bed (0.00 - 7.35s)
# ---------------------------------------------------------------------------
def synth_bed_layer(t: np.ndarray, rng: np.random.Generator, ir: np.ndarray) -> np.ndarray:
    """Whisper-quiet dark-velvet room tone and sub-air bed so the 3D stage never feels sterile."""
    n = len(t)
    bed_env = (
        smoothstep(0.02, 0.38, t)
        * (1.0 - 0.35 * smoothstep(T_FADE_START, T_FADE_END, t))
        * (1.0 - smoothstep(5.60, 7.25, t))
    )

    noise_l = one_pole_highpass(one_pole_lowpass(rng.standard_normal(n), 340.0), 95.0)
    noise_r = one_pole_highpass(one_pole_lowpass(rng.standard_normal(n), 340.0), 95.0)

    drone_l = (
        0.0110 * np.sin(2.0 * math.pi * 73.416 * t)
        + 0.0075 * np.sin(2.0 * math.pi * 110.00 * t + 0.2)
        + 0.0045 * np.sin(2.0 * math.pi * 146.832 * t + 0.5)
    )
    drone_r = (
        0.0110 * np.sin(2.0 * math.pi * 73.416 * t)
        + 0.0075 * np.sin(2.0 * math.pi * 110.12 * t - 0.2)
        + 0.0045 * np.sin(2.0 * math.pi * 146.95 * t - 0.4)
    )

    stereo = np.column_stack((
        (0.0042 * noise_l + drone_l) * bed_env,
        (0.0042 * noise_r + drone_r) * bed_env,
    ))
    stereo = apply_stereo_reverb(stereo, ir, wet=0.25)
    fade_out = 1.0 - smoothstep(6.80, 7.35, t)
    stereo *= fade_out[:, None]
    stereo[t >= 7.35] = 0.0
    return stereo


# ---------------------------------------------------------------------------
# WAV I/O, Metering, Visualization & FFmpeg Muxing
# ---------------------------------------------------------------------------
def measure_true_peak_linear(stereo: np.ndarray, oversample: int = 4) -> float:
    """Measure 4x-oversampled inter-sample true peak via zero-padded FFT sinc interpolation."""
    n = len(stereo)
    n_up = n * oversample
    spec = np.fft.rfft(stereo, axis=0)
    spec_pad = np.zeros((n_up // 2 + 1, stereo.shape[1]), dtype= np.complex128)
    spec_pad[: len(spec)] = spec * oversample
    up = np.fft.irfft(spec_pad, n=n_up, axis=0)
    return float(np.max(np.abs(up)))


def dbfs(val: float) -> float:
    """Convert linear amplitude to dBFS (floor at -120 dBFS)."""
    if val <= 1e-6:
        return -120.0
    return 20.0 * math.log10(val)


def write_wav_24bit(path: Path, stereo: np.ndarray) -> None:
    """Write a float64 stereo array in [-1.0, 1.0] to a 48 kHz 24-bit PCM WAV file."""
    clipped = np.clip(stereo, -1.0, 1.0)
    max_int24 = (1 << 23) - 1
    pcm = np.round(clipped * max_int24).astype(np.int32)
    pcm = np.clip(pcm, -(1 << 23), max_int24)

    # Pack little-endian 24-bit signed integers (3 bytes per sample)
    flat = pcm.reshape(-1)
    b0 = (flat & 0xFF).astype(np.uint8)
    b1 = ((flat >> 8) & 0xFF).astype(np.uint8)
    b2 = ((flat >> 16) & 0xFF).astype(np.uint8)
    packed = np.column_stack((b0, b1, b2)).tobytes()

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(SAMPLE_WIDTH_BYTES)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(packed)


def render_waveform_png(
    path: Path,
    t: np.ndarray,
    mix: np.ndarray,
    stems: dict[str, np.ndarray],
) -> None:
    """Render a diagnostic waveform + RMS loudness-over-time PNG with event markers."""
    width, height = 1800, 1020
    img = Image.new("RGB", (width, height), (11, 13, 18))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()

    margin_l, margin_r = 90, 40
    plot_w = width - margin_l - margin_r

    def time_to_x(sec: float) -> int:
        return int(round(margin_l + (sec / DURATION) * plot_w))

    # Title banner
    draw.text(
        (margin_l, 18),
        "REFLEKT 8.0s Intro Soundtrack  |  48 kHz 24-bit Stereo  |  Waveform, Stems & Loudness Profile",
        fill=(225, 232, 245),
        font=font,
    )

    # Panel 1: Stereo Master Waveform (top: L, bottom: R)
    wave_top, wave_bot = 52, 372
    wave_mid = (wave_top + wave_bot) // 2
    half_h = (wave_bot - wave_top) // 2 - 10
    draw.rectangle([margin_l, wave_top, width - margin_r, wave_bot], outline=(38, 44, 58), fill=(15, 18, 25))
    draw.line([(margin_l, wave_mid), (width - margin_r, wave_mid)], fill=(40, 48, 64), width=1)
    draw.text((16, wave_top + 12), "Master Mix", fill=(165, 180, 205), font=font)
    draw.text((16, wave_top + 30), "L / R Peak", fill=(120, 135, 160), font=font)

    samples_per_col = len(mix) / plot_w
    for col in range(plot_w):
        i0 = int(col * samples_per_col)
        i1 = min(len(mix), max(i0 + 1, int((col + 1) * samples_per_col)))
        seg = mix[i0:i1]
        peak_l = float(np.max(np.abs(seg[:, 0])))
        peak_r = float(np.max(np.abs(seg[:, 1])))
        rms_lr = float(np.sqrt(np.mean(seg ** 2)))

        x = margin_l + col
        y_l = int(round(wave_mid - peak_l * half_h))
        y_r = int(round(wave_mid + peak_r * half_h))
        y_rms_l = int(round(wave_mid - rms_lr * half_h))
        y_rms_r = int(round(wave_mid + rms_lr * half_h))

        draw.line([(x, y_l), (x, y_r)], fill=(65, 135, 210), width=1)
        draw.line([(x, y_rms_l), (x, y_rms_r)], fill=(125, 205, 255), width=1)

    # Panel 2:Loudness Envelope (dBFS Short-term RMS & Peak Envelope, 0 to -70 dBFS)
    db_top, db_bot = 398, 638
    db_min, db_max = -72.0, 0.0
    draw.rectangle([margin_l, db_top, width - margin_r, db_bot], outline=(38, 44, 58), fill=(15, 18, 25))
    draw.text((16, db_top + 12), "Loudness", fill=(165, 180, 205), font=font)
    draw.text((16, db_top + 30), "(dBFS)", fill=(120, 135, 160), font=font)

    def db_to_y(db_val: float) -> int:
        clamped = max(db_min, min(db_max, db_val))
        u = (db_max - clamped) / (db_max - db_min)
        return int(round(db_top + 8 + u * (db_bot - db_top - 16)))

    for grid_db in (-1, -12, -24, -36, -48, -60):
        gy = db_to_y(grid_db)
        color = (75, 50, 58) if grid_db == -1 else (30, 36, 48)
        draw.line([(margin_l, gy), (width - margin_r, gy)], fill=color, width=1)
        draw.text((margin_l - 48, gy - 6), f"{grid_db:>3d} dB", fill=(130, 142, 165), font=font)

    win_samples = int(0.050 * SAMPLE_RATE)  # 50 ms sliding RMS window
    peak_pts = []
    rms_pts = []
    for col in range(plot_w):
        center = int((col + 0.5) * samples_per_col)
        w0 = max(0, center - win_samples // 2)
        w1 = min(len(mix), center + win_samples // 2)
        seg = mix[w0:w1]
        pk_db = dbfs(float(np.max(np.abs(seg))))
        rm_db = dbfs(float(np.sqrt(np.mean(seg ** 2))))
        x = margin_l + col
        peak_pts.append((x, db_to_y(pk_db)))
        rms_pts.append((x, db_to_y(rm_db)))

    if len(peak_pts) > 1:
        draw.line(peak_pts, fill=(95, 165, 235), width=2)
        draw.line(rms_pts, fill=(245, 195, 95), width=2)
    draw.text((margin_l + 14, db_top + 10), "Blue: 50ms Peak dBFS   |   Gold: 50ms RMS dBFS", fill=(195, 205, 225), font=font)

    # Panel 3: Individual Stem Energy Strips
    stem_top, stem_bot = 664, 945
    stem_names = list(stems.keys())
    row_h = (stem_bot - stem_top) // len(stem_names)
    stem_colors = {
        "beam": (95, 190, 255),
        "ping": (140, 235, 255),
        "sparkle": (185, 155, 255),
        "materialize": (110, 225, 185),
        "resolve": (255, 190, 105),
        "bed": (130, 150, 180),
    }

    for idx, name in enumerate(stem_names):
        r0 = stem_top + idx * row_h
        r1 = r0 + row_h - 6
        rmid = (r0 + r1) // 2
        rh = (r1 - r0) // 2 - 2
        draw.rectangle([margin_l, r0, width - margin_r, r1], outline=(34, 40, 52), fill=(15, 18, 25))
        draw.text((16, rmid - 6), name, fill=stem_colors.get(name, (180, 195, 220)), font=font)

        s_arr = stems[name]
        c_rgb = stem_colors.get(name, (140, 180, 230))
        for col in range(plot_w):
            i0 = int(col * samples_per_col)
            i1 = min(len(s_arr), max(i0 + 1, int((col + 1) * samples_per_col)))
            pk = float(np.max(np.abs(s_arr[i0:i1])))
            # Non-linear visual gamma so quiet beds/tails remain clearly inspectable
            vis = min(1.0, (pk / 0.85) ** 0.65)
            h_px = int(round(vis * rh))
            if h_px > 0:
                x = margin_l + col
                draw.line([(x, rmid - h_px), (x, rmid + h_px)], fill=c_rgb, width=1)

    # Event Timeline Vertical Markers across all panels
    events = [
        (T_BEAM_VISIBLE, "0.43s Beam On-Screen", (110, 165, 220)),
        (T_HIT, "1.05s KEY HIT & PING", (255, 115, 115)),
        (T_LEG_DONE, "1.45s Leg Drawn", (135, 190, 235)),
        (T_FLARE_END, "1.82s Flare End", (185, 155, 245)),
        (T_SOLID_START, "2.50s Solidify Start", (110, 225, 185)),
        (T_SOLID_END, "3.45s Solid Chrome", (110, 225, 185)),
        (T_SETTLE_START, "4.00s Settle", (175, 185, 205)),
        (T_FADE_START, "4.30s 2D Crossfade", (255, 195, 105)),
        (T_FADE_END, "5.40s Hold 2D Logo", (255, 215, 130)),
        (T_SILENCE_START, "7.55s Silence", (130, 145, 165)),
    ]

    for idx, (ev_t, label, color) in enumerate(events):
        x = time_to_x(ev_t)
        for y in range(wave_top, stem_bot, 6):
            draw.line([(x, y), (x, min(y + 3, stem_bot))], fill=color, width=1)
        label_y = wave_top + 8 + (idx % 3) * 14
        draw.text((x + 4, label_y), label, fill=color, font=font)

    # Second ticks along bottom
    for sec in range(int(DURATION) + 1):
        x = time_to_x(float(sec))
        draw.line([(x, stem_bot), (x, stem_bot + 8)], fill=(150, 165, 190), width=1)
        draw.text((x - 10, stem_bot + 12), f"{sec}.0s", fill=(165, 180, 205), font=font)

    img.save(path)


def mux_audio_onto_video(video_in: Path, audio_in: Path, video_out: Path) -> None:
    """Copy the 4K60 video stream untouched and mux the stereo WAV as 320 kbps AAC."""
    cmd = [
        "ffmpeg",
        "-y",
        "-loglevel",
        "error",
        "-i",
        str(video_in),
        "-i",
        str(audio_in),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "320k",
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        str(CHANNELS),
        "-movflags",
        "+faststart",
        str(video_out),
    ]
    subprocess.run(
        cmd,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def verify_with_ffprobe(video_path: Path) -> dict:
    """Inspect the muxed MP4 with ffprobe and return stream summary."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=index,codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels,duration,bit_rate",
        "-of",
        "json",
        str(video_path),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    return json.loads(res.stdout)


# ---------------------------------------------------------------------------
# Main Entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(RNG_SEED)
    t = np.arange(NUM_SAMPLES, dtype=np.float64) / SAMPLE_RATE

    # Synthesize shared stereo impulse response for cohesive spatial stage
    ir = build_stereo_reverb_ir(rng, rt60=1.85, ir_seconds=2.4)

    # Synthesize each stem deterministically
    stems_raw: dict[str, np.ndarray] = {
        "beam": synth_beam_layer(t, rng, ir),
        "ping": synth_ping_layer(t, rng, ir),
        "sparkle": synth_sparkle_layer(t, rng, ir),
        "materialize": synth_materialize_layer(t, rng, ir),
        "resolve": synth_resolve_layer(t, rng, ir),
        "bed": synth_bed_layer(t, rng, ir),
    }

    # Sum raw stems and compute a single linear master gain so stems sum identically to the mix
    raw_mix = np.zeros((NUM_SAMPLES, CHANNELS), dtype=np.float64)
    for stem in stems_raw.values():
        raw_mix += stem

    # Enforce hard digital zero from T_SILENCE_START (7.55s) to 8.00s
    end_fade = 1.0 - smoothstep(T_SILENCE_START - 0.25, T_SILENCE_START, t)
    for name in stems_raw:
        stems_raw[name] *= end_fade[:, None]
        stems_raw[name][t >= T_SILENCE_START] = 0.0
    raw_mix *= end_fade[:, None]
    raw_mix[t >= T_SILENCE_START] = 0.0

    raw_true_peak = measure_true_peak_linear(raw_mix, oversample=4)
    target_linear = 10.0 ** (TARGET_PEAK_DBFS / 20.0)
    master_gain = target_linear / max(raw_true_peak, 1e-9)

    stems: dict[str, np.ndarray] = {}
    for name, arr in stems_raw.items():
        scaled = arr * master_gain
        stems[name] = scaled
        stem_path = OUT_DIR / f"intro_sound_{name}.wav"
        write_wav_24bit(stem_path, scaled)

    mix = raw_mix * master_gain
    write_wav_24bit(MIX_WAV, mix)

    # Render diagnostic waveform & loudness PNG
    render_waveform_png(WAVEFORM_PNG, t, mix, stems)

    # Mux audio onto the 4K60 video
    mux_audio_onto_video(VIDEO_IN, MIX_WAV, VIDEO_OUT)

    # Metering & Verification Output
    sample_peak_db = dbfs(float(np.max(np.abs(mix))))
    true_peak_db = dbfs(measure_true_peak_linear(mix, oversample=4))
    overall_rms_db = dbfs(float(np.sqrt(np.mean(mix ** 2))))

    print("=== REFLEKT SOUNDTRACK METERING ===")
    print(f"Sample Rate      : {SAMPLE_RATE} Hz, {CHANNELS} ch, {SAMPLE_WIDTH_BYTES * 8}-bit PCM")
    print(f"Duration         : {DURATION:.2f} s ({NUM_SAMPLES} samples)")
    print(f"Sample Peak      : {sample_peak_db:.2f} dBFS")
    print(f"4x True Peak     : {true_peak_db:.2f} dBFS")
    print(f"Overall RMS      : {overall_rms_db:.2f} dBFS")
    print("\n--- Per-Second Peak & RMS (dBFS) ---")
    for sec in range(int(DURATION)):
        i0 = sec * SAMPLE_RATE
        i1 = (sec + 1) * SAMPLE_RATE
        seg = mix[i0:i1]
        sec_peak = dbfs(float(np.max(np.abs(seg))))
        sec_rms = dbfs(float(np.sqrt(np.mean(seg ** 2))))
        print(f"  {sec}.0s - {sec + 1}.0s : Peak = {sec_peak:7.2f} dBFS  |  RMS = {sec_rms:7.2f} dBFS")

    tail_max = float(np.max(np.abs(mix[t >= T_SILENCE_START])))
    print(f"\nDigital silence check (t >= {T_SILENCE_START:.2f}s): max |sample| = {tail_max:.3e}")

    print("\n--- Stem Peaks (dBFS) ---")
    for name, s_arr in stems.items():
        sp_db = dbfs(float(np.max(np.abs(s_arr))))
        sr_db = dbfs(float(np.sqrt(np.mean(s_arr ** 2))))
        print(f"  intro_sound_{name:<11s}.wav : Peak = {sp_db:6.2f} dBFS  |  RMS = {sr_db:6.2f} dBFS")

    probe = verify_with_ffprobe(VIDEO_OUT)
    print("\n=== FFPROBE VERIFICATION ===")
    print(json.dumps(probe, indent=2))


if __name__ == "__main__":
    main()
