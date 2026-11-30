import type { RiskQuestion } from "./types";

export const riskQuestions: RiskQuestion[] = [
  {
    id: "q1", visual: "drawdown_100_85",
    text: "Khoản đầu tư 100 triệu của bạn giảm còn 85 triệu sau 3 tháng. Bạn sẽ làm gì?",
    options: ["Rút hết ngay, tôi không chịu được mất vốn gốc.", "Rất lo lắng, rút một phần sang tiết kiệm cho an tâm.", "Giữ nguyên kế hoạch, chờ thị trường hồi phục.", "Bình tĩnh, cân nhắc nạp thêm để mua giá thấp."],
  },
  {
    id: "q2", text: "Trong 1 năm, kịch bản nào khiến bạn ngủ ngon nhất?",
    options: ["Lãi khoảng 4–6%, gần như không giảm gốc.", "Lãi khoảng 6–8%, có thể tạm âm tới −5%.", "Lãi khoảng 8–11%, có thể tạm âm tới −15%.", "Lãi trên 12%, chấp nhận năm xấu giảm −25% đến −30%."],
  },
  {
    id: "q3", text: "Bạn đã từng dùng sản phẩm tài chính nào?",
    options: ["Chưa đầu tư, chỉ gửi tiết kiệm hoặc ví điện tử.", "Đã tìm hiểu hoặc từng mua quỹ trái phiếu, vàng.", "Từng mua quỹ cân bằng, ETF hoặc đầu tư định kỳ.", "Đã đầu tư cổ phiếu hoặc quỹ cổ phiếu trên 2 năm."],
  },
];
