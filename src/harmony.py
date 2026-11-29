"""
AI Music Studio - Harmony, form and humanisation.

Everything musical that used to be duplicated or hard-coded lives here:
chord voicings with real voice leading, the arrangement arc (intro/A/A'/B/
outro), motif generation, and the small timing/velocity/detune variations that
stop the output sounding like a MIDI demo.
"""

import numpy as np

# ---------------------------------------------------------------------------
# Scales
# ---------------------------------------------------------------------------

SCALES = {
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
}


# ---------------------------------------------------------------------------
# Voicings and voice leading
# ---------------------------------------------------------------------------

def invert_chord(root, intervals, inversion=0):
    """Raise the lowest `inversion` chord tones by an octave."""
    notes = sorted(root + i for i in intervals)
    inv = inversion % max(1, len(notes))
    for k in range(inv):
        notes[k] += 12
    return sorted(notes)


def _recentre(notes, low, high):
    """Shift the whole voicing by octaves until its centre sits in [low, high]."""
    centre = sum(notes) / len(notes)
    target = (low + high) / 2.0
    shift = int(round((target - centre) / 12.0)) * 12
    return [n + shift for n in notes]


def voice_lead_sequence(chords, low=52, high=74):
    """Turn (root, intervals) pairs into voiced chords that move as little as possible.

    For each chord we try every inversion, recentre it into the register, and
    pick the one with the smallest total movement from the previous voicing.
    """
    out = []
    prev = None
    for root, intervals in chords:
        best = None
        best_cost = None
        for inv in range(len(intervals)):
            notes = _recentre(invert_chord(root, intervals, inv), low, high)
            if prev is None:
                cost = abs(sum(notes) / len(notes) - (low + high) / 2.0)
            else:
                cost = sum(min(abs(n - p) for p in prev) for n in notes)
            if best_cost is None or cost < best_cost:
                best, best_cost = notes, cost
        out.append(best)
        prev = best
    return out


# ---------------------------------------------------------------------------
# Form: intro / A / A' / B / outro
# ---------------------------------------------------------------------------

SECTION_PLAN = [
    ("intro", 0.10),
    ("A", 0.25),
    ("A2", 0.30),
    ("B", 0.25),
    ("outro", 0.10),
]

# Per-layer gain inside each section (0 disables a layer, >1 pushes it forward)
LAYER_GAINS = {
    "intro": {"pad": 0.75, "bass": 0.0, "arp": 0.0, "texture": 0.70,
              "piano": 0.55, "lead": 0.0, "shimmer": 0.40},
    "A":     {"pad": 1.00, "bass": 1.0, "arp": 0.80, "texture": 1.00,
              "piano": 1.00, "lead": 0.0, "shimmer": 0.60},
    "A2":    {"pad": 1.00, "bass": 1.0, "arp": 1.00, "texture": 1.00,
              "piano": 1.00, "lead": 0.70, "shimmer": 0.80},
    "B":     {"pad": 0.90, "bass": 1.0, "arp": 1.15, "texture": 1.10,
              "piano": 0.90, "lead": 1.00, "shimmer": 1.00},
    "outro": {"pad": 0.80, "bass": 0.5, "arp": 0.40, "texture": 0.80,
              "piano": 0.90, "lead": 0.40, "shimmer": 0.50},
}


def section_boundaries(total_beats):
    """Return [(name, start_beat, end_beat), ...] covering the whole cycle."""
    out = []
    start = 0.0
    for name, frac in SECTION_PLAN:
        beats = total_beats * frac
        out.append((name, start, start + beats))
        start += beats
    return out


def section_at(boundaries, beat):
    """Section name + layer gain map active at `beat`."""
    for name, s, e in boundaries:
        if s <= beat < e:
            return name, LAYER_GAINS[name]
    return boundaries[-1][0], LAYER_GAINS[boundaries[-1][0]]


def section_spans(boundaries):
    """Compact [{'name','bars','start','end'}] record for provenance."""
    return [
        {"name": name, "start_beat": round(s, 2), "end_beat": round(e, 2)}
        for name, s, e in boundaries
    ]


# ---------------------------------------------------------------------------
# Motif
# ---------------------------------------------------------------------------

def build_motif(rng, scale="minor", length=8, span=4):
    """Generate a short melodic contour as (scale_degree, beats) pairs.

    Degrees are relative to the chord root, so the same motif keeps its shape
    as the harmony moves underneath it - which is what makes a track feel like
    one piece instead of a chord loop.
    """
    steps = SCALES.get(scale, SCALES["minor"])
    n_deg = len(steps)

    # Random walk with a bias back towards the centre of the scale
    degree = int(rng.integers(0, n_deg))
    motif = []
    for _ in range(length):
        if rng.random() < 0.25:
            motif.append((None, float(rng.choice([0.5, 1.0, 1.5]))))  # rest
            continue
        move = int(rng.integers(-2, 3))
        if degree + move < 0 or degree + move >= n_deg:
            move = -move
        degree = int(np.clip(degree + move, 0, n_deg - 1))
        dur = float(rng.choice([0.5, 1.0, 1.0, 1.5, 2.0]))
        motif.append((degree, dur))
    return motif, steps


def motif_note(motif_step, steps, root_midi, octave=12):
    """Resolve one motif step against a chord root -> MIDI note or None."""
    degree, _ = motif_step
    if degree is None:
        return None
    return root_midi + steps[degree] + octave


# ---------------------------------------------------------------------------
# Humanisation
# ---------------------------------------------------------------------------

def human_velocity(rng, vel, amount=0.12):
    return float(vel * (1.0 + rng.uniform(-amount, amount)))


def human_timing(rng, seconds, amount_ms=18.0):
    """Small onset jitter so stacked layers don't land on the same sample."""
    return float(seconds + rng.uniform(-amount_ms, amount_ms) / 1000.0)


def human_detune(rng, freq, cents=5.0):
    return float(freq * (2.0 ** (rng.uniform(-cents, cents) / 1200.0)))


def rubato(rng, beat_seconds, amount=0.02):
    """Tiny tempo drift applied per bar (a human never plays dead on the grid)."""
    return float(beat_seconds * (1.0 + rng.uniform(-amount, amount)))
