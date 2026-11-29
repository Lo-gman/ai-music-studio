"""
AI Music Studio - Expressive MIDI Composition Engine.
Generates multi-track Standard MIDI Files (Type 1) with authentic voicings,
voice leading, humanized timing and velocity, and style-specific arrangements
for all 12 musical styles.
"""

import math
import random
import numpy as np
import mido

TICKS_PER_BEAT = 480

# General MIDI Program Numbers (0-indexed)
PROG_ACOUSTIC_GRAND = 0
PROG_BRIGHT_PIANO = 1
PROG_ELECTRIC_GRAND = 2
PROG_RHODES_EP = 4
PROG_CHORUSED_EP = 5
PROG_CELESTA = 8
PROG_GLOCKENSPIEL = 9
PROG_MUSIC_BOX = 10
PROG_VIBRAPHONE = 11
PROG_TUBULAR_BELLS = 14
PROG_NYLON_GUITAR = 24
PROG_STEEL_GUITAR = 25
PROG_MUTED_GUITAR = 28
PROG_ACOUSTIC_BASS = 32
PROG_FINGER_BASS = 33
PROG_SYNTH_BASS_1 = 38
PROG_STRINGS_FAST = 48
PROG_STRINGS_SLOW = 49
PROG_SYNTH_STRINGS = 50
PROG_CHOIR_AAHS = 52
PROG_WARM_PAD = 89
PROG_POLYSYNTH_PAD = 90
PROG_CHOIR_PAD = 91
PROG_BOWED_GLASS = 92
PROG_METALLIC_PAD = 93
PROG_CRYSTAL_LEAD = 98

# Drum channel (Channel 9 in 0-indexed, channel 10 in GM)
DRUM_CHANNEL = 9
DRUM_ACOUSTIC_BASS = 35
DRUM_BASS_1 = 36
DRUM_SIDE_STICK = 37
DRUM_ACOUSTIC_SNARE = 38
DRUM_BRUSH_TAP = 40
DRUM_CLOSED_HH = 42
DRUM_PEDAL_HH = 44
DRUM_OPEN_HH = 46
DRUM_RIDE_CYMBAL = 51
DRUM_MARACAS = 70


class MidiTrackBuilder:
    def __init__(self, channel=0, program=0, name="Track"):
        self.channel = channel
        self.program = program
        self.name = name
        self.events = []  # (beat, event_type, channel, note, velocity)

    def add_note(self, start_beat, duration_beats, note, velocity):
        vel = int(np.clip(velocity, 1, 127))
        note = int(np.clip(note, 0, 127))
        self.events.append((start_beat, "note_on", self.channel, note, vel))
        self.events.append((start_beat + duration_beats, "note_off", self.channel, note, 0))

    def add_chord(self, start_beat, duration_beats, notes, velocity, strum_beats=0.0):
        for i, n in enumerate(notes):
            offset = i * strum_beats
            vel = velocity + random.randint(-4, 4)
            self.add_note(start_beat + offset, duration_beats - offset, n, vel)

    def build_mido_track(self, ticks_per_beat=TICKS_PER_BEAT):
        track = mido.MidiTrack()
        track.append(mido.MetaMessage("track_name", name=self.name, time=0))
        if self.channel != DRUM_CHANNEL:
            track.append(mido.Message("program_change", channel=self.channel, program=self.program, time=0))

        # Sort events: primary key beat, secondary key: note_off before note_on
        self.events.sort(key=lambda x: (x[0], 0 if x[1] == "note_off" else 1))

        prev_beat = 0.0
        for beat, ev_type, ch, note, vel in self.events:
            delta_ticks = max(0, int(round((beat - prev_beat) * ticks_per_beat)))
            track.append(mido.Message(ev_type, channel=ch, note=note, velocity=vel, time=delta_ticks))
            prev_beat = beat

        # End of track meta message
        track.append(mido.MetaMessage("end_of_track", time=ticks_per_beat))
        return track


