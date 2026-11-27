# Third-party parts

Spoken English for Madrasah's own code is under the AGPL-3.0 (see [LICENSE](LICENSE)). It uses the work of others, which keeps its own licence.

## Models (in the release zip)

| Part | Used for | Licence |
|---|---|---|
| [Whisper base.en](https://github.com/openai/whisper) by OpenAI, [CTranslate2 build](https://huggingface.co/Systran/faster-whisper-base.en) by Systran | Checking what the student said | MIT |
| [Kokoro-82M v1.0](https://huggingface.co/hexgrad/Kokoro-82M) by hexgrad, [ONNX files](https://github.com/thewh1teagle/kokoro-onnx) by thewh1teagle | George's and Lewis's English voices | Apache-2.0 |

## Fonts (in `assets/fonts` and the release zip)

| Font | Used for |
|---|---|
| Jameel Noori Nastaleeq | Urdu text |
| KhatalFaa | Arabic text |

These fonts are shared freely by their authors and are included here for Urdu and Arabic readers. They are not covered by the AGPL. If you are a font's owner and want it removed, please open an issue and it will be replaced.

## Software

- **Python packages** (installed by `uv` from `app/server/uv.lock`): FastAPI, Uvicorn, SQLAlchemy, faster-whisper, CTranslate2, kokoro-onnx, onnxruntime, eSpeak NG (through espeakng-loader, GPL-3.0), argon2-cffi, cryptography, openpyxl, RapidFuzz, jellyfish, soundfile (libsndfile), psutil, NumPy and their dependencies, each under its own licence.
- **Screens:** React and React DOM (MIT), built with Vite and TypeScript.
- **[uv](https://github.com/astral-sh/uv)** by Astral (`tools\uv.exe` in the release zip): MIT or Apache-2.0.

## Optional, installed separately

- **[SILMA TTS](https://huggingface.co/silma-ai)** and the Vocos vocoder, for the Arabic-accent voice. Not included in the release; see the guide. Check their licences before use.
