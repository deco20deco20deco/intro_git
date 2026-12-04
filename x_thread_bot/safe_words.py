"""
投稿前のNGワード対策（台本・字幕・タイトル・説明文）
作成日: 20261202

各サービスで表示が制限されやすい分野（暴力・性・自傷・薬物・差別）の言葉を投稿前に検出する。
  REPLACE : 自動で言い換える（意味が通る範囲で弱い表現へ）
  BLOCK   : 言い換えると話が壊れる・規約上危ない → 投稿を止めて台本を書き直す
使い方: from safe_words import sanitize; data2, changes, blocked = sanitize(data)
       python safe_words.py queue/xxx.json   # 確認だけ
"""
import copy, json, re, sys

REPLACE = {
    r"kill(s)?": r"end\1", r"killed": "ended", r"killing": "ending",
    r"murder(s|ed|ing)?": "destroy", r"poison(s)?": r"ruin\1", r"poisoned": "ruined", r"poisoning": "ruining",
    r"died": "passed away", r"dying": "fading",
    r"stab(bed|bing)?": "hurt",
    r"sex": "intimacy", r"sexual": "intimate", r"sexy": "attractive", r"hooked up": "got close",
    r"slept with": "got involved with", r"sleeping with": "involved with",
    r"drunk": "tipsy", r"wasted": "tipsy",
    r"hell": "heck", r"damn": "dang", r"shit": "mess", r"bitch(es)?": "jerk", r"f\*?ck(ing|ed)?": "freaking",
}
BLOCK = [
    r"suicid\w*", r"self[- ]harm", r"kill (my|him|her|them)self", r"cut(ting)? myself", r"overdos\w*",
    r"rap(e|ed|ing)", r"molest\w*", r"abus(e|ed|ive)", r"naked", r"nude\w*", r"porn\w*",
    r"guns?", r"knife|knives", r"bombs?", r"cocaine|heroin|meth|weed|drugs?",
    r"retard\w*", r"n[i1]gg\w*", r"fag\w*",
]
# 文脈次第で問題ない言葉（"shot me a look" "dead tired"）は置き換えず、警告だけ出す
WARN = [r"dead", r"die", r"shot|shoot", r"blood\w*", r"hit (me|him|her)", r"choke\w*"]
FIELDS = ["hook", "hook_question", "climax_line", "tease_line", "video_title", "description"]


def _case(src, dst):
    return dst[:1].upper() + dst[1:] if src[:1].isupper() else dst


def fix_text(s: str, where: str, changes: list, blocked: list, warns: list = None) -> str:
    for pat in WARN if warns is not None else []:
        for m in re.finditer(rf"\b(?:{pat})\b", s, re.I):
            warns.append(f"{where}: {m.group(0)}")
    for pat in BLOCK:
        for m in re.finditer(rf"\b(?:{pat})\b", s, re.I):
            blocked.append(f"{where}: {m.group(0)}")
    for pat, rep in REPLACE.items():
        def sub(m):
            new = _case(m.group(0), m.expand(rep))
            changes.append(f"{where}: {m.group(0)} → {new}")
            return new
        s = re.sub(rf"\b(?:{pat})\b", sub, s, flags=re.I)
    return s


def sanitize(data: dict):
    d = copy.deepcopy(data); changes, blocked, warns = [], [], []
    f = lambda t, w: fix_text(t, w, changes, blocked, warns)
    for k in FIELDS:
        if isinstance(d.get(k), str):
            d[k] = f(d[k], k)
    d["replies"] = [f(r, f"replies[{i}]") for i, r in enumerate(d.get("replies", []))]
    if isinstance(d.get("notification"), dict):
        d["notification"]["text"] = f(d["notification"]["text"], "notification")
    for i, ln in enumerate(d.get("lines", [])):
        if isinstance(ln, dict) and isinstance(ln.get("text"), str):
            ln["text"] = f(ln["text"], f"lines[{i}]")
    if isinstance(d.get("climax_card"), dict):
        for k in ("message", "signature"):
            d["climax_card"][k] = f(d["climax_card"][k], f"climax_card.{k}")
    d["_safe_words"] = {"replaced": changes, "warn": warns}
    return d, changes, blocked


if __name__ == "__main__":
    for p in sys.argv[1:]:
        d, c, b = sanitize(json.load(open(p, encoding="utf-8")))
        print(p, "\n  言い換え:", c or "なし", "\n  要確認:", d["_safe_words"]["warn"] or "なし", "\n  要書き直し:", b or "なし")
