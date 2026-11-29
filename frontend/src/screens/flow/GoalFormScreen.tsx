"use client";
import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/core/api";
import { useApi, useDebouncedApi } from "@/core/useApi";
import { digitsOnly, parseVnd, prettyInput } from "@/core/format";
import { cn } from "@/lib/cn";
import { Button, TextLink } from "@/components/ui/Button";
import { Field } from "@/components/ui/primitives";
import { BottomBar, Eyebrow, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

/** 05 · Đặt mục tiêu bằng biểu mẫu (US3.01) — tối đa 3 mục tiêu; "Quỹ dự phòng" ẩn ô số tiền. */
export function GoalFormScreen() {
  const router = useRouter();
  const sugg = useApi(api.goals.suggestions);
  const [name, setName] = useState("Đặt cọc căn hộ");
  const [amt, setAmt] = useState("300.000.000");
  const [term, setTerm] = useState("48");
  const [cap, setCap] = useState("0");
  const [count, setCount] = useState(1);
  const [shown, setShown] = useState(false);

  const isFund = name.trim() === "Quỹ dự phòng";
  const draft = useMemo(
    () => ({ name, amount: isFund ? null : parseVnd(amt), termMonths: Number(term || "0"), initialCapital: cap.trim().startsWith("-") ? -1 : parseVnd(cap) }),
    [name, amt, term, cap, isFund],
  );
  const v = useDebouncedApi(draft, api.goals.validate, 150).data;

  const submit = async () => {
    setShown(true);
    if (v?.ok) {
      await api.goals.create(draft);
      router.push("/app/emergency/essentials");
    }
  };

  return (
    <Screen>
      <ScreenHeader title="Mục tiêu của bạn" subtitle="Nhập bằng biểu mẫu" back="/app/goal/chat" />
      <ScreenBody>
        <div className="flex flex-col gap-3 rounded-[20px] bg-white p-4">
          <Eyebrow>Mục tiêu 1</Eyebrow>
          <Field label="Tên mục tiêu" value={name} onChange={setName} placeholder="VD: Laptop" />
          <div className="flex flex-wrap gap-1.5">
            {sugg.data?.map((s) => (
              <button key={s} type="button" aria-pressed={name === s} onClick={() => setName(s)}
                className={cn("h-9 rounded-full px-3 text-xs font-semibold", name === s ? "bg-pink-400" : "border border-pink-200 bg-white")}>
                {s}
              </button>
            ))}
          </div>
          {!isFund ? (
            <div className="flex flex-col gap-2">
              <Field label="Số tiền cần có" value={amt} onChange={(x) => setAmt(prettyInput(x))} placeholder="VD: 30.000.000" inputMode="numeric" />
              <TextLink href="/app/goal/chat">Chưa biết cần bao nhiêu? Để Piggy tra giá</TextLink>
            </div>
          ) : (
            <span className="rounded-btn bg-visor-50 p-3 text-[13px] leading-[1.5]">Quỹ dự phòng không cần nhập số tiền. Piggy tính theo chi tiêu thiết yếu và rủi ro của bạn ở bước Quỹ khẩn cấp.</span>
          )}
          <div className="grid grid-cols-2 gap-2">
            <Field label="Kỳ hạn (tháng)" value={term} onChange={(x) => setTerm(digitsOnly(x))} placeholder="1–120" inputMode="numeric" />
            <Field label="Vốn sẵn có" value={cap} onChange={(x) => setCap(x.trim().startsWith("-") ? x : prettyInput(x))} placeholder="0" inputMode="numeric" />
          </div>
          {shown && v?.error && <span role="alert" className="text-[13px] font-medium text-danger-700">{v.error}</span>}
          {shown && v?.alreadyEnough && <span role="status" className="text-[13px] font-medium text-success-700">Bạn đã đủ tiền cho mục tiêu này</span>}
          <p className="text-xs leading-[1.5] text-muted">Vốn sẵn có được để riêng cho mục tiêu này, không tính vào tài sản thanh khoản của quỹ khẩn cấp.</p>
        </div>
        {Array.from({ length: count - 1 }, (_, i) => (
          <div key={i} className="flex items-center justify-between rounded-card border border-dashed border-visor-200 bg-white p-4">
            <Eyebrow>Mục tiêu {i + 2}</Eyebrow>
            <span className="text-xs text-muted">Chạm để nhập</span>
          </div>
        ))}
        {count < 3 && (
          <button type="button" onClick={() => setCount(count + 1)} className="h-11 rounded-[14px] border border-dashed border-visor-200 text-sm font-semibold text-visor-700">
            + Thêm mục tiêu
          </button>
        )}
        {count > 1 && <p className="text-xs leading-[1.5] text-muted">Từ mục tiêu thứ 2, Piggy sẽ cho bạn sắp xếp thứ tự ưu tiên và chia khoản dư nền. Tối đa 3 mục tiêu.</p>}
      </ScreenBody>
      <BottomBar>
        <Button onClick={submit} className={cn(!v?.ok && "bg-line text-muted hover:bg-line")}>Lập kế hoạch</Button>
      </BottomBar>
    </Screen>
  );
}
