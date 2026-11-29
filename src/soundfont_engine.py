"""
AI Music Studio - Realistic SoundFont & MIDI Rendering Engine.
Uses authentic General MIDI SoundFonts (real multisampled instruments)
via FluidSynth or tinysoundfont to render rich, expressive acoustic and
ambient music.
"""

import os
import shutil
import subprocess
import urllib.request
import wave
import numpy as np

SR = 44100
SOUNDFONT_URL = "https://raw.githubusercontent.com/mrbumpy409/GeneralUser-GS/main/GeneralUser-GS.sf2"


def get_soundfont_dir():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sf_dir = os.path.join(base_dir, "soundfonts")
    os.makedirs(sf_dir, exist_ok=True)
    return sf_dir


def resolve_soundfont(custom_path=None):
    """
    Find or download a high-quality General MIDI SoundFont (.sf2).
    Checks local directory, environment variables, Linux system paths,
    and auto-downloads GeneralUser-GS.sf2 if needed.
    """
    if custom_path and os.path.isfile(custom_path):
        return os.path.abspath(custom_path)

    env_path = os.environ.get("SOUNDFONT_PATH")
    if env_path and os.path.isfile(env_path):
        return os.path.abspath(env_path)

    sf_dir = get_soundfont_dir()
    preferred_local = [
        os.path.join(sf_dir, "GeneralUser-GS.sf2"),
        os.path.join(sf_dir, "default.sf2"),
    ]
    for p in preferred_local:
        if os.path.isfile(p) and os.path.getsize(p) > 1000000:
            return p

    # Check for any .sf2 file in soundfonts dir
    if os.path.isdir(sf_dir):
        for f in os.listdir(sf_dir):
            if f.lower().endswith(".sf2"):
                full = os.path.join(sf_dir, f)
                if os.path.getsize(full) > 1000000:
                    return full

    # Check standard Linux / Ubuntu paths (fluid-soundfont-gm)
    system_paths = [
        "/usr/share/sounds/sf2/FluidR3_GM.sf2",
        "/usr/share/sounds/sf2/default-GM.sf2",
        "/usr/share/sounds/sf2/default.sf2",
        "/usr/share/soundfonts/default.sf2",
        "/usr/share/sounds/sf2/FluidR3_GS.sf2",
    ]
    for sp in system_paths:
        if os.path.isfile(sp) and os.path.getsize(sp) > 1000000:
            return sp

    # Auto-download GeneralUser-GS.sf2 (32MB) if missing
    target = os.path.join(sf_dir, "GeneralUser-GS.sf2")
    print(f"[SoundFont] Downloading GeneralUser-GS.sf2 to {target}...")
    try:
        urllib.request.urlretrieve(SOUNDFONT_URL, target)
        if os.path.isfile(target) and os.path.getsize(target) > 1000000:
            print("[SoundFont] Download complete!")
            return target
    except Exception as e:
        print(f"[SoundFont] Download failed: {e}")

    raise FileNotFoundError("No valid SoundFont (.sf2) found and automatic download failed.")


