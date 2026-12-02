import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/primitives";
import {
  newIdentifier, plannerApi, type Cashflow, type CashflowScheduleItem,
} from "@/core/api/planner";
import { vnd } from "@/core/format";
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
  const [settled, setSettled] = useState(item?.settled == null ? "" : String(item.settled));
  const payday = kind === "PAYDAY";
  const save = usePlannerAction((remove = false) => plannerApi(sessionId).updateSchedule({
    month: schedule.month,
    itemId: item?.id,
    newItemId,
    entry: remove ? null : {
      kind: kind || "BILL", name: name.trim(), amountVnd: readInteger(amount, "Số tiền", 1),
      dueDate: date, settled: settled === "true",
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
    if (kind && name.trim() && date && settled !== "") void submit();
  }}>
    {item?.lastObservedDate && <p className="wrap-anywhere text-sm text-muted">
      Sao kê ngày {item.lastObservedDate} · {vnd(item.amountVnd)}
      {item.memo ? ` · ${item.memo}` : " · Thiếu nội dung"}
    </p>}
    {item && !editingDetails && <Button size="sm" variant="ghost" type="button"
      onClick={() => setEditingDetails(true)}>Sửa tên, số tiền hoặc loại khoản</Button>}
    {(editingDetails || (item?.uncertain && item.settled == null)) && <label className="flex flex-col gap-1.5 text-sm font-semibold">Đây là khoản thu hay khoản phải trả?
      <select className={inputClass} required value={kind} onChange={(event) => {
        setKind(event.target.value === "PAYDAY" ? "PAYDAY" : event.target.value === "BILL" ? "BILL" : "");
        setSettled("");
      }}>
        <option value="">Chọn loại khoản</option>
        <option value="PAYDAY">Lương hoặc khoản thu dự kiến</option>
        <option value="BILL">Hóa đơn hoặc khoản phải trả</option>
      </select>
    </label>}
    {editingDetails && <>
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Tên khoản
      <input className={inputClass} required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
    </label>
    <NumberField label="Số tiền (VND)" value={amount} onChange={setAmount} />
    </>}
    {kind && <><label className="flex flex-col gap-1.5 text-sm font-semibold">{payday ? "Ngày dự kiến nhận" : "Ngày đến hạn"}
      <input className={inputClass} type="date" required min={schedule.month} max={endOfMonth} value={date} onChange={(event) => setDate(event.target.value)} />
    </label></>}
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Trạng thái tháng này
      <select className={inputClass} required value={settled} onChange={(event) => setSettled(event.target.value)}>
        <option value="">Chọn trạng thái</option>
        <option value="false">{payday ? "Chưa nhận" : "Chưa trả"}</option>
        <option value="true">{payday ? "Đã nhận" : "Đã trả"}</option>
      </select>
    </label>
    <ErrorNotice error={save.error} />
    <div className="flex flex-wrap gap-2">
      <Button size="sm" type="submit" disabled={save.pending || !kind || !name.trim() || !amount || !date || settled === ""}>
        {save.pending ? "Đang lưu…" : "Xác nhận khoản này"}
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
  const pending = schedule.items.filter((item) => item.settled == null);
  const confirmed = schedule.items.filter((item) => item.settled != null);
  function itemRow(item: CashflowScheduleItem) {
    const open = item.id === activeId;
    const dateLabel = item.dueDate?.split("-").reverse().join("/");
    return <div key={item.id} className="rounded-card border border-line px-3">
      <button type="button" aria-expanded={open} onClick={() => setActiveId(open ? undefined : item.id)}
        className="flex w-full items-start justify-between gap-2 py-3 text-left text-sm">
        <span className="min-w-0 wrap-anywhere"><strong className="block">{item.name}</strong>
          <span className="text-xs text-muted">{item.settled == null
            ? dateLabel ? `Ngày gợi ý ${dateLabel} · Chọn trạng thái`
              : item.uncertain ? "Chọn loại khoản, ngày và trạng thái" : "Chọn ngày và trạng thái"
            : `${dateLabel} · ${item.kind === "PAYDAY" ? (item.settled ? "Đã nhận" : "Chưa nhận") : (item.settled ? "Đã trả" : "Chưa trả")}`}</span>
        </span>
        <span className="shrink-0 font-semibold">{vnd(item.amountVnd)}</span>
      </button>
      {open && <div className="border-t border-line pb-3"><ScheduleEditor {...props} item={item} onCancel={() => setActiveId(undefined)} /></div>}
    </div>;
  }
  return <Card className="flex flex-col gap-3">
    <div><h2 className="font-semibold">Lịch thu chi tháng {schedule.month.slice(5, 7)}/{schedule.month.slice(0, 4)}</h2>
      <p className="mt-1 text-xs text-muted">Piggy dùng khoản đã xác nhận để chừa tiền cần trả trước khi góp.</p></div>
    <h3 className="text-sm font-semibold">Cần bạn xác nhận ({pending.length})</h3>
    {pending.length === 0 && <p className="text-xs text-muted">Không có gợi ý nào đang chờ.</p>}
    {(showAll ? pending : pending.slice(0, 3)).map(itemRow)}
    {pending.length > 3 && <Button size="sm" variant="ghost" onClick={() => setShowAll(!showAll)}>
      {showAll ? "Thu gọn gợi ý" : `Xem thêm ${pending.length - 3} gợi ý`}
    </Button>}
    {confirmed.length > 0 && <details className="rounded-card bg-visor-50 p-3">
      <summary className="cursor-pointer text-sm font-semibold">Đã xác nhận ({confirmed.length})</summary>
      <div className="mt-3 flex flex-col gap-2">{confirmed.map(itemRow)}</div>
    </details>}
    {adding
      ? <ScheduleEditor {...props} onCancel={() => setAdding(false)} />
      : <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>Thêm khoản thu hoặc khoản phải trả</Button>}
  </Card>;
}
