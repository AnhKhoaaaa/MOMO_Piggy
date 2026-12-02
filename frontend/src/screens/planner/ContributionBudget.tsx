import { Notice } from "@/components/ui/primitives";
import type { InstallmentProposal } from "@/core/api/planner";
import { vnd } from "@/core/format";
import { Values } from "./shared";

/** A period budget is not the wallet balance or the long-term monthly contribution. */
export function ContributionBudget({
  periodBudgetVnd,
  availableNowVnd,
  contributedVnd = 0,
  proposal,
}: {
  periodBudgetVnd?: number | null;
  availableNowVnd?: number | null;
  contributedVnd?: number;
  proposal?: InstallmentProposal | null;
}) {
  const context = proposal?.budgetContext;
  const recorded = context?.recordedPeriodBudgetVnd ?? periodBudgetVnd;
  const hasPlannedExpense = Boolean(context && context.additionalPlannedExpenseVnd > 0);
  if (recorded == null && !proposal && availableNowVnd == null) return null;
  return (
    <section aria-label="Ngân sách góp tháng này" className="space-y-2 rounded-field border border-line bg-white p-3 text-xs">
      <h3 className="font-semibold">Ngân sách góp tháng này</h3>
      <Values rows={[
        ...(recorded != null ? [["Theo giao dịch đã ghi nhận", vnd(recorded)] as [string, string]] : []),
        ...(contributedVnd > 0 ? [["Đã góp trong tháng", vnd(contributedVnd)] as [string, string]] : []),
        ...(hasPlannedExpense && context ? [
          ["Chi dự kiến thêm · chưa ghi nhận", vnd(context.additionalPlannedExpenseVnd)] as [string, string],
          ["Còn lại sau chi dự kiến", vnd(context.scenarioPeriodBudgetVnd)] as [string, string],
        ] : []),
        ...(availableNowVnd != null ? [["Có thể góp ngay · theo ví và lịch thu chi", vnd(availableNowVnd)] as [string, string]] : []),
        ...(proposal ? [[hasPlannedExpense ? "Có thể góp ngay · sau chi dự kiến" : "Có thể góp ngay · theo đề xuất", vnd(proposal.availableNowVnd)] as [string, string]] : []),
      ]} />
      <p className="leading-relaxed text-muted">Ngân sách theo giao dịch đã ghi nhận chưa trừ số đã góp trong tháng. Số có thể góp ngay còn xét số đã góp, số dư ví và lịch thu chi.</p>
      {hasPlannedExpense && (
        <Notice tone="info">Khoản chi dự kiến mới được tính thử, chưa trừ tiền khỏi ví. Mức còn lại sau chi dự kiến chỉ áp dụng tháng này.</Notice>
      )}
    </section>
  );
}
