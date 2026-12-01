"""
読み上げ用の文字の正規化（字幕は元の文字のまま。音声合成に渡す文だけ変える）
作成日: 20261202
  2:14 AM → two fourteen AM / 8:05 → eight oh five / 9:00 → nine o'clock
  Fri → Friday など曜日・月の略語を正式名に
"""
import re

ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty"}
DAYS = {"Mon": "Monday", "Tue": "Tuesday", "Tues": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Thur": "Thursday",
        "Thurs": "Thursday", "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}
MONTHS = {"Jan": "January", "Feb": "February", "Mar": "March", "Apr": "April", "Jun": "June", "Jul": "July", "Aug": "August",
          "Sep": "September", "Sept": "September", "Oct": "October", "Nov": "November", "Dec": "December"}


def num(n: int) -> str:
    if n < 20:
        return ONES[n]
    t, o = divmod(n, 10)
    return TENS.get(t, str(n)) + ("" if o == 0 else " " + ONES[o])


def _time(m):
    h, mm = int(m.group(1)), int(m.group(2))
    hour = num(h if h <= 12 else h - 12) if h != 0 else "twelve"
    mins = "o'clock" if mm == 0 else ("oh " + ONES[mm] if mm < 10 else num(mm))
    return f"{hour} {mins}"


def normalize(text: str) -> str:
    s = re.sub(r"\b(\d{1,2}):(\d{2})\b", _time, text)
    s = re.sub(r"\b([AaPp])\.[Mm]\.", lambda m: m.group(1).upper() + "M.", s)             # a.m. / p.m. → AM. / PM.
    s = re.sub(r"\b(" + "|".join(DAYS) + r")\b\.?", lambda m: DAYS[m.group(1)], s)
    s = re.sub(r"\b(" + "|".join(MONTHS) + r")\b\.", lambda m: MONTHS[m.group(1)], s)     # 月はピリオド付きのみ（May/Mar の誤変換防止）
    return s


if __name__ == "__main__":
    for t in ["His smartwatch lit up on the nightstand at 2:14 AM.", "\"Anniversary dinner 8pm Fri\"", "At 8:05 he walked in",
              "He saw me at 8:07.", "Some secrets come out at 2AM.", "Meet me Sat. at 9:00 p.m.", "Thursday, 7 PM"]:
        print(t, "→", normalize(t))
