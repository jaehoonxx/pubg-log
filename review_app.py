import pandas as pd
import streamlit as st
from PIL import Image, ImageDraw

REVIEW = "label/review_sample.csv"
MAP_SIZE = 816000
RADIUS_M = 50
TILE = 420
MAP_IMAGES = {"에란겔": "images/1.png", "태이고": "images/2.png", "론도": "images/3.png", "미라마": "images/4.png"}

st.set_page_config(page_title="라벨 검수", page_icon="🔍", layout="centered")


def load():
    for enc in ("utf-8-sig", "cp949"):
        try:
            df = pd.read_csv(REVIEW, encoding=enc, dtype={"manual_label": str})
            df["manual_label"] = df["manual_label"].fillna("").str.replace(".0", "", regex=False).str.strip()
            return df
        except UnicodeDecodeError:
            continue
    st.error("검수 파일을 읽을 수 없습니다.")
    st.stop()


@st.cache_data
def map_image(path):
    return Image.open(path).convert("RGB")


def make_tile(row):
    img = map_image(MAP_IMAGES[row["map_name"]])
    w, h = img.size
    cx, cy = row["x"] / MAP_SIZE * w, row["y"] / MAP_SIZE * h
    half = 250 * 100 / MAP_SIZE * w
    tile = img.crop((int(cx - half), int(cy - half), int(cx + half), int(cy + half))).resize((TILE, TILE))
    d = ImageDraw.Draw(tile)
    c = TILE / 2
    rr = RADIUS_M * 100 / MAP_SIZE * w * (TILE / (2 * half))
    d.ellipse((c - rr, c - rr, c + rr, c + rr), outline=(255, 0, 0), width=3)
    d.ellipse((c - 9, c - 9, c + 9, c + 9), fill=(0, 229, 255), outline=(0, 0, 0), width=2)
    return tile


def save_label(i, value):
    df = st.session_state.df
    df.loc[i, "manual_label"] = value
    df.to_csv(REVIEW, index=False, encoding="utf-8-sig")
    undone = df.index[df["manual_label"] == ""]
    later = [j for j in undone if j > i]
    st.session_state.pos = later[0] if later else (undone[0] if len(undone) else i)


if "df" not in st.session_state:
    st.session_state.df = load()
    undone = st.session_state.df.index[st.session_state.df["manual_label"] == ""]
    st.session_state.pos = undone[0] if len(undone) else 0

df = st.session_state.df
pos = st.session_state.pos
row = df.loc[pos]
done = (df["manual_label"] != "").sum()

st.title("🔍 라벨 수작업 검수")
st.progress(done / len(df), text=f"검수 완료 {done} / {len(df)}건")

st.markdown(
    f"**#{row['review_id']}** · {row['map_name']} · 경기 시작 후 {row['elapsed_time'] / 60:.1f}분 · "
    f"가장 가까운 아이콘까지 {row['nearest_dist_m']:.0f}m · 자동 라벨 **{row['auto_label']}**"
)
st.image(make_tile(row), use_container_width=True)
st.caption("하늘색 점 = 실제 탑승 위치 · 빨간 원 = 50m 범위")

current = row["manual_label"]
if current:
    st.info(f"이 기록은 이미 **{current}**(으)로 입력했어요. 다시 누르면 바뀝니다.")

c1, c2 = st.columns(2)
if c1.button("✅ 1 · 아이콘에 닿음", use_container_width=True, type="primary"):
    save_label(pos, "1")
    st.rerun()
if c2.button("❌ 0 · 아이콘 바깥", use_container_width=True):
    save_label(pos, "0")
    st.rerun()

c3, c4 = st.columns(2)
if c3.button("⬅ 이전", use_container_width=True, disabled=pos == df.index[0]):
    st.session_state.pos = df.index[df.index.get_loc(pos) - 1]
    st.rerun()
if c4.button("다음 ➡", use_container_width=True, disabled=pos == df.index[-1]):
    st.session_state.pos = df.index[df.index.get_loc(pos) + 1]
    st.rerun()

if done == len(df):
    st.success("🎉 100건 검수 완료! 터미널에서 python build_dataset.py를 실행하세요.")
elif done >= 50:
    st.success(f"{done}건 완료! 여기서 멈추고 python build_dataset.py를 실행해도 됩니다.")