"use client";

import { useRouter } from "next/navigation";
import { plannerSession, resetPlannerSession } from "@/core/api/planner";
import { useApi } from "@/core/useApi";
import { LiveEmergencyFundScreen, LiveRiskQuiz, LiveRiskResult } from "./AssessmentScreens";
import { LiveCashflowScreen, PlannerHome, SourceScreen } from "./CashflowScreens";
import { LiveDebitScreen } from "./DebitScreen";
import { LiveChatScreen, LiveGoalForm, LivePlanScreen } from "./PlanScreens";
import { PlannerScreen, RequestStatus } from "./shared";

const screens = {
  "/app/consent": SourceScreen,
  "/app/data-source": SourceScreen,
  "/app/cash-flow": LiveCashflowScreen,
  "/app/cash-flow/detail": LiveCashflowScreen,
  "/app/emergency/fund": LiveEmergencyFundScreen,
  "/app/risk/quiz": LiveRiskQuiz,
  "/app/risk/result": LiveRiskResult,
  "/app/goal/chat": LiveChatScreen,
  "/app/goal/form": LiveGoalForm,
  "/app/plan": LivePlanScreen,
  "/app/plan/shortfall": LivePlanScreen,
  "/app/plan/preview": LivePlanScreen,
  "/app/debit": LiveDebitScreen,
  "/app/qa": LiveChatScreen,
};

export const plannerNav = new Set([
  "/app", "/app/intro", "/app/data-source", "/app/cash-flow", "/app/goal/chat", "/app/goal/form", "/app/plan", "/app/debit",
  "/app/emergency/fund", "/app/risk/quiz", "/app/risk/result",
]);

export type PlannerPath = keyof typeof screens | "/app";

export function PlannerFlow({ path }: { path: PlannerPath }) {
  const session = useApi(async () => plannerSession());
  const router = useRouter();
  if (!session.data) return <PlannerScreen title="Piggy"><RequestStatus loading={session.loading} error={session.error} retry={session.reload} /></PlannerScreen>;
  if (path === "/app") {
    return <PlannerHome key={session.data} sessionId={session.data} newSession={() => {
      session.setData(resetPlannerSession());
      router.push("/app/data-source");
    }} />;
  }
  const View = screens[path];
  return <View key={session.data + path} sessionId={session.data} />;
}
