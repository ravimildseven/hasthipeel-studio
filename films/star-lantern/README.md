# The Runaway Star: HasthiPeel Christmas Short workprint (30 s, 9:16)

> On Christmas evening in a Konkan village, the wind snaps the string of the paper star lantern
> hanging by the porch and blows it away. HasthiPeel catches it on his trunk and hangs it back, and
> as night falls every star lantern down the lane lights up.

Made for the **HasthiPeel** channel's Shorts tab, for posting around 25 December. The owner judged
the Leaf Umbrella pilot "not catchy". This one follows what the channel's own data says works:
- It opens mid-action, with a big title in the first second.
- It's vertical.
- It's tied to a real date.
- The stakes are clear (the star flies away).
- It ends on a trunk wave and "Follow for more".

**The characters are the approved drawings, not redrawn.** `../ant-bridge/cutouts.py` cuts them from
the canonical sheet: the 3/4 sitting pose (`ele_sit34`, with the fawn on his head and two ants on
his trunk) and the expression heads. `../ant-bridge/rig.py` bends them. The trunk lifts and
stretches a little to catch and hang the star. The laughing head's trunk waves. The ears flap, the
eyes blink, he breathes, and the fawn looks around. He never walks.

Code paints everything else:
- The village: laterite yard, Mangalore-tile roof, coconut palms, the lane of houses.
- The paper star with its streamers.
- Dusk turning to night, the lantern glows, the stars and the fireflies.

Code also writes all the on-screen words and synthesises all the sound:
- A little waltz.
- The star's tiny bells.
- Wind, the snap, the boing of the catch, HasthiPeel's toot, and the chimes as the lane lights up.

```bash
pip install numpy pillow scipy                 # plus ffmpeg on PATH
python3 ../ant-bridge/cutouts.py               # regenerates the cut-outs from the sheet
python3 film.py sheet --t 1 4 9.7 15 24 28     # contact sheet -> out/star-lantern/sheet.png
python3 film.py film --size 540x960            # workprint (~45 s on 4 CPUs)
python3 film.py film --size 1080x1920          # master, only after review
```

## Shots
| s | shot | beat |
|---|---|---|
| 0–2.0 | close | The star swings hard in the wind beside his trunk and the ants. Title "The Runaway STAR". The string snaps at 1.25 s and it falls. |
| 2.0–6.0 | wide | It bounces across the red-earth yard, then a gust carries it up and away over the roofs. He and the fawn watch it go. |
| 6.0–7.6 | close-up | Surprised. The star whirls off across the sky. |
| 7.6–11.0 | wide, pushing in | The wind swoops it back. He lifts his trunk and catches it at 9.6 s (boing, toot). It dangles from his trunk. |
| 11.0–12.8 | close-up | Thoughtful. The empty cord sways above him. |
| 12.8–19.6 | wide | He reaches up and hooks it back on the cord (14.8 s). It glows bright (16.3 s, toot). Night falls, and the stars down the lane light up one by one (from 17.3 s). |
| 19.6–22.0 | close-up | His kind smile in the star's light. |
| 22.0–26.0 | wide | The village at night: lanterns, stars in the sky, fireflies. |
| 26.0–30.0 | close-up | Trunk wave. "Merry Christmas!" and "Follow for more". |

## Shorts layout
- Faces and words stay out of the bottom 22% and the right 14% of the frame (the Shorts caption and
  button areas). The title and end text are centred at 46.5% of the width.
- The close-ups use the sheet's heads, faded out softly at the neck, with the eyes at about 60% of
  the frame height.

## Workprint checks (540×960, 24 fps)
- It decodes cleanly. It runs exactly 30.000 s (720 frames), with 48 kHz stereo AAC.
- The sound cues land within 25 ms of their picture events:
  - the snap at 1.25 s
  - the bounces at 2.42 and 3.12 s
  - the catch at 9.60 s
  - the hook at 14.80 s
  - the first lane chime at 17.32 s
- Integrated loudness is −16.2 LUFS, with a −2.4 dBFS true peak.
- Frames from the delivered file were checked at both sides of every cut, at the catch, the hook and
  the lane lighting, and on the last frame.
- **Unheard:** the sound was measured, not listened to. There is no narration.

## Known limits
- **Limited animation.** It's a picture book come to life. The fawn and the ants are part of the
  sitting drawing, so they move only with him.
- **Resolution.** The sheet is 1320×880, so the characters will look soft in a 1080×1920 master,
  especially in the close-ups (about 6.7× the sheet's size).
- **Font:** Fredoka (SIL Open Font License, `assets/OFL.txt`).
