# Launch video and architecture diagram

The launch video is React code rendered by [Remotion](https://www.remotion.dev). Its screens are real screenshots of the app.

| File | What it makes |
|---|---|
| `src/Launch.tsx` | The video: 8 scenes, 51 s, 1920 × 1080 at 30 fps |
| `scripts/capture.mjs` | Screenshots in `public/shots/`, taken from the running app |
| `scripts/architecture.mjs` | `docs/architecture.excalidraw` and `docs/architecture.png` |

## Rebuild

```bash
npm install

# 1. Screenshots: start the backend on :8001 (mock providers, password login) and the frontend on :3002 first
npm run capture

# 2. Video → docs/media/callback-launch.mp4
npm run studio   # preview and edit in the browser
npm run render

# 3. Diagram (overwrites hand edits: after editing in Excalidraw, export the PNG from there)
node scripts/architecture.mjs
```

The scripts use your installed Chrome (`CHROME` overrides the path).

The README's GIF teaser is five clips of the MP4 (run from `docs/media`):

```bash
ffmpeg -i callback-launch.mp4 -filter_complex "[0:v]trim=0.3:3.8,setpts=PTS-STARTPTS[a];[0:v]trim=17:22,setpts=PTS-STARTPTS[b];[0:v]trim=25.2:29.5,setpts=PTS-STARTPTS[c];[0:v]trim=40.5:44,setpts=PTS-STARTPTS[d];[0:v]trim=47.2:50.5,setpts=PTS-STARTPTS[e];[a][b][c][d][e]concat=n=5:v=1,fps=15,scale=960:-1:flags=lanczos,split[x][y];[x]palettegen=max_colors=128:stats_mode=diff[p];[y][p]paletteuse=dither=bayer:bayer_scale=4" callback-teaser.gif
```

Remotion is free for individuals and small teams; larger companies need a [company license](https://www.remotion.dev/license).
