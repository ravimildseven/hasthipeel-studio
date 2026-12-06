# The Ant Bridge: series pilot workprint (41 s, 16:9)

> A little elephant is about to splash through a stream when he sees a line of ants carrying leaves,
> stuck at its edge. So he lies down across it and lets them march over him, giggling because they
> tickle. Once across, the ants bring him a tiny flower.

**The characters are the approved drawings, not redrawn.** `cutouts.py` cuts the elephant, deer and
ants out of `assets/character-sheet-canonical.jpg`. The film moves them as puppets: it slides, bobs,
squashes and tilts them, and cuts between the sheet's poses and expressions. Code paints everything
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

## Workprint checks (960×540, 24 fps)
- It decodes cleanly. It runs exactly 41.000 s (984 frames), with 48 kHz stereo AAC.
- The sound cues land on their picture events: the lie-down thump at 14.09 s, the surprise chime at
  9.0 s, the flower sparkle at 31.6 s and the final chord at 33.07 s.
- True peak is −3.2 dBFS and integrated loudness is −22.8 LUFS. That is quiet; normalize the master.
- Balance and feel are **unheard**: they were measured, not listened to. There is no narration yet.

## Known limits of the puppet route
- **No limb animation.** The walk is a sliding pose with a bob, footsteps and a rock. Real leg
  motion would need the art split into parts (legs, ears, trunk) or new pose drawings.
- **Resolution.** The sheet is 1320×880, so the puppets are only about 1.45× the sheet's pixels at
  960×540 and about 2.9× at 1080p. A 1080p master will look soft.
- **Pose count.** Only the sheet's poses exist. Each new action needs a new approved drawing.
