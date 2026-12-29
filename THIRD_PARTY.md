# Perevodyt · Third-party software and models

The original Perevodyt code is released under the [GNU General Public License, version 3 only](LICENSE) (SPDX `GPL-3.0-only`). Copyright © 2026 Perevodyt contributors.

The repository contains no model weights, downloaded videos, generated voice tracks, browser profiles or third-party executables. The installer downloads external components separately. Each component retains its own terms.

## Models installed by default

| Component | Purpose | Upstream terms |
|---|---|---|
| [Systran faster-whisper-large-v3](https://huggingface.co/Systran/faster-whisper-large-v3) | Transcription and word timestamps | [Model card · MIT](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) |
| [Qwen3 8B](https://ollama.com/library/qwen3:8b) | Translation through Ollama | [Apache 2.0](https://huggingface.co/Qwen/Qwen3-8B/blob/main/LICENSE) |
| [Silero Models](https://github.com/snakers4/silero-models) · `v5_6_ru` | Russian speech synthesis | [CC BY-NC-SA 4.0](https://github.com/snakers4/silero-models/blob/master/LICENSE) |

**Silero has a noncommercial restriction.** Review the [upstream terms](https://github.com/snakers4/silero-models/blob/master/LICENSE) before using or redistributing the speech model. The Perevodyt license does not grant rights to third-party models, voices or videos. Only process material you have permission to use.

## Runtime and tests

- [Python](https://www.python.org/), [Deno](https://deno.com/) and [Ollama](https://ollama.com/) are installed separately. On Windows, the setup scripts can use WinGet for missing tools.
- [PyTorch](https://pytorch.org/) is installed from its official wheel index by [launch.py](launch.py). The other runtime packages are listed in [requirements.txt](requirements.txt), including [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg). The latter supplies an [FFmpeg](https://ffmpeg.org/legal.html) executable on supported Windows systems.
- [Chrome](https://www.google.com/chrome/), [Chrome for Testing](https://googlechromelabs.github.io/chrome-for-testing/), [Node.js](https://nodejs.org/) and [optional Python test packages](requirements-dev.txt) are separate installations. Only regular Chrome is needed for normal use.
- For the exact versions in your environment, run `.\.venv\Scripts\python.exe -m pip list` after installation.
