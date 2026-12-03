"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { plannerSession, resetPlannerSession } from "@/core/api/planner";
import { useApi } from "@/core/useApi";
import { LiveCashflowDetail, LiveCashflowScreen, LiveConsentScreen, PlannerHome, SourceScreen } from "./CashflowScreens";
import { ExpenseDecisionScreen } from "./ExpenseDecisionScreen";
import { ExecutionDashboard } from "./ExecutionDashboard";
import { PlanningWorkspace } from "./PlanningWorkspace";
import { PlannerScreen, RequestStatus } from "./shared";

function RedirectTo({ to }: { to: string }) {
  const router = useRouter();
  useEffect(() => {
    router.replace(to);
  }, [router, to]);
  return <PlannerScreen title="Piggy"><RequestStatus loading error={undefined} retry={() => {}} /></PlannerScreen>;
}

export type PlannerPath =
  | "/app"
  | "/app/consent"
  | "/app/data-source"
  | "/app/cash-flow"
  | "/app/cash-flow/detail"
  | "/app/emergency/fund"
  | "/app/emergency/essentials"
  | "/app/risk/quiz"
  | "/app/risk/result"
  | "/app/goal/chat"
  | "/app/goal/form"
  | "/app/plan"
  | "/app/plan/shortfall"
  | "/app/plan/preview"
  | "/app/expense"
  | "/app/debit"
  | "/app/debit/shortage"
  | "/app/qa";

export function PlannerFlow({ path }: { path: PlannerPath }) {
  const session = useApi(async () => plannerSession());
  const router = useRouter();
  if (!session.data) return <PlannerScreen title="Piggy"><RequestStatus loading={session.loading} error={session.error} retry={session.reload} /></PlannerScreen>;

  if (path === "/app") {
    return <PlannerHome key={session.data} sessionId={session.data} newSession={() => {
      session.setData(resetPlannerSession());
      router.push("/app/consent");
    }} />;
  }
  if (path === "/app/data-source") {
    return <SourceScreen key={session.data} sessionId={session.data} switchSession={(id) => {
      session.setData(resetPlannerSession(id));
    }} />;
  }
  if (path === "/app/consent") return <LiveConsentScreen key={session.data + path} sessionId={session.data} />;
  if (path === "/app/cash-flow") return <LiveCashflowScreen key={session.data + path} sessionId={session.data} />;
  if (path === "/app/cash-flow/detail") return <LiveCashflowDetail key={session.data + path} sessionId={session.data} />;
  if (path === "/app/goal/chat" || path === "/app/qa") return <PlanningWorkspace key={session.data} sessionId={session.data} />;
  if (path === "/app/plan/preview") return <PlanningWorkspace key={session.data} sessionId={session.data} initialTab="preview" />;
  if (path === "/app/plan") return <PlanningWorkspace key={session.data} sessionId={session.data} initialTab="saved" />;
  if (path === "/app/expense") return <ExpenseDecisionScreen key={session.data} sessionId={session.data} />;
  if (path === "/app/debit") return <ExecutionDashboard key={session.data} sessionId={session.data} />;
  if (path === "/app/debit/shortage") return <ExecutionDashboard key={session.data} sessionId={session.data} />;

  if (path === "/app/emergency/fund" || path === "/app/emergency/essentials") {
    return <RedirectTo to="/app/cash-flow" />;
  }
  return <RedirectTo to="/app/plan" />;
}
