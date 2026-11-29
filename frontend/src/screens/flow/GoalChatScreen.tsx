"use client";
import { useState } from "react";
import { api } from "@/core/api";
import { useApi } from "@/core/useApi";
import { vnd } from "@/core/format";
import { Button } from "@/components/ui/Button";
import { Loading } from "@/components/ui/primitives";
import { AiBanner, AiBubble, ChatHeader, Screen, UserBubble } from "@/components/piggy";
import Link from "next/link";

/** 04 · Đặt mục tiêu qua chat (US3.02) — AI chỉ hỏi bù 1 câu; mọi tin AI gắn nhãn "Trợ lý AI". */
export function GoalChatScreen() {
  const { data, loading, setData } = useApi(api.goals.chat);
  const [text, setText] = useState("");

  const send = async (msg: string) => {
    if (!msg.trim()) return;
    setText("");
    setData(await api.goals.sendMessage(msg));
  };

  return (
    <Screen>
      <ChatHeader back="/app/cash-flow" />
      <AiBanner />
      {loading && <Loading lines={4} />}
      {data && (
        <main className="flex flex-1 flex-col gap-3 p-4">
          {data.turns.map((t, i) =>
            t.role === "ai" ? <AiBubble key={i}>{t.text}</AiBubble> : <UserBubble key={i}>{t.text}</UserBubble>,
          )}
          {data.quickReplies.length > 0 && (
            <div className="-mt-1 ml-9 flex flex-wrap gap-2" aria-label="Trả lời nhanh">
              {data.quickReplies.map((q) => (
                <button key={q} type="button" onClick={() => send(q)}
                  className={q === "Khác" ? "h-10 rounded-full bg-pink-400 px-3.5 text-[13px] font-semibold" : "h-10 rounded-full border border-pink-200 bg-white px-3.5 text-[13px] font-semibold"}>
                  {q}
                </button>
              ))}
            </div>
          )}
          {data.draft && (
            <div className="ml-9 flex flex-col gap-3 rounded-card bg-white p-3.5">
              <span className="text-xs font-semibold text-visor-700">Mục tiêu Piggy hiểu được</span>
              <div className="grid grid-cols-2 gap-y-2 text-[13px]">
                {[
                  ["Tên", data.draft.name],
                  ["Số tiền", data.draft.amount === null ? "Theo quỹ khẩn cấp" : vnd(data.draft.amount)],
                  ["Kỳ hạn", `${data.draft.termMonths} tháng`],
                  ["Vốn sẵn có", vnd(data.draft.initialCapital)],
                ].map(([k, v]) => (
                  <span key={k} className="flex flex-col"><span className="text-muted">{k}</span><span className="font-semibold">{v}</span></span>
                ))}
              </div>
              <div className="grid gap-2 min-[361px]:grid-cols-[auto_minmax(0,1fr)]">
                <Button href="/app/goal/form" variant="secondary" size="sm" className="px-4">Sửa</Button>
                <Button href="/app/emergency/essentials" size="sm" onClick={() => data.draft && api.goals.create(data.draft)}>Đúng rồi, lập kế hoạch</Button>
              </div>
            </div>
          )}
        </main>
      )}
      <div className="sticky bottom-0 flex gap-2 border-t border-line bg-white px-4 pt-3 pb-[max(16px,env(safe-area-inset-bottom))]">
        <form className="flex flex-1" onSubmit={(e) => { e.preventDefault(); send(text); }}>
          <label className="flex-1">
            <span className="sr-only">Tin nhắn cho Piggy</span>
            <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Nhắn cho Piggy..." className="h-11 w-full rounded-full bg-visor-50 px-4 text-[15px] outline-none focus:ring-2 focus:ring-visor-200" />
          </label>
        </form>
        <Link href="/app/goal/form" aria-label="Nhập bằng biểu mẫu" className="flex h-11 items-center rounded-full bg-visor-50 px-3 text-[13px] font-semibold text-visor-700">
          Biểu mẫu
        </Link>
      </div>
    </Screen>
  );
}
