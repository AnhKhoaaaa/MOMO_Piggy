import type { ReactNode } from "react";
import { PlannerFlow, type PlannerPath } from "./PlannerFlow";

export function PlannerPage({ path, children }: { path: PlannerPath; children?: ReactNode }) {
  void children;
  return <PlannerFlow path={path} />;
}
