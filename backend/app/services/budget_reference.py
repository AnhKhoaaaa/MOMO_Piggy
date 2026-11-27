"""Public price queries and inline web citations for optional planning estimates."""

import asyncio
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx

from app.schemas.planner import AnswerSource, BudgetQuote, BudgetRange

JAPAN_TOUR_TABLE = "https://hoangviettravel.vn/tour-du-lich-nhat-ban/"
TRAVEL = ("travel.com.vn", "saigontourist.net", "hoangviettravel.vn")
LAPTOP = ("apple.com", "fptshop.com.vn", "thegioididong.com", "phongvu.vn")
TUITION = ("ueh.edu.vn", "hust.edu.vn", "neu.edu.vn", "rmit.edu.vn")


# Web search receives public product terms, never the chat transcript or wallet history.
def budget_query(title: str, user_message: str) -> tuple[str, tuple[str, ...]] | None:
    title = title.casefold()
    if re.search(r"du lịch|đi chơi|chuyến đi|đi nhật|đi đà lạt|đi hàn", title):
        places = ("nhật", "đà lạt", "hàn quốc", "thái lan", "phú quốc", "đà nẵng", "singapore")
        place = next((p for p in places if p in title and p in user_message.casefold()), None)
        if not place:
            return None
        # Use a trip length supplied by the user. The time left to save can differ.
        duration = re.search(re.escape(place) + r"(?: bản| quốc)?[\s,]+(?:trong\s+|kéo dài\s+)?"
                             r"(\d{1,2}|một|hai)\s*(ngày|tuần)\b", user_message.casefold())
        if not duration or "tự túc" in user_message.casefold():
            return None
        days = int({"một": "1", "hai": "2"}.get(duration[1], duration[1]))
        if duration[2] == "tuần":
            days *= 7
        if not days:
            return None
        if place == "nhật":
            return ("Bảng giá tour Nhật Bản theo số ngày và thời điểm của Hoàng Việt Travel tại "
                    f"{JAPAN_TOUR_TABLE}. Chọn đúng dòng cho {days} ngày, "
                    "trích mức thấp nhất và cao nhất của cùng dòng. Đơn vị VND cho một khách, nêu mùa và năm giá.",
                    ("hoangviettravel.vn",))
        return (f"Giá tour trọn gói đi {place}, {days} ngày, một khách người lớn từ Việt Nam. "
                "Nêu điểm khởi hành, thời lượng và kỳ giá của từng ví dụ.", TRAVEL)
    if re.search(r"laptop|macbook|máy tính xách tay", title):
        # Keep any explicit public model/configuration from the goal title.
        query = re.findall(r"macbook|air|pro|m[1-9]|asus|vivobook|dell|lenovo|thinkpad|hp|acer|"
                           r"gaming|văn phòng|sinh viên|\d{1,4}\s*(?:gb|tb|inch)", title)
        return ("Giá mua trọn một laptop mới tại Việt Nam " + " ".join(query)
                + ". Hai cấu hình phù hợp, nêu hãng và cấu hình từng máy, không dùng giá trả góp.", LAPTOP)
    if re.search(r"thạc sĩ|cao học|mba", title):
        if re.search(r"du học|nước ngoài|tại (?:anh|mỹ|pháp|đức|úc|nhật|hàn)", title):
            return None
        school = next((d for d in TUITION if re.search(r"\b"+d.split(".")[0]+r"\b", title)), None)
        return ("Hai ví dụ học phí TOÀN KHÓA thạc sĩ tại Việt Nam bằng VND"
                + (" chương trình MBA" if "mba" in title else "")
                + ". Nêu tên chương trình, trường và khóa tuyển sinh. Loại học phí từng kỳ/tín chỉ.",
                (school,) if school else TUITION)
    return None


def _completed_search(body: dict) -> bool:
    return body.get("status") == "completed" and any(
        item.get("type") == "web_search_call" and item.get("status") == "completed"
        for item in body.get("output", [])
    )


def cited_range(body: dict, domains: tuple[str, ...], checked_on: date) -> BudgetRange | None:
    if not _completed_search(body):
        return None
    items = body.get("output", [])
    quotes = []
    for item in items:
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") != "output_text":
                continue
            text = part["text"]
            for line in re.finditer(r"[^\r\n]+", text):
                # Associate the published price with the provider citation ON THAT LINE.
                citation = next((a for a in part.get("annotations", [])
                                 if a.get("type") == "url_citation"
                                 and line.start() <= a["start_index"] < a["end_index"] <= line.end()), None)
                if not citation:
                    continue
                url = urlsplit(citation["url"])
                host = url.hostname or ""
                if (url.scheme != "https" or url.username or url.password or url.port not in (None, 443)
                        or not any(host == d or host.endswith("." + d) for d in domains)):
                    continue
                prefix = text[line.start():citation["start_index"]].strip().rstrip(" |([")
                match = re.fullmatch(r"(?:[-*]\s*)?(\d+|\d{1,3}(?:[., ]\d{3})+)\s*(?:VND|VNĐ|đ|₫)?"
                                     r"\s*\|\s*([^|\n]{3,400})", prefix, re.IGNORECASE)
                if match:
                    amount = int(re.sub(r"\D", "", match[1]))
                    if 0 < amount <= 10**12 and citation.get("title"):
                        quotes.append(BudgetQuote(amount_vnd=amount, description=match[2].strip(),
                                                  source=AnswerSource(title=citation["title"], location=citation["url"],
                                                                      checked_on=checked_on)))
    if len(quotes) != 2 or quotes[0].amount_vnd == quotes[1].amount_vnd:
        return None
    low, high = sorted(quotes, key=lambda quote: quote.amount_vnd)
    return BudgetRange(low=low, high=high)


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = False

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


