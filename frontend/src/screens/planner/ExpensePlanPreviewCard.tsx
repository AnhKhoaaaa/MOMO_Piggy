import { Notice, Tag } from "@/components/ui/primitives";
import type { ExpensePlanPreview } from "@/core/api/expense";
import { vnd } from "@/core/format";
import { PlannerDetails } from "./shared";

export function ExpensePlanPreviewCard({ preview }: { preview: ExpensePlanPreview }) {
  const nextGoalById = new Map(preview.nextChanges.map((g) => [g.goalId, g]));
  return (
    <section aria-label="Kế hoạch sau khoản chi" className="space-y-3 rounded-field border border-visor-200 bg-white p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">Kế hoạch sau khoản chi</h3>
        <Tag tone="visor">Bản xem thử</Tag>
      </div>

      {preview.alreadyContributedVnd > 0 ? (
        <p className="rounded-field bg-visor-50/70 p-2.5 text-ink">
          Đã góp kỳ này <strong>{vnd(preview.alreadyContributedVnd)}</strong>. Phần đã góp được giữ nguyên.
        </p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-field border border-line bg-canvas p-2.5">
              <p className="text-[11px] text-muted">Góp kỳ này</p>
              <p className="mt-0.5 text-sm font-semibold text-ink tnum">{vnd(preview.currentMonthlyVnd)}</p>
              <p className="mt-0.5 text-[11px] text-muted tnum">Đang lưu {vnd(preview.previousMonthlyVnd)}/tháng</p>
            </div>
            <div className="rounded-field border border-line bg-canvas p-2.5">
              <p className="text-[11px] text-muted">Dự kiến từ kỳ tới</p>
              <p className="mt-0.5 text-sm font-semibold text-visor-800 tnum">
                {preview.nextMonthlyVnd !== null ? `${vnd(preview.nextMonthlyVnd)}/tháng` : "Cần tính lại"}
              </p>
              <p className="mt-0.5 text-[11px] text-muted">Tối đa theo ngân sách</p>
            </div>
          </div>

          <ul className="divide-y divide-line rounded-field border border-line px-2.5">
            {preview.changes.map((goal) => {
              const nextGoal = nextGoalById.get(goal.goalId);
              return (
                <li key={goal.goalId} className="space-y-0.5 py-2">
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-ink">{goal.title}</span>
                    {goal.isProtected && <Tag tone="visor">Ưu tiên</Tag>}
                  </div>
                  <p className="tnum text-muted">
                    Kỳ này: <strong className="text-ink">{vnd(goal.proposedVnd)}</strong>
                    {nextGoal && (
                      <>
                        {" · "}Từ kỳ tới: <strong className="text-visor-800">{vnd(nextGoal.proposedVnd)}/tháng</strong>
                      </>
                    )}
                  </p>
                </li>
              );
            })}
          </ul>
        </>
      )}

      {preview.nextMonthlyVnd === null && (
        <Notice tone="warn">
          {preview.nextStatus === "RESERVE_REFILL_REQUIRED"
            ? "Quỹ dự phòng còn thiếu. Hãy xem lịch bù quỹ trước khi quyết định."
            : "Có mục tiêu sắp hết hạn. Cần chọn lại thời hạn trước khi tính mức góp kỳ tới."}
        </Notice>
      )}
      {preview.nextStatus === "OVER_BUDGET" && (
        <Notice tone="warn">Cần cân nhắc nới nhẹ kỳ hạn hoặc giảm mức chi để mọi mục tiêu đúng hạn.</Notice>
      )}

      <PlannerDetails title="Chi tiết giả định">
        <p className="text-xs text-ink">Mức rủi ro mô phỏng: {preview.effectiveRiskLevel}/5.</p>
        <p className="leading-relaxed text-muted">{preview.assumptions}</p>
      </PlannerDetails>
    </section>
  );
}
