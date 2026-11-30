import os
from collections import deque

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

Image.MAX_IMAGE_PIXELS = None

OFFICIAL_DIR = "official_maps"
OUT_DIR = "images"
CHECK_DIR = "map_check"
OUT_SIZE = 4096

JOBS = [
    ("images/1.png", "Erangel_Main_High_Res.png", "vehicle", "1.jpg", "에란겔"),
    ("images/1.2.png", "Erangel_Main_High_Res.png", "secret", "1.2.jpg", "에란겔"),
    ("images/2.png", "Taego_Main_High_Res.png", "vehicle", "2.jpg", "태이고"),
    ("images/2.2.png", "Taego_Main_High_Res.png", "secret", "2.2.png", "태이고"),
    ("images/3.png", "Rondo_Main_High_Res.png", "vehicle", "3.jpg", "론도"),
    ("images/3.2.png", "Rondo_Main_High_Res.png", "secret", "3.2.jpg", "론도"),
    ("images/4.png", "Miramar_Main_High_Res.png", "vehicle", "4.jpg", "미라마"),
    ("images/4.2.png", "Miramar_Main_High_Res.png", "secret", "4.2.jpg", "미라마"),
]

COLORS = {
    "magenta": (255, 0, 255),
    "yellow": (255, 230, 0),
    "red": (255, 40, 40),
}


