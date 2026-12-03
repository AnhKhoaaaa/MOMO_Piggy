import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/primitives";
import {
  newIdentifier, plannerApi, type Cashflow, type CashflowScheduleItem,
} from "@/core/api/planner";
import { dateInVietnamese, vnd } from "@/core/format";
import { ErrorNotice, inputClass, NumberField, readInteger, usePlannerAction } from "./shared";

interface ScheduleProps {
  sessionId: string;
  schedule: NonNullable<Cashflow["schedule"]>;
  onSaved: (cashflow: Cashflow) => void;
}

function defaultScheduleDate(item: CashflowScheduleItem | undefined, monthStart: string, endOfMonth: string): string {
  if (item?.dueDate) return item.dueDate;
  if (!item?.lastObservedDate) return "";
  const day = item.lastObservedDate.slice(8, 10);
  const candidate = `${monthStart.slice(0, 8)}${day}`;
  return candidate >= monthStart && candidate <= endOfMonth ? candidate : endOfMonth;
}

function ScheduleEditor({ sessionId, schedule, onSaved, item, onCancel }: ScheduleProps & {
  item?: CashflowScheduleItem;
  onCancel?: () => void;
}) {
  const lastDay = new Date(Number(schedule.month.slice(0, 4)), Number(schedule.month.slice(5, 7)), 0).getDate();
  const endOfMonth = `${schedule.month.slice(0, 8)}${String(lastDay).padStart(2, "0")}`;
  const [newItemId] = useState(() => item ? undefined : `manual-${newIdentifier()}`);
  const [kind, setKind] = useState<"" | CashflowScheduleItem["kind"]>(item?.uncertain && item.settled == null ? "" : item?.kind ?? "BILL");
  const [editingDetails, setEditingDetails] = useState(!item || !item.name?.trim() || !item.amountVnd);
  const [name, setName] = useState(item?.name ?? "");
  const [amount, setAmount] = useState(item ? String(item.amountVnd) : "");
  const [date, setDate] = useState(() => defaultScheduleDate(item, schedule.month, endOfMonth));
  const payday = kind === "PAYDAY";
  const save = usePlannerAction((remove = false) => plannerApi(sessionId).updateSchedule({
    month: schedule.month,
    itemId: item?.id,
    newItemId,
    entry: remove ? null : {
      kind: kind || "BILL", name: name.trim(), amountVnd: readInteger(amount, "Số tiền", 1),
      dueDate: date,
    },
  }));
  async function submit(remove = false) {
    const result = await save.submit(remove);
    if (result) {
      onSaved(result);
      onCancel?.();
    }
  }

  return <form className="mt-3 flex flex-col gap-3" onSubmit={(event) => {
    event.preventDefault();
    if (kind && name.trim() && amount && date) void submit();
  }}>
    {item?.lastObservedDate && <p className="wrap-anywhere text-sm text-muted">
      Giao dịch gần nhất ngày {dateInVietnamese(item.lastObservedDate)}
      {item.memo ? ` · ${item.memo}` : " · Thiếu nội dung"}
    </p>}
    {item && !editingDetails && <Button size="sm" variant="ghost" type="button"
      onClick={() => setEditingDetails(true)}>Sửa thông tin</Button>}
    {(editingDetails || (item?.uncertain && item.settled == null)) && <label className="flex flex-col gap-1.5 text-sm font-semibold">Loại khoản
      <select aria-label="Loại khoản" className={inputClass} required value={kind} onChange={(event) => {
        setKind(event.target.value === "PAYDAY" ? "PAYDAY" : event.target.value === "BILL" ? "BILL" : "");
      }}>
        <option value="">Chọn loại khoản</option>
        <option value="PAYDAY">Khoản thu</option>
        <option value="BILL">Khoản phải trả</option>
      </select>
    </label>}
    {editingDetails && <>
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Tên khoản
      <input className={inputClass} required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
    </label>
    <NumberField label="Số tiền (₫)" value={amount} onChange={setAmount} />
    </>}
    {kind && (
      <label className="flex flex-col gap-1.5 text-sm">
        <span className="flex flex-wrap items-baseline justify-between gap-x-2">
          <span className="font-semibold">{payday ? "Ngày dự kiến nhận" : "Ngày đến hạn"}</span>
          {date && <span aria-hidden className="text-xs text-muted">{dateInVietnamese(date)}</span>}
        </span>
        <input aria-label={payday ? "Ngày dự kiến nhận" : "Ngày đến hạn"}
          className={inputClass} type="date" required min={schedule.month} max={endOfMonth}
          value={date} onChange={(event) => setDate(event.target.value)} />
      </label>
    )}
    <ErrorNotice error={save.error} />
    <div className="flex flex-wrap gap-2">
      <Button size="sm" type="submit" disabled={save.pending || !kind || !name.trim() || !amount || !date}>
        {save.pending ? "Đang lưu…" : "Lưu khoản này"}
      </Button>
      {item && <Button size="sm" type="button" variant="ghost" disabled={save.pending}
        onClick={() => void submit(true)}>{item.settled === null ? "Bỏ qua gợi ý" : "Bỏ khỏi lịch"}</Button>}
      {onCancel && <Button size="sm" type="button" variant="ghost" disabled={save.pending} onClick={onCancel}>Hủy</Button>}
    </div>
  </form>;
}

