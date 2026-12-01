"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { Card, Notice } from "@/components/ui/primitives";
import { plannerApi, type PlanReview } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { ErrorNotice, usePlannerAction } from "./shared";

export function PlanReviewCard({ review, sessionId, onSaved }: { review: PlanReview; sessionId: string; onSaved?: () => void }) {
  const api = plannerApi(sessionId);
  const [selected, setSelected] = useState<string>();
  const [saved, setSaved] = useState(false);
  const confirmation = usePlannerAction((optionId: string) => api.confirmReview(review.reviewId, optionId));
  return <section className="flex min-w-0 flex-col gap-3" aria-label="Phương án điều chỉnh kế hoạch">
    <h2 className="font-semibold">So sánh và chọn phương án</h2>
    <p className="whitespace-pre-line text-sm">{review.explanation}</p>
    <Notice tone="info">Phương án chỉ được lưu khi bạn xác nhận. Lợi suất dùng để tính là giả định; các tháng sau cần được kiểm tra lại khi thu chi thay đổi và chưa có lệnh chuyển tiền tự động.</Notice>
    {!review.protectionSatisfied && <Notice>Chưa đủ tiền bảo vệ mục tiêu đã chọn. Không tự giảm hoặc dời mục tiêu đó.</Notice>}
    {review.options.map((option) => <Card key={option.optionId} className="flex min-w-0 flex-col gap-2">
      <h3 className="font-semibold">{option.title}</h3>
      <p className="text-sm">{option.explanation}</p>
      {option.simulation?.fundingSchedule && <p className="text-sm">
        Tổng góp thêm tháng này: {vnd(option.simulation.plannedMonthlyVnd)}.
        Từ tháng sau: {vnd(option.simulation.fundingSchedule.subsequentPlannedVnd)}/tháng,
        trong ngân sách {vnd(option.simulation.fundingSchedule.subsequentBudgetVnd)}/tháng.
        Mỗi khoản góp dừng khi hết thời hạn mục tiêu tương ứng.
      </p>}
      {option.changes.map((goal) => <div key={goal.goalId} className="border-t border-gray-100 pt-2 text-sm">
        <strong>{goal.title}{goal.protected ? " · Được bảo vệ" : ""}</strong>
        <p>Mục tiêu: {vnd(goal.targetBeforeVnd)} → {vnd(goal.targetAfterVnd)}</p>
        <p>Thời hạn: {goal.horizonBeforeMonths} → {goal.horizonAfterMonths} tháng</p>
        {goal.subsequentMonthlyVnd != null ? <>
          <p>Góp theo bản cũ: {vnd(goal.monthlyBeforeVnd)}/tháng</p>
          <p>Góp thêm tháng này: {vnd(goal.monthlyAfterVnd)}</p>
          <p>Từ tháng sau: {vnd(goal.subsequentMonthlyVnd)}/tháng, đến hết thời hạn mục tiêu</p>
        </> : <p>Góp mỗi tháng: {vnd(goal.monthlyBeforeVnd)} → {vnd(goal.monthlyAfterVnd)}</p>}
      </div>)}
      {option.available && review.canConfirm && !saved && <Button size="sm" variant={selected === option.optionId ? "primary" : "secondary"} disabled={confirmation.pending} onClick={() => setSelected(option.optionId)}>Chọn phương án này</Button>}
      {!option.available && <p className="text-sm text-muted">{option.conditional ? "Cần bổ sung và xác minh ngân sách trước" : "Chưa khả thi"}</p>}
    </Card>)}
    {!review.canConfirm && <Button href="/app/cash-flow" variant="secondary">Ghi giao dịch mô phỏng trước khi lưu</Button>}
    {selected && !saved && <Button disabled={confirmation.pending} onClick={async () => {
      if ((await confirmation.submit(selected))?.status === "READY") { setSaved(true); onSaved?.(); }
    }}>{confirmation.pending ? "Đang lưu…" : "Xác nhận lưu phương án đã chọn"}</Button>}
    <ErrorNotice error={confirmation.error} />
    {saved && <Notice tone="success">Đã lưu phiên bản mới, chưa chuyển tiền. <Button href="/app/plan" size="sm">Mở kế hoạch</Button></Notice>}
  </section>;
}
