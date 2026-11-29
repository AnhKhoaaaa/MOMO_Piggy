"use client";
import { useState } from "react";
import { api } from "@/core/api";
import { Button, TextLink } from "@/components/ui/Button";
import { Checkbox, Sheet } from "@/components/ui/primitives";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";
import { useRouter } from "next/navigation";

const PURPOSES = [
  {
    key: "readTransactions" as const,
    title: "(1) Đọc lịch sử giao dịch ví mô phỏng",
    rows: [
      ["Loại dữ liệu", "Giao dịch 3 tháng gần nhất: số tiền, ngày, nhóm chi"],
      ["Mục đích", "Tính toán thu nhập, chi tiêu và khoản dư tiền nhàn rỗi của bạn."],
      ["Bên xử lý", "Piggy · [máy chủ tại Việt Nam]"],
    ],
  },
  {
    key: "shareAggregatesWithAi" as const,
    title: "(2) Gửi số liệu tổng hợp sang nhà cung cấp AI để trò chuyện và giải thích",
    rows: [
      ["Loại dữ liệu", "Số tổng: thu nhập, chi tiêu, khoản dư, mục tiêu"],
      ["Mục đích", "Trò chuyện và giải thích kế hoạch"],
      ["Bên xử lý", "[Tên nhà cung cấp AI, vị trí server]"],
    ],
  },
];

function Grid({ rows }: { rows: string[][] }) {
  return (
    <div className="grid grid-cols-[92px_minmax(0,1fr)] gap-x-2 gap-y-1 text-xs leading-[1.45]">
      {rows.map(([k, v]) => (
        <span key={k} className="contents">
          <span className="text-muted">{k}</span>
          <span>{v}</span>
        </span>
      ))}
    </div>
  );
}

/** 01 · Đồng ý dữ liệu (US1.01) — 2 mục có ô tích, không chọn sẵn; câu chữ chờ Pháp chế (K10, K12). */
export function ConsentScreen() {
  const router = useRouter();
  const [c, setC] = useState({ readTransactions: false, shareAggregatesWithAi: false });
  const [sheet, setSheet] = useState<null | "terms" | "alt">(null);

  const next = async () => {
    await api.consent.save(c);
    if (c.readTransactions) router.push("/app/data-source");
    else setSheet("alt");
  };

  return (
    <Screen>
      <ScreenHeader title="Quyền riêng tư" subtitle="Bước 1 · Đồng ý dữ liệu" back="/app/intro" />
      <ScreenBody>
        <div className="flex flex-col gap-1">
          <h2 className="text-[21px] leading-[1.3] font-semibold">Piggy dùng dữ liệu của bạn thế nào?</h2>
          <p className="text-[13px] leading-[1.5] text-muted">Tự tích từng mục bạn đồng ý. Không mục nào được chọn sẵn.</p>
        </div>
        {PURPOSES.map((p) => (
          <Checkbox key={p.key} checked={c[p.key]} onChange={(v) => setC({ ...c, [p.key]: v })} className="rounded-card border border-line bg-white p-3.5">
            <span className="flex flex-col gap-2">
              <span className="text-[15px] leading-[1.4] font-semibold">{p.title}</span>
              <Grid rows={p.rows} />
            </span>
          </Checkbox>
        ))}
        <div className="flex gap-2.5 rounded-card bg-visor-50 p-3.5">
          <span aria-hidden className="flex size-6 shrink-0 items-center justify-center rounded-full border-[1.5px] border-visor-700 text-xs font-bold text-visor-700">i</span>
          <span className="flex flex-col gap-2">
            <span className="text-[13px] leading-[1.5]">Lịch sử trò chuyện được tự động lưu để Piggy nhớ bối cảnh của bạn. Bạn có thể xóa bất cứ lúc nào trong Cài đặt &gt; Quyền riêng tư.</span>
            <Grid rows={[["Loại dữ liệu", "Nội dung trò chuyện, đã che số tài khoản và tên riêng"], ["Mục đích", "Nhớ bối cảnh; không dùng để huấn luyện mô hình hay tiếp thị"], ["Bên xử lý", "Piggy · [vị trí server]"]]} />
          </span>
        </div>
        <p className="text-[13px] leading-[1.5] font-medium">Piggy không gửi tên người nhận, số tài khoản hay nội dung giao dịch gốc sang mô hình AI bên ngoài.</p>
        <TextLink onClick={() => setSheet("terms")}>Điều khoản đầy đủ</TextLink>
      </ScreenBody>
      <BottomBar>
        <Button onClick={next}>Tiếp tục</Button>
      </BottomBar>

      <Sheet open={sheet === "terms"} onClose={() => setSheet(null)} label="Điều khoản xử lý dữ liệu">
        <span className="text-lg font-semibold">Điều khoản xử lý dữ liệu</span>
        <span className="text-xs text-muted">Phiên bản v1.0 · hiệu lực từ 01/12/2026</span>
        <span className="text-sm leading-[1.6]">[Toàn văn điều khoản do Pháp chế cung cấp: căn cứ Luật 91/2025/QH15 và Nghị định 356/2025; danh sách bên xử lý; vị trí máy chủ; thời hạn lưu; quyền rút lại đồng ý và yêu cầu xóa dữ liệu.]</span>
        <Button variant="secondary" onClick={() => setSheet(null)}>Quay lại</Button>
      </Sheet>

      <Sheet open={sheet === "alt"} onClose={() => setSheet(null)} label="Cách khác để lập kế hoạch">
        <span className="text-lg font-semibold">Piggy sẽ không đọc lịch sử giao dịch</span>
        <span className="text-sm leading-[1.5] text-muted">Bạn vẫn lập được kế hoạch bằng một trong hai cách:</span>
        <Button href="/app/data-source?mode=sample">Dùng hồ sơ mẫu</Button>
        <Button href="/app/data-source?mode=manual" variant="secondary">Tự nhập 3 con số</Button>
        {!c.shareAggregatesWithAi && (
          <p className="text-xs leading-[1.5] text-muted">Bạn chưa bật mục (2): khung chat AI sẽ ẩn, thay bằng dòng “Bật trợ lý AI trong Cài đặt &gt; Quyền riêng tư”.</p>
        )}
        <Button variant="ghost" size="sm" onClick={() => setSheet(null)}>Quay lại chọn lại</Button>
      </Sheet>
    </Screen>
  );
}
