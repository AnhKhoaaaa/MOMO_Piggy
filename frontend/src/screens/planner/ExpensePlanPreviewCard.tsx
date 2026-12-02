import { Notice } from "@/components/ui/primitives";
import type { ExpensePlanPreview } from "@/core/api/expense";
import { vnd } from "@/core/format";

export function ExpensePlanPreviewCard({ preview }: { preview: ExpensePlanPreview }) {
  return (
    <section aria-label="Kế hoạch sau khoản chi" className="space-y-2 rounded-field border border-visor-200 bg-white p-3 text-xs">
      <h3 className="font-semibold">Kế hoạch sau khoản chi · Bản xem thử</h3>
      {preview.alreadyContributedVnd > 0 ? (
        <p>Đã góp kỳ này {vnd(preview.alreadyContributedVnd)}. Phần đã góp được giữ nguyên.</p>
      ) : (
        <>
          <p>Mức góp dài hạn đang lưu: <strong>{vnd(preview.previousMonthlyVnd)}/tháng</strong>.</p>
          <p>Đề xuất riêng kỳ này: <strong>{vnd(preview.currentMonthlyVnd)}</strong> · Ngân sách sau chi: {vnd(preview.currentBudgetVnd)}.</p>
          <ul className="space-y-1">
            {preview.changes.map((goal) => <li key={goal.goalId}>
              {goal.title}: {vnd(goal.previousVnd)} → <strong>{vnd(goal.proposedVnd)}</strong>
              {goal.isProtected ? " · Được ưu tiên" : ""}
            </li>)}
          </ul>
        </>
      )}
      <div className="space-y-1 border-t border-line pt-2">
        <p className="font-semibold">Dự kiến từ kỳ tới</p>
        {preview.nextMonthlyVnd !== null ? <>
          <p>Tổng mức góp: <strong>{vnd(preview.nextMonthlyVnd)}/tháng</strong>.</p>
          {preview.nextChanges.map((goal) => <p key={goal.goalId}>{goal.title}: {vnd(goal.proposedVnd)}/tháng.</p>)}
        </> : <Notice tone="warn">{preview.nextStatus === "RESERVE_REFILL_REQUIRED"
          ? "Các mục tiêu đã đủ vốn theo giả định, nhưng quỹ dự phòng còn thiếu. Hãy xem lịch bù quỹ trước khi quyết định."
          : "Có mục tiêu sắp hết hạn. Cần chọn lại thời hạn trước khi tính mức góp kỳ tới."}</Notice>}
        {preview.nextStatus === "OVER_BUDGET" && <Notice tone="warn">Ngân sách kỳ tới chưa đủ để giữ mọi mục tiêu đúng hạn. Cần cân nhắc thời hạn hoặc mức chi trước khi áp dụng.</Notice>}
        <p>Mức rủi ro mô phỏng: {preview.effectiveRiskLevel}/5.</p>
      </div>
      <p className="leading-relaxed text-muted">{preview.assumptions}</p>
    </section>
  );
}
