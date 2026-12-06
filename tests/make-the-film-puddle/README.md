# make-the-film render test: "The Biggest Puddle"

> **This elephant is NOT the HasthiPeel mascot.** It is a code-drawn lookalike made from a text
> description, only to judge how close code can get. Drawing it again counts as a substitution.
> Never use it in an episode, Short or thumbnail, or offer it as a mascot option.
> It lives outside `src/`, so `Root.tsx` can't pick it up.

**Question:** can the make-the-film skill (JamesDimachkie/make-the-film @ `1a0c9f5`, Dec 4 2026)
plus a custom renderer draw an elephant that reads as Hasthi?

**Film (two sentences):** A little grey-blue watercolour elephant walks past two small puddles and finds
the biggest puddle in town, so he wiggles, crouches and leaps. He lands with a big splash that throws
water everywhere and soaks him, and ends standing in it, wet through and delighted, with his trunk up.

## Run
```bash
pip install numpy pillow scipy            # plus ffmpeg on PATH
python3 film.py proof --out out/mtf-puddle/proof                 # face/trunk proof sheet
python3 film.py still --t 2.6 5.3 --out out/mtf-puddle/stills    # single frames
python3 film.py film  --size 960x540   --out out/mtf-puddle      # workprint (~35 s on 4 CPUs)
python3 film.py film  --size 1920x1080 --out out/mtf-puddle      # master, only after review
```
The renderer uses only NumPy, Pillow, SciPy and ffmpeg: no Remotion, no generative models.
The sound is synthesized on the picture's clock. Each droplet's landing sound comes from the same
ballistic physics that draws the droplet.

## Workprint checks (960×540, 24 fps)
- It decodes cleanly. It runs exactly 10.000 s (240 frames), with 48 kHz stereo AAC.
- The splash peak lands at 5.20 s, on the impact frame. True peak is −4.2 dBFS; integrated
  loudness is −25 LUFS, which is quiet and should be raised for a master.
- The balance and feel of the sound are **unheard**: they were measured, not listened to.

## Verdict
The verdict is still pending: it needs a side-by-side with the canonical character sheet, which
this run never had. The provisional notes are in the session report.
