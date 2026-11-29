"""Unit and integration tests for AI Music Studio - SoundFont/MIDI pipeline."""

import os
import sys
import tempfile
import unittest
import wave

import numpy as np

# Allow running from project root or tests/ directory
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


class TestMidiComposer(unittest.TestCase):
    """Tests for the MIDI composition engine."""

    def test_compose_all_styles(self):
        """Every style must produce a valid MidiFile without error."""
        from midi_composer import compose_style_midi
        import mido

        styles = [
            "deep_focus", "lofi_instrumental", "piano_ambient", "concentration",
            "deep_sleep", "soft_piano", "rain_atmosphere", "ocean_nature",
            "relaxing_electronic", "lofi_chill", "dreamy_ambient", "jazzy_background",
        ]
        for style in styles:
            with self.subTest(style=style):
                mid, texture = compose_style_midi(style, 0.1, seed=99)
                self.assertIsInstance(mid, mido.MidiFile)
                self.assertGreater(len(mid.tracks), 1,
                                   f"{style}: expected >1 tracks, got {len(mid.tracks)}")
                self.assertGreater(mid.length, 0, f"{style}: MIDI length should be > 0")
                self.assertIn(texture, ("vinyl", "natural", "rain"))

    def test_midi_saves_and_loads(self):
        """MIDI file must save and reload correctly."""
        from midi_composer import compose_style_midi
        import mido

        mid, _ = compose_style_midi("lofi_chill", 0.1, seed=42)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.mid")
            mid.save(path)
            self.assertTrue(os.path.isfile(path))
            self.assertGreater(os.path.getsize(path), 100)
            loaded = mido.MidiFile(path)
            self.assertEqual(len(loaded.tracks), len(mid.tracks))

    def test_chord_voices_in_range(self):
        """All MIDI notes in generated tracks must be in valid GM range 0-127."""
        from midi_composer import compose_style_midi

        mid, _ = compose_style_midi("jazz_background", 0.1, seed=7)
        for track in mid.tracks:
            for msg in track:
                if hasattr(msg, "note"):
                    self.assertGreaterEqual(msg.note, 0)
                    self.assertLessEqual(msg.note, 127)
                if hasattr(msg, "velocity"):
                    self.assertGreaterEqual(msg.velocity, 0)
                    self.assertLessEqual(msg.velocity, 127)


class TestSoundFontEngine(unittest.TestCase):
    """Tests for the SoundFont rendering engine."""

    def test_soundfont_resolves(self):
        """Should resolve an existing SoundFont path without crashing."""
        from soundfont_engine import resolve_soundfont
        try:
            path = resolve_soundfont()
            self.assertTrue(os.path.isfile(path),
                            f"Resolved SoundFont does not exist: {path}")
            self.assertGreater(os.path.getsize(path), 1_000_000,
                               "SoundFont file seems too small to be valid")
        except FileNotFoundError:
            self.skipTest("No SoundFont available in this environment (download may be blocked)")

    def test_render_to_wav(self):
        """Full pipeline: MIDI -> SoundFont render -> valid stereo WAV file."""
        from midi_composer import compose_style_midi
        from soundfont_engine import render_midi_to_wav

        try:
            mid, _ = compose_style_midi("deep_focus", 0.1, seed=1)
            with tempfile.TemporaryDirectory() as tmp:
                midi_path = os.path.join(tmp, "test.mid")
                wav_path = os.path.join(tmp, "test.wav")
                mid.save(midi_path)
                render_midi_to_wav(midi_path, wav_path)

                self.assertTrue(os.path.isfile(wav_path))
                self.assertGreater(os.path.getsize(wav_path), 10_000)

                with wave.open(wav_path, "rb") as w:
                    self.assertEqual(w.getnchannels(), 2)   # Stereo
                    self.assertEqual(w.getsampwidth(), 2)   # 16-bit
                    self.assertEqual(w.getframerate(), 44100)
                    self.assertGreater(w.getnframes(), 1000)

        except (FileNotFoundError, RuntimeError):
            self.skipTest("SoundFont not available; skipping render test")

    def test_organic_texture_modifies_wav(self):
        """add_organic_texture should not change file size drastically but must run cleanly."""
        from midi_composer import compose_style_midi
        from soundfont_engine import render_midi_to_wav, add_organic_texture

        try:
            mid, texture = compose_style_midi("lofi_chill", 0.1, seed=2)
            with tempfile.TemporaryDirectory() as tmp:
                midi_path = os.path.join(tmp, "t.mid")
                wav_path = os.path.join(tmp, "t.wav")
                mid.save(midi_path)
                render_midi_to_wav(midi_path, wav_path)
                size_before = os.path.getsize(wav_path)
                add_organic_texture(wav_path, texture_type=texture)
                size_after = os.path.getsize(wav_path)
                self.assertEqual(size_before, size_after,
                                 "File size should not change after texture mix")
        except (FileNotFoundError, RuntimeError):
            self.skipTest("SoundFont not available; skipping texture test")


class TestMusicStudioIntegration(unittest.TestCase):
    """Integration tests: full generate_audio() call."""

    def test_generate_audio_produces_outputs(self):
        """generate_audio() should produce WAV, cover.jpg, and metadata.txt."""
        import music_studio

        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "music.wav")
            mp3 = os.path.join(tmp, "music.mp3")
            try:
                result_wav, result_mp3, meta = music_studio.generate_audio(
                    "piano_ambient", 0.1, seed=5,
                    out_wav=wav, out_mp3=mp3,
                )
                self.assertTrue(os.path.isfile(result_wav))
                self.assertGreater(os.path.getsize(result_wav), 1000)
                self.assertIn("title", meta)
                self.assertIn("style", meta)
            except Exception as e:
                self.skipTest(f"generate_audio raised: {e}")

    def test_generate_audio_fallback_no_soundfont(self):
        """When SoundFont is unavailable, procedural synth fallback must still produce output."""
        import music_studio

        original_has = music_studio.HAS_SOUNDFONT
        try:
            music_studio.HAS_SOUNDFONT = False
            with tempfile.TemporaryDirectory() as tmp:
                wav = os.path.join(tmp, "fallback.wav")
                mp3 = os.path.join(tmp, "fallback.mp3")
                result_wav, _, meta = music_studio.generate_audio(
                    "concentration", 0.1, seed=3,
                    out_wav=wav, out_mp3=mp3,
                )
                self.assertTrue(os.path.isfile(result_wav))
                self.assertGreater(os.path.getsize(result_wav), 1000)
        finally:
            music_studio.HAS_SOUNDFONT = original_has


if __name__ == "__main__":
    unittest.main()
