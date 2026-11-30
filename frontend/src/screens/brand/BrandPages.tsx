/* Brand guideline Piggy — 6 trang tài liệu (responsive). Server components, không cần dữ liệu động. */
import Link from "next/link";
import { cn } from "@/lib/cn";
import { MASCOT_SRC, type Expression } from "@/components/piggy/assets";

const Img = ({ src, className, alt = "" }: { src: string; className?: string; alt?: string }) => (
  // eslint-disable-next-line @next/next/no-img-element
  <img src={src} alt={alt} className={cn("object-contain", className)} />
);

const Face = ({ size, className }: { size: number; className?: string }) => (
  <span className={cn("inline-flex shrink-0 overflow-hidden rounded-full bg-pink-50", className)} style={{ width: size, height: size }}>
    <Img src={MASCOT_SRC.face} className="size-full object-cover" />
  </span>
);

export function Kicker({ children, tone = "pink" }: { children: React.ReactNode; tone?: "pink" | "visor" }) {
  return <span className={cn("text-[13px] font-semibold tracking-[2.5px] uppercase", tone === "pink" ? "text-pink-700" : "text-visor-700")}>{children}</span>;
}

function Lockup({ size = "lg" }: { size?: "lg" | "md" }) {
  return (
    <span className="flex items-center gap-3">
      <Face size={size === "lg" ? 52 : 44} />
      <span className={cn("font-bold tracking-tight", size === "lg" ? "text-3xl" : "text-[26px]")}>Piggy</span>
      <span className="rounded-full bg-ink px-2.5 py-1 text-xs font-semibold text-white">AI agent</span>
    </span>
  );
}

/* ---------------- 00 · Cover ---------------- */
export function CoverPage() {
  const toc = ["Mascot", "Biểu cảm", "Màu sắc", "Typography", "Giọng điệu & UI chatbot", "Điểm vào trong app"];
  const hrefs = ["/brand/mascot", "/brand/expressions", "/brand/colors", "/brand/typography", "/brand/voice", "/app"];
  return (
    <div className="grid min-h-[calc(100dvh-57px)] lg:grid-cols-[minmax(0,1fr)_clamp(460px,48vw,680px)]">
      <div className="flex flex-col gap-8 px-6 py-10 md:px-20 md:py-16">
        <Lockup />
        <div className="flex flex-col gap-4 lg:mt-20">
          <Kicker>Brand guideline · v2 · 2026</Kicker>
          <h1 className="max-w-[520px] text-5xl leading-[1.05] font-semibold tracking-tight md:text-[70px]">Trợ lý tài chính AI, ngay trong ví của bạn.</h1>
          <p className="max-w-[520px] text-lg leading-[1.6] text-muted">
            Piggy biến một mong muốn như “300 triệu đặt cọc căn hộ” thành kế hoạch tích lũy có con số rõ ràng: xây quỹ khẩn cấp trước, đầu tư sau, hạ rủi ro trước ngày cần tiền.
          </p>
        </div>
        <nav className="mt-auto grid max-w-[600px] gap-x-8 border-t border-line sm:grid-cols-2">
          {toc.map((t, i) => (
            <Link key={t} href={hrefs[i]} className="flex items-center gap-4 border-b border-line py-4 text-[17px] font-medium hover:text-pink-700">
              <span className="text-[13px] font-semibold text-pink-700">0{i + 1}</span>
              {t}
            </Link>
          ))}
        </nav>
      </div>
      <div className="relative hidden overflow-hidden bg-ink lg:block">
        <span className="absolute -top-40 -right-20 size-[560px] rounded-full bg-pink-400" />
        <span className="absolute top-[540px] -left-24 size-[300px] rounded-full bg-visor-700" />
        <div className="absolute top-12 left-1/2 w-[410px] -translate-x-1/2 overflow-hidden rounded-[54px] border-[10px] border-[#0e0a22] shadow-[0_40px_80px_rgb(0_0_0/0.4)]">
          <iframe title="Trang chủ có Piggy" src="/app" className="pointer-events-none h-[844px] w-[390px] border-0" tabIndex={-1} />
        </div>
        <Img src={MASCOT_SRC.front} className="absolute bottom-10 left-5 w-60" />
      </div>
    </div>
  );
}

