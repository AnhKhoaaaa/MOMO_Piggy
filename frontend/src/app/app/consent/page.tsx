import type { Metadata } from "next";
import { ConsentScreen } from "@/screens/flow/ConsentScreen";

export const metadata: Metadata = { title: "Đồng ý dữ liệu" };

export default function Page() {
  return <ConsentScreen />;
}
