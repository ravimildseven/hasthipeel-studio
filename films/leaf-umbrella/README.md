# The Leaf Umbrella: series pilot workprint (41 s, 16:9)

> A little elephant is lying in the meadow when a monsoon shower catches a line of ants carrying food
> home, out in the open with puddles rising. He catches a torn banana leaf on his trunk and holds it
> over them like an umbrella until the rain passes. When the rainbow comes out, the ants bring him a
> tiny flower.

**The characters are the approved drawings, not redrawn.** `../ant-bridge/cutouts.py` cuts them from
the canonical sheet, and `../ant-bridge/rig.py` bends them: breathing, blinks, ear flaps, and a small
trunk lift to catch the leaf and take the flower. Code paints the meadow, banana plant, clouds, rain,
puddles, the leaf, the rainbow and the flower, and synthesises all the sound on the picture's clock.

**He never walks or makes a big new move.** The first pilot showed that a single drawing can't walk
convincingly: the body never shifts weight, so it reads as dancing. A test of the ear as an umbrella
failed for the same reason, because the sheet draws the ear flat against his side, so it can only
slide, never lift toward us. So this story is staged around what the drawings can do: lying,
looking, blinking, ear flaps, a small trunk lift, and cuts between the sheet's expressions. The
action is carried by the weather, the leaf, the fawn and the ants.

```bash
pip install numpy pillow scipy                 # plus ffmpeg on PATH
python3 ../ant-bridge/cutouts.py               # regenerates the cut-outs from the sheet
python3 film.py still --t 3 13.8 24 35.4       # single frames -> out/leaf-umbrella/stills/
python3 film.py film --size 960x540            # workprint (~50 s on 4 CPUs)
python3 film.py film --size 1920x1080          # master, only after review
```

## Shots
| s | shot | beat |
|---|---|---|
| 0–7.4 | wide | Sunny meadow. He lies in the grass, the fawn rests nearby, ants carry food along the red-earth path. Clouds roll in. |
| 7.4–9.6 | close-up | Curious, he looks up. A drop lands on his head: surprised. |
| 9.6–11.9 | wide | The rain comes. The fawn bounds off home; the ants stop, stuck in the open. |
| 11.9–13.1 | insert | The ants huddle, shivering, by a rising puddle. |
| 13.1–14.6 | wide | A gust tears a piece off the banana plant and it tumbles away. |
| 14.6–16.6 | close-up | Thoughtful: what can he do? The leaf whips past; his ears perk up. |
| 16.6–26.6 | wide, pushing in | The leaf flutters down and he catches it on his trunk. He holds it sloping to the grass like a lean-to, and the ants hurry under. The rain drums on it and drips off its edges; the ground under it stays dry. |
| 26.6–28.8 | close-up | His kind smile, as the rain eases. |
| 28.8–41 | wide, pushing in | The rain stops, the sun returns, a rainbow. He lets the leaf slide off, the ants come out cheering, the fawn bounds back, and three ants carry a flower up his paw to his trunk. |

## Workprint checks (960×540, 24 fps)
- It decodes cleanly. It runs exactly 41.000 s (984 frames), with 48 kHz stereo AAC.
- The sound cues land on their picture events within 10 ms: the drop at 8.10 s, the catch at
  17.81 s, the rainbow shimmer at 30.22 s and the flower sparkle at 35.16 s. The rain hiss is about
  16 dB louder in the storm than in the sun.
- Integrated loudness is −17.3 LUFS with a −3.0 dBFS peak.
- Frames from the delivered file were checked at both sides of every cut and at every story beat.
- **Unheard:** the sound was measured, not listened to. There is no narration yet.

## Known limits
- **Limited animation.** It moves like a picture book come to life, not like full TV animation.
  Bigger actions (walking, sitting up, the ear umbrella) need new drawings from the same artist or
  tool. The deer and ants are still drawings that slide, hop and bob.
- **Resolution.** The sheet is 1320×880, so a 1080p master will look soft on the characters.
