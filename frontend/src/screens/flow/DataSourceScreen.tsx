"use client";
import { useState } from "react";
import type { DataSourceMode, ManualEstimateResult } from "@/core/types";
import { api } from "@/core/api";
import { useApi, useMutation } from "@/core/useApi";
import { num, parseVnd, prettyInput } from "@/core/format";
import { cn } from "@/lib/cn";
import { useQueryParam } from "@/lib/useQueryParam";
import { Button } from "@/components/ui/Button";
import { CheckIcon } from "@/components/ui/icons";
import { Field, Loading, OptionTile } from "@/components/ui/primitives";
import { BottomBar, Screen, ScreenBody, ScreenHeader } from "@/components/piggy";

const MODES: { value: DataSourceMode; label: string; sub: string }[] = [
  { value: "wallet", label: "Ví mô phỏng", sub: "Đọc 3 tháng" },
  { value: "sample", label: "Hồ sơ mẫu", sub: "Dữ liệu giả lập" },
  { value: "manual", label: "Tự nhập", sub: "3 con số" },
];

type Key = "inc" | "fix" | "flex";
const LABELS: Record<Key, [string, string]> = {
  inc: ["Thu nhập mỗi tháng", "VD: 13.000.000"],
  fix: ["Chi cố định mỗi tháng", "VD: 5.500.000"],
  flex: ["Chi linh hoạt trung bình", "VD: 5.500.000"],
};
const BAD = /[^0-9.\s]/;

