"use client";

import { useRouter } from "next/navigation";
import { plannerSession, resetPlannerSession } from "@/core/api/planner";
import { useApi } from "@/core/useApi";
import { LiveEmergencyFundScreen, LiveEssentialsScreen, LiveRiskQuiz, LiveRiskResult } from "./AssessmentScreens";
import { LiveCashflowDetail, LiveCashflowScreen, LiveConsentScreen, PlannerHome, SourceScreen } from "./CashflowScreens";
import { LiveDebitScreen, LiveDebitShortage } from "./DebitScreen";
import { LiveChatScreen, LiveGoalForm, LivePlanScreen, LiveShortfallScreen } from "./PlanScreens";
import { PlannerScreen, RequestStatus } from "./shared";

const screens = {
  "/app/consent": LiveConsentScreen,
  "/app/cash-flow": LiveCashflowScreen,
  "/app/cash-flow/detail": LiveCashflowDetail,
  "/app/emergency/fund": LiveEmergencyFundScreen,
  "/app/emergency/essentials": LiveEssentialsScreen,
  "/app/risk/quiz": LiveRiskQuiz,
  "/app/risk/result": LiveRiskResult,
  "/app/goal/chat": LiveChatScreen,
  "/app/goal/form": LiveGoalForm,
  "/app/plan": LivePlanScreen,
  "/app/plan/shortfall": LiveShortfallScreen,
  "/app/plan/preview": LivePlanScreen,
  "/app/debit": LiveDebitScreen,
  "/app/debit/shortage": LiveDebitShortage,
  "/app/qa": LiveChatScreen,
};

export type PlannerPath = keyof typeof screens | "/app" | "/app/data-source";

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
  if (path === "/app/data-source") {
    return <SourceScreen key={session.data} sessionId={session.data} switchSession={(id) => {
      session.setData(resetPlannerSession(id));
    }} />;
  }
  const View = screens[path];
  return <View key={session.data + path} sessionId={session.data} />;
}