/* ---------------- 01 · Mascot ---------------- */
export function MascotPage() {
  return (
    <div className="flex flex-col gap-10 px-6 py-10 md:px-20 md:py-16">
      <div className="grid gap-8 lg:grid-cols-[420px_1fr]">
        <div className="flex flex-col gap-3">
          <Kicker>01 · Mascot</Kicker>
          <h1 className="text-5xl font-semibold tracking-tight md:text-[56px]">Gặp Piggy.</h1>
          <p className="text-base leading-[1.65] text-muted">
            Chú heo đất robot đeo kính visor màu Midnight với đôi mắt phát sáng: đôi mắt AI luôn để ý chi tiêu giúp bạn. Khe bỏ xu trên lưng nhắc rằng việc của Piggy là giúp bạn để dành, từng chút một.
          </p>
        </div>
        <figure className="flex flex-col gap-3 rounded-[28px] bg-pink-25 p-6">
          <Img src={MASCOT_SRC.turnaround} className="w-full" alt="Piggy ở 4 góc: chính diện, ba phần tư, nghiêng, phía sau" />
          <figcaption className="grid grid-cols-4 text-center text-[13px] text-muted">
            <span>Chính diện</span><span>Ba phần tư</span><span>Nghiêng</span><span>Phía sau · khe bỏ xu</span>
          </figcaption>
        </figure>
      </div>
      <div className="grid gap-6 md:grid-cols-3">
        <div className="flex flex-col gap-5 rounded-3xl bg-ink p-7 text-white">
          <span className="text-[13px] font-semibold tracking-[1.5px] text-pink-400">TÍNH CÁCH</span>
          {[["Lanh lợi", "Nhìn ra khoản dư trước cả bạn, nói bằng con số cụ thể."], ["Ân cần", "Nhắc nhẹ nhàng, không trách khi bạn lỡ tiêu nhiều."], ["Đáng tin", "Không bao giờ tự ý chuyển tiền khi chưa được xác nhận."]].map(([t, d]) => (
            <div key={t} className="flex flex-col gap-1"><span className="text-[22px] font-semibold">{t}</span><span className="text-sm leading-[1.5] text-visor-200">{d}</span></div>
          ))}
        </div>
        <div className="flex flex-col gap-4 rounded-3xl bg-pink-25 p-7">
          <span className="text-[13px] font-semibold tracking-[1.5px] text-pink-700">CÁCH DÙNG TRONG APP</span>
          <div className="flex items-end gap-6">
            {[[64, "64 · nút nổi"], [40, "40 · đầu chat"], [28, "28 · tin nhắn"]].map(([s, l]) => (
              <span key={l as string} className="flex flex-col items-center gap-1.5 text-xs text-muted"><Face size={s as number} className="bg-white" />{l}</span>
            ))}
          </div>
          <span className="text-[13px] font-semibold">Lockup tính năng</span>
          <div className="rounded-[18px] bg-white p-4"><Lockup size="md" /></div>
          <p className="text-[13px] leading-[1.55] text-muted">Dùng avatar khuôn mặt (cắt từ góc chính diện) trên nền tròn; dùng toàn thân cho màn chào, trạng thái trống và thông báo thành công.</p>
        </div>
        <div className="flex flex-col gap-4 rounded-3xl border border-pink-200 bg-white p-7">
          <span className="text-[13px] font-semibold tracking-[1.5px] text-pink-700">KHÔNG NÊN</span>
          <div className="grid grid-cols-3 gap-2">
            {[["Đổi màu thân", "hue-rotate-90"], ["Kéo giãn", "scale-x-150"], ["Làm mờ, khử màu", "blur-[1px] grayscale"]].map(([l, f]) => (
              <span key={l} className="flex flex-col items-center gap-2 text-center text-xs text-muted">
                <span className="flex h-[84px] w-full items-center justify-center rounded-2xl bg-[#F7F6FA]"><Face size={56} className={f} /></span>{l}
              </span>
            ))}
          </div>
          {["Không dùng Piggy thay logo của app chủ: Piggy là một tính năng.", "Không che đôi mắt visor, đó là dấu hiệu nhận ra AI.", "Không để Piggy xuất hiện trên màn thanh toán của app chủ."].map((t, i, a) => (
            <span key={t} className={cn("pb-2.5 text-sm leading-[1.5]", i < a.length - 1 && "border-b border-pink-200")}>{t}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ---------------- 02 · Biểu cảm ---------------- */
const EXPRESSIONS: { key: Expression; code: string; name: string; eyes: string; when: string; where: string }[] = [
  { key: "default", code: "DEFAULT / FRIENDLY", name: "Thân thiện", eyes: "Mắt trắng tròn", when: "Lời chào, avatar mặc định, nút Piggy nổi trên trang chủ.", where: "Dùng ở: màn đồng ý dữ liệu, chat" },
  { key: "happy", code: "HAPPY / SUCCESS", name: "Thành công", eyes: "Mắt cười", when: "Giao dịch hoàn tất, lưu kế hoạch mới, xác nhận đã hiểu.", where: "Dùng ở: trích tiền xong, lưu v2" },
  { key: "thinking", code: "THINKING / ANALYZING", name: "Đang phân tích", eyes: "Mắt nheo, vòng chấm xoay", when: "Đang tính toán hoặc tạo Bản xem thử. Thay cho vòng tải.", where: "Dùng ở: tính quỹ khẩn cấp, lập kế hoạch" },
  { key: "rewarded", code: "REWARDED / RICH", name: "Được thưởng", eyes: "Mắt sao Vàng Xu #FFD700", when: "Mốc lớn: đủ quỹ khẩn cấp, đạt mục tiêu. Hiếm, không dùng hằng ngày.", where: "Dùng ở: hoàn thành Giai đoạn 1, về đích" },
  { key: "alert", code: "ALERT / WARNING", name: "Cảnh báo", eyes: "Mắt cam, dấu chấm than", when: "Rủi ro cần dừng lại. Luôn đi kèm lý do, không dùng để dọa.", where: "Dùng ở: cảnh báo lừa đảo, thiếu khoản dư" },
  { key: "sleep", code: "IDLE / SLEEP MODE", name: "Nghỉ", eyes: "Mắt gạch, zZz", when: "Người dùng lâu không tương tác, hoặc đã tắt gợi ý của Piggy.", where: "Dùng ở: nút nổi khi tắt gợi ý" },
];

export function ExpressionsPage() {
  return (
    <div className="flex flex-col gap-8 bg-visor-50 px-6 py-10 md:px-20 md:py-16">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div className="flex flex-col gap-2"><Kicker>02 · Biểu cảm</Kicker><h1 className="text-4xl font-semibold tracking-tight md:text-[46px]">Sáu trạng thái, nói bằng đôi mắt.</h1></div>
        <p className="max-w-[420px] text-[15px] leading-[1.6] text-muted">Thân và kính visor giữ nguyên; chỉ đôi mắt đổi để báo Piggy đang làm gì. Mỗi biểu cảm gắn với một loại khoảnh khắc trong app.</p>
      </div>
      <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        {EXPRESSIONS.map((e) => (
          <div key={e.key} className="flex items-center gap-4 rounded-3xl bg-white p-5">
            <Img src={MASCOT_SRC[e.key]} className="size-[130px] shrink-0 md:size-[150px]" alt={e.name} />
            <span className="flex flex-col gap-1.5">
              <span className="text-xs font-semibold tracking-[1.5px] text-muted">{e.code}</span>
              <span className="text-[22px] font-semibold">{e.name}</span>
              <span className="text-xs text-muted">{e.eyes}</span>
              <span className="text-sm leading-[1.5]">{e.when}</span>
              <span className="text-xs font-medium text-visor-700">{e.where}</span>
            </span>
          </div>
        ))}
      </div>
      <ol className="grid gap-5 md:grid-cols-3">
        {["Mỗi màn chỉ một biểu cảm, khớp với nội dung tin nhắn đi kèm.", "Không dùng Thành công hay Được thưởng trên màn có cảnh báo hoặc tiền bị trừ.", "Biểu cảm không thay chữ: điều quan trọng phải được viết ra, cả với người đọc màn hình."].map((t, i) => (
          <li key={t} className="flex gap-2.5 text-sm leading-[1.5]"><span className="font-semibold text-pink-700">{i + 1}</span>{t}</li>
        ))}
      </ol>
    </div>
  );
}

/* ---------------- 03 · Màu sắc ---------------- */
const SCALES = [
  { name: "Hồng Piggy", tag: "Màu chính", tagCls: "bg-pink-50 text-pink-700", use: "Nút nổi, bong bóng chat, avatar, điểm nhấn",
    sw: [["50", "#FFE9F2"], ["200", "#FFC2DA"], ["400", "#FE7FB4"], ["600", "#D54E82"], ["700", "#B03A6A"]] },
  { name: "Tím Visor", tag: "Bổ trợ", tagCls: "bg-visor-50 text-visor-700", use: "Nền khung chat, Piggy đang suy nghĩ, biểu đồ, chữ",
    sw: [["50", "#F3F1FD"], ["200", "#CFC8F7"], ["400", "#8B7FE8"], ["700", "#4B3FA8"], ["900", "#1B153C"]] },
  { name: "Vàng Xu", tag: "Tương phản", tagCls: "bg-gold-50 text-gold-800", use: "Mốc đạt, phần thưởng, mắt sao của Piggy",
    sw: [["50", "#FFF8D6"], ["200", "#FFEA80"], ["400", "#FFD700"], ["600", "#E0A800"], ["800", "#7A5600"]] },
];
const ROOTS = [["#FE7FB4", "Piggy Pink", "text-ink"], ["#D54E82", "Piggy Rose", "text-white"], ["#1B153C", "Midnight", "text-white"], ["#FFD700", "Vàng Xu", "text-ink"], ["#FFFFFF", "White", "text-ink"]];

export function ColorsPage() {
  return (
    <div className="flex flex-col gap-8 px-6 py-10 md:px-20 md:py-16">
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-end">
        <div className="flex max-w-[840px] flex-col gap-2"><Kicker>03 · Màu sắc</Kicker><h1 className="text-4xl leading-[1.12] font-semibold tracking-tight md:text-[42px]">Hồng từ thân heo, tím từ kính visor, vàng từ đôi mắt sao.</h1></div>
        <p className="max-w-[372px] text-[15px] leading-[1.6] text-muted">Năm màu gốc lấy trực tiếp từ mascot. Mỗi màu gốc mở thành một dãy sắc độ có nhiệm vụ riêng.</p>
      </div>
      <div className="grid gap-10 lg:grid-cols-[400px_1fr]">
        <div className="flex flex-col gap-5">
          <div className="grid grid-cols-5 gap-2">
            {ROOTS.map(([hex, name, fg]) => (
              <div key={hex} className={cn("flex h-[220px] flex-col justify-between rounded-[14px] p-3 md:h-[330px]", fg, hex === "#FFFFFF" && "border border-line")} style={{ background: hex }}>
                <span className="text-xs font-semibold">{hex}</span>
                <span className="rotate-180 text-[15px] font-semibold [writing-mode:vertical-rl]">{name}</span>
              </div>
            ))}
          </div>
          <span className="text-sm font-semibold">Tỉ lệ trong không gian của Piggy</span>
          <div className="flex h-[34px] overflow-hidden rounded-[10px] border border-line">
            {[["#FFFFFF", 50], ["#1B153C", 20], ["#FE7FB4", 15], ["#CFC8F7", 10], ["#FFD700", 5]].map(([c, w]) => <span key={c} style={{ background: c as string, width: `${w}%` }} />)}
          </div>
          <span className="text-xs text-muted">Trắng 50 · Midnight 20 · Hồng 15 · Tím 10 · Vàng 5</span>
          <span className="text-sm font-semibold">Quy tắc phối</span>
          <ul className="flex flex-col gap-2 text-[13px] leading-[1.5] text-muted">
            <li>Nút chính: nền Midnight, chữ trắng. Chữ trắng trên Piggy Rose chỉ dùng từ 24px, hoặc 19px đậm.</li>
            <li>Trên mọi tông 50 đến 500, dùng chữ Midnight.</li>
            <li>Vàng chỉ dành cho khoảnh khắc được thưởng (mắt sao, mốc đạt), tối đa 5% diện tích. Chữ trên nền vàng luôn là Midnight.</li>
          </ul>
        </div>
        <div className="flex flex-col gap-8">
          {SCALES.map((s) => (
            <div key={s.name} className="flex flex-col gap-3">
              <div className="flex flex-wrap items-center gap-2.5"><span className="text-[17px] font-semibold">{s.name}</span><span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", s.tagCls)}>{s.tag}</span><span className="text-[13px] text-muted">{s.use}</span></div>
              <div className="grid grid-cols-5 gap-2.5">
                {s.sw.map(([k, hex]) => (
                  <span key={k} className="flex flex-col gap-1.5">
                    <span className={cn("h-[84px] rounded-[14px]", hex === "#F3F1FD" && "border border-line")} style={{ background: hex }} />
                    <span className="text-xs"><strong className="font-semibold">{k}</strong> · {hex}</span>
                  </span>
                ))}
              </div>
            </div>
          ))}
          <div className="flex flex-col gap-3">
            <span className="text-[17px] font-semibold">Màu trạng thái</span>
            <div className="grid gap-2.5 sm:grid-cols-3">
              <span className="rounded-btn bg-success-50 px-3 py-2.5 text-[13px] font-semibold text-success-700">Thành công · #0E7A5C</span>
              <span className="rounded-btn bg-warn-50 px-3 py-2.5 text-[13px] font-semibold text-warn-700">Lưu ý · #8A5A00</span>
              <span className="rounded-btn bg-danger-50 px-3 py-2.5 text-[13px] font-semibold text-danger-700">Cảnh báo · #B42335</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ---------------- 04 · Typography ---------------- */
export function TypographyPage() {
  const scale = [
    ["Display", "Gặp Piggy", "text-[48px] font-semibold tracking-tight leading-[1.15]", "48/56 · SemiBold"],
    ["Số tiền", "120.000 ₫", "text-[22px] font-semibold tnum", "22/28 · SemiBold"],
    ["Tiêu đề chat", "Piggy", "text-[17px] font-semibold", "17/24 · SemiBold"],
    ["Tin nhắn", "Tuần này bạn dư 120.000 ₫ đó.", "text-[15px] leading-[22px]", "15/22 · Regular"],
    ["Nút, chip", "Bỏ vào heo", "text-sm font-semibold", "14/20 · SemiBold"],
    ["Chú thích", "AI agent · vừa xong", "text-xs font-medium text-muted", "12/16 · Medium"],
  ];
  return (
    <div className="grid gap-10 bg-visor-50 px-6 py-10 md:px-20 md:py-16 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="flex flex-col gap-5">
        <Kicker tone="visor">04 · Typography</Kicker>
        <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">Be Vietnam Pro</h1>
        <p className="max-w-[560px] text-base leading-[1.65] text-muted">Font không chân thiết kế cho tiếng Việt: dấu thanh rõ, không chồng nhau ở cỡ nhỏ trong bong bóng chat. Nét tròn hợp với thân hình tròn trịa của Piggy, và đủ trung tính để đọc con số tài chính.</p>
        <div className="flex flex-wrap gap-2">
          {[["Regular", "font-normal"], ["Medium", "font-medium"], ["SemiBold", "font-semibold"], ["Bold", "font-bold"]].map(([l, c]) => <span key={l} className={cn("rounded-lg bg-white px-3 py-1.5 text-sm", c)}>{l}</span>)}
        </div>
        <div className="mt-auto flex flex-wrap items-end gap-3">
          <span className="text-[clamp(68px,13vw,150px)] leading-[0.9] font-semibold tracking-[-6px]">AaĐđ</span>
          <Img src={MASCOT_SRC.front} className="mb-2 w-16 sm:w-24 md:w-[130px]" />
        </div>
      </div>
      <div className="flex flex-col gap-3">
        <span className="text-sm font-semibold">Thang chữ cho giao diện chatbot</span>
        <div className="flex flex-col rounded-3xl bg-white px-4 py-2 sm:px-7">
          {scale.map(([k, sample, cls, spec], i) => (
            <div key={k} className={cn("grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 py-4 sm:grid-cols-[100px_minmax(0,1fr)_auto]", i < scale.length - 1 && "border-b border-line")}>
              <span className="text-xs text-muted">{k}</span>
              <span className={cn("col-span-2 row-start-2 sm:col-span-1 sm:row-start-auto", cls)}>{sample}</span>
              <span className="col-start-2 row-start-1 text-right text-xs text-muted sm:col-start-auto sm:row-start-auto">{spec}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ---------------- 05 · Giọng điệu & UI chatbot ---------------- */
export function VoicePage() {
  const pairs = [
    ["Tháng này có khoản chi đột xuất, khả năng tiết kiệm dài hạn của bạn vẫn giữ nguyên.", "Bạn đã chi vượt mức. Kế hoạch có nguy cơ thất bại."],
    ["Lợi suất tham chiếu 9,8%/năm: giả định, chưa trừ phí và thuế, không cam kết.", "Danh mục này sinh lời 9,8% mỗi năm."],
    ["Piggy không khuyến nghị mã quỹ cụ thể. Bạn có thể tự so sánh tại màn hình đối tác.", "Bạn nên mua quỹ cổ phiếu X ngay."],
    ["Piggy thấy 3 dấu hiệu rủi ro. Bạn xem kỹ trước khi chuyển nhé.", "LỪA ĐẢO! Dừng lại ngay!"],
  ];
  return (
    <div className="grid gap-12 bg-visor-50 px-6 py-10 md:px-20 md:py-16 lg:grid-cols-2">
      <div className="flex flex-col gap-5">
        <Kicker>05 · Giọng điệu</Kicker>
        <h1 className="text-4xl leading-[1.1] font-semibold tracking-tight md:text-[44px]">Như một người bạn giỏi tính toán.</h1>
        <div className="grid gap-3 sm:grid-cols-3">
          {[["[01]", "Thân thiện", "Xưng “bạn”, câu ngắn, không thuật ngữ khi không cần."], ["[02]", "Rõ ràng", "Dùng đúng con số của engine và chỉ một hành động tiếp theo."], ["[03]", "Trung thực", "Nói rõ giả định, không hứa lợi nhuận, không nêu mã quỹ."]].map(([n, t, d]) => (
            <div key={n} className="flex flex-col gap-1.5 rounded-[18px] bg-white p-4"><span className="text-xs font-semibold text-pink-700">{n}</span><span className="text-base font-semibold">{t}</span><span className="text-[13px] leading-[1.5] text-muted">{d}</span></div>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <span className="text-[13px] font-semibold text-success-700">Nên viết</span>
          <span className="text-[13px] font-semibold text-danger-700">Không nên viết</span>
          {pairs.flatMap(([good, bad]) => [
            <span key={good} className="rounded-[14px] border-[3px] border-success-700 bg-white p-3.5 text-sm leading-[1.5]">{good}</span>,
            <span key={bad} className="rounded-[14px] border-[3px] border-danger-700 bg-white p-3.5 text-sm leading-[1.5] text-muted">{bad}</span>,
          ])}
        </div>
        <span className="text-sm font-semibold">Từ ngữ thống nhất</span>
        <div className="flex flex-wrap gap-2">
          {["Khoản dư nền · Khoản dư kỳ này", "Bản xem thử → Xác nhận lưu thay đổi", "Quỹ khẩn cấp · Giai đoạn 1, 2, 3", "Tỷ suất sinh lời, không dùng “rủi ro 0%”"].map((t) => <span key={t} className="rounded-full bg-white px-3 py-1.5 text-[13px]">{t}</span>)}
        </div>
      </div>
      <div className="flex flex-col gap-6">
        <Kicker>Thành phần UI chatbot</Kicker>
        <p className="text-sm text-muted">Toàn bộ thành phần dưới đây là component thật trong <code className="rounded bg-white px-1">src/components</code>. Xem trực tiếp trong luồng app:</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {[["Tin nhắn & nhãn Trợ lý AI", "/app/goal/chat"], ["Trả lời nhanh", "/app/goal/chat"], ["Nút chính / phụ / cảnh báo", "/app/transfer"], ["Thẻ Bản xem thử", "/app/plan/preview"], ["Thông báo pháp lý", "/app/ttt"], ["Nút Piggy nổi", "/app"]].map(([t, h]) => (
            <Link key={t} href={h} className="flex items-center justify-between rounded-[18px] bg-white p-4 text-sm font-semibold hover:ring-2 hover:ring-pink-200">{t}<span className="text-pink-700">→</span></Link>
          ))}
        </div>
        <div className="grid gap-4 text-[13px] leading-[1.6] sm:grid-cols-2">
          <span><strong>Bo góc:</strong> <span className="text-muted">12 nút nhỏ · 18 bong bóng, thẻ · 28 tấm trượt · tròn cho nút chính, chip</span></span>
          <span><strong>Khoảng cách:</strong> <span className="text-muted">lưới 4px · 8 · 12 · 16 · 24 · 32; vùng chạm tối thiểu 44px</span></span>
        </div>
      </div>
    </div>
  );
}
