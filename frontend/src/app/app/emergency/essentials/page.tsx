import type { Metadata } from "next";
import { EssentialsScreen } from "@/screens/flow/EssentialsScreen";

export const metadata: Metadata = { title: "Chi tiêu thiết yếu" };

export default function Page() {
  return <EssentialsScreen />;
}