/** 02 · Chọn nguồn dữ liệu (US1.02 · US1.03) */
export function DataSourceScreen() {
  const qMode = useQueryParam("mode");
  const [picked, setMode] = useState<DataSourceMode | null>(null);
  const mode: DataSourceMode = picked ?? (qMode === "manual" || qMode === "wallet" ? qMode : "sample");

  const profiles = useApi(api.dataSource.samples);
  const [sel, setSel] = useState("thao-vy");

  const [vals, setVals] = useState<Record<Key, string>>({ inc: "", fix: "", flex: "" });
  const [errs, setErrs] = useState<Partial<Record<Key, string>>>({});
  const [result, setResult] = useState<ManualEstimateResult | null>(null);
  const estimate = useMutation(api.dataSource.manualEstimate);

  const setField = (k: Key) => (raw: string) => {
    const bad = BAD.test(raw);
    setVals({ ...vals, [k]: bad ? raw : prettyInput(raw) });
    setErrs({ ...errs, [k]: bad ? "Chỉ nhập số, không có chữ hay dấu âm" : undefined });
    setResult(null);
  };

  const calc = async () => {
    const e: Partial<Record<Key, string>> = {};
    (Object.keys(vals) as Key[]).forEach((k) => {
      if (!vals[k].trim()) e[k] = "Vui lòng nhập số tiền";
      else if (BAD.test(vals[k])) e[k] = "Chỉ nhập số, không có chữ hay dấu âm";
    });
    if (!e.inc && parseVnd(vals.inc) <= 0) e.inc = "Thu nhập phải lớn hơn 0";
    setErrs(e);
    if (Object.values(e).some(Boolean)) return setResult(null);
    setResult(await estimate.run({ monthlyIncome: parseVnd(vals.inc), fixedSpend: parseVnd(vals.fix), flexibleSpend: parseVnd(vals.flex) }));
  };

  const selected = profiles.data?.find((p) => p.id === sel);
  const choose = () => api.dataSource.select(mode, mode === "sample" ? sel : undefined);

  return (
    <Screen>
      <ScreenHeader title="Chọn nguồn dữ liệu" back="/app/consent" />
      <ScreenBody>
        <div role="radiogroup" aria-label="Nguồn dữ liệu" className="flex gap-2">
          {MODES.map((m) => (
            <OptionTile key={m.value} selected={mode === m.value} onClick={() => setMode(m.value)} label={m.label} sub={m.sub} className="min-h-16 rounded-[14px] text-[13px]" />
          ))}
        </div>

        {mode === "sample" &&
          (profiles.loading ? (
            <Loading />
          ) : (
            <div className="flex flex-col gap-2.5">
              {profiles.data?.map((p) => {
                const on = p.id === sel;
                return (
                  <button
                    key={p.id}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setSel(p.id)}
                    className={cn("flex items-start gap-3 rounded-card bg-white p-3.5 text-left", on ? "border-2 border-ink" : "border border-line")}
                  >
                    <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-visor-50 text-base font-semibold">{p.initial}</span>
                    <span className="flex min-w-0 flex-1 flex-col gap-1.5">
                      <span className="text-[15px] font-semibold">
                        {p.name} · {p.role}
                      </span>
                      <span className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-x-2 text-xs leading-[1.4] wrap-anywhere">
                        <span className="text-muted">Thu nhập 3 tháng</span><span>{p.incomeLine}</span>
                        <span className="text-muted">Khoản dư nền</span><span>{p.baseSurplusLine}</span>
                        <span className="text-muted">Quỹ khẩn cấp</span><span>{p.emergencyLine}</span>
                        <span className="text-muted">Rủi ro</span><span className="font-semibold">{p.riskLine}</span>
                      </span>
                    </span>
                    <span className={cn("flex size-6 shrink-0 items-center justify-center rounded-full", on ? "bg-ink text-white" : "border-2 border-visor-200")}>
                      {on && <CheckIcon size={14} />}
                    </span>
                  </button>
                );
              })}
            </div>
          ))}

        {mode === "manual" && (
          <div className="flex flex-col gap-3">
            <div className="flex flex-col gap-3 rounded-card bg-white p-4">
              {(Object.keys(LABELS) as Key[]).map((k) => (
                <Field key={k} label={LABELS[k][0]} placeholder={LABELS[k][1]} inputMode="numeric" value={vals[k]} onChange={setField(k)} error={errs[k]} />
              ))}
              <Button variant="secondary" size="md" onClick={calc} disabled={estimate.pending}>
                Tính khoản dư
              </Button>
            </div>
            {result && (
              <div aria-live="polite" className="flex flex-col gap-1.5 rounded-card bg-ink p-4 text-white">
                <span className="text-xs text-visor-200">Khoản dư nền ước tính</span>
                <span className="tnum text-2xl font-semibold">{num(result.baseSurplus)} ₫/tháng</span>
                <span className="w-fit rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-semibold">Số liệu tự khai, chưa đối chiếu giao dịch</span>
                {!result.hasSafeSurplus && (
                  <span className="text-[13px] leading-[1.5] text-pink-200">Hiện chưa có khoản dư an toàn. Piggy chưa đề xuất danh mục đầu tư, bạn thử xem lại chi linh hoạt nhé.</span>
                )}
                <span className="text-xs leading-[1.5] text-visor-200">
                  Ở bước Quỹ khẩn cấp, chi tiêu thiết yếu được khởi tạo bằng chi cố định ({num(result.essentialSeed)} ₫) để bạn xác nhận.
                </span>
              </div>
            )}
          </div>
        )}

        {mode === "wallet" && (
          <div className="flex flex-col gap-2 rounded-card bg-white p-4">
            <span className="text-[15px] font-semibold">Đọc giao dịch Ví Piggy (ví mô phỏng)</span>
            <span className="text-[13px] leading-[1.5] text-muted">
              Piggy đọc 3 tháng giao dịch gần nhất để tính thu nhập chuẩn, chi cố định và trung vị chi linh hoạt. Cần đồng ý mục (1) ở bước trước.
            </span>
            <Button href="/app/consent" variant="secondary" size="sm">Xem lại đồng ý dữ liệu</Button>
          </div>
        )}
      </ScreenBody>
      <BottomBar>
        {mode === "sample" && <Button href="/app/cash-flow" onClick={choose}>Dùng hồ sơ {selected?.name ?? ""}</Button>}
        {mode === "wallet" && <Button href="/app/cash-flow" onClick={choose}>Đọc giao dịch ví</Button>}
        {mode === "manual" && (
          <Button href="/app/cash-flow" onClick={choose} disabled={!result}>
            Tiếp tục với số tự khai
          </Button>
        )}
      </BottomBar>
    </Screen>
  );
}
