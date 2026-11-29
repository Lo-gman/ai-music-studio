# Wheels Directory
## AI Music Studio - Pre-built Wheels

This directory contains pre-built Windows wheels for dependencies used by the AI Music Studio project.

### pyaudio
**NOT INCLUDED** - pyaudio is not required for this project.

The AI Music Studio generates procedural music using `numpy` synthesis without needing:
- Microphone input
- Audio playback
- External audio devices

**To avoid the 'Failed building wheel for pyaudio' error:**
- pyaudio is NOT included in requirements.txt
- The project runs completely without pyaudio
- If you need pyaudio for other projects, install via: `pip install pyaudio` (requires portaudio dev libraries)

### Included Wheels
- **numpy>=1.26** - Pre-built for Windows
- **Pillow>=10** - Pre-built for Windows  
- **mido>=1.3.0** - MIDI library
- **tinysoundfont>=0.3.7** - SoundFont loader

### How to Use
1. Ensure Python 3.11+ is installed
2. Run: `pip install -r requirements.txt`
3. All wheels are available system-wide after installation

### Troubleshooting
If you still see pyaudio build errors:
- This project does not use pyaudio
- Ignore the error or remove any pyaudio references
- The music generation works completely without it