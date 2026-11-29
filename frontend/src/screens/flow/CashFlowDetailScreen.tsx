"use client";
import { useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import type { CashflowBreakdown, SpendGroup, SpendItem } from "@/core/types";
import { api } from "@/core/api";
import { useApi, useDebouncedApi, useMutation } from "@/core/useApi";
import { num } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button } from "@/components/ui/Button";
import { GripIcon } from "@/components/ui/icons";
import { InfoDot, Loading, PillTabs } from "@/components/ui/primitives";
import { BottomBar, Mascot, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

const GROUPS: { key: SpendGroup; title: string; short: string; help: string; hint: string; tone: string; box: string }[] = [
  { key: "fixed", title: "CHI CỐ ĐỊNH", short: "Lặp lại đều, khó cắt giảm", hint: "Tính mỗi tháng vào khoản dư nền", tone: "text-visor-700",
    help: "Khoản phải trả gần như bằng nhau mỗi tháng và khó cắt ngay, ví dụ tiền nhà, điện nước, internet, trả góp, học phí. Piggy trừ đủ mỗi tháng.", box: "bg-white" },
  { key: "flex", title: "CHI LINH HOẠT", short: "Thay đổi theo thói quen", hint: "Dùng trung vị 3 tháng của nhóm này", tone: "text-pink-700",
    help: "Khoản thay đổi theo thói quen và có thể tăng giảm, ví dụ ăn uống, đi lại, mua sắm, giải trí. Piggy lấy mức ở giữa của 3 tháng gần nhất.", box: "bg-white" },
  { key: "shock", title: "CHI ĐỘT XUẤT · CHỈ THÁNG NÀY", short: "Không ảnh hưởng khoản dư nền", hint: "Chỉ trừ vào khoản dư kỳ này", tone: "text-danger-700",
    help: "Khoản bất thường chỉ xảy ra một lần, ví dụ sửa xe, khám bệnh. Chỉ trừ vào khoản dư kỳ này, không làm giảm khoản dư nền.", box: "border-2 border-dashed border-pink-400 bg-[#FFF7FA]" },
];
const NAMES: Record<SpendGroup, string> = { fixed: "Cố định", flex: "Linh hoạt", shock: "Đột xuất" };

/** 03b · Cách Piggy tính dòng tiền — kéo thả giữa nhóm, sửa tên/số tiền, sửa thu nhập 3 tháng. */
export function CashFlowDetailScreen() {
  const initial = useApi(api.cashflow.breakdown);
  if (!initial.data)
    return (
      <Screen>
        <ScreenHeader title="Cách Piggy tính dòng tiền" back="/app/cash-flow" />
        <Loading lines={5} />
      </Screen>
    );
  return <CashFlowEditor initial={initial.data} />;
}

function CashFlowEditor({ initial }: { initial: CashflowBreakdown }) {
  const router = useRouter();
  const [b, setB] = useState<CashflowBreakdown>(initial);
  const seq = useRef(0);
  const [tab, setTab] = useState<"spend" | "income">("spend");
  const [editing, setEditing] = useState<string | null>(null);
  const [help, setHelp] = useState<SpendGroup | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const save = useMutation(api.cashflow.save);

  const calc = useDebouncedApi(b, api.cashflow.recalc, 150);
  const r = calc.data;

  const upd = (id: string, patch: Partial<SpendItem>) => {
    setDirty(true);
    setB({ ...b, items: b.items.map((x) => (x.id === id ? { ...x, ...patch } : x)) });
  };
  const add = (group: SpendGroup) => {
    const id = `new-${++seq.current}`;
    setDirty(true);
    setEditing(id);
    setB({ ...b, items: [...b.items, { id, name: "Khoản chi mới", amount: 500_000, group }] });
  };
  const remove = (id: string) => {
    setDirty(true);
    setEditing(null);
    setB({ ...b, items: b.items.filter((x) => x.id !== id) });
  };
  const maxMonth = useMemo(() => Math.max(...b.months.map((m) => m.amount), 1), [b]);

  return (
    <Screen>
      <ScreenHeader title="Cách Piggy tính dòng tiền" back="/app/cash-flow" />
      <ScreenBody>
        <div aria-live="polite" className="flex flex-col gap-2 rounded-[20px] bg-ink p-4 text-white">
          <div className="grid grid-cols-2 gap-3">
            <span className="flex flex-col text-xs text-visor-200">Khoản dư nền<strong className="tnum text-xl font-semibold text-white">{r ? `${num(r.baseSurplus)} ₫` : "…"}</strong></span>
            <span className="flex flex-col text-xs text-visor-200">Khoản dư kỳ này<strong className="tnum text-xl font-semibold text-white">{r ? `${num(r.periodSurplus)} ₫` : "…"}</strong></span>
          </div>
          {r && (
            <span className="text-xs leading-[1.5] text-visor-200">
              {num(r.medianIncome)} thu nhập chuẩn − {num(r.sums.fixed)} cố định − {num(r.sums.flex)} linh hoạt, làm tròn xuống. Kỳ này trừ thêm {num(r.sums.shock)} đột xuất.
            </span>
          )}
        </div>

        <PillTabs label="Loại số liệu" value={tab} onChange={(v) => { setTab(v); setEditing(null); }} tabs={[{ value: "spend", label: "Chi tiêu" }, { value: "income", label: "Thu nhập" }]} />

        {tab === "spend" ? (
          <>
            <span className="text-xs leading-[1.45] text-muted">Kéo khoản chi sang nhóm khác nếu Piggy xếp chưa đúng. Chạm để sửa số tiền.</span>
            {GROUPS.map((g) => (
              <section
                key={g.key}
                aria-label={g.title}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => { e.preventDefault(); if (dragging) upd(dragging, { group: g.key }); setDragging(null); }}
                className={cn("flex flex-col rounded-card px-3.5 py-3", g.box, dragging && "outline-2 outline-dashed outline-visor-200")}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2">
                    <span className={cn("text-xs font-bold", g.tone)}>{g.title}</span>
                    <InfoDot symbol="?" label="Giải thích nhóm này" onClick={() => setHelp(help === g.key ? null : g.key)} tone={g.key === "shock" ? "danger" : g.key === "flex" ? "pink" : "visor"} />
                  </span>
                  <span className="tnum text-[13px] font-bold">{r ? num(r.sums[g.key]) : "…"} ₫</span>
                </div>
                <span className={cn("mt-1 text-[11px] leading-[1.45] text-muted", help === g.key && "rounded-lg bg-visor-50 p-2 text-xs text-ink")}>
                  {help === g.key ? g.help : g.short}
                </span>
                {b.items.filter((x) => x.group === g.key).map((it) =>
                  editing === it.id ? (
                    <div key={it.id} className="my-1 flex flex-col gap-2.5 rounded-field bg-visor-50 p-3">
                      <div className="flex items-center gap-2.5 text-sm"><GripIcon /><span className="flex-1 font-semibold">{it.name}</span><span className="tnum font-semibold">{num(it.amount)} ₫</span></div>
                      <label className="flex flex-col gap-1 text-xs font-medium">Tên khoản chi
                        <input value={it.name} onChange={(e) => upd(it.id, { name: e.target.value })} className="h-10 rounded-btn border border-line bg-white px-3 text-sm" />
                      </label>
                      <label className="flex flex-col gap-1 text-xs font-medium"><span className="sr-only">Số tiền {it.name}</span>
                        <input type="range" min={0} max={Math.max(5_000_000, it.amount * 2)} step={50_000} value={it.amount} onChange={(e) => upd(it.id, { amount: Number(e.target.value) })} className="accent-ink" />
                      </label>
                      <span className="text-[11px] text-muted">{g.hint}</span>
                      <div className="flex flex-wrap gap-1.5">
                        {GROUPS.filter((o) => o.key !== g.key).map((o) => (
                          <button key={o.key} type="button" onClick={() => upd(it.id, { group: o.key })} className="h-8 rounded-full border border-visor-200 bg-white px-3 text-xs font-semibold">Chuyển sang {NAMES[o.key]}</button>
                        ))}
                        <button type="button" onClick={() => remove(it.id)} className="h-8 rounded-full border border-danger-300 bg-white px-3 text-xs font-semibold text-danger-700">Xóa khoản này</button>
                        <button type="button" onClick={() => setEditing(null)} className="h-8 rounded-full bg-ink px-3 text-xs font-semibold text-white">Xong</button>
                      </div>
                    </div>
                  ) : (
                    <button
                      key={it.id}
                      type="button"
                      draggable
                      onDragStart={(e) => { e.dataTransfer.setData("text/plain", it.id); setDragging(it.id); }}
                      onDragEnd={() => setDragging(null)}
                      onClick={() => setEditing(it.id)}
                      className="flex h-10 items-center gap-2.5 border-b border-line text-left text-sm last-of-type:border-0"
                    >
                      <GripIcon /><span className="flex-1">{it.name}</span><span className="tnum font-semibold">{num(it.amount)} ₫</span>
                    </button>
                  ),
                )}
                <button type="button" onClick={() => add(g.key)} className="mt-1.5 h-9 rounded-btn border border-dashed border-visor-200 text-[13px] font-semibold text-visor-700">+ Thêm khoản chi</button>
              </section>
            ))}
          </>
        ) : (
          <>
            <div className="flex flex-col gap-2 rounded-card bg-white p-3.5">
              <span className="text-xs font-bold text-visor-700">THU NHẬP 3 THÁNG GẦN NHẤT</span>
              {b.months.map((m) =>
                editing === m.id ? (
                  <div key={m.id} className="flex flex-col gap-2 rounded-field bg-visor-50 p-3">
                    <div className="flex justify-between text-sm font-semibold"><span>{m.label}</span><span className="tnum">{num(m.amount)} ₫</span></div>
                    <label><span className="sr-only">Thu nhập {m.label}</span>
                      <input type="range" min={0} max={35_000_000} step={500_000} value={m.amount} className="w-full accent-ink"
                        onChange={(e) => { setDirty(true); setB({ ...b, months: b.months.map((y) => (y.id === m.id ? { ...y, amount: Number(e.target.value) } : y)) }); }} />
                    </label>
                    {m.note && <span className="text-[11px] text-muted">{m.note}</span>}
                  </div>
                ) : (
                  <button key={m.id} type="button" onClick={() => setEditing(m.id)} className="flex items-center gap-3 py-1.5 text-left text-sm">
                    <span className="w-16">{m.label}</span>
                    <span className="h-2.5 flex-1 overflow-hidden rounded-full bg-visor-50">
                      <span className={cn("block h-full rounded-full", r?.medianMonthId === m.id ? "bg-pink-400" : "bg-visor-200")} style={{ width: `${(m.amount / maxMonth) * 100}%` }} />
                    </span>
                    <span className="tnum w-24 text-right font-semibold">{num(m.amount)} ₫</span>
                  </button>
                ),
              )}
            </div>
            <div className="flex items-center gap-3 rounded-card bg-pink-25 p-3.5">
              <Mascot expression="thinking" size={56} />
              <span className="text-[13px] leading-[1.5]">
                Piggy xếp 3 tháng từ thấp đến cao và lấy <strong>tháng ở giữa</strong> ({r ? num(r.medianIncome) : "…"} ₫). Nhờ vậy một tháng thưởng cao không làm kế hoạch quá lạc quan.
              </span>
            </div>
            <span className="text-xs leading-[1.45] text-muted">Chạm vào một tháng để sửa nếu Piggy tính nhầm khoản không phải thu nhập (ví dụ tiền bạn bè trả lại).</span>
          </>
        )}
      </ScreenBody>
      <BottomBar className="flex-row">
        {dirty && (
          <Button variant="secondary" className="w-auto px-5" onClick={() => { setB(initial); setDirty(false); setEditing(null); }}>
            Khôi phục
          </Button>
        )}
        <Button onClick={async () => { await save.run(b); router.push("/app/cash-flow"); }} disabled={save.pending}>
          Lưu và quay lại
        </Button>
      </BottomBar>
    </Screen>
  );
}
