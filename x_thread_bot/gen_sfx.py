"""
効果音ライブラリを作る（fal.ai / ElevenLabs Sound Effects）。一度作れば sfx/ に保存して使い回す
作成日: 20261203
"""
import json, sys, time, urllib.request
from pathlib import Path

EP = "https://queue.fal.run/fal-ai/elevenlabs/sound-effects/v2"
AUTH = {"Authorization": "Key proxy-injected"}
LIB = {
    "whoosh": ("fast cinematic whoosh swoosh transition, short", 1.0),
    "impact": ("deep cinematic boom impact hit with sub bass, dramatic reveal", 2.0),
    "riser": ("tense cinematic riser building suspense, ends abruptly", 3.0),
    "phone_buzz": ("smartphone vibrating on a wooden nightstand, two short buzzes, close up", 1.5),
    "ding": ("single soft smartphone notification ding", 1.0),
    "heartbeat": ("slow heavy heartbeat, two beats, close and muffled", 1.6),
    "scratch": ("vinyl record scratch stop, comedic dramatic pause", 1.0),
    "shutter": ("smartphone camera shutter click", 0.6),
    "door": ("door creaking open slowly in a quiet room", 2.0),
    "gasp": ("woman's soft shocked gasp, close microphone", 1.0),
    "glass": ("ceramic coffee mug shattering on a tile floor", 1.5),
    "rain": ("gentle rain on a window at night, ambience", 6.0),
    "typing": ("fast typing on a smartphone keyboard, soft taps", 2.0),
    "tension_drone": ("dark low suspense drone, cinematic thriller underscore, seamless", 10.0),
    "sting": ("short dramatic orchestral sting, shocking reveal", 2.0),
    "page_turn": ("turning a single page of an old paper diary, soft and close, quiet room", 1.0),
    "pen": ("short scribble of a pen on paper, close", 0.8),
    "breath_in": ("a woman's sharp nervous inhale, close microphone, quiet room", 0.8),
    "rewind": ("cassette tape rewinding fast with a short squeal, rewind transition", 1.2),
    "phone_ring": ("old smartphone ringtone ringing once in a quiet room at night", 1.5),
    "slam": ("hand slamming down on a wooden table, single hit", 0.8),
    "camera_zoom": ("short cinematic camera zoom punch hit, tight and modern", 0.6),
}


def http(url, data=None, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", **AUTH})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def main(names):
    out = Path(__file__).parent / "sfx"; out.mkdir(exist_ok=True)
    jobs = {}
    for n in names:
        if (out / f"{n}.mp3").exists():
            continue
        text, dur = LIB[n]
        jobs[n] = json.loads(http(EP, {"text": text, "duration_seconds": dur, "prompt_influence": 0.6}))
    for _ in range(60):
        for n, j in list(jobs.items()):
            st = json.loads(http(j["status_url"]))
            if st.get("status") == "COMPLETED":
                res = json.loads(http(j["response_url"]))
                url = (res.get("audio") or {}).get("url") or res.get("audio_file", {}).get("url")
                (out / f"{n}.mp3").write_bytes(http(url)); print("ok", n); jobs.pop(n)
        if not jobs:
            break
        time.sleep(4)
    if jobs:
        print("unfinished", list(jobs))


if __name__ == "__main__":
    main(sys.argv[1:] or list(LIB))
