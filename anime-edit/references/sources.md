# What was found online (2026-12-01/02) and what we took

Searched: GitHub (code and repos), skills.sh, claudemarketplaces, tessl, skillsmp / claudskills, openskillindex,
Hugging Face (models and datasets), Reddit and X. Code was read before any use; no install script was run.
Nothing was copied in whole: the scripts here are our own, built on the ideas below.

| Find | URL | Licence | Stars | What we took |
|---|---|---|---|---|
| iart-ai motion-design-skills (beat-sync-editing) | https://github.com/iart-ai/motion-design-skills | MIT | 289 | frames-per-beat math, round cumulative beat times, cut on phrases (4/2/1 beats), speed ramp into the hit, pacing arc. In recipe.md section 4 |
| browser-use video-use | https://github.com/browser-use/video-use | MIT | 31,822 | self-review on the rendered output at cut points, measure loudness instead of assuming, 3-pass cap, short audio fades at cuts |
| AEON-7 aeon-music-video | https://github.com/AEON-7/aeon-music-video | MIT | 8 | confirmed the librosa beat map -> ffmpeg pattern and the colour-split idea; no code used |
| m4bwav sfxwright | https://github.com/m4bwav/sfxwright | MIT | 1 | closest public SFX skill; its audio/video sync check matches our hits-on-picture check; no code used |
| devbret av-sync | https://github.com/devbret/av-sync | MIT | 1 | read only (ffmpeg filter-graph sync) |
| ecliptic-ai skills (cadence beats.py) | https://github.com/ecliptic-ai/skills | none stated | 1 | read only; same librosa beat_track call we use |
| scherroman mugen | https://github.com/scherroman/mugen | MIT | 247 | not used (2023, random music-video cutter) |
| moritzef AutoCutter | https://github.com/moritzef/AutoCutter | MIT | 7 | not used |
| WyattBlue auto-editor | https://github.com/WyattBlue/auto-editor | Unlicense | 6,261 | not used (silence cutter) |
| kajisho5 ffmpeg-skill | https://github.com/kajisho5/ffmpeg-skill | MIT | 13,443 | not used (general ffmpeg skill) |
| digitalsamba agent-video-toolkit | https://github.com/digitalsamba/agent-video-toolkit | MIT | 2,921 | not used |
| ZJU-REAL Easel (beat-sync-video skill) | https://github.com/ZJU-REAL/Easel | Apache-2.0 | 5,055 | not used (heavier framework) |
| Dumoura amv_genre_multimodal_dataset | https://huggingface.co/datasets/Dumoura/amv_genre_multimodal_dataset | see card | n/a | not used: genre labels only, no beat or cut labels |

Not found:
- Lokio's "/sfx-designer" skill is private. It is not on GitHub or any skills directory searched. We copied its
  measured behaviour instead (references/recipe.md section 3, from ref-edits/REPORT.md).
- No Reddit or X thread on making AMVs with Claude or an agent.

Our own studies used:
- A frame-by-frame study of three popular JJK edits
- ref-edits/REPORT.md (the Lokio clip sound study)
