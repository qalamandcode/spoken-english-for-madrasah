"""SILMA TTS worker: George's cloned voice, English and Arabic in one sentence (§8.4).

Runs in its own Python environment (torch + silma-tts), started by the lab server only
when the Arabic voice is switched on. Reads one JSON request per line on stdin:
    {"text": "...", "out": "C:/.../s001.wav", "speed": 0.9}
and prints one JSON line per request: {"ok": true, "out": ..., "seconds": 81.2}.
"""
import json
import os
import sys
import time
from pathlib import Path

# Never reach the internet: the SILMA and Vocos models must already be in the local
# Hugging Face cache (downloaded once when the Arabic voice is installed).
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "stubs"))

# Windows workarounds: torchaudio.load needs FFmpeg DLLs and pydub needs ffmpeg.exe.
import soundfile as _sf, torch as _torch, torchaudio as _ta, imageio_ffmpeg as _iff  # noqa: E401
from pydub import AudioSegment as _AS


def _load(path, *a, **k):
    data, sr = _sf.read(str(path), dtype="float32", always_2d=True)
    return _torch.from_numpy(data.T.copy()), sr


_ta.load = _load
_AS.converter = _iff.get_ffmpeg_exe()

from silma_tts.api import SilmaTTS  # noqa: E402

tts = SilmaTTS(enable_normalizer=False, force_tashkeel=False, device="cpu")
ref_wav = str(HERE / "ref" / "george.wav")
ref_txt = (HERE / "ref" / "george.txt").read_text(encoding="utf-8")
print(json.dumps({"ready": True}), flush=True)

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    t = time.time()
    try:
        tts.infer(ref_file=ref_wav, ref_text=ref_txt, gen_text=req["text"], seed=42,
                  normalize_numbers=False, force_tashkeel=False, speed=float(req.get("speed", 0.9)),
                  nfe_step=32, file_wave=req["out"], show_info=lambda *a, **k: None)
        print(json.dumps({"ok": True, "out": req["out"], "seconds": round(time.time() - t, 1)}), flush=True)
    except Exception as e:  # report and carry on with the next sentence
        print(json.dumps({"ok": False, "out": req.get("out"), "error": str(e)[:300]}), flush=True)