def compose_style_midi(style, total_minutes, seed=2026):
    """
    Composes a complete multi-track MIDI file for the given style and duration.
    Returns a mido.MidiFile object.
    """
    rng = np.random.default_rng(seed)
    random.seed(seed)

    # Style tempos and base chords
    style_configs = {
        "deep_focus": {
            "bpm": 72,
            "progression": [
                (48, [0, 3, 7, 10], 4),   # Cm7
                (51, [0, 3, 7, 10], 4),   # Ebm7
                (46, [0, 4, 7, 11], 4),   # Bbmaj7
                (43, [0, 3, 7, 10], 4),   # Gm7
            ],
            "instruments": {
                "keys": PROG_RHODES_EP,
                "pad": PROG_WARM_PAD,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_VIBRAPHONE,
            },
            "has_drums": False,
            "texture": "vinyl",
        },
        "lofi_instrumental": {
            "bpm": 76,
            "progression": [
                (48, [0, 4, 7, 11], 4),   # Cmaj7
                (45, [0, 3, 7, 10], 4),   # Am7
                (50, [0, 3, 7, 10], 4),   # Dm7
                (43, [0, 4, 7, 10], 4),   # G7
            ],
            "instruments": {
                "keys": PROG_RHODES_EP,
                "pad": PROG_WARM_PAD,
                "bass": PROG_FINGER_BASS,
                "lead": PROG_NYLON_GUITAR,
            },
            "has_drums": True,
            "drum_style": "lofi_boombap",
            "texture": "vinyl",
        },
        "piano_ambient": {
            "bpm": 64,
            "progression": [
                (48, [0, 4, 7], 6),       # C
                (45, [0, 3, 7], 6),       # Am
                (41, [0, 4, 7], 6),       # F
                (43, [0, 4, 7], 6),       # G
            ],
            "instruments": {
                "keys": PROG_ACOUSTIC_GRAND,
                "pad": PROG_STRINGS_SLOW,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_CELESTA,
            },
            "has_drums": False,
            "texture": "natural",
        },
        "concentration": {
            "bpm": 68,
            "progression": [
                (48, [0, 3, 7], 8),       # Cm
                (48, [0, 3, 7], 8),       # Cm
                (46, [0, 4, 7], 8),       # Bb
                (43, [0, 3, 7], 8),       # Gm
            ],
            "instruments": {
                "keys": PROG_CHORUSED_EP,
                "pad": PROG_SYNTH_STRINGS,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_GLOCKENSPIEL,
            },
            "has_drums": False,
            "texture": "natural",
        },
        "deep_sleep": {
            "bpm": 52,
            "progression": [
                (36, [0, 3, 7, 10], 8),   # C low m7
                (36, [0, 3, 7, 10], 8),
                (39, [0, 4, 7, 11], 8),   # Eb low maj7
                (41, [0, 3, 7, 10], 8),   # F low m7
            ],
            "instruments": {
                "keys": PROG_WARM_PAD,
                "pad": PROG_BOWED_GLASS,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_TUBULAR_BELLS,
            },
            "has_drums": False,
            "texture": "natural",
        },
        "soft_piano": {
            "bpm": 58,
            "progression": [
                (48, [0, 4, 7, 11], 6),   # Cmaj7
                (45, [0, 3, 7, 10], 6),   # Am7
                (41, [0, 4, 7, 11], 6),   # Fmaj7
                (43, [0, 4, 7], 6),       # G
            ],
            "instruments": {
                "keys": PROG_ACOUSTIC_GRAND,
                "pad": PROG_STRINGS_SLOW,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_MUSIC_BOX,
            },
            "has_drums": False,
            "texture": "natural",
        },
        "rain_atmosphere": {
            "bpm": 60,
            "progression": [
                (48, [0, 3, 7], 6),
                (44, [0, 4, 7], 6),
                (41, [0, 3, 7], 6),
                (43, [0, 4, 7], 6),
            ],
            "instruments": {
                "keys": PROG_NYLON_GUITAR,
                "pad": PROG_WARM_PAD,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_VIBRAPHONE,
            },
            "has_drums": False,
            "texture": "rain",
        },
        "ocean_nature": {
            "bpm": 54,
            "progression": [
                (48, [0, 4, 7, 11], 8),
                (45, [0, 3, 7, 10], 8),
                (41, [0, 4, 7, 11], 8),
                (43, [0, 4, 7, 10], 8),
            ],
            "instruments": {
                "keys": PROG_STRINGS_SLOW,
                "pad": PROG_CHOIR_AAHS,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_ACOUSTIC_GRAND,
            },
            "has_drums": False,
            "texture": "rain",
        },
        "relaxing_electronic": {
            "bpm": 80,
            "progression": [
                (48, [0, 3, 7, 10], 4),
                (51, [0, 3, 7, 10], 4),
                (53, [0, 4, 7, 11], 4),
                (48, [0, 3, 7, 10], 4),
            ],
            "instruments": {
                "keys": PROG_POLYSYNTH_PAD,
                "pad": PROG_WARM_PAD,
                "bass": PROG_SYNTH_BASS_1,
                "lead": PROG_CRYSTAL_LEAD,
            },
            "has_drums": True,
            "drum_style": "electronic_minimal",
            "texture": "vinyl",
        },
        "lofi_chill": {
            "bpm": 74,
            "progression": [
                (48, [0, 4, 7, 11, 14], 4),  # Cmaj9
                (45, [0, 3, 7, 10, 14], 4),  # Am9
                (50, [0, 3, 7, 10, 14], 4),  # Dm9
                (43, [0, 4, 7, 10, 14], 4),  # G9
            ],
            "instruments": {
                "keys": PROG_RHODES_EP,
                "pad": PROG_WARM_PAD,
                "bass": PROG_FINGER_BASS,
                "lead": PROG_MUTED_GUITAR,
            },
            "has_drums": True,
            "drum_style": "lofi_boombap",
            "texture": "vinyl",
        },
        "dreamy_ambient": {
            "bpm": 62,
            "progression": [
                (48, [0, 4, 7, 11], 6),
                (52, [0, 4, 7, 11], 6),
                (55, [0, 4, 7, 11], 6),
                (48, [0, 4, 7, 11], 6),
            ],
            "instruments": {
                "keys": PROG_WARM_PAD,
                "pad": PROG_CHOIR_PAD,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_VIBRAPHONE,
            },
            "has_drums": False,
            "texture": "natural",
        },
        "jazzy_background": {
            "bpm": 78,
            "progression": [
                (48, [0, 3, 7, 10], 4),   # Cm7
                (53, [0, 4, 7, 10], 4),   # F7
                (46, [0, 4, 7, 11], 4),   # Bbmaj7
                (43, [0, 3, 7, 10], 4),   # Gm7
            ],
            "instruments": {
                "keys": PROG_RHODES_EP,
                "pad": PROG_STRINGS_FAST,
                "bass": PROG_ACOUSTIC_BASS,
                "lead": PROG_VIBRAPHONE,
            },
            "has_drums": True,
            "drum_style": "jazz_brush",
            "texture": "vinyl",
        },
    }

    cfg = style_configs.get(style, style_configs["deep_focus"])
    bpm = cfg["bpm"]
    beat_sec = 60.0 / bpm
    total_beats = int((total_minutes * 60.0) / beat_sec)

    mid = mido.MidiFile(ticks_per_beat=TICKS_PER_BEAT)

    # Track 0: Tempo and Meta
    tempo_track = mido.MidiTrack()
    tempo_track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm), time=0))
    tempo_track.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    tempo_track.append(mido.MetaMessage("end_of_track", time=TICKS_PER_BEAT))
    mid.tracks.append(tempo_track)

    # Instrument tracks
    t_keys = MidiTrackBuilder(channel=0, program=cfg["instruments"]["keys"], name="Harmony Keys")
    t_pad = MidiTrackBuilder(channel=1, program=cfg["instruments"]["pad"], name="Ambient Pad")
    t_bass = MidiTrackBuilder(channel=2, program=cfg["instruments"]["bass"], name="Bass Foundation")
    t_lead = MidiTrackBuilder(channel=3, program=cfg["instruments"]["lead"], name="Melody Motif")
    t_drums = MidiTrackBuilder(channel=DRUM_CHANNEL, program=0, name="Percussion")

    prog = cfg["progression"]
    cycle_beats = sum(dur for _, _, dur in prog)

    current_beat = 0.0
    while current_beat < total_beats:
        for root, intervals, dur_beats in prog:
            if current_beat >= total_beats:
                break

            actual_dur = min(dur_beats, total_beats - current_beat)
            # Voicing: root in octave 4-5
            chord_notes = [root + 12 + iv for iv in intervals]

            # Sectional dynamics
            section_pos = current_beat / total_beats
            if section_pos < 0.10:     # Intro
                vel_mult = 0.70
                play_lead = False
                play_drums = False
            elif section_pos < 0.40:   # Part A
                vel_mult = 0.85
                play_lead = (random.random() < 0.6)
                play_drums = True
            elif section_pos < 0.75:   # Part B / Peak
                vel_mult = 1.00
                play_lead = True
                play_drums = True
            elif section_pos < 0.90:   # Part A'
                vel_mult = 0.85
                play_lead = True
                play_drums = (random.random() < 0.5)
            else:                      # Outro
                vel_mult = 0.65
                play_lead = False
                play_drums = False

            # 1. Pad Layer (Sustained, soft)
            t_pad.add_chord(current_beat, actual_dur, chord_notes,
                            velocity=int(55 * vel_mult))

            # 2. Keys Layer (Gentle rhythmic / arpeggiated movement)
            if style in ["piano_ambient", "soft_piano", "rain_atmosphere"]:
                # Delicate arpeggios
                step_dur = actual_dur / len(chord_notes)
                for step_idx, n in enumerate(chord_notes):
                    b = current_beat + step_idx * step_dur
                    vel = int((68 + random.randint(-6, 6)) * vel_mult)
                    t_keys.add_note(b, step_dur * 1.8, n, vel)
            else:
                # Rich chord comping with slight human strum
                t_keys.add_chord(current_beat, actual_dur * 0.92, chord_notes,
                                 velocity=int(72 * vel_mult), strum_beats=0.035)

            # 3. Bass Foundation (Low octave, grounded)
            bass_note = root - 12
            t_bass.add_note(current_beat, actual_dur * 0.95, bass_note,
                            velocity=int(78 * vel_mult))
            # Subtle passing bass note in second half if long enough
            if actual_dur >= 4:
                passing_note = bass_note + intervals[min(2, len(intervals)-1)]
                t_bass.add_note(current_beat + actual_dur * 0.75, actual_dur * 0.22,
                                passing_note, velocity=int(68 * vel_mult))

            # 4. Melodic Motif Lead
            if play_lead and actual_dur >= 2:
                # Sparse, expressive notes from the chord scale
                lead_notes = [root + 24 + iv for iv in intervals]
                num_notes = random.randint(1, 3)
                for _ in range(num_notes):
                    pick_note = random.choice(lead_notes)
                    offset_beat = random.uniform(0.5, actual_dur - 0.8)
                    note_len = random.uniform(1.0, 2.5)
                    vel = int((75 + random.randint(-5, 5)) * vel_mult)
                    t_lead.add_note(current_beat + offset_beat, note_len, pick_note, vel)

            # 5. Percussion / Drums (Where enabled)
            if cfg.get("has_drums") and play_drums:
                drum_style = cfg.get("drum_style", "lofi_boombap")
                bar_beats = int(actual_dur)
                for b_idx in range(bar_beats):
                    b = current_beat + b_idx
                    # Soft Closed Hi-Hat on every beat with subtle 8th-note swing
                    t_drums.add_note(b, 0.2, DRUM_CLOSED_HH, velocity=int(45 * vel_mult))
                    t_drums.add_note(b + 0.58, 0.2, DRUM_CLOSED_HH, velocity=int(35 * vel_mult))

                    if drum_style == "lofi_boombap":
                        # Soft kick on beat 1, brushed snare on beat 3
                        if b_idx % 4 == 0:
                            t_drums.add_note(b, 0.4, DRUM_ACOUSTIC_BASS, velocity=int(75 * vel_mult))
                        elif b_idx % 4 == 2:
                            t_drums.add_note(b, 0.3, DRUM_SIDE_STICK, velocity=int(60 * vel_mult))
                        elif b_idx % 4 == 3 and random.random() < 0.4:
                            t_drums.add_note(b + 0.5, 0.3, DRUM_ACOUSTIC_BASS, velocity=int(55 * vel_mult))

                    elif drum_style == "jazz_brush":
                        # Jazz ride cymbal and brush tap
                        t_drums.add_note(b, 0.4, DRUM_RIDE_CYMBAL, velocity=int(48 * vel_mult))
                        if b_idx % 2 == 1:
                            t_drums.add_note(b, 0.3, DRUM_BRUSH_TAP, velocity=int(52 * vel_mult))

            current_beat += actual_dur

    mid.tracks.append(t_keys.build_mido_track())
    mid.tracks.append(t_pad.build_mido_track())
    mid.tracks.append(t_bass.build_mido_track())
    mid.tracks.append(t_lead.build_mido_track())
    if cfg.get("has_drums"):
        mid.tracks.append(t_drums.build_mido_track())

    return mid, cfg["texture"]
