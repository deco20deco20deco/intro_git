"""
縦型動画のレイアウト基準（TikTok / YouTubeショート / Instagramリール共通・1080x1920）
作成日: 20261202
すべての動画生成はこの値を使う。アプリのボタン・説明文に重なる位置へ文字や顔を置かない。

  上     0〜15%   : ステータスバー・タブ（LIVE / Following / For You）→ 何も置かない
  タイトル 15〜22% : タイトル・見出しはここ（上のUIの直下）
  目線   約30%    : 人物の目の高さ。顔は上1/3に収める
  字幕   約50%    : 字幕は画面の中央
  下     73〜100% : アカウント名・説明文・音源表示 → 何も置かない
  右     87〜100% : いいね・コメント等のボタン列 → 文字を寄せない
"""
W, H = 1080, 1920

TOP_UI = 0.15          # 上のUIの下端
BOTTOM_UI = 0.73       # 下のUIの上端
RIGHT_UI = 0.87        # 右のボタン列の左端
LEFT_PAD = 0.06

TITLE_Y = int(H * 0.185)    # タイトル・見出しの中心
EYE_Y = int(H * 0.30)       # 目線の高さ
CAPTION_Y = int(H * 0.50)   # 字幕の中心
LOWER_Y = int(H * 0.62)     # 2行目の情報（カード等）の中心。これより下には置かない

SAFE_L = int(W * LEFT_PAD)                 # 65
SAFE_R = int(W * (1 - RIGHT_UI)) + 20      # 160
SAFE_W = W - SAFE_L - SAFE_R               # 文字の最大幅
SAFE_CX = SAFE_L + SAFE_W // 2             # 文字の横中心（ボタン列を避けて少し左）

SCENE_PROMPT = ("vertical 9:16 composition, the main person's eyes at the upper third of the frame, "
                "face fully inside the central area, the bottom quarter of the frame calm and uncluttered")


def overlay_guide(img):
    """確認用：セーフエリアを描く（PIL Image を受け取り描いて返す）"""
    from PIL import ImageDraw
    d = ImageDraw.Draw(img, "RGBA")
    w, h = img.size; sx, sy = w / W, h / H
    d.rectangle((0, 0, w, h * TOP_UI), fill=(255, 0, 0, 70))
    d.rectangle((0, h * BOTTOM_UI, w, h), fill=(255, 0, 0, 70))
    d.rectangle((w * RIGHT_UI, h * TOP_UI, w, h * BOTTOM_UI), fill=(255, 0, 0, 70))
    for y, c in ((TITLE_Y, (255, 200, 0)), (EYE_Y, (0, 255, 120)), (CAPTION_Y, (0, 200, 255)), (LOWER_Y, (200, 120, 255))):
        d.line((0, y * sy, w, y * sy), fill=c + (220,), width=3)
    return img
