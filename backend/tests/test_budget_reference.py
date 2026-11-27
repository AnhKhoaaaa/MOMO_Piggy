from datetime import date

import httpx
import pytest

from app.services.budget_reference import budget_query, cited_range, prices_on_source_pages

DOMAIN = "hoangviettravel.vn"
URL = f"https://{DOMAIN}/tour-du-lich-nhat-ban/"


def web_response(second_url=URL):
    lines = ["38.000.000 đ | Tour 7 ngày dịp Tết | (nguồn)",
             "32.000.000 đ | Tour 7 ngày mùa thấp điểm | (nguồn)"]
    text = "\n".join(lines)
    annotations = []
    offset = 0
    for line, url in zip(lines, (URL, second_url), strict=True):
        annotations.append(dict(type="url_citation", start_index=offset + line.index("(nguồn)"),
                                end_index=offset + len(line), title="Bảng giá tour", url=url))
        offset += len(line) + 1
    return {"status": "completed", "output": [
        {"type": "web_search_call", "status": "completed"},
        {"type": "message", "content": [{"type": "output_text", "text": text, "annotations": annotations}]},
    ]}


def test_range_requires_completed_search_and_citation_for_each_endpoint():
    body = web_response()
    result = cited_range(body, (DOMAIN,), date.today())
    assert [result.low.amount_vnd, result.high.amount_vnd] == [32_000_000, 38_000_000]
    assert result.low.source.location == URL
    body["output"][1]["content"][0]["annotations"].pop()
    assert cited_range(body, (DOMAIN,), date.today()) is None
    body = web_response()
    body["output"].pop(0)
    assert cited_range(body, (DOMAIN,), date.today()) is None


@pytest.mark.parametrize("url", ["https://hoangviettravel.vn.example.com/bang-gia", "http://hoangviettravel.vn/",
                                 "https://hoangviettravel.vn:9000/", "https://user@hoangviettravel.vn/"])
def test_range_rejects_untrusted_citation(url):
    assert cited_range(web_response(url), (DOMAIN,), date.today()) is None


@pytest.mark.parametrize(("second", "valid"), [
    ("38.000.000đ", True), ("<script>38000000</script>", False), ("138.000.000đ", False),
])
async def test_both_prices_must_appear_on_source_page(second, valid):
    result = cited_range(web_response(), (DOMAIN,), date.today())
    requests = []
    def serve(req):
        requests.append(req)
        return httpx.Response(200, headers={"Content-Type":"text/html"},
                              text=f"<p>32.000.000đ</p><div>{second}</div>")
    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        assert await prices_on_source_pages(client, result) is valid
    assert len(requests) == 1
    assert "Authorization" not in requests[0].headers


def test_web_query_contains_only_public_price_terms():
    query, domains = budget_query("Đi Nhật Bản 1 tuần", "Lương 26 triệu và đi Nhật Bản 1 tuần")
    assert "7 ngày" in query and "26 triệu" not in query
    assert domains == (DOMAIN,)
    assert budget_query("Quỹ khẩn cấp", "Lương 26 triệu") is None
    assert budget_query("Đi Nhật", "Muốn đi Nhật sau 6 tháng") is None
    assert budget_query("Đi Nhật 7 ngày", "Muốn đi Nhật sau 7 ngày") is None


@pytest.mark.parametrize(("year", "duration", "last_price", "valid"), [
    (2026, 7, "38.000.000đ", True),
    (2025, 7, "38.000.000đ", False),
    (2026, 5, "38.000.000đ", False),
    (2026, 7, "Liên hệ", False),
])
async def test_published_table_only_uses_matching_year_duration_and_seasons(year, duration, last_price, valid):
    from app.services.budget_reference import verified_web_range

    html = f"""
        <h2><b>Giá tour du lịch Nhật Bản {year} bao nhiêu tiền?</b></h2>
        <h3>Bảng giá tour Nhật Bản theo số ngày &amp; thời điểm</h3>
        <table><tr><th>Thời gian tour</th><th>Thấp điểm</th><th>Lễ</th></tr>
        <tr><td>Tour Nhật Bản {duration} Ngày 6 Đêm</td><td>32.000.000đ</td><td>{last_price}</td></tr></table>
    """
    query, domains = budget_query("Đi Nhật", "Đi Nhật 7 ngày")
    def serve(req):
        assert str(req.url) == URL
        return httpx.Response(200, headers={"content-type": "text/html"}, text=html)
    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        body = web_response()
        body["output"].pop()  # Hosted search completed, then verify the official table directly.
        estimate = await verified_web_range(client, body, query, domains, date(2026, 11, 27))
    if valid:
        assert estimate.low.amount_vnd == 32_000_000 and "Thấp điểm" in estimate.low.description
        assert estimate.high.amount_vnd == 38_000_000 and "Lễ" in estimate.high.description
    else:
        assert estimate is None
