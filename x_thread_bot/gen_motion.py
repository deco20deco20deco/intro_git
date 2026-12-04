"""
要所の場面だけを「動くAI映像」にする（fal.ai / Kling 2.5 Turbo Pro・画像→動画・5秒）
作成日: 20261202
  - 対象: JSON の "motion": [{"scene": 場面番号, "prompt": 動きの説明}]（最大4つ）
    無い場合は 冒頭(0)・climax_scene・その前後から自動で4つ選び、汎用の動き指示を使う
  - 出力: <scene-dir>/scene_XX.mp4（make_video.py が自動で使う）
  - 費用の目安: 1本約$0.35（5秒）→ 4本で約$1.4/日（推定）
使い方: python gen_motion.py queue/xxx.json --scene-dir <dir> [--max 4]
"""
import argparse, base64, json, time, urllib.request
from pathlib import Path

EP = "https://queue.fal.run/fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
AUTH = {"Authorization": "Key proxy-injected"}                    # 実際のキーはプロキシが付与
DEFAULT = "subtle natural movement of the people, breathing, small gestures, slow cinematic camera push-in, moody lighting, realistic"
SAFE = " No children. Realistic adult people only."


def http(url, data=None, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **AUTH})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def pick(data, n):
    if data.get("motion"):
        return [(m["scene"], m["prompt"]) for m in data["motion"][:n]]
    k = len(data["scenes"]); c = data.get("climax_scene", k - 2)
    idx = []
    for i in (0, max(1, c - 3), c - 1, c):
        if 0 <= i < k and i not in idx:
            idx.append(i)
    return [(i, DEFAULT) for i in idx[:n]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--scene-dir", required=True); ap.add_argument("--max", type=int, default=4)
    a = ap.parse_args()
    data = json.loads(Path(a.input).read_text(encoding="utf-8")); sd = Path(a.scene_dir)
    jobs = {}
    for i, prompt in pick(data, a.max):
        mp4 = sd / f"scene_{i:02d}.mp4"
        if mp4.exists():
            continue
        img = base64.b64encode((sd / f"scene_{i:02d}.jpg").read_bytes()).decode()
        try:
            for key, desc in (data.get("cast") or {}).items():
                prompt = prompt.replace("{" + key + "}", f"the {key}")
            jobs[i] = json.loads(http(EP, {"prompt": prompt + SAFE, "image_url": f"data:image/jpeg;base64,{img}", "duration": "5",
                                           "negative_prompt": "blur, distort, low quality, extra limbs, text, watermark"}))
            print("submitted", i)
        except Exception as e:
            print("submit failed", i, e)
    done = set()
    for _ in range(90):                                              # 最大約12分待つ
        for i, j in jobs.items():
            if i in done:
                continue
            try:
                st = json.loads(http(j["status_url"]))
                if st.get("status") == "COMPLETED":
                    res = json.loads(http(j["response_url"]))
                    (sd / f"scene_{i:02d}.mp4").write_bytes(http(res["video"]["url"], timeout=300)); done.add(i); print("done", i)
            except Exception as e:
                print("poll error", i, e)
        if len(done) == len(jobs):
            break
        time.sleep(8)
    print(f"motion clips: {len(done)}/{len(jobs)}（失敗した場面は静止画で代用）")


if __name__ == "__main__":
    main()