async def _source_html(client: httpx.AsyncClient, url: str) -> str:
    async with client.stream("GET", url, timeout=5, follow_redirects=False) as response:
        response.raise_for_status()
        if "html" not in response.headers.get("content-type", ""):
            return ""
        chunks = bytearray()
        async for chunk in response.aiter_bytes():
            if len(chunks) + len(chunk) > 3_000_000:
                return ""
            chunks.extend(chunk)
        return chunks.decode(response.encoding or "utf-8", errors="replace")


class _TourTable(HTMLParser):
    """Read the first table under the supplier's dated seasonal price heading."""
    def __init__(self):
        super().__init__()
        self.tag = None
        self.buffer = []
        self.year = None
        self.seasonal = False
        self.reading = False
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3") or (self.reading and tag in ("td", "th")):
            self.tag, self.buffer = tag, []
        elif tag == "table" and self.seasonal:
            self.reading, self.seasonal = True, False
        elif self.reading and tag == "tr":
            self.rows.append([])

    def handle_data(self, data):
        if self.tag:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag == "table":
            self.reading = False
        if tag != self.tag:
            return
        value = " ".join("".join(self.buffer).split())
        if tag == "h2" and not self.rows:
            match = re.search(r"Giá tour du lịch Nhật Bản (20[0-9]{2})", value, re.I)
            self.year = int(match[1]) if match else None
            self.seasonal = False
        elif tag == "h3":
            self.seasonal = bool(self.year and not self.rows and
                                 "bảng giá tour nhật bản theo số ngày" in value.casefold())
        elif self.rows and self.reading:
            self.rows[-1].append(value)
        self.tag = None


async def japan_tour_range(client: httpx.AsyncClient, days: int, checked_on: date) -> BudgetRange | None:
    table = _TourTable()
    table.feed(await _source_html(client, JAPAN_TOUR_TABLE))
    if table.year != checked_on.year or not table.rows:
        return None
    header, *rows = table.rows
    if len(header) < 3 or header[0].casefold() != "thời gian tour":
        return None
    for row in rows:
        if len(row) != len(header) or not re.fullmatch(rf"Tour Nhật Bản {days} Ngày [0-9]+ Đêm", row[0], re.I):
            continue
        source = AnswerSource(title=f"Hoàng Việt Travel · Bảng giá tour Nhật Bản {table.year}",
                              location=JAPAN_TOUR_TABLE, checked_on=checked_on)
        quotes = []
        for season, cell in zip(header[1:], row[1:], strict=True):
            if not season or not re.fullmatch(r"[1-9]\d{0,2}(?:[.]\d{3})+\s*đ", cell, re.I):
                return None
            quotes.append(BudgetQuote(amount_vnd=int(re.sub(r"\D", "", cell)), source=source,
                                      description=f"{row[0]}, {season}, năm {table.year}, một khách"))
        quotes.sort(key=lambda q: q.amount_vnd)
        if quotes[0].amount_vnd < quotes[-1].amount_vnd:
            return BudgetRange(low=quotes[0], high=quotes[-1])
    return None


async def prices_on_source_pages(client: httpx.AsyncClient, estimate: BudgetRange) -> bool:
    """Check both numbers against visible source text."""
    async def visible_text(url):
        parser = _VisibleText()
        parser.feed(await _source_html(client, url))
        return " ".join(parser.parts)

    urls = list(dict.fromkeys(q.source.location for q in (estimate.low, estimate.high)))
    pages = dict(zip(urls, await asyncio.gather(*(visible_text(url) for url in urls)), strict=True))
    for quote in (estimate.low, estimate.high):
        groups = f"{quote.amount_vnd:,}".split(",")
        pattern = r"(?<![0-9.,])" + r"[.,\s]?".join(groups) + r"(?![0-9]|[.,]\d)"
        if not re.search(pattern, pages[quote.source.location]):
            return False
    return True


async def verified_web_range(client: httpx.AsyncClient, body: dict, query: str,
                             domains: tuple[str, ...], checked_on: date) -> BudgetRange | None:
    if domains == ("hoangviettravel.vn",) and JAPAN_TOUR_TABLE in query:
        days = re.search(r"Chọn đúng dòng cho (\d+) ngày", query)
        if days and _completed_search(body):
            return await japan_tour_range(client, int(days[1]), checked_on)
        return None
    estimate = cited_range(body, domains, checked_on)
    if estimate and await prices_on_source_pages(client, estimate):
        return estimate
    return None
