"""
Client gọi Confluence REST API (Server/Data Center, Personal Access Token).

Giống jira_client.py: đây là nơi DUY NHẤT được đọc CONFLUENCE_TOKEN và gọi
thẳng lên Confluence. Các script khác (fill_template.py, create_draft.py)
chỉ được gọi qua các hàm ở đây.
"""

import re
import sys
from urllib.parse import urlparse, parse_qs, unquote

import requests
from bs4 import BeautifulSoup


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }


def resolve_page_id_from_url(base_url: str, token: str, page_url: str) -> str:
    """Suy ra page ID từ URL Confluence, hỗ trợ 2 dạng URL phổ biến:

    - .../pages/viewpage.action?pageId=123456
    - .../display/SPACEKEY/Page+Title

    Dạng thứ hai không chứa page ID trực tiếp nên phải tra cứu qua API bằng
    spaceKey + title.
    """
    parsed = urlparse(page_url)

    qs = parse_qs(parsed.query)
    if "pageId" in qs:
        return qs["pageId"][0]

    # Một số link Confluence dùng dạng query parameters thay vì /display/...
    # (vd. /pages/viewpage.action?spaceKey=GP&title=Page+Title).
    if qs.get("spaceKey") and qs.get("title"):
        return _find_page_id_by_title(
            base_url,
            token,
            qs["spaceKey"][0],
            qs["title"][0],
        )

    match = re.search(r"/display/([^/]+)/([^/?#]+)", parsed.path)
    if match:
        space_key = unquote(match.group(1))
        title = unquote(match.group(2)).replace("+", " ")
        return _find_page_id_by_title(base_url, token, space_key, title)

    raise ValueError(
        f"Không parse được page ID/space+title từ URL: {page_url}. "
        "Hỗ trợ dạng /pages/viewpage.action?pageId=... hoặc /display/SPACE/Title."
    )


def _find_page_id_by_title(base_url: str, token: str, space_key: str, title: str) -> str:
    url = f"{base_url.rstrip('/')}/rest/api/content"
    resp = requests.get(
        url,
        headers=_headers(token),
        params={"spaceKey": space_key, "title": title, "limit": 1},
        timeout=20,
    )
    resp.raise_for_status()
    results = resp.json().get("results", [])
    if not results:
        raise ValueError(f"Không tìm thấy page '{title}' trong space '{space_key}'.")
    return results[0]["id"]


