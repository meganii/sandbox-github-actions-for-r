import re
import io
import requests
import pandas as pd
import cairosvg
from pathlib import Path
from urllib.parse import quote
from PIL import Image

PROJECT = "villagepump"
BASE_URL = "https://scrapbox.io"
ICONS_DIR = Path("./icons")
TIMEOUT = 15

USER_AGENT = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'
    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.114 Safari/537.36'
)

def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({'User-Agent': USER_AGENT})
    return session

def get_sb_text(session: requests.Session, title: str) -> str:
    encoded_title = quote(title, safe="")
    url = f"{BASE_URL}/api/pages/{PROJECT}/{encoded_title}/text"
    res = session.get(url, timeout=TIMEOUT)
    res.raise_for_status()
    return res.text

def get_all_sb_text(session: requests.Session) -> str:
    page_title = "アクティブユーザーの移り変わり。"
    texts = [get_sb_text(session, page_title)]

    encoded_title = quote(page_title, safe="")
    url = f"{BASE_URL}/api/pages/v2/{PROJECT}/{encoded_title}/links1hop"
    res = session.get(url, params={"perPage" : 1000},timeout=TIMEOUT)
    res.raise_for_status()
    data = res.json()

    for link in data.get('links1hop', []):
        title = link.get('title', '')
        if title.startswith("アクティブユーザーの移り変わり"):
            texts.append(get_sb_text(session, title))

    return "\n".join(texts)

def get_users_from_sb_text(text: str) -> list[str]:
    return re.findall(r'\[([^\]]*?)\.icon\]', text)

def get_timeline_df(text: str) -> pd.DataFrame:
    rows = []
    for m in re.finditer(r'^\[?(\d{4}/\d{2})\]?(.*)$', text, re.MULTILINE):
        body = m.group(2).strip()
        if not body:
            continue

        year, month = map(int, m.group(1).split('/'))
        date_str = f"{year:04d}-{month:02d}-01"

        for username in get_users_from_sb_text(body):
            rows.append({"Name": username, "Date": date_str})

    df = pd.DataFrame(rows, columns=['Name', 'Date'])
    # 同じユーザーが同月に複数回記載されていても1行にまとめる
    return df.drop_duplicates(subset=['Name', 'Date']).reset_index(drop=True)

def sanitize_filename(name: str) -> str:
    # パス区切りやOS禁則文字を置換
    return re.sub(r'[\\/:*?"<>|]', "_", name)

def save_image_from_response(res: requests.Response, dst_path: Path) -> None:
    content_type = res.headers.get("content-type", "").split(";")[0].strip().lower()

    if content_type == "image/svg+xml":
        cairosvg.svg2png(bytestring=res.content, write_to=str(dst_path))
    elif content_type in ("image/jpeg", "image/gif", "image/webp"):
        with Image.open(io.BytesIO(res.content)) as im:
            im = im.convert('RGBA').resize((96,96))
            im.save(dst_path, format='PNG')
    else:
        dst_path.write_bytes(res.content)


def download_icon(session: requests.Session, icon: str, dst_path: Path) -> None:
    url = f"{BASE_URL}/api/pages/{PROJECT}/{quote(icon, safe='')}/icon"
    try:
        res = session.get(url, timeout=TIMEOUT)
        content_type = res.headers.get("content-type", "").split(";")[0].strip().lower()
        if res.status_code == 200 and content_type.startswith("image/"):
            save_image_from_response(res, dst_path)
            return
        print(
            f"Icon unavailable for {icon} "
            f"(HTTP {res.status_code}, {content_type}), using fallback."
        )
    except requests.RequestException as e:
        print(f"Failed to fetch icon for {icon} ({e}), using fallback.")

    # フォールバック：who アイコン（ここでの失敗は呼び出し元へ伝える）
    fallback_url = f"{BASE_URL}/api/pages/{PROJECT}/who/icon"
    res = session.get(fallback_url, timeout=TIMEOUT)
    res.raise_for_status()
    save_image_from_response(res, dst_path)

def prepare_images(session: requests.Session, icons: list[str]) -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)

    for icon in icons:
        dst_path = ICONS_DIR / f"{sanitize_filename(icon)}.png"
        try:
            print(f"Downloading: {icon}")
            download_icon(session, icon, dst_path)
        except Exception as e:
            print(f"Error downloading icon for {icon}: {e}")

def main() -> None:
    with create_session() as session:
        # Create data for Ganttchart
        sbText = get_all_sb_text(session)
        df = get_timeline_df(sbText)
        df.to_csv("./data.csv", index=False)

        # Prepare icon png
        prepare_images(session, df["Name"].unique().tolist())


if __name__ == "__main__":
    main()