export function CashflowSchedule(props: ScheduleProps) {
  const [adding, setAdding] = useState(false);
  const [activeId, setActiveId] = useState<string>();
  const [showAll, setShowAll] = useState(false);
  const { schedule } = props;
  const record = usePlannerAction((itemId: string) => plannerApi(props.sessionId).recordSchedule(schedule.month, itemId));
  async function recordItem(itemId: string) {
    const result = await record.submit(itemId);
    if (!result) return;
    setActiveId(undefined);
    props.onSaved(result);
  }
  const pending = schedule.items.filter((item) => item.settled == null);
  const upcoming = schedule.items.filter((item) => item.settled === false);
  const recorded = schedule.items.filter((item) => item.settled === true);
  function itemRow(item: CashflowScheduleItem) {
    const open = item.id === activeId;
    const dateLabel = item.dueDate?.split("-").reverse().join("/");
    const dateText = item.kind === "PAYDAY" ? "Dự kiến nhận" : "Hạn trả";
    const contents = <>
      <strong className="min-w-0 wrap-anywhere">{item.name}</strong>
      <span className="font-semibold tnum">{vnd(item.amountVnd)}</span>
      <span className="col-span-2 text-xs text-muted">{item.settled === true
        ? `${item.kind === "PAYDAY" ? "Đã nhận" : "Đã trả"}${item.settledOn ? ` ngày ${dateInVietnamese(item.settledOn)}` : ""}`
        : dateLabel ? `${dateText} ${dateLabel}` : "Chưa rõ ngày thu chi"}</span>
    </>;
    const rowClass = "grid w-full grid-cols-[minmax(0,1fr)_auto] items-start gap-x-2 gap-y-0.5 py-3 text-left text-sm";
    return <div key={item.id} className="rounded-card border border-line px-3">
      {item.settled === true ? <div className={rowClass}>{contents}</div> : <>
        <button type="button" aria-expanded={open} onClick={() => setActiveId(open ? undefined : item.id)}
          className={rowClass}>{contents}</button>
        {open && <div className="space-y-2 border-t border-line pb-3">
          {item.settled === false && item.dueDate && (
            <Button size="sm" variant="secondary" disabled={record.pending} onClick={() => void recordItem(item.id)}>
              {item.kind === "PAYDAY" ? "Mô phỏng nhận khoản thu" : "Mô phỏng trả khoản này"}
            </Button>
          )}
          <ErrorNotice error={record.error} />
          <ScheduleEditor {...props} item={item} onCancel={() => setActiveId(undefined)} />
        </div>}
      </>}
    </div>;
  }
  return <Card className="flex flex-col gap-3">
    <div><h2 className="font-semibold">Lịch thu chi tháng {schedule.month.slice(5, 7)}/{schedule.month.slice(0, 4)}</h2>
      {schedule.asOf && <p className="mt-1 text-xs text-muted">Đối chiếu giao dịch đến {dateInVietnamese(schedule.asOf)}.</p>}</div>
    {upcoming.length > 0 && <>
      <h3 className="text-sm font-semibold">Chưa thấy giao dịch</h3>
      {upcoming.map(itemRow)}
    </>}
    {pending.length > 0 && <>
      <h3 className="text-sm font-semibold">Cần bổ sung ngày</h3>
      {(showAll ? pending : pending.slice(0, 3)).map(itemRow)}
      {pending.length > 3 && <Button size="sm" variant="ghost" onClick={() => setShowAll(!showAll)}>
        {showAll ? "Thu gọn gợi ý" : `Xem thêm ${pending.length - 3} gợi ý`}
      </Button>}
    </>}
    {recorded.length > 0 && <details className="rounded-card bg-visor-50 p-3">
      <summary className="cursor-pointer text-sm font-semibold">Đã ghi nhận ({recorded.length})</summary>
      <div className="mt-3 flex flex-col gap-2">{recorded.map(itemRow)}</div>
    </details>}
    {adding
      ? <ScheduleEditor {...props} onCancel={() => setAdding(false)} />
      : <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>Thêm khoản vào lịch</Button>}
  </Card>;
}
