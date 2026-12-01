import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/primitives";
import type { InstallmentProposal } from "@/core/api/planner";
import { vnd } from "@/core/format";

export function InstallmentProposalCard({ proposal, showLink = true }: {
  proposal: InstallmentProposal; showLink?: boolean;
}) {
  const protectedGoal = proposal.changes.find((item) => item.goalId === proposal.protectedGoalId);
  const protectedAmount = protectedGoal && protectedGoal.proposedVnd >= protectedGoal.previousVnd;
  return <Card className="flex flex-col gap-3">
    <h2 className="font-semibold">Đề xuất góp kỳ này</h2>
    <p className="text-sm">Kế hoạch dài hạn vẫn giữ nguyên. Hạn mức dùng để đề xuất là {vnd(proposal.availableNowVnd)}.</p>
    {protectedGoal && <p className="text-sm">
      {protectedAmount ? `Giữ mức góp cho mục tiêu ${protectedGoal.title}.`
        : `Đã ưu tiên mục tiêu ${protectedGoal.title}, nhưng hạn mức kỳ này chưa đủ giữ mức góp cũ.`}
    </p>}
    <table className="w-full text-left text-xs">
      <thead><tr className="border-b border-line">
        <th scope="col" className="py-2">Khoản góp</th>
        <th scope="col" className="py-2 text-right">Theo kế hoạch</th>
        <th scope="col" className="py-2 text-right">Đề xuất kỳ này</th>
      </tr></thead>
      <tbody>
        {proposal.changes.map(({ goalId, title, previousVnd, proposedVnd }) => <tr key={goalId} className="border-b border-line">
          <th scope="row" className="py-2 pr-1 font-medium">{title}</th>
          <td className="py-2 text-right">{vnd(previousVnd)}</td>
          <td className="py-2 text-right">{vnd(proposedVnd)}</td>
        </tr>)}
        <tr className="font-semibold">
          <th scope="row" className="py-2">Tổng</th>
          <td className="text-right">{vnd(proposal.previousTotalVnd)}</td>
          <td className="text-right">{vnd(proposal.proposedTotalVnd)}</td>
        </tr>
      </tbody>
    </table>
    {proposal.proposedTotalVnd === 0
      ? <p className="text-sm text-muted">Kỳ này chưa có khoản đủ để tạo phiếu góp.</p>
      : showLink && <Button href={`/app/debit?proposal=${encodeURIComponent(proposal.proposalId)}`}>Xem phiếu theo đề xuất</Button>}
  </Card>;
}
