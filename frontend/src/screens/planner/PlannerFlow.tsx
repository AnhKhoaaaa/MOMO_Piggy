"use client";

import type { ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/Button";
import { Notice } from "@/components/ui/primitives";
import { plannerSession, resetPlannerSession } from "@/core/api/planner";
import { useApi } from "@/core/useApi";
import { LiveCashflowScreen, PlannerHome, SourceScreen } from "./CashflowScreens";
import { LiveDebitScreen } from "./DebitScreen";
import { LiveChatScreen, LiveGoalForm, LivePlanScreen } from "./PlanScreens";
import { PlannerScreen, RequestStatus } from "./shared";

const screens = {
  "/app/consent": SourceScreen,
  "/app/data-source": SourceScreen,
  "/app/cash-flow": LiveCashflowScreen,
  "/app/cash-flow/detail": LiveCashflowScreen,
  "/app/goal/chat": LiveChatScreen,
  "/app/goal/form": LiveGoalForm,
  "/app/plan": LivePlanScreen,
  "/app/plan/shortfall": LivePlanScreen,
  "/app/plan/preview": LivePlanScreen,
  "/app/debit": LiveDebitScreen,
  "/app/debit/shortage": LiveDebitScreen,
  "/app/qa": LiveChatScreen,
};

export const plannerNav = new Set([
  "/app", "/app/intro", "/app/data-source", "/app/cash-flow", "/app/goal/chat", "/app/goal/form", "/app/plan", "/app/debit",
]);

export function PlannerFlow({ path, children }: { path: string; children: ReactNode }) {
  const session = useApi(async () => plannerSession());
  const router = useRouter();
  if (path === "/app/intro") return children;
  if (!session.data) return <PlannerScreen title="Piggy"><RequestStatus loading={session.loading} error={session.error} retry={session.reload} /></PlannerScreen>;
  if (path === "/app") {
    return <PlannerHome key={session.data} sessionId={session.data} newSession={() => {
      session.setData(resetPlannerSession());
      router.push("/app/data-source");
    }} />;
  }
  const View = screens[path as keyof typeof screens];
  if (View) return <View key={session.data + path} sessionId={session.data} />;
  return (
    <PlannerScreen title="Tính năng trên bản thiết kế">
      <Notice tone="info">Màn này chưa có API trong backend Piggy. Bạn có thể xem bản thiết kế ở chế độ mock.</Notice>
      <Button href="/app/plan">Về kế hoạch</Button>
    </PlannerScreen>
  );
}
