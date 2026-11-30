import type { Metadata } from "next";
import { TttScreen } from "@/screens/flow/TttScreen";

export const metadata: Metadata = { title: "Chuyển vào Túi Thần Tài" };

export default function Page() {
  return <TttScreen />;
}
