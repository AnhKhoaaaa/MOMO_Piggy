/** Đường dẫn ảnh mascot trong /public/piggy (dùng được ở cả server & client component). */
export type Expression = "default" | "happy" | "thinking" | "rewarded" | "alert" | "sleep";

export const MASCOT_SRC: Record<Expression | "face" | "front" | "turnaround", string> = {
  default: "/piggy/exp_default.png",
  happy: "/piggy/exp_happy.png",
  thinking: "/piggy/exp_thinking.png",
  rewarded: "/piggy/exp_rewarded.png",
  alert: "/piggy/exp_alert.png",
  sleep: "/piggy/exp_sleep.png",
  face: "/piggy/face.png",
  front: "/piggy/front.png",
  turnaround: "/piggy/turnaround.png",
};
