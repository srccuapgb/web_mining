# Slides

| File | Content |
|---|---|
| [Group10_Slide.pdf](Group10_Slide.pdf) | the presentation, 15 slides in five parts for 10 minutes |
| [Group10_Slide.pptx](Group10_Slide.pptx) | editable source with native charts and diagrams, and speaker notes |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | timing, dashboard demo and likely questions (Vietnamese) |
| [src/](src/) | the script that builds the PPTX: `build.py` (layout), `notes.py` (speaker notes), `lib.py`, `img/` (formulas, QR code, dashboard screenshots) |

Present from the PDF. The PPTX uses the font Avenir Next, which ships with macOS; other systems replace it.
All numbers come from `data/results/` and `report/generated/synth_noise_experiment.csv`.

Rebuild (needs python-pptx and the local `data/`, which is not published):

```bash
python docs/presentation/src/build.py docs/presentation/Group10_Slide.pptx
soffice --headless --convert-to pdf --outdir docs/presentation docs/presentation/Group10_Slide.pptx
```
