"""Checked facts selected by semantic concept ID, never by user keywords.

General financial education is separate from simulated product policy and from
actual product terms. Only the selected facts' supporting sources are attached.
"""
from datetime import date
from typing import Literal

from app.schemas.planner import AnswerSource, ProductQAResponse
from app.services.policy_loader import load_policy

ConceptId = Literal[
    "pmt", "drawdown", "glide", "pareto", "lp", "emergency_fund", "compound_interest",
    "liquidity", "diversification", "investment_risk", "inflation", "available_surplus",
    "saving_vs_investing", "simulation_returns",
]
CHECKED_ON = date(2026, 12, 2)
INVESTOR = "https://www.investor.gov/introduction-investing/investing-basics/"

# Paraphrased educational material, not local product terms or recommendations.
FACTS = {
    "pmt": ("PMT là số tiền cần góp đều mỗi tháng để hướng tới mục tiêu, phụ thuộc số tiền cần có, vốn ban đầu, thời hạn và lợi suất giả định.",
        "Phương pháp tính mức góp của Piggy", "backend/app/services/portfolio_solver.py"),
    "drawdown": ("Drawdown là mức giảm từ một đỉnh giá trị xuống đáy sau đó. Mức giảm trong mô phỏng không phải giới hạn lỗ được bảo đảm.",
        "Kịch bản rủi ro mô phỏng Piggy", "backend/app/services/portfolio_solver.py"),
    "glide": ("Glide path là cách giảm dần rủi ro khi gần đến ngày cần dùng tiền, nhằm giảm nguy cơ phải bán lúc thị trường xuống.",
        "Các giai đoạn kế hoạch trong Piggy", "backend/app/services/roadmap_service.py"),
    "pareto": ("Pareto nghĩa là trong các phương án đã xét, không có phương án tốt hơn về lợi suất mà vẫn giữ nguyên hoặc giảm rủi ro.",
        "Các phương án tối ưu mô phỏng Piggy", "backend/app/services/yield_optimizer.py"),
    "lp": ("LP là phương pháp tối ưu toán học theo các giới hạn; kết quả phụ thuộc giả định, không bảo đảm lợi nhuận thực tế.",
        "Phương pháp tối ưu mô phỏng Piggy", "backend/app/services/yield_optimizer.py"),
    "emergency_fund": ("Quỹ khẩn cấp là khoản tiền dự phòng riêng cho việc bất ngờ như mất thu nhập, khám chữa bệnh hoặc sửa xe. Khoản này giúp bạn bớt phải vay nợ hay rút tiền đang dành cho mục tiêu khác. Mức cần để dành phụ thuộc hoàn cảnh; ưu tiên nơi dễ tiếp cận khi cần.",
        "CFPB — Hướng dẫn quỹ khẩn cấp", "https://www.consumerfinance.gov/an-essential-guide-to-building-an-emergency-fund/"),
    "compound_interest": ("Lãi kép là khi tiền lãi được giữ lại cùng tiền gốc, để các kỳ sau có thể sinh lãi trên cả hai. Kết quả phụ thuộc lãi suất, thời gian và cách nhập lãi; với đầu tư, mức sinh lời có thể thay đổi và không được bảo đảm.",
        "CFPB — Cách lãi kép hoạt động", "https://www.consumerfinance.gov/ask-cfpb/how-does-compound-interest-work-en-1683/"),
    "liquidity": ("Thanh khoản là mức độ dễ và nhanh chuyển tài sản thành tiền để dùng, với ảnh hưởng đến giá hoặc chi phí bán. Một khoản đầu tư có thể đang có lãi trên giấy nhưng chưa rút được ngay. Điều kiện rút và phí cụ thể phải xem tài liệu của từng sản phẩm.",
        "Investor.gov — Liquidity", INVESTOR + "glossary/liquidity-or-marketability"),
    "diversification": ("Đa dạng hóa là chia tiền vào nhiều khoản đầu tư thay vì phụ thuộc hết vào một khoản. Việc này giúp phân tán rủi ro, nhưng không loại bỏ khả năng thua lỗ khi nhiều tài sản cùng giảm giá.",
        "Investor.gov — Diversification", INVESTOR + "glossary/diversification"),
    "investment_risk": ("Rủi ro đầu tư là khả năng kết quả khác kỳ vọng, bao gồm mất một phần tiền đã bỏ vào. Giá có thể tăng giảm, tiền có thể khó rút khi cần và lạm phát có thể làm giảm sức mua. Chịu được biến động không có nghĩa là chắc chắn có lãi.",
        "Investor.gov — Rủi ro đầu tư", INVESTOR + "what-risk"),
    "inflation": ("Lạm phát là khi mặt bằng giá tăng, khiến cùng một số tiền mua được ít hàng hóa và dịch vụ hơn. Vì vậy số dư tăng chưa chắc sức mua tăng, nếu tiền tăng chậm hơn giá cả.",
        "Investor.gov — Rủi ro lạm phát", INVESTOR + "what-risk"),
    "available_surplus": ("Tiền nhàn rỗi an toàn trong Piggy là phần thu nhập ổn định còn lại sau khi trừ chi cố định và chi biến đổi bình quân theo dữ liệu đang dùng, rồi làm tròn theo chính sách mô phỏng. Đây là khả năng dành tiền ước tính, không đồng nghĩa số dư đang có trong ví hay khoản đã được phép trích.",
        "Phương pháp phân tích dòng tiền Piggy", "backend/app/services/cashflow_service.py"),
    "saving_vs_investing": ("Tiết kiệm là để riêng tiền cho nhu cầu sau này, thường ưu tiên dễ dùng khi cần và ít biến động. Đầu tư chấp nhận rủi ro để hướng tới tăng trưởng; giá trị có thể giảm và tiền có thể chưa rút được ngay. Với nhu cầu gần hạn, cần cân nhắc thời điểm dùng tiền và điều kiện rút thay vì chỉ nhìn lợi suất.",
        "Investor.gov — Tiết kiệm và nhu cầu dự phòng", INVESTOR + "save-and-invest/save-rainy-day"),
}


def concept_answer(terms: list[str]) -> ProductQAResponse | None:
    notes, sources, seen = [], [], set()
    for term in dict.fromkeys(terms):
        if term == "simulation_returns":
            policy = load_policy()
            notes.append("Lợi suất Piggy dùng để tính kế hoạch lấy từ bộ giả định mô phỏng của hệ thống, "
                "không phải báo giá lãi suất hiện hành hoặc mức chắc chắn bạn nhận được. "
                "Lợi suất thực tế có thể khác; kế hoạch và các kịch bản lỗ đều không phải cam kết lợi nhuận hay bảo toàn vốn.")
            fact = ("", f"Bộ giả định mô phỏng Piggy — {policy.version}", "data/policy_config.yaml")
        else:
            fact = FACTS.get(term)
            if fact is None:
                continue
            notes.append(fact[0])
        _, title, location = fact
        if location not in seen:
            sources.append(AnswerSource(title=title, location=location, checked_on=CHECKED_ON))
            seen.add(location)
    if not notes:
        return None  # Never claim to explain a concept using only a follow-up invitation.
    return ProductQAResponse(status="PRODUCT_QA", ai_explanation="\n\n".join(notes), sources=sources)
