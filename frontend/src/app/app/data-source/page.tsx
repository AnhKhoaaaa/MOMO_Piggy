import type { Metadata } from "next";
import { DataSourceScreen } from "@/screens/flow/DataSourceScreen";

export const metadata: Metadata = { title: "Chọn nguồn dữ liệu" };

export default function Page() {
  return <DataSourceScreen />;
}