def render_midi_to_wav(midi_path, wav_path, soundfont_path=None, sr=SR, gain=0.9):
    """
    Renders a standard MIDI file to WAV using real instrument samples from a SoundFont.
    Prioritizes the native fluidsynth CLI if available, otherwise uses tinysoundfont in Python.
    """
    sf_path = resolve_soundfont(soundfont_path)
    os.makedirs(os.path.dirname(os.path.abspath(wav_path)), exist_ok=True)

    fluidsynth_exe = shutil.which("fluidsynth")
    if fluidsynth_exe:
        print(f"[SoundFont] Rendering with FluidSynth CLI ({sf_path})...")
        cmd = [
            fluidsynth_exe,
            "-ni",
            "-g", str(gain),
            "-r", str(sr),
            "-F", wav_path,
            sf_path,
            midi_path
        ]
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode == 0 and os.path.isfile(wav_path) and os.path.getsize(wav_path) > 1000:
            print(f"[SoundFont] Successfully rendered to {wav_path}")
            return wav_path
        else:
            print(f"[SoundFont] FluidSynth CLI failed (code {result.returncode}), falling back to Python synth...")

    # Python in-process fallback using tinysoundfont
    try:
        import tinysoundfont
        print(f"[SoundFont] Rendering with tinysoundfont engine ({sf_path})...")
        synth = tinysoundfont.Synth(samplerate=sr)
        synth.sfload(sf_path)
        seq = tinysoundfont.Sequencer(synth)
        seq.midi_load(midi_path)

        # Estimate duration from MIDI file
        import mido
        mid = mido.MidiFile(midi_path)
        duration_sec = mid.length + 3.0  # Allow 3s for instrument decay/reverb tail
        total_samples = int(duration_sec * sr)

        chunk_size = 4096
        generated = 0
        audio_buffer = bytearray()

        while generated < total_samples:
            to_gen = min(chunk_size, total_samples - generated)
            seq.process(to_gen / float(sr))
            buf = synth.generate_simple(to_gen)
            audio_buffer.extend(buf)
            generated += to_gen

        # Convert float32 interleaved stereo samples to 16-bit PCM WAV
        audio_f32 = np.frombuffer(audio_buffer, dtype=np.float32)
        peak = np.max(np.abs(audio_f32)) if len(audio_f32) > 0 else 1.0
        if peak > 0.001:
            audio_f32 = audio_f32 / peak * 0.88  # Peak headroom

        pcm_i16 = (np.clip(audio_f32, -1.0, 1.0) * 32767).astype(np.int16)

        with wave.open(wav_path, "wb") as w:
            w.setnchannels(2)      # Stereo
            w.setsampwidth(2)      # 16-bit
            w.setframerate(sr)     # 44100 Hz
            w.writeframes(pcm_i16.tobytes())

        print(f"[SoundFont] Rendered {duration_sec:.1f}s audio to {wav_path}")
        return wav_path

    except ImportError:
        raise RuntimeError("Neither fluidsynth CLI nor tinysoundfont package is available.")


def add_organic_texture(wav_path, texture_type="vinyl", mix_db=-28.0):
    """
    Subtly mixes in warm analog texture (vinyl dust/hiss or gentle rain ambience)
    to give the track an organic, cohesive lo-fi/ambient aesthetic.
    """
    if not os.path.isfile(wav_path):
        return

    with wave.open(wav_path, "rb") as w:
        n_ch = w.getnchannels()
        sampwidth = w.getsampwidth()
        sr = w.getframerate()
        n_frames = w.getnframes()
        raw = w.readframes(n_frames)

    if sampwidth != 2:
        return  # Only process 16-bit PCM

    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

    # Generate organic texture
    n_samples = len(audio)
    rng = np.random.default_rng(2026)
    noise = rng.normal(0, 0.3, n_samples).astype(np.float32)

    # Soft lowpass smoothing
    kernel_size = 31
    kernel = np.ones(kernel_size, dtype=np.float32) / kernel_size
    smoothed_noise = np.convolve(noise, kernel, mode="same")

    if texture_type == "vinyl":
        # Occasional micro crackles
        crackle_prob = 0.0004
        crackles = (rng.uniform(0, 1, n_samples) < crackle_prob) * rng.uniform(-0.8, 0.8, n_samples)
        texture = smoothed_noise + crackles
    else:  # Rain / natural
        texture = smoothed_noise

    gain = 10.0 ** (mix_db / 20.0)
    audio += texture * gain

    # Soft clip limiter
    peak = max(0.001, float(np.max(np.abs(audio))))
    if peak > 0.95:
        audio = audio / peak * 0.95

    out_pcm = (audio * 32767).astype(np.int16)
    with wave.open(wav_path, "wb") as w:
        w.setnchannels(n_ch)
        w.setsampwidth(sampwidth)
        w.setframerate(sr)
        w.writeframes(out_pcm.tobytes())
