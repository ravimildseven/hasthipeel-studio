# The Ant Bridge: series pilot workprint (41 s, 16:9)

> A little elephant is about to splash through a stream when he sees a line of ants carrying leaves,
> stuck at its edge. So he lies down across it and lets them march over him, giggling because they
> tickle. Once across, the ants bring him a tiny flower.

**The characters are the approved drawings, not redrawn.** `cutouts.py` cuts the elephant, deer and
ants out of `assets/character-sheet-canonical.jpg`. `rig.py` turns each elephant drawing into a
**deformation puppet**: soft weight maps for the ears, trunk, head, tail and legs, each turning about
its own pivot, so the approved drawing bends rather than being repainted. The drawing's own pixels are
warped, nothing is redrawn. Blinks fill the eye from the surrounding skin and draw a lid line. Code paints everything
else: the riverbank, the stream, the dust, the flower, and all the sound, which is synthesized on the
picture's clock. The painting helpers are imported from `tests/make-the-film-puddle/film.py`.

```bash
pip install numpy pillow scipy            # plus ffmpeg on PATH
python3 cutouts.py                        # regenerates assets/cut/ from the sheet
python3 film.py still --t 7.5 22 31.8     # single frames  -> out/ant-bridge/stills/
python3 film.py film --size 960x540       # workprint (~30 s on 4 CPUs)
python3 film.py film --size 1920x1080     # master, only after review
```

## Shots
| s | shot | beat |
|---|---|---|
| 0–6.2 | wide | He walks toward the stream with the deer riding him; ants march toward the stream ahead of him. He rears back to stomp. |
| 6.2–9 | ant's-eye insert | The ants wait at the bank as his shadow looms over them. The front ant waves up. |
| 9–13.2 | close-ups | Surprised, then thoughtful (sheet expressions). |
| 13.2–21 | wide, pushing in | He walks to the water and lies across it. The deer leaps off and the ants climb over him. |
| 21–23.2 | close-up | Laughing, with ants on his head (tickles). |
| 23.2–33 | wide, pushing in | The ants come down his trunk side and the deer cheers. Three ants climb his paw and lift a flower to his trunk. |
| 33–41 | front-view sit | Flower in trunk, deer on his head, ants cheering. Slow push-in, then hold. |

## What moves (rig pass)
- **Walk:** real stepping legs in diagonal pairs. The planted foot stays put on the ground and the
  swinging foot lifts. Head nod, ear swing, trunk and tail sway follow the step. Footsteps sound on
  each foot plant.
- **Stomp:** he rears back with the front foot raised, head and trunk up.
- **Close-ups:** in surprise the ears flare and settle. In thinking the ears are slow, then perk up.
  In laughing the trunk waves and the ears flap fast. Every close-up has blinks.
- **Lying across the stream:** breathing, ear flaps, tail. When the ants tickle he wriggles and the
  ears flap faster. At the end he lifts his trunk, and the ants deliver the flower to its tip.
- **Final sit:** ear flaps, trunk sway, head tilt, tail wag, the deer's head turns, three blinks.

## Workprint checks (960×540, 24 fps)
- It decodes cleanly. It runs exactly 41.000 s (984 frames), with 48 kHz stereo AAC.
- The footsteps land within one frame of the rig's foot plants (0.64, 1.26, 1.89 s …; 13.53 and
  13.84 s). The lie-down thump is at 14.09 s, the surprise chime at 9.0 s, the flower sparkle at
  31.6 s and the final chord at 33.07 s.
- True peak is −2.6 dBFS and integrated loudness is −23.7 LUFS. That is quiet; normalize the master.
- Balance and feel are **unheard**: they were measured, not listened to. There is no narration yet.

## Known limits of the puppet route
- **Bends, not new poses.** The rig can swing, lift and tilt parts by small angles (about ±15°).
  Anything bigger, like a turn of the head, a sit-down or a jump, still needs a new approved drawing.
  The deer and ants are not rigged; they still slide, hop and bob.
- **Far-side front leg** is part of the body, because the sheet draws it overlapped by the near leg.
- **Resolution.** The sheet is 1320×880, so the puppets are only about 1.45× the sheet's pixels at
  960×540 and about 2.9× at 1080p. A 1080p master will look soft.
- **Pose count.** Only the sheet's poses exist. Each new action needs a new approved drawing.
