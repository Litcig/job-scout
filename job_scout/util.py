"""금액·날짜·글자 정리 도우미."""
from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

USER_AGENT = "job-scout/0.1 (+notice collector)"


def http_get_json(url: str, params: dict, timeout: int = 30) -> dict | list:
    query = urllib.parse.urlencode(params, safe=":[]")
    req = urllib.request.Request(f"{url}?{query}", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        # data.go.kr는 키 오류를 HTTP 4xx와 함께 JSON 본문으로 알려줍니다.
        body = e.read().decode("utf-8", errors="replace")
        try:
            check_data_go_kr_error(json.loads(body))
        except json.JSONDecodeError:
            pass
        raise RuntimeError(f"HTTP {e.code}: {clean_text(body, 150)}") from e
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        # data.go.kr는 키 오류 등을 XML로 돌려줄 때가 있습니다.
        raise RuntimeError(f"JSON이 아닌 응답: {body[:200]}") from e


BROWSER_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def http_text(url: str, params: dict | None = None, data: dict | None = None, timeout: int = 30) -> str:
    """웹 페이지를 글자로 받습니다. data를 주면 POST로 보냅니다."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


class WebSession:
    """쿠키를 유지하며 요청하는 간단한 브라우저 흉내. (나라장터처럼 첫 화면 쿠키가 필요한 사이트용)"""

    def __init__(self, headers: dict | None = None):
        import http.cookiejar
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.headers = {"User-Agent": BROWSER_UA, **(headers or {})}

    retries = 3
    wait = 3.0

    def _open(self, req, timeout: int) -> bytes:
        """연결이 끊기는 등 일시적인 오류면 잠시 뒤 다시 시도합니다."""
        import time
        for attempt in range(1, self.retries + 1):
            try:
                with self.opener.open(req, timeout=timeout) as resp:
                    return resp.read()
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
                if attempt == self.retries:
                    raise
                time.sleep(self.wait * attempt)

    def get(self, url: str, timeout: int = 60) -> str:
        req = urllib.request.Request(url, headers=self.headers)
        return self._open(req, timeout).decode("utf-8", errors="replace")

    def post_json(self, url: str, payload: dict, headers: dict | None = None, timeout: int = 60):
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={
            **self.headers, "Content-Type": "application/json;charset=UTF-8", "Accept": "application/json",
            **(headers or {})})
        return json.loads(self._open(req, timeout).decode("utf-8", errors="replace"))


def check_data_go_kr_error(data) -> None:
    """공공데이터포털 공통 오류 응답이면 알아보기 쉬운 메시지로 예외를 냅니다."""
    if isinstance(data, dict) and "OpenAPI_ServiceResponse" in data:
        h = data["OpenAPI_ServiceResponse"].get("cmmMsgHeader", {})
        raise RuntimeError(f"API 오류: {h.get('returnAuthMsg') or h.get('errMsg')}")


def clean_text(s: str | None, limit: int | None = None) -> str:
    if not s:
        return ""
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s)))
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


_UNITS = [("조", 10**12), ("억", 10**8), ("천만", 10**7), ("백만", 10**6), ("만", 10**4)]


def parse_krw(value) -> int | None:
    """'50,000,000', '5천만원', '1억 2천만원', 120000000 같은 값을 원 단위 정수로 바꿉니다."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    s = str(value).replace(",", "").replace(" ", "")
    if not s:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", s):
        n = int(float(s))
        return n if n > 0 else None
    total, matched = 0, False
    for unit, mul in _UNITS:
        m = re.search(r"(\d+(?:\.\d+)?)" + unit, s)
        if m:
            total += int(float(m.group(1)) * mul)
            s = s.replace(m.group(0), "", 1)
            matched = True
    return total if matched and total > 0 else None


def format_krw(n: int | None) -> str:
    if not n:
        return ""
    eok, rest = divmod(n, 10**8)
    man = rest // 10**4
    parts = []
    if eok:
        parts.append(f"{eok:,}억")
    if man:
        parts.append(f"{man:,}만")
    return (" ".join(parts) or f"{n:,}") + "원"


_DATE_PATTERNS = [
    ("%Y-%m-%d %H:%M:%S", 19), ("%Y-%m-%d %H:%M", 16), ("%Y%m%d%H%M", 12),
    ("%Y/%m/%d %H:%M", 16), ("%Y-%m-%d", 10), ("%Y.%m.%d", 10), ("%Y/%m/%d", 10), ("%Y%m%d", 8),
]


def parse_date(value) -> datetime | None:
    """여러 형식의 날짜를 datetime으로 바꿉니다. 시간이 없으면 그날 23:59로 봅니다."""
    if not value:
        return None
    s = str(value).strip()
    for fmt, length in _DATE_PATTERNS:
        try:
            dt = datetime.strptime(s[:length], fmt)
        except ValueError:
            continue
        if "%H" not in fmt:
            dt = dt.replace(hour=23, minute=59)
        return dt
    return None


def last_date_in(text: str) -> datetime | None:
    """'20260101 ~ 20260131', '2026. 12. 07 ~ 2026. 12. 30', '... ~ 2026-12-24 15:00' 같은 기간 글에서
    마지막 날짜(시각이 있으면 시각까지)를 찾습니다."""
    if not text:
        return None
    found = re.findall(
        r"(\d{4})\s*[-./]?\s*(\d{1,2})\s*[-./]?\s*(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", text)
    if not found:
        return None
    y, m, d, hh, mm = found[-1]
    try:
        if hh:
            return datetime(int(y), int(m), int(d), int(hh), int(mm))
        return datetime(int(y), int(m), int(d), 23, 59)
    except ValueError:
        return None


def parse_posted(value) -> tuple[datetime | None, bool]:
    """등록일 글을 (일시, 시각 포함 여부)로 바꿉니다. 날짜만 있으면 그날 00:00."""
    if not value:
        return None, False
    m = re.search(r"(\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", str(value))
    if not m:
        return None, False
    y, mo, d, hh, mm = m.groups()
    try:
        if hh:
            return datetime(int(y), int(mo), int(d), int(hh), int(mm)), True
        return datetime(int(y), int(mo), int(d)), False
    except ValueError:
        return None, False
