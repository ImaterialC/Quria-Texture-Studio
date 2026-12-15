import csv
import pathlib
import shutil
import sys
from PIL import Image, ImageDraw, ImageOps

sys.stdout.reconfigure(encoding="utf-8")

CSV_PATH = pathlib.Path(r"_work\quria_serif\serif_master.csv")
BACKUP_PATH = pathlib.Path(r"_work\quria_serif\serif_master.bak.csv")
MANIFEST_PATH = pathlib.Path(r"_work\quria_serif\reports\manifest.csv")
MISSING_DIR = pathlib.Path(r"_work\quria_serif\reports\Missing_Masters")
OUT_SHEET = pathlib.Path(r"_work\quria_serif\ocr_verify_sheet_2.png")

JP_FIXES = {
    # Verified from ocr_suspect_sheet_1
    "chara_serif_106401.png": "私も、【美食殿】のみんなと一緒に戦うわ！",
    "chara_serif_115901.png": "牙の如く研ぎ澄ました騎士狼の剣…試してみるかい？",
    "chara_serif_116801_04.png": "たい焼きメーカーがあればあたしは最強にゃ！",
    "chara_serif_117401_04.png": "仕方ありませんね！アンコールに応えてあげますよ！",
    "chara_serif_118001.png": "【リッチモンド商工会】代表！ …ですけれど…",
    "chara_serif_118501_04.png": "皆さんの力を一つに！ 後方支援はお任せください♪",
    "chara_serif_119201_03.png": "聖夜のお笑いショーを始めるべ！",
    "chara_serif_121101.png": "あんたのためなら…限界くらい超えてみせるわ！",
    "chara_serif_121501_03.png": "存在感がないのも、一つの才能…ですよね！",
    "chara_serif_126701_01.png": "熱い風、白い砂浜…機は熟しましたわ！",
    "chara_serif_127101.png": "聞こえますか？ 彼方からの呼び声が……",
    "chara_serif_127301.png": "しー……ヒデサイ、こっちこっち♪",
    "chara_serif_128801.png": "この風と共に…私たちはもっと先へ！",
    "chara_serif_129601.png": "花には――毒もありますよ",
    "chara_serif_130801_03.png": "ドド、ドジはなかなか直りませんが……",
    "chara_serif_130801_04.png": "あなたといると…心に花が咲いたように感じます",
    "chara_serif_132101.png": "果てが見えません…これが海…！",
    "chara_serif_134301_04.png": "あなたとなら…届けられる…！",
    "chara_serif_138001_03.png": "この心は、ジオ・ニヴルヘルと共に……",
    "chara_serif_138901.png": "さぁ、ショーの幕開けですぴょん",
    "chara_serif_139501.png": "雲外蒼天――白き翼にて、再起を！",
    "chara_serif_140301.png": "あたしは中立で平等――……あんた以外にはね♪",
    "chara_serif_140501.png": "もう隠さない―あたしの全力、ぶち込むッ！",
    # Unambiguous semantic/OCR fixes
    "chara_serif_104401_05.png": "夜を統べる者の真なる姿、刮目して焼き付けよ！",
    "chara_serif_105701_05.png": "あなたと蒼い空を守りたい！",
    "chara_serif_106101_05.png": "世界一の大悪党にまた一歩近づいたな！",
    "chara_serif_106701_03.png": "感じるよ、君からの力…♪",
    "chara_serif_114701_01.png": "心機一転！景気よく行くぞ！",
    "chara_serif_115001_03.png": "興が乗りました、遊びはここまでです",
    "chara_serif_115501.png": "これからも新しい物語を紡ぎましょう",
    "chara_serif_116001_03.png": "王子はん、一緒に踊ってくれはりますか？",
    "chara_serif_116501_04.png": "あたしこそが真のビッグボスですよ！",
    "chara_serif_116801_03.png": "このたい焼きメーカーでみんなに笑顔をお届けにゃ！",
    "chara_serif_117301.png": "唱喚士としてアイドルとして、夏を守ってみせます！",
    "chara_serif_120901_04.png": "はーっはっは！世界も正月も完全征服じゃ！",
    "chara_serif_123301_05.png": "騎士きゅんパワー、満タ〜ン♡",
    "chara_serif_123801_04.png": "ここか？生態系の頂点は！",
    "chara_serif_124101_03.png": "感じるわ、聖夜の力…！",
    "chara_serif_125701_03.png": "さあ、共にまだ見ぬ冒険へ向かいましょう！",
    "chara_serif_126901.png": "渚の子守歌を、あなたへ…",
    "chara_serif_128501.png": "新年早々―事件が私を呼んでいる！",
    "chara_serif_128801_01.png": "これが私に眠っていた新たな力…！",
    "chara_serif_130101.png": "ふ、普通のカレーですけど。良かったら…♪",
    "chara_serif_133701.png": "少年も知らない力…真価をお見せする時だ！",
    "chara_serif_134701_04.png": "崇高なる神鳥、華麗なる成長っ！",
    "chara_serif_140601_03.png": "スクリュー、回転数マックスですっ！",
    "chara_serif_180701_04.png": "さぁ、あなたも一緒に！",
    # Dash normalization
    "chara_serif_129601_04.png": "棘と、毒と――花を、力に",
    "chara_serif_130001_03.png": "欲しいモンは問答無用で奪う。それが――",
    "chara_serif_134501_03.png": "あの大空目指して――",
    "chara_serif_135401_03.png": "夏らしいこと――少しだけ、なら",
    "chara_serif_135401_04.png": "見つけました――私の、夏――",
    "chara_serif_137401_04.png": "聖なる鏡を託されし者――この世の罪の裁き手だ！",
    "chara_serif_137601.png": "『嚮導幼君』としてどこまでも、いつまでも――",
    "chara_serif_137601_04.png": "嚮導の輝きを、ここに――",
    "chara_serif_139001_04.png": "あなたと一緒だって信じられたから――",
    "chara_serif_139601.png": "聖女なんかじゃ、ありません。だとしても――",
    "chara_serif_181201.png": "みんな――ただいま！",
}

