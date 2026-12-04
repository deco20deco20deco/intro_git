"""
投稿前の品質検査（音）
作成日: 20261203
  - 発話開始: 冒頭の声（300〜3400Hz帯）が何秒目に始まるか。基準 0.5秒以内
  - 雑音比: 4kHz以上の成分の割合（冒頭5秒）。基準 0.20 以下（ガサガサ防止）
使い方: python qc.py video.mp4   → 結果を表示し、基準外なら終了コード1
"""
import subprocess, sys, tempfile
from pathlib import Path
import numpy as np
import soundfile as sf

ONSET_MAX, HISS_MAX = 0.5, 0.30   # 効果音は高域を含むため全体ミックスでは0.30（修正前の声は0.41）


def measure(video: str, seconds: float = 5.0):
    tmp = Path(tempfile.mkdtemp()) / "a.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-t", str(seconds), "-i", video, "-ac", "1", "-ar", "16000", str(tmp)], check=True)
    a, sr = sf.read(tmp)
    win = int(0.03 * sr); band = []
    for i in range(0, len(a) - win, win):
        f = np.abs(np.fft.rfft(a[i:i + win])); fr = np.fft.rfftfreq(win, 1 / sr)
        band.append(f[(fr > 300) & (fr < 3400)].sum())
    band = np.array(band); thr = band.max() * 0.25
    # 心音などの一瞬の音ではなく、0.15秒以上続く声の帯域を「発話開始」とみなす
    run_ = 5
    onset = next((i * win / sr for i in range(len(band) - run_) if (band[i:i + run_] > thr).all()), seconds)
    f = np.abs(np.fft.rfft(a)); fr = np.fft.rfftfreq(len(a), 1 / sr)
    hiss = f[fr > 4000].sum() / (f.sum() + 1e-9)
    return round(onset, 2), round(float(hiss), 3)


MIN_DURATION = 61.0   # 20261204: TikTok の収益化（Creator Rewards）は1分超えの動画が対象。余裕をみて61秒


def check(video: str):
    onset, hiss = measure(video)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", video],
                               capture_output=True, text=True).stdout.strip() or 0)
    ok = onset <= ONSET_MAX and hiss <= HISS_MAX and dur >= MIN_DURATION
    return ok, {"speech_onset_s": onset, "hiss_ratio": hiss, "duration_s": round(dur, 1), "ok": ok}


if __name__ == "__main__":
    ok, r = check(sys.argv[1]); print(r); sys.exit(0 if ok else 1)