def get_page_storage(base_url: str, token: str, page_id: str, status: str = None) -> dict:
    """Lấy nội dung storage-format (XHTML kèm macro Confluence) của một page.

    Dùng cho: (a) tải bản gốc template để làm khung dựng test plan, (b) nếu
    cần đọc nội dung epic doc ở định dạng gần với bản gốc nhất, (c) đọc lại
    page draft đã tạo trước đó để sửa 1 phần nội dung.

    Mặc định REST API content endpoint chỉ trả về bản published/current —
    page ở trạng thái draft sẽ 404 nếu không truyền `status="draft"`.

    LƯU Ý: dùng đúng `status="draft"` khi đọc lại 1 draft, ĐỪNG dùng
    `status="any"` — trên instance này, "any" từng trả về nội dung cũ/stale
    (có vẻ đọc từ 1 index/cache khác, không phản ánh đúng bản mới nhất ngay
    sau khi update), trong khi "draft" luôn đọc đúng bản hiện tại.
    """
    url = f"{base_url.rstrip('/')}/rest/api/content/{page_id}"
    params = {"expand": "body.storage,version,space"}
    if status:
        params["status"] = status
    resp = requests.get(
        url,
        headers=_headers(token),
        params=params,
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()
    return {
        "id": data["id"],
        "title": data["title"],
        "space_key": data["space"]["key"],
        "version": data["version"]["number"],
        "storage_value": data["body"]["storage"]["value"],
    }


def get_page_plaintext(base_url: str, token: str, page_id: str) -> str:
    """Lấy nội dung dạng text thuần của một page — dùng để đọc nội dung epic
    doc (do PO/dev viết) làm ngữ cảnh, không cần giữ format."""
    storage = get_page_storage(base_url, token, page_id)
    soup = BeautifulSoup(storage["storage_value"], "html.parser")
    return soup.get_text("\n", strip=True)


def update_page_content(
    base_url: str,
    token: str,
    page_id: str,
    title: str,
    storage_xhtml: str,
    version: int,
    status: str = None,
) -> dict:
    """Cập nhật nội dung 1 page đã tồn tại (vd. sửa lại 1 mục sau khi đã tạo
    draft). `version` phải là version hiện tại của page (lấy từ
    get_page_storage).

    LƯU Ý: với page ở trạng thái draft, instance Confluence này KHÔNG hỗ trợ
    tăng version (PUT với version+1 trả về 409 "Draft versioning is not
    supported") — phải gửi lại đúng version hiện tại. Với page published
    bình thường, hành vi chuẩn của Confluence là cần version+1; nếu về sau
    cần update page published qua hàm này, cân nhắc thử version+1 trước rồi
    fallback về version giữ nguyên nếu gặp lỗi tương tự.

    Truyền `status` (vd "draft") để giữ nguyên trạng thái page hiện tại —
    nếu bỏ trống, Confluence có thể mặc định coi đây là publish.
    """
    url = f"{base_url.rstrip('/')}/rest/api/content/{page_id}"
    payload = {
        "type": "page",
        "title": title,
        "body": {
            "storage": {
                "value": storage_xhtml,
                "representation": "storage",
            }
        },
        "version": {"number": version},
    }
    if status:
        payload["status"] = status

    resp = requests.put(url, headers=_headers(token), json=payload, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    page_id = data["id"]
    link = f"{base_url.rstrip('/')}/pages/viewpage.action?pageId={page_id}"
    return {"id": page_id, "title": data["title"], "status": data.get("status"), "url": link}


def create_draft_page(
    base_url: str,
    token: str,
    space_key: str,
    title: str,
    storage_xhtml: str,
) -> dict:
    """Tạo page mới ở trạng thái DRAFT trong personal space.

    Quan trọng: KHÔNG publish. `status: "draft"` khiến page chỉ hiển thị cho
    tác giả cho tới khi họ tự bấm Publish trên Confluence — đây chính là
    bước "approve" mà người dùng skill này yêu cầu, không phải Claude tự hỏi
    xác nhận trong chat.

    Một số bản Confluence Server/Data Center cũ có thể không chấp nhận
    status=draft qua REST API (tùy version). Nếu gặp lỗi 400 nhắc tới
    "status", hàm sẽ thử lại KHÔNG kèm field status, đồng thời cảnh báo rõ
    ràng — vì lúc đó page sẽ được tạo ở trạng thái published bình thường
    (dù vẫn nằm trong personal space, người khác vẫn có thể xem nếu có
    quyền), khác với ý định ban đầu.
    """
    url = f"{base_url.rstrip('/')}/rest/api/content"
    payload = {
        "type": "page",
        "title": title,
        "space": {"key": space_key},
        "status": "draft",
        "body": {
            "storage": {
                "value": storage_xhtml,
                "representation": "storage",
            }
        },
    }
    resp = requests.post(url, headers=_headers(token), json=payload, timeout=30)

    if resp.status_code == 400 and "status" in resp.text.lower():
        print(
            "[confluence_client] Instance này có vẻ không hỗ trợ status=draft "
            "qua REST API. Đang tạo lại KHÔNG có field status — page sẽ ở "
            "trạng thái published, hãy tự kiểm tra quyền xem của personal "
            "space trước khi coi đây là bản riêng tư.",
            file=sys.stderr,
        )
        payload.pop("status")
        resp = requests.post(url, headers=_headers(token), json=payload, timeout=30)

    resp.raise_for_status()
    data = resp.json()
    page_id = data["id"]
    link = f"{base_url.rstrip('/')}/pages/viewpage.action?pageId={page_id}"
    return {"id": page_id, "title": data["title"], "status": data.get("status"), "url": link}


if __name__ == "__main__":
    import argparse
    from env_config import load_config

    parser = argparse.ArgumentParser(description="Confluence helper CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_resolve = sub.add_parser("resolve", help="In ra page ID từ URL")
    p_resolve.add_argument("url")

    p_text = sub.add_parser("text", help="In nội dung text thuần của một page")
    p_text.add_argument("page_id")

    args = parser.parse_args()
    cfg = load_config()

    if args.command == "resolve":
        print(resolve_page_id_from_url(cfg["CONFLUENCE_BASE_URL"], cfg["CONFLUENCE_TOKEN"], args.url))
    elif args.command == "text":
        print(get_page_plaintext(cfg["CONFLUENCE_BASE_URL"], cfg["CONFLUENCE_TOKEN"], args.page_id))
