# Hoa Tiêu Frontend (Next.js 15 + TailwindCSS + Recharts)

## Khởi tạo (Dev B - Ngày 25/11)

Chạy lệnh sau bên trong thư mục `hoa-tieu/frontend/`:

```bash
npx create-next-app@latest . --typescript --tailwind --eslint --app --src-dir --no-import-alias
npm install recharts lucide-react
npx shadcn@latest init
```

## Cấu trúc Component đề xuất

- `src/app/page.tsx` — Layout 2 cột (Chat Agentic bên trái + Wealth Dashboard bên phải).
- `src/components/CashflowPanel.tsx` — Chọn Persona, toggle Consent, sửa danh mục, thẻ xác nhận 1 chạm (S4).
- `src/components/GoalChat.tsx` — Khung chat tiếng Việt tự nhiên + thẻ hỏi bù 1 biến số + nút chọn nhanh.
- `src/components/AllocationPie.tsx` — Biểu đồ tròn phân bổ các nguồn lớn nhỏ.
- `src/components/ProjectionChart.tsx` — Biểu đồ vùng phóng chiếu lãi kép vs kịch bản thị trường xấu + What-if Slider.
- `src/components/SandboxPanel.tsx` — Khung Ví Sandbox + nút 1-Click Thực thi + nút Giả lập phát sinh giao dịch mới.
- `src/lib/api.ts` — Typed client gọi 5 endpoints `/api/v1/planner/*`.
