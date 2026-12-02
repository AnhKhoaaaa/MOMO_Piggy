import { useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Notice, PillTabs, Sheet } from "@/components/ui/primitives";
import { plannerApi, type Cashflow, type CashflowCategoryGroup, type CashflowCategoryTransaction } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { cn } from "@/lib/cn";
import { ErrorNotice, inputClass, NumberField, PlannerDetails, readInteger, RequestStatus, usePlannerAction, Values } from "./shared";

export const cashflowCategoryNames: Record<string, string> = {
  INCOME_STABLE: "Thu nhập ổn định",
  INCOME_ONEOFF: "Thu một lần",
  EXPENSE_FIXED: "Chi cố định",
  EXPENSE_DINING: "Ăn uống",
  EXPENSE_SHOPPING: "Mua sắm",
  EXPENSE_OTHER: "Chi khác",
  ONE_OFF: "Chi đột xuất",
  UNCATEGORIZED: "Chưa phân loại",
};

const groupKey = ({ direction, category }: Pick<CashflowCategoryGroup, "direction" | "category">) => `${direction}-${category}`;
const editCategories = ["EXPENSE_FIXED", "EXPENSE_DINING", "EXPENSE_SHOPPING", "EXPENSE_OTHER", "ONE_OFF"];

type ExpenseEdit = { tx: CashflowCategoryTransaction; category: string };
type OpenExpense = (expense: ExpenseEdit) => void;

const transferDate = (date: string) => date.split("-").reverse().join("/");

interface CashflowSection {
  title: string;
  groups: CashflowCategoryGroup[];
  note?: string;
  tone?: string;
  showTotal?: boolean;
  singleCategory?: boolean;
  emphasis?: boolean;
}

function CategoryTransactions({ sessionId, group, onEdit }: {
  sessionId: string;
  group: CashflowCategoryGroup;
  onEdit: OpenExpense;
}) {
  const [offset, setOffset] = useState(0);
  const page = useApi(() => plannerApi(sessionId).categoryTransactions(group, offset), [sessionId, groupKey(group), offset]);
  const editable = group.direction === "OUTFLOW" && group.category !== "INTERNAL_TRANSFER";

  return <div className="space-y-3 px-3 py-3">
    <RequestStatus loading={page.loading} error={page.error} retry={page.reload} />
    {!page.loading && !page.error && page.data && (
      <>
        <ul className="divide-y divide-line">
          {page.data.transactions.map((tx) => {
            const expense = { tx, category: group.category };
            const rowClass = "flex min-h-11 min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-2 gap-y-1 px-1 py-2 text-left text-sm";
            const body = <>
              <span className="min-w-0 flex-1 wrap-anywhere">
                {group.category === "INTERNAL_TRANSFER" && <span className="block text-xs text-muted">Nội dung chuyển khoản</span>}
                {tx.memo.trim() || "Không có nội dung"}
                <time className="block text-xs text-muted" dateTime={tx.date}>{group.category === "INTERNAL_TRANSFER" ? "Ngày chuyển " : "Ngày "}{transferDate(tx.date)}</time>
              </span>
              <span className="ml-auto min-w-0 font-semibold wrap-anywhere tnum">{vnd(tx.amountVnd)}</span>
            </>;
            return <li key={tx.txId} className="flex min-w-0 items-start">
              {editable ? (
                <button type="button" className={cn(rowClass, "rounded-field hover:bg-white")} onClick={() => onEdit(expense)} aria-label={`Sửa khoản chi · ${tx.memo || transferDate(tx.date)} · ${vnd(tx.amountVnd)}`}>
                  {body}
                </button>
              ) : <div className={rowClass}>{body}</div>}
            </li>;
          })}
        </ul>
        {page.data.totalCount === 0 && <p className="text-muted">Nhóm này chưa có giao dịch trong kỳ quan sát.</p>}
        {page.data.totalCount > 25 && <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => setOffset(Math.max(0, offset - 25))} disabled={offset === 0}>Trang trước</Button>
          <span className="text-xs text-muted">{offset + 1}–{offset + page.data.transactions.length} / {page.data.totalCount} giao dịch</span>
          <Button size="sm" variant="ghost" onClick={() => setOffset(offset + 25)} disabled={offset + 25 >= page.data.totalCount}>Trang sau</Button>
        </div>}
      </>
    )}
  </div>;
}

