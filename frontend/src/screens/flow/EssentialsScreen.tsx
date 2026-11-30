"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { EssentialItem } from "@/core/types";
import { api } from "@/core/api";
import { useApi, useDebouncedApi } from "@/core/useApi";
import { dec, digitsOnly, num, shortVnd } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { GripIcon, LockIcon } from "@/components/ui/icons";
import { Checkbox, InfoDot, Loading, PillTabs } from "@/components/ui/primitives";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

type Tab = EssentialItem["tab"];
const COPY: Record<Tab, { hint: string; inLabel: string; outLabel: string; inHelp: string; outHelp: string }> = {
  spend: {
    hint: "Kéo thẻ giữa 2 cột hoặc chạm để sửa. Quỹ tạm tính dùng N mặc định 6,0 (bước sau sẽ chỉnh).",
    inLabel: "THIẾT YẾU", outLabel: "KHÔNG THIẾT YẾU",
    inHelp: "Thiết yếu là khoản bạn vẫn phải trả để sống nếu mất thu nhập: nhà ở, điện nước, viễn thông, thực phẩm cơ bản, y tế, bảo hiểm, đi lại cơ bản, trả nợ tối thiểu. Tổng này là E, dùng để tính quỹ khẩn cấp.",
    outHelp: "Không thiết yếu là khoản có thể tạm dừng khi khó khăn: ăn ngoài, mua sắm, giải trí, du lịch, đầu tư. Không tính vào quỹ khẩn cấp.",
  },
  liquid: {
    hint: "Kéo thẻ số dư vào hoặc ra vùng Tính. Chạm để sửa số tiền.",
    inLabel: "VÙNG TÍNH", outLabel: "KHÔNG TÍNH",
    inHelp: "Chỉ gồm tiền rút được ngay mà không hao hụt gốc: Túi Thần Tài, tiền gửi rút ngay, số dư ví nhàn rỗi. Tiền đã gắn cho mục tiêu không tính.",
    outHelp: "Khoản nằm ở đây không được tính vào tỷ số thanh khoản.",
  },
};

/** 06 · Chi tiêu thiết yếu (US4.02) — 2.1 Thiết yếu | Không thiết yếu; 2.2 Tài sản thanh khoản. */
export function EssentialsScreen() {
  const init = useApi(api.emergency.essentials);
  if (!init.data)
    return (
      <Screen>
        <ScreenHeader title="Quỹ khẩn cấp · số liệu" subtitle="Bước 1/2 · Xác nhận số liệu" back="/app/goal/form" />
        <Loading lines={6} />
      </Screen>
    );
  return <EssentialsEditor initial={init.data} />;
}