def load_font(size):
    for path in (
        "C:/Windows/Fonts/malgunbd.ttf",
        "C:/Windows/Fonts/malgun.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def color_mask(arr, kind):
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    if kind == "magenta":
        return (r > 170) & (b > 170) & (g < 100)
    if kind == "yellow":
        return (r > 200) & (g > 170) & (b < 90)
    return (r > 160) & (r - g > 60) & (r - b > 60)


def components(mask):
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    found = []
    for y0, x0 in zip(*np.nonzero(mask)):
        if seen[y0, x0]:
            continue
        q = deque([(y0, x0)])
        seen[y0, x0] = True
        ys, xs = [], []
        while q:
            y, x = q.popleft()
            ys.append(y)
            xs.append(x)
            for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    q.append((ny, nx))
        cw = max(xs) - min(xs) + 1
        ch = max(ys) - min(ys) + 1
        found.append({
            "px": (min(xs) + max(xs)) / 2,
            "py": (min(ys) + max(ys)) / 2,
            "size": max(cw, ch),
            "w": cw,
            "h": ch,
            "box": (min(xs), min(ys), max(xs) + 1, max(ys) + 1),
        })
    return found


def find_markers(img, kind):
    arr = np.asarray(img.convert("RGB")).astype(int)
    kinds = ["magenta", "yellow"] if kind == "vehicle" else ["red"]
    raw = {}
    for k in kinds:
        base_mask = color_mask(arr, k)
        grow = 7 if k == "red" else 5
        mask = Image.fromarray((base_mask * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(grow))
        comps = components(np.asarray(mask) > 0)
        if k == "red":
            rings = []
            for c in comps:
                x0, y0, x1, y1 = c["box"]
                ratio = c["w"] / c["h"]
                if not 0.7 <= ratio <= 1.4:
                    continue
                inner = base_mask[y0 + c["h"] // 3:y1 - c["h"] // 3, x0 + c["w"] // 3:x1 - c["w"] // 3]
                if inner.size and inner.mean() > 0.35:
                    continue
                rings.append(c)
            comps = rings
        raw[k] = comps

    base = raw[kinds[0]]
    sizes = [c["size"] for c in base if c["size"] >= 8]
    ref = float(np.median(sizes)) if sizes else 20.0

    markers = []
    for k, comps in raw.items():
        for c in comps:
            if 0.5 * ref <= c["size"] <= 1.6 * ref:
                markers.append({"color": k, "px": c["px"], "py": c["py"], "size": c["size"]})

    merged = []
    for m in markers:
        for g in merged:
            if g["color"] == m["color"] and (g["px"] - m["px"]) ** 2 + (g["py"] - m["py"]) ** 2 < (0.6 * ref) ** 2:
                break
        else:
            merged.append(m)
    return merged, ref


def align(old_img, new_small):
    a = cv2.cvtColor(np.asarray(old_img.convert("RGB")), cv2.COLOR_RGB2GRAY)
    b = cv2.cvtColor(np.asarray(new_small.convert("RGB")), cv2.COLOR_RGB2GRAY)
    orb = cv2.ORB_create(8000)
    ka, da = orb.detectAndCompute(a, None)
    kb, db = orb.detectAndCompute(b, None)
    if da is None or db is None:
        return None, 0
    matches = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(da, db, k=2)
    good = [m for m, n in (p for p in matches if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(good) < 20:
        return None, len(good)
    src = np.float32([ka[m.queryIdx].pt for m in good])
    dst = np.float32([kb[m.trainIdx].pt for m in good])
    M, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC, ransacReprojThreshold=4)
    n_in = int(inliers.sum()) if inliers is not None else 0
    return (M if n_in >= 30 else None), n_in


def draw_car(draw, cx, cy, s, color):
    w, h = s * 0.62, s * 0.26
    draw.rounded_rectangle((cx - w / 2, cy - h / 2 + s * 0.06, cx + w / 2, cy + h / 2 + s * 0.06), radius=s * 0.06, fill=color)
    draw.polygon([
        (cx - w * 0.30, cy - h / 2 + s * 0.06), (cx - w * 0.18, cy - h * 1.15 + s * 0.06),
        (cx + w * 0.18, cy - h * 1.15 + s * 0.06), (cx + w * 0.30, cy - h / 2 + s * 0.06),
    ], fill=color)
    r = s * 0.075
    for dx in (-w * 0.28, w * 0.28):
        draw.ellipse((cx + dx - r, cy + h / 2 + s * 0.06 - r, cx + dx + r, cy + h / 2 + s * 0.06 + r), fill=(20, 20, 20))


def draw_vehicle_icon(draw, cx, cy, s, color):
    half = s / 2
    draw.rounded_rectangle((cx - half, cy - half * 0.8, cx + half, cy + half * 0.8), radius=s * 0.12,
                           fill=(20, 20, 20, 200), outline=color + (255,), width=max(3, int(s * 0.1)))
    draw_car(draw, cx, cy, s, color + (255,))


def draw_secret_icon(draw, cx, cy, s, color):
    r = s / 2
    width = max(4, int(s * 0.16))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(0, 0, 0, 160), width=width + 4)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color + (255,), width=width)


def draw_legend(draw, W, H, items, s):
    font = load_font(int(s * 0.9))
    pad = s * 0.6
    row = s * 1.4
    box_w = s * 1.6 + max(draw.textlength(t, font=font) for _, t in items) + pad * 2
    box_h = row * len(items) + pad * 1.4
    x0, y0 = W - box_w - s, H - box_h - s
    draw.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=s * 0.4, fill=(10, 12, 8, 210),
                           outline=(242, 169, 0, 255), width=max(2, int(s * 0.08)))
    for i, (kind, text) in enumerate(items):
        cy = y0 + pad + row * i + row / 2 - s * 0.2
        cx = x0 + pad + s * 0.5
        if kind == "red":
            draw_secret_icon(draw, cx, cy, s * 0.9, COLORS[kind])
        else:
            draw_vehicle_icon(draw, cx, cy, s, COLORS[kind])
        draw.text((cx + s * 0.9, cy), text, font=font, fill=(255, 255, 255, 255), anchor="lm")


def main():
    os.makedirs(CHECK_DIR, exist_ok=True)
    cache = {}
    for old_path, official_name, kind, out_name, map_name in JOBS:
        official_path = os.path.join(OFFICIAL_DIR, official_name)
        if not os.path.exists(old_path) or not os.path.exists(official_path):
            print(f"[건너뜀] {old_path} 또는 {official_path} 파일이 없어요.")
            continue

        if official_name not in cache:
            big = Image.open(official_path).convert("RGB")
            cache[official_name] = big.resize((OUT_SIZE, OUT_SIZE), Image.LANCZOS)
        new = cache[official_name].copy()

        old = Image.open(old_path).convert("RGB")
        markers, ref = find_markers(old, kind)

        small_size = 1600
        new_small = new.resize((small_size, small_size), Image.LANCZOS)
        M, n_in = align(old, new_small)
        k = OUT_SIZE / small_size
        if M is not None:
            how = f"지형 맞추기 성공 (일치점 {n_in}개)"
            scale = float(np.sqrt(M[0, 0] ** 2 + M[1, 0] ** 2)) * k
            def to_new(px, py):
                x, y = M @ np.array([px, py, 1.0])
                return x * k, y * k
        else:
            how = f"지형 맞추기 실패 (일치점 {n_in}개) → 지도 전체 비율로 옮김"
            sx, sy = OUT_SIZE / old.width, OUT_SIZE / old.height
            scale = (sx + sy) / 2
            def to_new(px, py):
                return px * sx, py * sy

        overlay = Image.new("RGBA", new.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        icon = max(36, ref * scale * 0.9)
        for m in markers:
            x, y = to_new(m["px"], m["py"])
            if kind == "vehicle":
                draw_vehicle_icon(d, x, y, icon, COLORS[m["color"]])
            else:
                draw_secret_icon(d, x, y, icon * 0.9, COLORS["red"])

        if kind == "vehicle":
            yellow_label = "황금 미라도" if map_name == "미라마" else "차고"
            legend = [("magenta", "고정차"), ("yellow", yellow_label)]
        else:
            legend = [("red", "비밀의 방")]
        draw_legend(d, OUT_SIZE, OUT_SIZE, legend, icon * 1.3)

        result = Image.alpha_composite(new.convert("RGBA"), overlay).convert("RGB")
        out_path = os.path.join(OUT_DIR, out_name)
        result.save(out_path, "JPEG", quality=88, optimize=True)

        side = Image.new("RGB", (1600, 800), (20, 20, 20))
        side.paste(old.resize((800, 800)), (0, 0))
        side.paste(result.resize((800, 800)), (800, 0))
        side.save(os.path.join(CHECK_DIR, f"check_{out_name}"), "JPEG", quality=85)

        n_mag = sum(1 for m in markers if m["color"] == "magenta")
        n_yel = sum(1 for m in markers if m["color"] == "yellow")
        n_red = sum(1 for m in markers if m["color"] == "red")
        counts = f"고정차 {n_mag} · 차고 {n_yel}" if kind == "vehicle" else f"비밀의 방 {n_red}"
        size_mb = os.path.getsize(out_path) / 1024 / 1024
        print(f"[완료] {map_name} {kind}: {counts} | {how} | {out_path} ({size_mb:.1f}MB)")

    print(f"\n비교 이미지는 {CHECK_DIR} 폴더에서 확인하세요. (왼쪽: 예전 지도, 오른쪽: 새 지도)")


if __name__ == "__main__":
    main()