function ExpenseEditor({ sessionId, expense, onClose, onSaved }: {
  sessionId: string;
  expense: ExpenseEdit;
  onClose: () => void;
  onSaved: (data: Cashflow, category: string) => void;
}) {
  const [category, setCategory] = useState(expense.category);
  const [amount, setAmount] = useState(String(expense.tx.amountVnd));
  const save = usePlannerAction(plannerApi(sessionId).reviewCashflow);
  const valid = /^\d+$/.test(amount) && Number.isSafeInteger(Number(amount)) && Number(amount) > 0;
  const changed = category !== expense.category || Number(amount) !== expense.tx.amountVnd;
  return <Sheet open label="Sửa khoản chi" onClose={save.pending ? undefined : onClose}>
    <h2 className="text-lg font-semibold">Sửa khoản chi</h2>
    <div className="rounded-field bg-canvas p-3 text-sm">
      <p className="font-semibold wrap-anywhere">{expense.tx.memo.trim() || "Không có nội dung"}</p>
      <time className="text-xs text-muted" dateTime={expense.tx.date}>Ngày {transferDate(expense.tx.date)}</time>
    </div>
    <form className="space-y-3" onSubmit={async (event) => {
      event.preventDefault();
      if (!valid || !changed) return;
      const value = readInteger(amount, "Số tiền", 1);
      const result = await save.submit(expense.tx.txId, category !== expense.category ? category : undefined, value !== expense.tx.amountVnd ? value : undefined);
      if (result) onSaved(result, category);
    }}>
      <NumberField label="Số tiền (₫)" value={amount} onChange={setAmount} />
      {!valid && <p className="text-xs text-danger-700">Nhập số tiền nguyên lớn hơn 0.</p>}
      <label className="flex flex-col gap-1.5 text-sm font-semibold">
        Nhóm chi
        <select value={category} onChange={(event) => setCategory(event.target.value)} className={inputClass}>
          {!editCategories.includes(expense.category) && <option value={expense.category}>{cashflowCategoryNames[expense.category] ?? expense.category}</option>}
          {editCategories.map((option) => <option key={option} value={option}>{cashflowCategoryNames[option]}</option>)}
        </select>
      </label>
      <p className="text-xs text-muted">Điều chỉnh số liệu dùng để tính dòng tiền.</p>
      <ErrorNotice error={save.error} />
      <Button type="submit" disabled={!valid || !changed || save.pending}>{save.pending ? "Đang lưu…" : "Lưu thay đổi"}</Button>
    </form>
  </Sheet>;
}

