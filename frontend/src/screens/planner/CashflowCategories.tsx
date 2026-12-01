import { Fragment, useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, PillTabs } from "@/components/ui/primitives";
import { plannerApi, type Cashflow, type CashflowCategoryGroup } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { useApi } from "@/core/useApi";
import { RequestStatus } from "./shared";

const categoryNames: Record<string, string> = {
  INCOME_STABLE: "Thu nhập ổn định",
  INCOME_ONEOFF: "Thu một lần",
  EXPENSE_FIXED: "Chi cố định",
  EXPENSE_DINING: "Ăn uống",
  EXPENSE_SHOPPING: "Mua sắm",
  EXPENSE_OTHER: "Chi khác",
  ONE_OFF: "Chi một lần",
  UNCATEGORIZED: "Chưa phân loại",
};

const groupKey = ({ direction, category }: CashflowCategoryGroup) => `${direction}-${category}`;

function CategoryTransactions({ sessionId, group }: { sessionId: string; group: CashflowCategoryGroup }) {
  const [offset, setOffset] = useState(0);
  const page = useApi(() => plannerApi(sessionId).categoryTransactions(group, offset), [sessionId, groupKey(group), offset]);

  return <div className="space-y-3 px-3 py-3">
    <RequestStatus loading={page.loading} error={page.error} retry={page.reload} />
    {!page.loading && !page.error && page.data && (
      <>
        <ul className="divide-y divide-line">
          {page.data.transactions.map((tx) => <li key={tx.txId} className="flex justify-between gap-3 py-2">
            <span className="min-w-0 wrap-anywhere">
              {tx.memo || "Thiếu nội dung"}
              <time className="block text-xs text-muted" dateTime={tx.date}>{tx.date.split("-").reverse().join("/")}</time>
            </span>
            <span className="shrink-0 font-semibold tnum">{vnd(tx.amountVnd)}</span>
          </li>)}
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

export function CashflowCategories({ sessionId, breakdown, detail }: {
  sessionId: string;
  breakdown: Cashflow["categoryBreakdown"];
  detail?: boolean;
}) {
  const [open, setOpen] = useState<string>();
  const [tab, setTab] = useState("OUTFLOW");
  const detailId = useId();
  const groups = breakdown?.groups ?? [];
  const sections = [
    { title: "Khoản thu", groups: groups.filter((group) => group.direction === "INFLOW" && group.category !== "INTERNAL_TRANSFER") },
    { title: "Khoản chi", groups: groups.filter((group) => group.direction === "OUTFLOW" && group.category !== "INTERNAL_TRANSFER") },
    { title: "Chuyển nội bộ", groups: groups.filter((group) => group.category === "INTERNAL_TRANSFER") },
  ].filter((section) => !detail || section.title === "Chuyển nội bộ" ||
    section.title === (tab === "INFLOW" ? "Khoản thu" : "Khoản chi"));

  return <div className="flex flex-col gap-2">
    {detail && breakdown && <PillTabs label="Loại dòng tiền" value={tab} onChange={setTab}
      tabs={[{value:"OUTFLOW",label:"Chi tiêu"},{value:"INFLOW",label:"Thu nhập"}]} />}
    <Card className="flex flex-col gap-2">
    <h2 className="font-semibold">Thu chi theo danh mục</h2>
    {!breakdown ? <p className="text-sm text-muted">Nguồn nhập tay chỉ có số tổng hợp. Hãy dùng sao kê hoặc hồ sơ mô phỏng để xem từng giao dịch.</p>
      : !groups.length ? <p className="text-sm text-muted">Chưa có giao dịch trong cửa sổ phân tích.</p>
      : <>
        <p className="text-xs text-muted">
          “Tháng này” là tiền đã thu hoặc chi trong tháng {breakdown.month.slice(5, 7)}/{breakdown.month.slice(0, 4)} tính đến hôm nay. “Bình quân” là tổng chia cho {breakdown.observedMonthCount} tháng có dữ liệu, kể cả tháng này nếu có giao dịch.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="border-b border-line text-xs text-muted">
              <tr>
                <th scope="col" className="py-2 text-left">Danh mục</th>
                <th scope="col" className="px-2 py-2 text-right">Tháng này</th>
                <th scope="col" className="py-2 text-right">Bình quân tháng</th>
              </tr>
            </thead>
            {sections.filter((section) => section.groups.length).map((section) => <tbody key={section.title}>
              <tr className="bg-paper"><th scope="rowgroup" colSpan={3} className="py-2 text-left">{section.title}</th></tr>
              {section.groups.map((group) => {
                const key = groupKey(group);
                const expanded = open === key;
                const name = group.category === "INTERNAL_TRANSFER"
                  ? (group.direction === "INFLOW" ? "Tiền vào" : "Tiền ra")
                  : categoryNames[group.category] ?? group.category;
                return <Fragment key={key}>
                  <tr className="border-b border-line">
                    <th scope="row" className="py-2 text-left">
                      <button type="button" className="cursor-pointer text-left underline underline-offset-2"
                        aria-expanded={expanded} aria-controls={expanded ? detailId : undefined}
                        onClick={() => setOpen(expanded ? undefined : key)}>{name}</button>
                    </th>
                    <td className="whitespace-nowrap px-2 py-2 text-right tnum">{vnd(group.currentMonthVnd)}</td>
                    <td className="whitespace-nowrap py-2 text-right tnum">{vnd(group.monthlyAverageVnd)}</td>
                  </tr>
                  {expanded && <tr id={detailId} className="border-b border-line"><td colSpan={3}>
                    <CategoryTransactions key={`${group.transactionCount}-${group.currentMonthVnd}-${group.monthlyAverageVnd}`}
                      sessionId={sessionId} group={group} />
                  </td></tr>}
                </Fragment>;
              })}
            </tbody>)}
          </table>
        </div>
      </>}
    </Card>
  </div>;
}