AMBIGUOUS_FILES = [
    "chara_serif_101601_05.png",
    "chara_serif_116401_04.png",
    "chara_serif_116701.png",
    "chara_serif_118201_04.png",
    "chara_serif_122001_04.png",
    "chara_serif_126901_03.png",
    "chara_serif_129601_03.png",
    "chara_serif_131101.png",
    "chara_serif_131601.png",
    "chara_serif_132901_04.png",
    "chara_serif_134601.png",
    "chara_serif_135001_03.png",
    "chara_serif_135401.png",
    "chara_serif_135901.png",
    "chara_serif_138201_03.png",
    "chara_serif_138201_04.png",
    "chara_serif_139901.png",
]


def norm_dots(s: str) -> str:
    s = s.replace("．．．．．．", "……").replace("．．．．．", "……").replace("．．．．", "……")
    s = s.replace("．．．", "…").replace("．．", "…")
    s = s.replace("・．．．", "……").replace("・．", "…").replace("・・", "…")
    return s


def prep_black_on_white(png_path: pathlib.Path, target_h: int = 56) -> Image.Image:
    img = Image.open(png_path).convert("RGBA")
    alpha = img.getchannel("A")
    bbox = alpha.getbbox()
    if bbox is None:
        return Image.new("RGB", (64, target_h), (255, 255, 255))
    cropped = alpha.crop(bbox)
    w, h = cropped.size
    if h < target_h:
        scale = target_h / float(h)
        cropped = cropped.resize((max(1, round(w * scale)), target_h), Image.Resampling.LANCZOS)
    return ImageOps.invert(cropped).convert("RGB")


def find_jp_png(fname: str, manifest_map: dict[str, dict]) -> pathlib.Path | None:
    m = manifest_map.get(fname, {})
    for c in [
        m.get("jp_path"),
        m.get("source_jp_path"),
        m.get("missing_master_path"),
        str(MISSING_DIR / fname),
        str(pathlib.Path(r"D:\CDN\a\unit\serif") / fname),
    ]:
        if c:
            p = pathlib.Path(c)
            if p.is_file():
                return p
    return None


def main() -> None:
    shutil.copy2(CSV_PATH, BACKUP_PATH)
    rows = list(csv.DictReader(CSV_PATH.open("r", encoding="utf-8-sig", newline="")))
    fieldnames = list(rows[0].keys())
    manifest_rows = list(csv.DictReader(MANIFEST_PATH.open("r", encoding="utf-8", newline="")))
    manifest_map = {r.get("filename", ""): r for r in manifest_rows}

    fixed_count = 0
    for r in rows:
        fn = r["filename"]
        if fn == "chara_serif_113701_04.png":
            r["en_text"] = "I'm bursting with such angelic happiness... I want you to feel it all! ♪"
            r["jp_source"] = "crunchyroll_two_line_en_verified"
            r["status"] = "EN_READY_RERENDER"
            fixed_count += 1
            continue
        if fn in JP_FIXES:
            r["jp_text"] = JP_FIXES[fn]
            r["jp_source"] = "manga_ocr_chunk_verified"
            fixed_count += 1
        elif fn in AMBIGUOUS_FILES:
            r["status"] = "NEEDS_VISUAL_CHECK"
        else:
            cleaned = norm_dots(r["jp_text"])
            if cleaned != r["jp_text"]:
                r["jp_text"] = cleaned
                fixed_count += 1

    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    items = []
    for fn in AMBIGUOUS_FILES:
        p = find_jp_png(fn, manifest_map)
        if p:
            items.append((fn, prep_black_on_white(p, target_h=56)))

    max_w = max(s.width for _, s in items) + 40
    row_h = 88
    sheet = Image.new("RGB", (max(max_w, 860), row_h * len(items) + 16), (245, 245, 245))
    draw = ImageDraw.Draw(sheet)
    for i, (label, strip) in enumerate(items):
        y = 8 + i * row_h
        draw.text((14, y), label, fill=(20, 20, 20))
        sheet.paste(strip, (14, y + 18))
        draw.line([(0, y + row_h - 3), (sheet.width, y + row_h - 3)], fill=(210, 210, 210), width=1)
    sheet.save(OUT_SHEET)

    print(f"Backup saved -> {BACKUP_PATH}")
    print(f"Updated rows -> {fixed_count}")
    print(f"Saved final 17-row verify sheet -> {OUT_SHEET}")


if __name__ == "__main__":
    main()
