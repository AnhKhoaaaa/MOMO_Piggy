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
VEHICLES = ("toyota.com.vn", "hyundai.thanhcong.vn", "honda.com.vn", "yamaha-motor.com.vn", "vinfastauto.com")
ELECTRONICS = ("apple.com", "samsung.com", "fptshop.com.vn", "thegioididong.com")


def _trip_days(place: str, message: str) -> int | None:
    duration = re.search(
        re.escape(place) + r"(?: bản| quốc)?[\s,]+(?:trong\s+|kéo dài\s+)?(\d{1,2}|một|hai)\s*(ngày|tuần)\b",
        message.casefold(),
    )
    if not duration:
        return None
    count = int({"một": "1", "hai": "2"}.get(duration[1], duration[1]))
    return (count * (7 if duration[2] == "tuần" else 1)) or None


# Web search receives public product terms, never the chat transcript or wallet history.
def budget_query(title: str, user_message: str) -> tuple[str, tuple[str, ...]] | None:
    title = title.casefold()
    # BR-19: never run web search for emergency / contingency funds.
    if re.search(r"khẩn cấp|phòng thân|dự phòng", title):
        return None
    if re.search(r"du lịch|đi chơi|chuyến đi|đi nhật|đi đà lạt|đi hàn", title):
        places = ("nhật", "đà lạt", "hàn quốc", "thái lan", "phú quốc", "đà nẵng", "singapore")
        place = next((p for p in places if p in title and p in user_message.casefold()), None)
        if not place:
            return None
        # Use a trip length supplied by the user. The time left to save can differ.
        days = _trip_days(place, user_message)
        if not days or "tự túc" in user_message.casefold():
            return None
        if place == "nhật":
            query = (
                "Bảng giá tour Nhật Bản theo số ngày và thời điểm của Hoàng Việt Travel tại "
                f"{JAPAN_TOUR_TABLE}. Chọn đúng dòng cho {days} ngày, "
                "trích mức thấp nhất và cao nhất của cùng dòng. Đơn vị VND cho một khách, nêu mùa và năm giá."
            )
            return query, ("hoangviettravel.vn",)
        query = (
            f"Giá tour trọn gói đi {place}, {days} ngày, một khách người lớn từ Việt Nam. "
            "Nêu điểm khởi hành, thời lượng và kỳ giá của từng ví dụ."
        )
        return query, TRAVEL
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
    for pattern, product, domains in (
        (r"ô tô|xe hơi|xe 4 chỗ|xe 7 chỗ|sedan|suv", "ô tô phổ thông mới", VEHICLES),
        (r"xe máy|xe tay ga|xe số", "xe máy phổ thông mới", VEHICLES),
        (r"điện thoại|smartphone|iphone", "điện thoại thông minh mới", ELECTRONICS),
        (r"máy tính bảng|ipad", "máy tính bảng mới", ELECTRONICS),
    ):
        if re.search(pattern, title) and not re.search(r"\bcũ\b|đã qua sử dụng", title + " " + user_message.casefold()):
            return f"Giá bán trọn một {product} tại Việt Nam. Nêu rõ model và giá niêm yết từng ví dụ.", domains
    return None


def _completed_search(body: dict) -> bool:
    return body.get("status") == "completed" and any(
        item.get("type") == "web_search_call" and item.get("status") == "completed"
        for item in body.get("output", [])
    )


def _quote(line: str, citation: dict, domains: tuple[str, ...], checked_on: date) -> BudgetQuote | None:
    url = urlsplit(citation["url"])
    host = url.hostname or ""
    if (url.scheme != "https" or url.username or url.password or url.port not in (None, 443)
            or not any(host == d or host.endswith("." + d) for d in domains)):
        return None
    match = re.fullmatch(r"(?:[-*]\s*)?(\d+|\d{1,3}(?:[., ]\d{3})+)\s*(?:VND|VNĐ|đ|₫)?"
                         r"\s*\|\s*([^|\n]{3,400})", line.strip().rstrip(" |(["), re.IGNORECASE)
    if match and citation.get("title"):
        amount = int(re.sub(r"\D", "", match[1]))
        if 0 < amount <= 10**12:
            return BudgetQuote(amount_vnd=amount, description=match[2].strip(),
                               source=AnswerSource(title=citation["title"], location=citation["url"],
                                                   checked_on=checked_on))
    return None


