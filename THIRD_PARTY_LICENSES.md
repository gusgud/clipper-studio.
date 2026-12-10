# Third-party licenses

> Written from the maintainers' knowledge, **not verified online** (the build
> sandbox had no internet). Re-check each upstream license before commercial
> release. This file is not legal advice.

The Clipper Studio source code is MIT (see `LICENSE`). Software licensing does
**not** grant any rights to the videos you process. You must own the source
video or have permission to clip, subtitle and republish it.

## ⚠️ Needs your explicit approval: GPL component (FFmpeg + x264)

Clipper Studio encodes H.264 with **libx264**. x264 is **GPL-2.0+**, so any
FFmpeg build that includes it (Debian/Ubuntu `ffmpeg`, used in the Dockerfile)
is distributed under the **GPL**.

- Clipper Studio runs `ffmpeg` as a **separate program** (command line). Our
  MIT code is not linked with it and stays MIT.
- If you **distribute** a Docker image/Space containing that ffmpeg to others,
  you are distributing GPL software and must offer its corresponding source
  (Debian provides it). Running it privately for yourself does not trigger this.
- H.264 is covered by patent pools in some jurisdictions. Check obligations
  before selling a hosted service.
- GPL-free alternative: an LGPL-only FFmpeg build with `libopenh264` or
  AV1/VP9 output. Not implemented; ask if you want it.

## Runtime dependencies

| Component | License | Notes |
|---|---|---|
| FastAPI | MIT | |
| Starlette | BSD-3-Clause | |
| Pydantic | MIT | |
| Uvicorn | BSD-3-Clause | |
| python-multipart | Apache-2.0 | |
| faster-whisper | MIT | |
| CTranslate2 | MIT | pulled in by faster-whisper |
| Whisper model weights (tiny/base/small/medium) | MIT | OpenAI release; downloaded at first use |
| OpenCV (opencv-python-headless) | Apache-2.0 | wheel bundles LGPL FFmpeg libs |
| OpenCV Haar cascades | Intel/BSD-style | face detection data file |
| NumPy | BSD-3-Clause | |
| yt-dlp | Unlicense (public domain) | executed as a subprocess |
| FFmpeg | LGPL-2.1+ / GPL-2+ with x264 | see warning above |
| SQLite | Public domain | stdlib `sqlite3` |
| DejaVu Sans (caption font) | Bitstream Vera / free license | commercial use and embedding allowed; do not sell the font by itself |

## Frontend (to be listed once the frontend lands)

React (MIT), Vite (MIT), Tailwind CSS (MIT), lucide (ISC).

## Not used

PySceneDetect (BSD-3) is **not** included in this version.