function EssentialsEditor({ initial }: { initial: EssentialItem[] }) {
  const router = useRouter();
  const [items, setItems] = useState<EssentialItem[]>(initial);
  const seq = useRef(0);
  const [tab, setTab] = useState<Tab>("spend");
  const [editing, setEditing] = useState<string | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [open, setOpen] = useState<{ in: boolean; out: boolean }>({ in: false, out: false });
  const [checked, setChecked] = useState(false);

  const ev = useDebouncedApi(items, api.emergency.evaluate, 120).data;

  const upd = (id: string, patch: Partial<EssentialItem>) => setItems(items.map((x) => (x.id === id ? { ...x, ...patch } : x)));
  const add = (included: boolean) => {
    const id = `new-${++seq.current}`;
    setItems([...items, { id, tab: "spend", name: "Khoản chi mới", amount: 500_000, original: 500_000, included, originallyIncluded: included, addedByUser: true }]);
    setEditing(id);
  };
  const mine = items.filter((x) => x.tab === tab && !x.locked);
  const locked = items.filter((x) => x.tab === tab && x.locked);
  const c = COPY[tab];
  const E = ev?.essentialMonthly ?? 0;

  const column = (inCol: boolean) => {
    const list = mine.filter((x) => x.included === inCol);
    const sum = list.reduce((a, x) => a + x.amount, 0);
    return (
      <section
        aria-label={inCol ? c.inLabel : c.outLabel}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); if (dragging) upd(dragging, { included: inCol }); setDragging(null); }}
        className={cn("flex flex-col rounded-card px-3.5 py-3", inCol ? "bg-white" : "border-2 border-dashed border-pink-400 bg-[#FFF7FA]", dragging && "outline-2 outline-dashed outline-visor-200")}
      >
        <div className="flex items-center justify-between">
          <span className="flex items-center gap-2">
            <span className={cn("text-xs font-bold", inCol ? "text-visor-700" : "text-pink-700")}>{inCol ? c.inLabel : c.outLabel}</span>
            <InfoDot symbol="?" label="Giải thích nhóm này" tone={inCol ? "visor" : "pink"} onClick={() => setOpen({ ...open, [inCol ? "in" : "out"]: !open[inCol ? "in" : "out"] })} />
          </span>
          <span className="tnum text-[13px] font-bold">{num(sum)} ₫</span>
        </div>
        {open[inCol ? "in" : "out"] && <span className="mt-1.5 rounded-lg bg-visor-50 p-2 text-xs leading-[1.5]">{inCol ? c.inHelp : c.outHelp}</span>}
        {list.map((it) => {
          const edited = !it.addedByUser && it.amount !== it.original;
          const warn = tab === "spend" && it.included && !it.originallyIncluded;
          return editing === it.id ? (
            <div key={it.id} className="my-1 flex flex-col gap-2.5 rounded-field bg-visor-50 p-3">
              <div className="flex items-center gap-2.5 text-sm"><GripIcon /><span className="flex-1 font-semibold">{it.name}</span><span className="tnum font-semibold">{num(it.amount)} ₫</span></div>
              <label className="flex flex-col gap-1 text-xs font-medium">Tên khoản
                <input value={it.name} onChange={(e) => upd(it.id, { name: e.target.value })} className="h-10 rounded-btn border border-line bg-white px-3 text-sm" />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium">Số tiền (số nguyên ≥ 0)
                <input inputMode="numeric" value={num(it.amount)} onChange={(e) => upd(it.id, { amount: Number(digitsOnly(e.target.value) || 0) })} className="tnum h-10 rounded-btn border border-line bg-white px-3 text-sm" />
              </label>
              <div className="flex flex-wrap gap-1.5">
                <button type="button" onClick={() => upd(it.id, { included: !it.included })} className="h-8 rounded-full border border-visor-200 bg-white px-3 text-xs font-semibold">Chuyển sang cột kia</button>
                <button type="button" onClick={() => { setItems(items.filter((y) => y.id !== it.id)); setEditing(null); }} className="h-8 rounded-full border border-danger-300 bg-white px-3 text-xs font-semibold text-danger-700">Xóa khoản này</button>
                <button type="button" onClick={() => setEditing(null)} className="h-8 rounded-full bg-ink px-3 text-xs font-semibold text-white">Xong</button>
              </div>
            </div>
          ) : (
            <div key={it.id} className="border-b border-line last:border-0">
              <button type="button" draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", it.id); setDragging(it.id); }} onDragEnd={() => setDragging(null)}
                onClick={() => setEditing(it.id)} className="flex min-h-11 w-full items-center gap-2.5 py-1.5 text-left text-sm">
                <GripIcon />
                <span className="flex flex-1 flex-col">
                  {it.name}
                  {edited && <span className="text-[11px] font-semibold text-visor-700">Đã sửa · gốc {num(it.original)} ₫</span>}
                </span>
                <span className="tnum font-semibold">{num(it.amount)} ₫</span>
              </button>
              {warn && <span className="mb-1.5 block text-[11px] font-medium text-warn-700">Khoản này thường có thể cắt khi mất thu nhập</span>}
            </div>
          );
        })}
        {!inCol && tab === "liquid" && list.length === 0 && <span className="py-2 text-xs leading-[1.5] text-muted">Kéo thẻ vào đây nếu khoản đó không rút ngay được mà không mất gốc.</span>}
        {tab === "spend" && <button type="button" onClick={() => add(inCol)} className="mt-1.5 h-9 rounded-btn border border-dashed border-visor-200 text-[13px] font-semibold text-visor-700">+ Thêm khoản</button>}
        {!inCol && locked.map((l) => (
          <div key={l.id} aria-disabled className="mt-1.5 flex items-center gap-2.5 rounded-btn bg-white/70 p-2.5 text-sm opacity-60">
            <LockIcon size={16} />
            <span className="flex flex-1 flex-col">{l.name}<span className="text-[11px] text-muted">Đã gắn nhãn mục tiêu, không kéo vào được</span></span>
            <span className="tnum">{num(l.amount)} ₫</span>
          </div>
        ))}
      </section>
    );
  };

  return (
    <Screen>
      <ScreenHeader title="Quỹ khẩn cấp · số liệu" subtitle="Bước 1/2 · Xác nhận số liệu" back="/app/goal/form" />
      <ScreenBody>
        <PillTabs label="Bước nhập" value={tab} onChange={(v) => { setTab(v); setEditing(null); }} tabs={[{ value: "spend", label: "2.1 Chi thiết yếu" }, { value: "liquid", label: "2.2 Tài sản thanh khoản" }]} />
        <div aria-live="polite" className="grid grid-cols-3 gap-2 rounded-card bg-ink p-3.5 text-white">
          <span className="flex flex-col text-[11px] text-visor-200">Chi thiết yếu (E)<strong className="tnum text-[15px] font-semibold text-white">{ev ? shortVnd(ev.essentialMonthly) : "…"}</strong></span>
          <span className="flex flex-col text-[11px] text-visor-200">Quỹ tạm tính<strong className="tnum text-[15px] font-semibold text-white">{ev ? shortVnd(ev.provisionalFund) : "…"}</strong></span>
          <span className="flex flex-col text-[11px] text-visor-200">Tỷ số thanh khoản<strong className="text-[15px] font-semibold text-white">{ev ? dec(ev.liquidityRatio) : "…"} tháng</strong></span>
        </div>
        <span className="px-1 text-xs leading-[1.45] text-muted">{c.hint}</span>
        {column(true)}
        {column(false)}
        {tab === "liquid" && <p className="text-xs leading-[1.5] text-muted">Tỷ số thanh khoản dùng tất cả tiền rút ngay, còn trạng thái đủ quỹ chỉ tính Túi Thần Tài.</p>}
      </ScreenBody>
      <BottomBar>
        {ev && E === 0 && <span role="alert" className="text-xs font-medium text-danger-700">Chi tiêu thiết yếu phải lớn hơn 0</span>}
        <Checkbox checked={checked} onChange={setChecked} className="text-sm leading-[1.45]">Tôi đã tự kiểm tra lại chi thiết yếu và tài sản thanh khoản</Checkbox>
        <Button disabled={!(checked && E > 0)} onClick={async () => { await api.emergency.confirm(items); router.push("/app/emergency/fund"); }}>
          Xác nhận số liệu
        </Button>
      </BottomBar>
    </Screen>
  );
}
