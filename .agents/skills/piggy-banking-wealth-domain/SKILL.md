---
name: piggy-banking-wealth-domain
description: >-
  Apply Vietnamese retail banking and goal-based wealth planning to Piggy's
  product UX, cashflow classification, emergency reserves, portfolio projections,
  sandbox ledger execution, or financial AI and disclosures.
---

# Nghiệp vụ ngân hàng và hoạch định tài chính Piggy

Piggy giúp người dùng Việt Nam hiểu dòng tiền, lập kế hoạch theo mục tiêu và thử kỳ góp đầu tiên trên ví mô phỏng. Dùng skill khi thay đổi quyết định nghiệp vụ, dữ liệu tài chính hiển thị hoặc cách người dùng xem và xác nhận một giao dịch.

## Chọn tài liệu theo task

| Khi xử lý | Đọc |
|---|---|
| Dữ liệu ví, phân loại, thu nhập thất thường, chi một lần, khả năng góp kỳ này | [Dòng tiền và khả năng góp](references/cashflow.md) |
| Quỹ khẩn cấp, đa mục tiêu, sức chịu lỗ, kỳ góp, phân bổ, dự phóng, đánh đổi | [Hoạch định theo mục tiêu](references/goal_planning.md) |
| Màn hình, onboarding, tiếng Việt, biểu đồ, mô phỏng, lỗi và biên nhận | [Trải nghiệm tài chính](references/ux.md) |
| Bản nháp, xác nhận, số dư, retry, đối soát và ghi sổ | [Sổ cái và thực thi](references/ledger_execution.md) |
| Điều kiện sản phẩm, phí, thanh khoản, bảo hiểm, quyền đọc dữ liệu và tư vấn tại Việt Nam | [Pháp lý và sản phẩm Việt Nam](references/vn_regulatory_and_product_matrix.md) |
| NLP tiếng Việt, hỏi bù, tool orchestration, RAG và memory | [Hướng dẫn AI của Piggy](references/dev_b_agent_prompt_and_flows.md) |

## Quy tắc dùng chung

1. **Xác định lớp dữ liệu trước khi dùng số.** Sổ cái và biên nhận là số liệu thực tế *trong môi trường mô phỏng*. Thu chi quan sát hoặc tự nhập dùng để ước tính khả năng góp. Solver trả số dự phóng theo giả định. Tài liệu phát hành của đối tác là nguồn riêng cho điều khoản sản phẩm thật. Đặt nhãn theo đúng lớp dữ liệu, kể cả khi số giống nhau.
2. **Core chịu trách nhiệm về số.** API nghiệp vụ nhận tiền VND dạng số nguyên nghiêm ngặt. Dùng kiểu chính xác cho tiền và phép tính trung gian, kiểm tra giới hạn lưu trữ và truyền qua JSON/UI. AI hiểu ý, thu thập dữ liệu, gọi công cụ và giải thích kết quả. UI và AI lấy số từ hợp đồng backend hoặc phép suy ra đã quy định, cùng phiên bản kế hoạch và cùng mốc thời gian.
3. **Khả năng góp, số dư có thể chi và mục tiêu có thể đạt là ba phép kiểm tra riêng.** Kế hoạch dự kiến đủ tiền đến đích vẫn có thể thiếu tiền trong ví ngày thực hiện. Mức góp cần thiết có thể khác số dự định góp và số đã ghi sổ.
4. **Bảo vệ quyền quyết định của người dùng.** Tôn trọng quyền đọc giao dịch và lựa chọn nhập tay. Bản xem trước chỉ thử giả định. Mọi kỳ góp mô phỏng đi từ bản nháp hiển thị đầy đủ sang xác nhận rõ ràng của người dùng. Phạm vi Piggy hiện tại là lập kế hoạch và giao dịch thử trong sandbox.
5. **Đọc hợp đồng trước khi hứa hành vi.** Trong repo Piggy mở [schema API](../../../backend/app/schemas/planner.py), [routes](../../../backend/app/api/routes/planner.py), [policy](../../../data/policy_config.yaml) và test liên quan. Code và test cho biết hành vi hiện tại, policy cho biết tham số demo, PRD cho biết tính năng mong muốn. Khi chúng lệch nhau, nêu chênh lệch và chỉ thay đổi hợp đồng trong phạm vi task. Các ngưỡng Piggy như số tháng quỹ khẩn cấp, bậc rủi ro và mức làm tròn là cấu hình sản phẩm. Dùng nguồn gốc và ngày hiệu lực cho nhận định pháp lý hoặc thông số sản phẩm thật.

Khi triển khai, lần theo tình huống từ dữ liệu đầu vào qua chính sách và kết quả tính đến màn hình hoặc bút toán. Chọn ca biên có khả năng làm người dùng hiểu sai, trích góp quá khả năng hoặc lệch số dư. Mỗi tài liệu có ví dụ để kiểm tra hành vi tương ứng.
