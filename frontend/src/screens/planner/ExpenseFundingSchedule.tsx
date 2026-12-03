import Link from "next/link";
import type { FundingScheduleEvent } from "@/core/api/expense";
import { dateInVietnamese, vnd } from "@/core/format";
import { PlannerDetails } from "./shared";

function scheduleStatus(item: FundingScheduleEvent) {
  const income = item.kind === "PAYDAY";
  switch (item.status) {
    case "POSTED":
      return `${income ? "Đã nhận" : "Đã trả"}${item.recordedOn ? ` · ${dateInVietnamese(item.recordedOn)}` : ""}`;
    case "UNVERIFIED":
      return income ? "Chưa xác định ngày nhận" : "Cần bổ sung hạn trả";
    case "OVERDUE":
      return `${income ? "Quá ngày nhận · Chưa thấy giao dịch" : "Quá hạn trả"}${item.dueDate ? ` · ${dateInVietnamese(item.dueDate)}` : ""}`;
    default:
      return `${income ? "Chưa nhận · Dự kiến" : "Chưa trả · Đến hạn"}${item.dueDate ? ` ${dateInVietnamese(item.dueDate)}` : ""}`;
  }
}

export function ExpenseFundingSchedule({ events, dependsOnExpectedIncome, scheduleHref }: {
  events?: FundingScheduleEvent[];
  dependsOnExpectedIncome?: boolean;
  scheduleHref: string;
}) {
  if (!events?.length) return null;
  const ordered = [...events].sort((a, b) =>
    (a.dueDate ?? a.recordedOn ?? "").localeCompare(b.dueDate ?? b.recordedOn ?? ""),
  );
  const inflows = ordered.filter((item) => item.kind === "PAYDAY");
  const next = inflows.find((item) => item.status === "EXPECTED");
  const received = inflows.reduce((total, item) => total + (item.status === "POSTED" ? item.amountVnd : 0), 0);
  return <div className="space-y-2 text-xs">
    {received > 0 && <p>Đã nhận theo lịch <strong>{vnd(received)}</strong></p>}
    {next && <p>{next.name} · {scheduleStatus(next)} · <strong>{vnd(next.amountVnd)}</strong></p>}
    {dependsOnExpectedIncome && (
      <p className="rounded-field bg-warn-50 p-2.5 text-warn-700">
        Phương án này dựa vào khoản thu về đúng lịch để trả hóa đơn sau đó.
      </p>
    )}
    <PlannerDetails title="Đối chiếu khoản thu và hóa đơn">
      <ul className="divide-y divide-line">
        {ordered.map((item) => (
          <li key={item.id} className="flex flex-wrap justify-between gap-x-3 gap-y-1 py-2">
            <div className="min-w-0">
              <p className="font-semibold wrap-anywhere">{item.name}</p>
              <p className="text-muted">{scheduleStatus(item)}</p>
            </div>
            <strong className="tnum">{vnd(item.amountVnd)}</strong>
          </li>
        ))}
      </ul>
      <Link href={scheduleHref} className="inline-flex min-h-9 items-center font-semibold underline">Mở lịch thu chi</Link>
    </PlannerDetails>
  </div>;
}
