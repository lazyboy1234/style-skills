# Ramps

A key is `[seconds, value, "easing-to-next-key"]`. The first and last values hold outside their keys. Times are on the output timeline. Audio speed is integrated over time to get source position, so a two-second stretch at half speed consumes one source second. Gain is independent and is written in dB.

- `python3 ramps.py table plan.json lanes.json --fps 30` writes source time and one numeric column per lane. Key camera angle, roll, position, zoom, aperture, grade, overlay opacity, shadow intensity or any scalar. Import the values in a frame renderer or use them as keys in the native editor. The table's last row is the ending boundary. The continuous audio render integrates per sample, so a hard speed step between video frames can differ by a fraction of a frame from its table estimate.
- `python3 ramps.py audio plan.json music-ramped.wav --source music.wav` applies separate sample-resolution gain and playback curves. Audio playback bends pitch with speed. For a stretch that holds pitch, use a pitch-preserving stretcher first, then apply the gain curve here. Use floating-point WAV a little below clipping and leave room for other tracks.
- Curves include linear, hold, smooth, smoother, sine, quad, cubic, quart, quint, exponential, circular, back, bounce and elastic. Most accept `-in`, `-out` or `-in-out`. Back and elastic can overshoot. Keep speed positive and use restrained shapes for music and opacity. For an ending that dies away, start the gain fade after the last interesting event, check the beat tail in the source and audition the render. Bass may release while other instruments continue. Fade their level, too. Keep the same end point when bending the shared music. Check the table's final source position and balance slower sections with faster ones.
- To keep the same song cues, leave speed at 1 and move only the gain lane. For foley, choose a separate speed and gain plan so tiny pitch changes can follow a moving object without shifting the backing track.

Example plan:

```json
{
  "duration": 8,
  "source_in": 0,
  "gain_db": [[0, -3, "sine-in-out"], [2, -3, "sine-in"], [3, -17, "cubic-out"], [4, -3, "linear"], [6, -3, "smooth"], [8, -42]],
  "speed": [[0, 1]],
  "lanes": {
    "camera_roll_deg": [[0, 0, "sine-in"], [2, 0, "cubic-out"], [3.4, 14, "sine-in-out"], [6, 0]],
    "vignette_amount": [[0, 0, "sine-in-out"], [3.4, 0.42, "quad-out"], [6, 0]]
  }
}
```