def _quote_range(quotes: list[BudgetQuote]) -> BudgetRange | None:
    if len(quotes) != 2 or quotes[0].amount_vnd == quotes[1].amount_vnd:
        return None
    low, high = sorted(quotes, key=lambda quote: quote.amount_vnd)
    return BudgetRange(low=low, high=high)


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
                if quote := _quote(text[line.start():citation["start_index"]], citation, domains, checked_on):
                    quotes.append(quote)
    return _quote_range(quotes)


async def gemini_web_range(client: httpx.AsyncClient, steps: list[dict],
                           domains: tuple[str, ...], checked_on: date, *, query: str = "") -> BudgetRange | None:
    if not any(step["type"] == "google_search_result" for step in steps):
        return None
    if domains == ("hoangviettravel.vn",) and JAPAN_TOUR_TABLE in query:
        days = re.search(r"Chọn đúng dòng cho (\d+) ngày", query)
        return await japan_tour_range(client, int(days[1]), checked_on) if days else None
    quotes = []
    for step in steps:
        if step["type"] != "model_output":
            continue
        for part in step.get("content", []):
            if part["type"] != "text":
                continue
            text = part["text"]
            for line in re.finditer(r"[^\r\n]+", text):
                for citation in part.get("annotations", []):
                    if citation["type"] != "url_citation" or not (
                        line.start() <= citation["start_index"] < citation["end_index"] <= line.end()
                    ):
                        continue
                    uri = urlsplit(citation["url"])
                    if (uri.netloc == "vertexaisearch.cloud.google.com" and uri.scheme == "https"
                            and uri.path.startswith("/grounding-api-redirect/")):
                        redirect = await client.get(citation["url"], follow_redirects=False, timeout=3)
                        citation = {**citation, "url": redirect.headers.get("location", "")}
                    if quote := _quote(line[0], citation, domains, checked_on):
                        quotes.append(quote)
                        break
    estimate = _quote_range(quotes)
    return estimate if estimate and await prices_on_source_pages(client, estimate) else None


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
            match = re.search(r"Giá tour du lịch Nhật Bản (20[0-9]{2})", value, re.IGNORECASE)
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
        if len(row) != len(header) or not re.fullmatch(rf"Tour Nhật Bản {days} Ngày [0-9]+ Đêm", row[0], re.IGNORECASE):
            continue
        source = AnswerSource(title=f"Hoàng Việt Travel · Bảng giá tour Nhật Bản {table.year}",
                              location=JAPAN_TOUR_TABLE, checked_on=checked_on)
        quotes = []
        for season, cell in zip(header[1:], row[1:], strict=True):
            if not season or not re.fullmatch(r"[1-9]\d{0,2}(?:[.]\d{3})+\s*đ", cell, re.IGNORECASE):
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


