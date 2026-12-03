"""
動画の場面画像を生成
作成日: 20261201 / 更新: 20261202（fal.ai の FLUX schnell を優先。縦長 9:16 でそのまま生成）
  - fal.ai（認証はプロキシが付与）: 縦長 896x1600 を直接生成。1枚あたり約$0.004（推定）
  - 失敗時は Cloudflare Workers AI（無料枠 1日1万ニューロン・正方形）に切り替え
queue/*.json の "scenes": [{"at": 文番号, "prompt": 場面の説明}] から1枚ずつ作る。
使い方: python gen_scenes.py queue/xxx.json --outdir scenes/xxx [--only 1 3]
"""
import argparse, base64, json, os, sys, time
from pathlib import Path
import urllib.request

from layout import SCENE_PROMPT
STYLE = (SCENE_PROMPT + ", cinematic film still, moody cinematic lighting but the main subject and faces are clearly lit and easy to see, "
         "shallow depth of field, 35mm film grain, muted colors, realistic, no text, no watermark")
FAL = "https://queue.fal.run/fal-ai/flux/schnell"
CF_MODEL = "@cf/black-forest-labs/flux-1-schnell"


def http(url, data=None, headers=None, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def gen_fal(prompt: str) -> bytes:
    auth = {"Authorization": "Key proxy-injected"}           # 実際のキーはプロキシが付与
    job = json.loads(http(FAL, {"prompt": f"{prompt}, {STYLE}", "image_size": {"width": 896, "height": 1600},
                                "num_inference_steps": 4, "enable_safety_checker": True}, auth))
    for _ in range(60):
        time.sleep(1.5)
        st = json.loads(http(job["status_url"], headers=auth))
        if st.get("status") == "COMPLETED":
            res = json.loads(http(job["response_url"], headers=auth))
            return http(res["images"][0]["url"])
    raise RuntimeError("fal timeout")


def gen_cf(prompt: str) -> bytes:
    acc = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "40f393deafb7b6f502ba98f1c2047fcb")
    d = json.loads(http(f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{CF_MODEL}",
                        {"prompt": f"{prompt}, {STYLE}", "steps": 8}, {"Authorization": "Bearer dummy"}))
    if not d.get("success"):
        raise RuntimeError(d.get("errors"))
    return base64.b64decode(d["result"]["image"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--outdir", required=True); ap.add_argument("--only", nargs="*", type=int)
    a = ap.parse_args()
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(data["scenes"]):
        f = out / f"scene_{i:02d}.jpg"
        if f.exists() and not (a.only and i in a.only):
            continue
        if a.only and i not in a.only:
            continue
        for attempt in range(3):
            try:
                f.write_bytes(gen_fal(s["prompt"])); print("ok(fal)", f); break
            except Exception as e:
                print("fal failed", i, e)
                try:
                    f.write_bytes(gen_cf(s["prompt"])); print("ok(cf)", f); break
                except Exception as e2:
                    print("cf failed", i, e2); time.sleep(3)
        else:
            sys.exit(f"scene {i} を生成できませんでした")


if __name__ == "__main__":
    main()