export function CashflowCategories({ sessionId, breakdown, onUpdate }: {
  sessionId: string;
  breakdown: Cashflow["categoryBreakdown"];
  onUpdate: (data: Cashflow) => void;
}) {
  const [open, setOpen] = useState<string>();
  const [tab, setTab] = useState<"OUTFLOW" | "INFLOW">("OUTFLOW");
  const [editing, setEditing] = useState<ExpenseEdit>();
  const [revision, setRevision] = useState(0);
  const tabsId = useId();
  if (!breakdown) return <Notice tone="info">Nguồn tự nhập chỉ có tổng thu chi. Dùng hồ sơ mẫu hoặc sao kê để xem từng giao dịch.</Notice>;
  const groups = breakdown.groups.filter((group) => group.direction === tab);
  const categories = groups.filter((group) => group.category !== "INTERNAL_TRANSFER");
  const sections: CashflowSection[] = [
    ...(tab === "OUTFLOW" ? [
      { title: "Chi cố định", note: "Các khoản phải trả đều đặn.", tone: "text-visor-700", groups: categories.filter((group) => group.category === "EXPENSE_FIXED"), showTotal: true, singleCategory: true },
      { title: "Chi linh hoạt", note: "Thay đổi theo mức chi mỗi tháng.", tone: "text-pink-700", groups: categories.filter((group) => !["EXPENSE_FIXED", "ONE_OFF", "UNCATEGORIZED"].includes(group.category)), showTotal: true },
      { title: "Chi đột xuất", note: "Ảnh hưởng khoản dư kỳ này.", tone: "text-danger-700", groups: categories.filter((group) => group.category === "ONE_OFF"), showTotal: true, singleCategory: true, emphasis: true },
      { title: "Chưa phân loại", groups: categories.filter((group) => group.category === "UNCATEGORIZED"), showTotal: true, singleCategory: true },
    ] : [{ title: "Khoản thu", groups: categories, showTotal: true }]),
    { title: "Chuyển nội bộ", groups: breakdown.groups.filter((group) => group.category === "INTERNAL_TRANSFER"), note: "Tách riêng khi tính thu chi." },
  ];
  const visibleSections = sections.filter((section) => section.groups.length || section.tone);
  return <div className="flex min-w-0 flex-col gap-3">
    <PillTabs id={tabsId} sharedPanel label="Loại dòng tiền" value={tab} onChange={(value) => { setTab(value); setOpen(undefined); }}
      tabs={[{ value: "OUTFLOW", label: "Chi tiêu" }, { value: "INFLOW", label: "Thu nhập" }]} />
    <div id={`${tabsId}-panel`} role="tabpanel" aria-labelledby={`${tabsId}-tab-${tab}`} className="space-y-3">
      {tab === "OUTFLOW" && <p className="text-xs text-muted">Chạm khoản chi để sửa số tiền hoặc đổi nhóm.</p>}
      <p role="status" className="sr-only">{revision > 0 ? "Đã lưu và cập nhật dòng tiền." : ""}</p>
      {visibleSections.length ? <>
        <p className="text-xs leading-relaxed text-muted">Tổng tháng {breakdown.month.slice(5, 7)}/{breakdown.month.slice(0, 4)}</p>
        {visibleSections.map((section) => (
          <section key={section.title}
            className={cn("rounded-card border border-line bg-white p-3", section.emphasis && "border-dashed border-pink-400 bg-pink-50/40")}>
            <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1">
              <h2 className={cn("text-xs font-semibold uppercase", section.tone)}>{section.title}</h2>
              {section.showTotal && <strong className="ml-auto text-sm wrap-anywhere tnum">{vnd(section.groups.reduce((sum, group) => sum + group.currentMonthVnd, 0))}</strong>}
            </div>
            {section.note && <p className="mt-1 text-xs text-muted">{section.note}</p>}
            {section.groups.length > 0 && <ul className="mt-1 divide-y divide-line">
              {section.groups.map((group) => {
                const key = groupKey(group);
                const expanded = open === key;
                const name = group.category === "INTERNAL_TRANSFER"
                  ? (group.direction === "INFLOW" ? "Tiền vào" : "Tiền ra")
                  : cashflowCategoryNames[group.category] ?? group.category;
                const singleCategory = section.singleCategory;
                const panelId = `${tabsId}-${key}`;
                return <li key={key}>
                  <button type="button" aria-expanded={expanded} aria-controls={panelId} aria-label={singleCategory ? `Xem giao dịch · ${name}` : undefined}
                    onClick={() => setOpen(expanded ? undefined : key)} className="flex min-h-11 w-full flex-wrap items-center justify-between gap-x-2 gap-y-1 rounded-field px-1 py-2 text-left text-sm hover:bg-visor-50">
                    <span className="min-w-0 wrap-anywhere">{singleCategory ? "Xem giao dịch" : name}</span>
                    <span className="ml-auto flex min-w-0 items-center gap-2 text-right font-semibold wrap-anywhere tnum">
                      {!singleCategory && vnd(group.currentMonthVnd)}
                      <span aria-hidden className={cn("piggy-disclosure-chevron size-1.5 shrink-0 rotate-45 border-r-2 border-b-2 border-visor-700", expanded && "rotate-[225deg]")} />
                    </span>
                  </button>
                  <div id={panelId} hidden={!expanded} className="border-t border-line bg-visor-50/50 px-3 pb-1">
                    {expanded && <>
                      <Values rows={[["Bình quân tháng", vnd(group.monthlyAverageVnd)]]} />
                      <CategoryTransactions key={revision} sessionId={sessionId} group={group} onEdit={setEditing} />
                    </>}
                  </div>
                </li>;
              })}
            </ul>}
          </section>
        ))}
      </> : <Notice tone="info">Chưa có giao dịch trong nhóm này.</Notice>}
      <PlannerDetails title="Cách đọc số liệu">
        <p className="text-xs leading-relaxed text-muted">Mỗi thẻ hiển thị tổng trong tháng. Mở nhóm để xem giao dịch và số bình quân trong {breakdown.observedMonthCount} tháng có dữ liệu.</p>
      </PlannerDetails>
    </div>
    {editing && <ExpenseEditor sessionId={sessionId} expense={editing} onClose={() => setEditing(undefined)} onSaved={(data, category) => {
      onUpdate(data);
      setOpen(groupKey({ direction: "OUTFLOW", category }));
      setRevision((last) => last + 1);
      setEditing(undefined);
    }} />}
  </div>;
}
