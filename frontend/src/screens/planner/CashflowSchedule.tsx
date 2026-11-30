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

function ScheduleEditor({ sessionId, schedule, onSaved, item, onCancel }: ScheduleProps & {
  item?: CashflowScheduleItem;
  onCancel?: () => void;
}) {
  const [newItemId] = useState(() => item ? undefined : `manual-${newIdentifier()}`);
  const [kind, setKind] = useState(item?.kind ?? "BILL");
  const [name, setName] = useState(item?.name ?? "");
  const [amount, setAmount] = useState(item ? String(item.amountVnd) : "");
  const [date, setDate] = useState(item?.dueDate ?? "");
  const [settled, setSettled] = useState(item?.settled == null ? "" : String(item.settled));
  const payday = kind === "PAYDAY";
  const save = usePlannerAction((remove = false) => plannerApi(sessionId).updateSchedule({
    month: schedule.month,
    itemId: item?.id,
    newItemId,
    entry: remove ? null : {
      kind, name: name.trim(), amountVnd: readInteger(amount, "Số tiền", 1),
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
    if (name.trim() && date && settled !== "") void submit();
  }}>
    {item?.lastObservedDate && <p className="wrap-anywhere text-sm text-muted">
      Sao kê ngày {item.lastObservedDate} · {vnd(item.amountVnd)}
      {item.memo ? ` · ${item.memo}` : " · Thiếu nội dung"}
    </p>}
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Loại khoản
      <select className={inputClass} value={kind} onChange={(event) => {
        setKind(event.target.value === "PAYDAY" ? "PAYDAY" : "BILL");
        setSettled("");
      }}>
        <option value="PAYDAY">Lương hoặc khoản thu dự kiến</option>
        <option value="BILL">Hóa đơn hoặc khoản phải trả</option>
      </select>
    </label>
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Tên khoản
      <input className={inputClass} required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} />
    </label>
    <NumberField label="Số tiền (VND)" value={amount} onChange={setAmount} />
    <label className="flex flex-col gap-1.5 text-sm font-semibold">{payday ? "Ngày dự kiến nhận" : "Ngày đến hạn"}
      <input className={inputClass} type="date" required min={schedule.month} value={date} onChange={(event) => setDate(event.target.value)} />
    </label>
    <label className="flex flex-col gap-1.5 text-sm font-semibold">Trạng thái tháng này
      <select className={inputClass} required value={settled} onChange={(event) => setSettled(event.target.value)}>
        <option value="">Chọn trạng thái</option>
        <option value="false">{payday ? "Chưa nhận" : "Chưa trả"}</option>
        <option value="true">{payday ? "Đã nhận" : "Đã trả"}</option>
      </select>
    </label>
    <ErrorNotice error={save.error} />
    <div className="flex flex-wrap gap-2">
      <Button size="sm" type="submit" disabled={save.pending || !name.trim() || !amount || !date || settled === ""}>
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
  const { schedule } = props;
  return <Card className="flex flex-col gap-3">
    <h2 className="font-semibold">Lịch thu chi tháng {schedule.month.slice(5, 7)}/{schedule.month.slice(0, 4)}</h2>
    {schedule.items.map((item) => <details key={item.id} className="rounded-card border border-line p-3">
      <summary className="cursor-pointer wrap-anywhere text-sm font-semibold">
        {item.name} · {vnd(item.amountVnd)}
        <span className="block font-normal text-muted">{item.settled === null
          ? (item.dueDate ? `Ngày gợi ý ${item.dueDate} · Cần xác nhận` : item.uncertain ? "Cần xác nhận loại khoản và ngày" : "Cần bổ sung ngày")
          : `${item.dueDate} · ${item.kind === "PAYDAY"
            ? (item.settled ? "Đã nhận" : "Chưa nhận")
            : (item.settled ? "Đã trả" : "Chưa trả")}`}</span>
      </summary>
      <ScheduleEditor key={`${item.name}:${item.amountVnd}:${item.dueDate}:${item.settled}`} {...props} item={item} />
    </details>)}
    {adding
      ? <ScheduleEditor {...props} onCancel={() => setAdding(false)} />
      : <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>Thêm khoản thu hoặc khoản phải trả</Button>}
  </Card>;
}
