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


KONTEXT = "https://queue.fal.run/fal-ai/flux-pro/kontext"
KONTEXT_MULTI = "https://queue.fal.run/fal-ai/flux-pro/kontext/max/multi"


def _fal_run(url: str, payload: dict) -> bytes:
    auth = {"Authorization": "Key proxy-injected"}
    job = json.loads(http(url, payload, auth))
    for _ in range(90):
        time.sleep(1.5)
        st = json.loads(http(job["status_url"], headers=auth))
        if st.get("status") == "COMPLETED":
            res = json.loads(http(job["response_url"], headers=auth))
            return http(res["images"][0]["url"])
    raise RuntimeError("fal timeout")


def _data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()


def cast_refs(data: dict, out: Path) -> dict:
    """登場人物ごとの参照ポートレートを1回だけ作る（同じ人物を全場面でそろえるため）"""
    refs = {}
    for key, desc in (data.get("cast") or {}).items():
        f = out / f"cast_{key}.jpg"
        if not f.exists():
            f.write_bytes(gen_fal(f"waist-up portrait photo of {desc}, facing the camera, neutral expression, plain softly lit background, "
                                  f"realistic, natural skin, no text"))
            print("ok(cast)", key)
        refs[key] = f
    return refs


def expand(prompt: str, data: dict) -> tuple[str, list]:
    """{key} を人物の説明に置き換え、登場する人物のキーを返す"""
    keys = []
    for key, desc in (data.get("cast") or {}).items():
        if "{" + key + "}" in prompt:
            prompt = prompt.replace("{" + key + "}", f"the {key} ({desc})"); keys.append(key)
    return prompt, keys


def gen_scene(prompt: str, data: dict, refs: dict) -> bytes:
    text, keys = expand(prompt, data)
    full = f"{text}, {STYLE}"
    if not keys:
        return gen_fal(text)
    if len(keys) == 1:
        return _fal_run(KONTEXT, {"prompt": f"Keep the exact same person, face, hair and clothing as in the reference image. New scene: {full}",
                                  "image_url": _data_uri(refs[keys[0]]), "aspect_ratio": "9:16", "output_format": "jpeg"})
    order = ", ".join(f"the {k} is the person in image {i + 1}" for i, k in enumerate(keys))
    return _fal_run(KONTEXT_MULTI, {"prompt": f"One single continuous photograph of one scene with all of them together in the same frame, "
                                              f"not a collage, no split screen, no panels. Keep each person's exact face, hair and clothing "
                                              f"from the reference images ({order}). Scene: {full}",
                                    "image_urls": [_data_uri(refs[k]) for k in keys], "aspect_ratio": "9:16", "output_format": "jpeg"})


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
    refs = cast_refs(data, out)
    for i, s in enumerate(data["scenes"]):
        f = out / f"scene_{i:02d}.jpg"
        if f.exists() and not (a.only and i in a.only):
            continue
        if a.only and i not in a.only:
            continue
        for attempt in range(3):
            try:
                f.write_bytes(gen_scene(s["prompt"], data, refs)); print("ok(fal)", f); break
            except Exception as e:
                print("fal failed", i, e)
                try:
                    f.write_bytes(gen_cf(expand(s["prompt"], data)[0])); print("ok(cf)", f); break
                except Exception as e2:
                    print("cf failed", i, e2); time.sleep(3)
        else:
            sys.exit(f"scene {i} を生成できませんでした")


if __name__ == "__main__":
    main()