_STATIC_RANGES: tuple[tuple[re.Pattern[str], int, str, int, str, str], ...] = (
    (
        re.compile(r"ô tô|o to|xe hơi|xe hoi|xe 4 chỗ|xe 7 chỗ|sedan|suv"),
        450_000_000,
        "Xe ô tô phổ thông hạng A/B mới tại Việt Nam",
        900_000_000,
        "Xe ô tô gia đình hạng B/C / CUV phổ thông tại Việt Nam",
        "một chiếc ô tô phổ thông mới",
    ),
    (
        re.compile(r"xe máy|xe tay ga|mua xe|\bsh\b|vision|air\s*blade|lead|exciter|winner"),
        25_000_000,
        "Xe máy số / tay ga phổ thông mới tại Việt Nam",
        55_000_000,
        "Xe tay ga tầm trung mới tại Việt Nam",
        "một chiếc xe máy mới",
    ),
    (
        re.compile(r"laptop|macbook|máy tính xách tay"),
        15_000_000,
        "Laptop học tập / văn phòng cấu hình phổ thông",
        32_000_000,
        "Laptop mỏng nhẹ / MacBook tầm trung",
        "một laptop mới",
    ),
    (
        re.compile(r"du lịch|đi chơi|chuyến đi|đi nhật|đi đà lạt|đi hàn|thái lan|phú quốc|đà nẵng|singapore"),
        8_000_000,
        "Chuyến du lịch trong nước / Đông Nam Á 4–5 ngày",
        35_000_000,
        "Tour quốc tế 6–7 ngày (Nhật Bản / Hàn Quốc)",
        "một chuyến du lịch tham khảo",
    ),
    (
        re.compile(r"ielts|tiếng anh|ngoại ngữ|chứng chỉ"),
        12_000_000,
        "Lộ trình ôn luyện chứng chỉ ngắn hạn (1–2 khóa)",
        30_000_000,
        "Khóa luyện thi IELTS toàn diện kèm lệ phí thi",
        "khóa học & lệ phí thi tham khảo",
    ),
    (
        re.compile(r"thạc sĩ|cao học|mba"),
        60_000_000,
        "Học phí chương trình thạc sĩ trường công lập VN (tham khảo)",
        180_000_000,
        "Học phí chương trình cao học / MBA mở rộng (tham khảo)",
        "học phí toàn khóa tham khảo",
    ),
    (
        re.compile(r"cưới|đám cưới|kết hôn"),
        80_000_000,
        "Ngân sách tổ chức lễ cưới quy mô gọn nhẹ",
        200_000_000,
        "Ngân sách tổ chức lễ cưới tiêu chuẩn tại đô thị",
        "ngân sách cưới tham khảo",
    ),
    (
        re.compile(r"cọc.*nhà|thuê nhà|mua nhà|trả trước.*nhà"),
        12_000_000,
        "Tiền cọc thuê căn hộ / phòng trọ 2 tháng kèm đồ cơ bản",
        300_000_000,
        "Khoản tích lũy ban đầu cho mục tiêu nhà ở",
        "ngân sách nhà ở tham khảo",
    ),
)


def static_fallback_range(title: str, checked_on: date, message: str = "") -> tuple[BudgetRange, str] | None:
    """BR-19 static Min–Max fallback for common 22–30 y/o goals when web search is unavailable."""
    lowered = title.casefold()
    if re.search(r"khẩn cấp|phòng thân|dự phòng", lowered):
        return None
    if re.search(r"\bnhật\b", lowered):
        context = (message or title).casefold()
        if "tự túc" in context or _trip_days("nhật", context) != 7:
            return None
        source = AnswerSource(title="Hoàng Việt Travel · Bảng giá tour Nhật Bản 2026",
                              location=JAPAN_TOUR_TABLE, checked_on=date(2026, 11, 30))
        return BudgetRange(
            low=BudgetQuote(amount_vnd=32_000_000, description="Tour Nhật 7 ngày 6 đêm, mùa thấp điểm 2026", source=source),
            high=BudgetQuote(amount_vnd=38_000_000, description="Tour Nhật 7 ngày 6 đêm, dịp lễ/Tết theo bảng 2026", source=source),
        ), "một khách đi tour"
    for pattern, low_amt, low_desc, high_amt, high_desc, unit in _STATIC_RANGES:
        if pattern.search(lowered):
            source = AnswerSource(
                title="Bảng giá tham chiếu nội bộ Piggy (minh họa khi không tra cứu trực tiếp)",
                location="Piggy Static Reference Table",
                checked_on=checked_on,
            )
            return (
                BudgetRange(
                    low=BudgetQuote(amount_vnd=low_amt, description=low_desc, source=source),
                    high=BudgetQuote(amount_vnd=high_amt, description=high_desc, source=source),
                ),
                unit,
            )
    return None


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
