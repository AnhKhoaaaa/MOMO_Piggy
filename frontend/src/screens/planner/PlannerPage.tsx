import type { ReactNode } from "react";
import { PlannerFlow, type PlannerPath } from "./PlannerFlow";

export function PlannerPage({ path, children }: { path: PlannerPath; children: ReactNode }) {
  return process.env.NEXT_PUBLIC_API_MODE === "mock" ? children : <PlannerFlow path={path} />;
}
