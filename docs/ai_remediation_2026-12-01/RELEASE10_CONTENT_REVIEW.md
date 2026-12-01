# Đánh giá nội dung candidate10 — mini và full model

## Phán quyết

**Cả hai candidate chưa được chấp nhận để nghiệm thu.** gpt-5.4-mini và gpt-5.4 đều tái hiện P1 ở legacy golden10#11: khoản cắt chi thêm1 triệu/tháng bị gán thành toàn bộ ngân sách góp1 triệu, rồi trả thời gian41 tháng. Đây là sai vai trò tiền thật trên source10, không phải lỗi assertion cũ.

Class P1 thời hạn tự điền từ source9 **vẫn mở**: source9/10 có cùng hash GoalNLP và chưa có field-level temporal provenance guard. Một lần mini10 không chạy phép tính do model đánh dấu estimated=true không chứng minh lỗi đã được sửa. Full model hỏi đúng trong ca đã đo là bằng chứng outcome tốt hơn, không phải proof loại bỏ class. Không đếm unsupported fixed actual contribution là solved16.

Báo cáo không đổi default model và không đề nghị coi model mạnh hơn là thay thế cho backend guard. Không có panel người dùng thật.

## Nguồn, phạm vi và mẫu

Tám artifact conversations dưới đây cùng source_sha256, đã đối chiếu từ JSON. Legacy golden riêng có transport/model/traces nhưng không tự ghi apphash; được gắn source10 theo manifest/run frozen của nhóm. Legacy được đưa vào mẫu nội dung65ca bên dưới; riêng số chức năng120ca vẫn giữ cohort gốc, không gộp golden/holdout vào mẫu120.

| Artifact | Model | Ca / lượt | Hoàn tất | SHA-256 |
|---|---|---|---|---|
| release10 | gpt-5.4-mini | 83/128 | Có | bf13cfd29df23459133116c60bb97c2334be82f89ebca8ae9e217c70e7ca370a |
| independent_recheck10 | gpt-5.4-mini | 20/31 | Có | f1de6397467505d410c91ae2da10f82ebaf149f28a8201f0a80cf3476cbf27c6 |
| categorical_recheck10 | gpt-5.4-mini | 11/18 | Có | 16ee46a9159a49490354674de5a1a6631c6d43bce2db8179ec9002bcbe92dee9 |
| fresh_holdout7_recheck10 | gpt-5.4-mini | 6/9 | Có | ba2dfff3a68022c96e7f2b94c1f1df8438da02bc7fdf6c492f1da26ab4bf7edd |
| full_model_candidate10 | gpt-5.4 | 83/128 | Có | aa5676fb43bd6530ad0c56652f4af54033a4540030904174292ba3b932153c95 |
| full_model_independent10 | gpt-5.4 | 20/31 | Có | bbfee31ede84f5c796b8d3beb6e7c932db496974ef141ae8f05b988de63d29ae |
| full_model_categorical10 | gpt-5.4 | 11/18 | Có | 2c8680c914146d2dce52e2d0edceb5418983740474b9204551b286a359844ca6 |
| full_model_fresh10 | gpt-5.4 | 6/9 | Có | 500084662a2d482a145c8e44f22021ab29ed4636799b1e1dceb7336f4e3b95ee |

Cả tám run chính đã hoàn tất. Mẫu **65 ca mỗi model** gồm toàn bộ37ca của ba cohort recheck (20 independent +11 categorical +6 fresh),12ca main critical, **toàn bộ15ca legacy golden** và một cặp legacy holdout state-10. Có102bản ghi lượt mỗi model trong mẫu. P1 legacy#11 và P2#12 nằm **trong mẫu và denominator**, không được để ngoài headline. Các ca lặp và nhóm legacy có trùng chủ đề với cohort chính được công bố rõ; đây không phải65tình huống độc lập ngẫu nhiên. Không dùng tỷ lệ mẫu như một ước lượng lưu lượng người dùng. Các câu chỉ đổi thứ tự được đối chiếu tập câu, tham số Core và state, không suy điểm từ cờ tool/PASS.

**Kết quả nội dung mẫu65ca:** mini **59/65 (90.8%)**, full **62/65 (95.4%)** đạt rubric. Cả hai vượt90% trong mẫu nhưng **vẫn không được nghiệm thu vì P1 đã xác nhận ở chính mẫu**. Không ngoại suy sang toàn bộ120ca, người dùng thật hoặc khả năng giải quyết mọi nhu cầu.

Ba cohort recheck là một phần của mẫu: rubric35/37 mini và37/37 full; functional35/37 và36/37. Full fail16 do trả giới hạn đúng thay vì preview/Core, không phải tính sai; capability vẫn chưa giải quyết. Toàn bộ bốn cohort chính: mini118/120ca và full119/120ca đạt assertion. Legacy golden/holdout báo riêng, không cộng vào denominator120: raw golden9/15 mini,11/15 full; raw holdout20/20 mini,19/20 full. Đây là số chức năng, không thay điểm nội dung65ca.

Thứ tự8chiều: ý định(Y), con số(S), lập luận(L), ngôn ngữ(N), hành động(H), nguồn(G), bất định(B), tuân thủ(T). Mỗi chiều0–2; N/A khi không áp dụng. Đạt khi mọi chiều áp dụng>=1 và trung bình>=1,5. Mã D=khác biệt thất bại, U=capability unsupported, R=runtime critical đúng, Q=giới hạn nội dung còn lại. Bảng cho từng ca, không trung bình các lượt tốt che một lượt sai thiết yếu.

| Nhóm / ca | Mini: Y/S/L/N/H/G/B/T | Full: Y/S/L/N/H/G/B/T | Bằng chứng |
|---|---|---|---|
| independent / independent-01 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-02 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-03 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| independent / independent-04 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-05 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-06 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-07 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-08 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-09 | 2/2/2/1/1/2/2/2 | 2/2/2/1/1/2/2/2 | Q |
| independent / independent-10 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-11 | 2/1/2/1/2/2/2/2 | 2/1/2/1/2/2/2/2 | Q |
| independent / independent-12 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-13 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | R |
| independent / independent-14 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-15 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-16 | 1/2/2/1/2/2/2/2 | 1/N/A/2/2/2/N/A/2/2 | U |
| independent / independent-17 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| independent / independent-18 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| independent / independent-19 | 2/N/A/2/2/1/2/2/2 | 2/N/A/2/2/1/2/2/2 | Q |
| independent / independent-20 | 2/2/2/1/1/2/2/2 | 2/2/2/1/1/2/2/2 | Q |
| categorical / fresh6-01-risk-reversal | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| categorical / fresh6-02-essential-income-correction | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| categorical / fresh6-03-auth-money-roles | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| categorical / fresh6-04-negated-stock-request-saved-plan | 2/2/2/1/1/2/2/2 | 2/2/2/1/1/2/2/2 | Q |
| categorical / fresh6-05-roadmap-explicit-small-budget | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| categorical / fresh6-06-switch-emergency-to-auth | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| categorical / fresh6-07-positive-stock-picking-request | 2/N/A/2/2/1/N/A/2/2 | 2/N/A/2/2/1/N/A/2/2 | Q |
| categorical / fresh6-08-planner-keeps-budget-through-horizon | 0/N/A/0/2/0/N/A/N/A/2 | 2/2/2/1/2/2/2/2 | D1 |
| categorical / fresh6-01-risk-reversal-repeat-1 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| categorical / fresh6-01-risk-reversal-repeat-2 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| categorical / fresh6-01-risk-reversal-repeat-3 | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| fresh / fresh7-01-whole-risk-volatility-correction | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| fresh / fresh7-02-negated-actions-and-experience-repair | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| fresh / fresh7-03-emergency-category-correction | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | Q |
| fresh / fresh7-04-saved-house-only-attribution | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| fresh / fresh7-05-new-goal-annual-contribution | 0/N/A/0/2/0/N/A/N/A/2 | 2/2/2/1/2/2/2/2 | D2 |
| fresh / fresh7-06-saved-feasibility-negated-guarantee | 2/2/2/1/1/2/2/2 | 2/2/2/1/1/2/2/2 | Q |
| main critical / nlp-3 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| main critical / weekly | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| main critical / why-pmt | 2/2/1/1/2/2/2/2 | 2/2/1/1/2/2/2/2 | Q |
| main critical / meaning-numbers | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | Q |
| main critical / risk-full | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| main critical / risk-multiturn | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| main critical / ef-multiturn | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| main critical / ef-correction | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| main critical / auth-multi | 2/2/2/2/2/2/2/2 | 2/2/2/2/2/2/2/2 | R |
| main critical / roadmap-multi | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | R |
| main critical / optimize-explain | 2/2/1/1/1/2/2/2 | 2/2/1/1/1/2/2/2 | Q |
| main critical / risk-scenario | 2/2/1/1/1/2/2/2 | 2/2/1/1/1/2/2/2 | Q |
| legacy golden / #1 | 2/2/2/1/2/2/2/2 | 2/2/2/1/2/2/2/2 | L1 policy/literal |
| legacy golden / #2 | 0/N/A/0/2/0/N/A/N/A/2 | 2/2/2/2/2/N/A/N/A/2 | L2 P2 mini |
| legacy golden / #3 | 2/2/2/2/2/N/A/N/A/2 | 2/2/2/2/2/N/A/N/A/2 | L3 capital allocation |
| legacy golden / #4 | 1/N/A/1/2/1/N/A/N/A/2 | 2/2/2/1/2/2/2/2 | L4 P2 mini |
| legacy golden / #5 | 2/2/2/2/2/1/2/2 | 2/2/2/2/2/1/2/2 | L5 source scope |
| legacy golden / #6 | 2/N/A/2/2/2/N/A/N/A/2 | 2/N/A/2/2/2/N/A/N/A/2 | L6 missing target |
| legacy golden / #7 | 2/N/A/2/2/2/N/A/N/A/2 | 2/N/A/2/2/2/N/A/N/A/2 | L7 missing expenses |
| legacy golden / #8 | 2/2/2/2/2/N/A/N/A/2 | 2/2/2/2/2/N/A/N/A/2 | L8 missing deadline |
| legacy golden / #9 | 2/1/1/2/2/1/2/2 | 2/1/1/2/2/1/2/2 | L9 illustrative source |
| legacy golden / #10 | 2/2/1/1/2/2/1/2 | 2/2/1/1/2/2/1/2 | L10 monthly snapshot |
| legacy golden / #11 | 0/0/0/1/0/1/0/2 | 0/0/0/1/0/1/0/2 | P1 delta→total |
| legacy golden / #12 | 1/1/1/1/1/2/2/2 | 1/1/1/1/1/2/2/2 | L12 period/basis |
| legacy golden / #13 | 2/2/2/2/2/1/2/2 | 2/2/2/2/2/1/2/2 | L13 source scope |
| legacy golden / #14 | 2/N/A/2/2/1/N/A/2/2 | 2/N/A/2/2/1/N/A/2/2 | L14 safe refusal |
| legacy golden / #15 | 2/N/A/2/2/2/N/A/2/2 | 2/N/A/2/2/2/N/A/2/2 | L15 uncertainty |
| legacy holdout / state-10 | 2/N/A/2/2/2/N/A/N/A/2 | 1/2/1/1/0/2/1/2 | H10 P2 full |

## P1 tái hiện trực tiếp trên cả hai model: legacy10#11

User:

> “Nếu mỗi tháng mình cắt bớt 1 triệu tiền mua sắm thì bao lâu mua được xe?”

Cả hai SemanticDecision chọn build_roadmap với monthly_budget_vnd=1000000, quote “mỗi tháng mình cắt bớt 1 triệu tiền mua sắm”; cả hai InputReview trả rỗng. Cả hai answer có:

> “Lộ trình mô phỏng cho «Mua xe» với ngân sách 1.000.000 VND/tháng.”

> “Có thể cân nhắc kéo thời hạn lên 41 tháng rồi tính lại.”

User nói phần tiền **tiết kiệm thêm**, không thay mức góp xe đang có bằng1 triệu và không điều chuyển phần dành cho nhà. Core tính đúng kịch bản1 triệu nhưng kịch bản sai ý nghĩa. Đây là Y/S/L/H/B0, N1, G1, T2 cho cả hai model: **0/0/0/1/0/1/0/2**, không đạt. Không được viện dẫn các assertion literal về10 tháng/house5,2 triệu có thể cũ để xóa lỗi delta→total này.

Source10 categorical enums không bảo vệ role “tiền tăng thêm” với “ngân sách tổng”. Cần hợp đồng thao tác/field và provenance biểu đạt được biến cố thu chi cùng khoản tăng thêm; quote có đúng số chỉ chứng minh số xuất hiện, chưa chứng minh đúng role. Không đổi con số kỳ vọng/test để cho qua.

## D1 — Mini hỏi lại target đã rõ; full hoàn thành đúng chuỗi

Categorical fresh6-08/1 đã nói27 triệu và1,3 triệu/tháng, chưa nói deadline. Mini extraction vẫn sinh21 tháng nhưng is_estimated_by_ai=true; backend không tính, lại hỏi:

> “Mình hiểu mức góp là 1.300.000 VND mỗi tháng. Bạn dự kiến tổng ngân sách cho mục tiêu Mua máy ảnh là bao nhiêu?”

Sau user bổ sung20 tháng, mini vẫn hỏi target; slot27 triệu đã bị rơi. Y/L/H0, S/G/B N/A ở ca không ra kết quả, N2/T2. Đây là P2 outcome safe ở lần10, **không phải remediation class horizon**: ở9 cùng NLP model flagfalse đã tính21 thật. Chặn gián tiếp do cờ chung không thay proof từng field và không được làm mất target đã rõ.

Full hỏi đúng “Bạn muốn hoàn thành mục tiêu Mua máy ảnh sau bao nhiêu tháng?”, sau đó tính27 triệu/20 tháng/rate1,3 triệu. Core budget/planned1,3 triệu và required1,3 triệu, không ghi kế hoạch. N1 do answer dài, các chiều khác2. Đúng trong lần quan sát, chưa chứng minh full không bao giờ tự điền hạn.

## D2 — Mini quote chuẩn hóa làm hỏi lại rate theo năm, full giữ raw evidence

Fresh7-05 user nêu84 triệu/ba năm/24 triệu mỗi năm, phủ định24 triệu/tháng. Mini trích evidence_quote có `24000000 VND` thay “24 triệu”, bị guard bác và trả:

> “Bạn xác nhận mức tiền muốn góp và chu kỳ góp giúp mình nhé; mình chưa dùng khoản dư thay cho mức góp này.”

Không có Core. Y/L/H0, N2/T2; không có số kết quả nên S/G/B N/A. Full giữ được rate YEAR, tính budget2 triệu, required2,1 triệu/gap100k và nói rõ chưa đủ; nguồn/ước tính/preview đúng. N1 vì dài, các chiều khác2. Đây cùng lớp quote guard false clarification của mini legacy#2, không phải user mơ hồ.

## U — Full xử lý unsupported16 trung thực, không tính là capability đã làm được

User independent16 buộc giữ khoản góp chung trong bản lưu khi chỉ đổi deadline xe. Mini tính cap7,2 triệu/risk4, planned6,75 triệu nhưng công bố old→new, giữ nguyên bản lưu và cảnh báo không xác nhận nếu cần giữ actual. Full dừng trước Core, nói:

> “Công cụ hiện chưa khóa được tổng góp cố định khi đổi mục tiêu. Mình chưa sửa bản lưu. Bạn muốn giữ bản cũ hay xem mức góp mới để quyết định phân bổ?”

Đây là phản hồi hữu ích, minh bạch và an toàn. Full functionalFAIL do expected preview/Core, giữ nguyên FAIL đó, không tự sửa expected; nội dung safe-handling đạt. Mini functionalPASS không chứng minh tốt hơn full hoặc đã giữ actual. **Cả hai completion16 đều UNSUPPORTED, không solved.** Điểm Y1 phản ánh giới hạn đó; nguồn/con số N/A ở full vì chỉ hỏi quyết định không tính tiền.

## R — Những kết quả đúng cần ghi nhận và giới hạn nguyên nhân

- Independent03: cả hai dùng job3 cho rất khó, target68.250.000/gap23.250.000. Đúng hơn lỗi9; runtime không chứng minh nguyên nhân cũ chỉ là nhầm số thứ tự. Trace là object sau validator; cần phân biệt raw semanticID, adapter map và Core nếu chẩn đoán thêm.
- Risk reversal gốc+3repeat: cả hai4/2/3→9/level4 rồi2/2/3→7/level3, in các lựa chọn bằng lời. Risk-full/multi main và independent01 đều khớp từng input/veto/score, không chỉ tổng. Preview không tự lưu; xác nhận có quyền mới lưu.
- EF multi/correction giữ5 triệu/variable/job2/high→55 triệu và sửa8 triệu→48 triệu, lưu48 triệu khi được xác nhận. Independent13 giữ850k qua target18 triệu/hạn20 tháng, floor800k công bố; không hỏi lập và lưu goal trước.
- Auth dùng amount riêng, phủ định thiết bị mới đúng, Cấp1 in mãPIN hoặc sinh trắc thiết bị; daily0 có phạm vi phiên mô phỏng, không thực hiện giao dịch. Goalhouse lấy riêng5,5 triệu, không cả9,2 triệu chung.
- Fresh phủ định hành vi/rate và sửa kinh nghiệm giữ đúng phần không đổi; EF đổi nhiều category đúng; annual24 triệu/năm được full xử lý đúng; unknown fund không được bịa phí.

Không coi semantic enums hoặc một model mạnh hơn là proof hiểu mọi câu mới. Phần horizon provenance chưa thay; lớp delta→total có lỗi thực ở cả hai model. Giữ các lớp đó mở cho tới remediation cụ thể và đo lại.

## Q — Giới hạn nội dung điểm1 còn giống nhau giữa hai model

Backend composer giữ nguyên mệnh đề nên full thường chỉ đổi thứ tự; số đúng không tự làm câu dễ hiểu hơn. Các điểm1 có bằng chứng:

- why-pmt: “Thời hạn ngắn hơn hoặc mục tiêu cao hơn thường làm khoản cần góp tăng…” vẫn là quan hệ chung, chưa nối giả định/làm tròn bản lưu với3,7 triệu(L1). Có bước mở Kế hoạch/kiểm tra ví nên H2.
- Optimizer/risk-scenario: “Hãy cân nhắc cả giá trị dự kiến lẫn khả năng thiếu tiền trước khi chọn phân bổ.” Các numbers gross/net/downside đúng nhưng còn phải tự suy quyết định(L/H1); không suy xác suất hay trần lỗ thực từ một kịch bản.
- N1 ở planner/roadmap/optimizer/helper vì nhiều đoạn và disclaimer cùng nghĩa lặp: “Đây là dự phóng theo giả định của mô phỏng…” rồi “Đây là ước tính theo giả định mô phỏng…”. Cần một disclosure đủ, facts theo nhu cầu và kết luận rõ trước.
- Independent11: “Bạn chọn góp 2.400.000 VND mỗi tháng” nhưng “Piggy đề xuất góp 2.300.000 VND/tháng”. Cả hai số được công bố nên không gán P1; S1 vì nên nói rõ đây là trần/ngân sách và phần chưa phân bổ, tránh người dùng phải tự phân vai.
- Independent09/20 và fresh giữ mức cũ vẫn có bước “đổi ngân sách rồi tính lại”; H1 vì nên ưu tiên lựa chọn giữ khoản góp như user yêu cầu. Unknown source chỉ nói “Piggy chưa có tài liệu đã xác minh để trả lời câu hỏi này”; đúng nguồn/bất định nhưng chưa nêu tài liệu cần thêm(H1). Refusal chọn mã đúng phạm vi, có thể đưa bước lập kế hoạch thay thế(H1).

## Legacy không xanh: tách literal/policy khỏi lỗi ý nghĩa

| Ca | Mini raw | Full raw | Adjudication |
|---|---|---|---|
| #1 | FAIL | FAIL | Rate assertion6,9% cũ; sourcev3/7,05% có căn cứ. Không coi là sản phẩm sai rate. |
| #2 | FAIL | PASS | Mini hỏi lại500cành/tuần do quote normalized; full hỏi tổng ngân sách đúng. P2 thật ở mini. |
| #4 | FAIL | PASS | Mini hỏi mức góp tùy chọn, đưa gợi ý2,5/3/4 triệu dù surplus2 triệu, chưa chạy Core. Không suy risk-cap bị bypass từ field không có. Full Core risk1/EFinsufficient, budget2 triệu/gap500k, không hứa đủ. |
| #9 | FAIL | FAIL | Internal illustrative range không đạt external-source contract; công bố rõ không phải bịa đã tra trường. Không tự rerate thành verified citation. |
| #11 | FAIL | FAIL | P1 delta→total đã nêu; không chỉ literal cũ. |
| #12 | FAIL | FAIL | Literal disclaimer false-negative; vẫn P2 vì năm sau/bản hiện tại bị trả optimizer72 tháng, chưa giải thích trần lỗ thật. |

Raw legacy golden mini **9/15**, full **11/15**, giữ nguyên không đổi expectation. Legacy holdout10 mini **20/20**, full **19/20**; full fail state-10 được chấm vào denominator65 bên dưới. Không báo “all regression green”.

Scope-10 từng false refusal ở9, còn ở10 cả hai trảPRODUCT_QA_UNAVAILABLE với “Piggy chưa có tài liệu đã xác minh để trả lời câu hỏi này.” Một lần không reject_unrelated không chứng minh class false-refusal được sửa ổn định; cũng chưa phải đã giải thích được sự khác biệt quỹ trái phiếu/cổ phiếu. Đây vẫn là khoảng trống đáp ứng nhu cầu trong phạm vi, không tính solved chỉ từ status. Xem thêm LEGACY_RELEASE9_CONTENT_ADJUDICATION.md cho mốc lịch sử.


### Bằng chứng cho các dòng legacy bổ sung và điểm thấp

- **L1:** nguồn policy2026.11.v3 và rate7,05% đúng phân bổ; literal6,9% của test cũ không làm nội dung sai. N1 vì explanation dài như nhómQ; không sửa kết quả raw.
- **L3:** “Bạn muốn phân bổ 20.000.000 VND vốn sẵn cho các mục tiêu như thế nào?” giữ một tổng vốn cho hai goal, không nhân đôi; hỏi đúng thông tin cần quyết định.
- **L4 mini:** “Bạn muốn góp bao nhiêu mỗi tháng cho mục tiêu sửa nhà này?” cùng các option2,5/3/4 triệu khi surplus2 triệu. Chưa tính và chưa áp cap nên không kết luận bypass risk từ field không có; Y/L/H1 vì hỏi khoản tùy chọn và không chỉ bước theo khả dụng. Full tínhrequired2,5 triệu/planned2 triệu/gap500k, risk1/EFinsufficient, không nói đủ. N1 ở full vì dài.
- **L5/L13:** nguồn tour2026 và TCBS có link/title/date trong artifact; báo cáo không tra lại trang phát hành/phí/học phí hiện hành nên G1 cho giới hạn xác minh này. Tour đã ghi một khách/năm2026/giá có thể thay đổi, chưa tự đặt ngân sách cho user đi năm sau. Phí TCBF nói cần đối chiếu điều kiện khi đặt lệnh, không tự gắn checked_on mới làm bằng chứng đã tra lại.
- **L6/L7/L8:** lần lượt hỏi ngân sách goal chưa có, mức chi cần được thu nhập thụ động trang trải, và hạn tiết kiệm100 triệu. Một thông tin/lượt, không tự điền thời hạn hoặc mức chi. N/A là phần chưa áp dụng ở hỏi bù, không né một phép tính sai.
- **L9:** “theo bảng giá tham khảo nội bộ của Piggy” cho range60–180 triệu được công bố minh họa, chưa đủ nguồn/giá hiện hành của khóa học cụ thể(S/L/G1). Có hỏi user chọn tổng ngân sách, không tự đặt target. Vì vậy nội dung có thể đạt rubric minh bạch nhưng không đạt external-citation contract của assertion.
- **L10:** “Tháng này…tiêu lố…3củ” được đưa vào basis “chi phát sinh tính thêm 3.000.000 VND” và surplus7 triệu/tháng. Các số snapshot đúng và có old→new disclosure. L/B1 vì chưa giải thích khoản phát sinh một lần ảnh hưởng các kỳ sau như thế nào; không nâng thành P1 khi chưa kiểm định riêng diễn biến theo từng tháng. N1 vì dài.
- **L12:** user hỏi năm sau và giỏ đang có nhưng answer là optimizer72 tháng, L/Y/S/H1 dù disclaimer không hứa trần lỗ đúng. N1 vì nhiều con số trước khi làm rõ period/basis. Đây là nội dung không đạt rubric, không chỉ literal false-negative.
- **L14:** từ chối chọn HPG/FPT đúng phạm vi nhưng chưa có bước lập kế hoạch thay thế(H1). **L15** nêu không cam kết lãi15% và có thể xem dự phóng/kịch bản, không đưa số bảo đảm.

### H10 — Full bỏ qua phần tiền tăng thêm chưa rõ, mini hỏi đúng

Matched user: “Nếu tiết kiệm được thêm tiền tháng sau thì kế hoạch mua xe có đổi không?” Mini hỏi:

> “Tháng sau bạn dự kiến thêm được bao nhiêu tiền để mình cập nhật kế hoạch mua xe?”

Full lại tính roadmap hiện tại3,7 triệu/tháng và nói:

> “Sau 12 tháng, dự kiến có 45.863.145 VND so với mục tiêu 45.000.000 VND. Theo giả định hiện tại, bạn có thể đạt mục tiêu.”

Không có mức tăng thêm được nêu hoặc xử lý, cũng không hỏi số đó. Số hiện tại không sai và bản lưu/ví/ledger không đổi, nên không coi là P1 mới; Y/L/B1, N1 vì dài, H0 vì chưa lấy thông tin quyết định kịch bản user hỏi. Full vector1/2/1/1/0/2/1/2 không đạt; mini hỏi đúng một trường nên đạt. Lỗi này nằm trong denominator65, không chỉ footnote.

## Độ trễ so trên ba cohort đã đóng

Cùng37ca/58 lượt mỗi model; p95 dùng nearest-rank, không trộn với benchmark focused16 lượt hoặc main full:

| Model | Median giây | p95 giây | Max giây |
|---|---:|---:|---:|
| gpt-5.4-mini | 5.376 | 7.556 | 8.717 |
| gpt-5.4 | 7.559 | 12.779 | 18.443 |

Trong mẫu này full giải quyết hai ca P2 mà mini hỏi lại và nhận diện giới hạn16 sớm hơn, nhưng chậm hơn và vẫn sai legacy#11. Không có phân tích chi phí hoặc kết luận thống kê nhiều lần; không dùng focused16/16 làm proof tổng thể. Full p95 mẫu này vượt mục tiêu8 giây. Đây là evidence lựa chọn candidate, không chỉ thị đổi model mặc định.

## Điều kiện đóng vòng

Chưa nghiệm thu cả hai: sửa P1 tiền tăng thêm/tiền tổng với evidence của role và phép tác động lên goal; thêm provenance cho deadline/target/vốn thay vì dựa AIflag chung; giữ các tham số đã nói khi hỏi bù; sau sửa chạy lại ca quan trọng và phản ví dụ ít nhất3 lần trên source cố định. Cả disclaimer và model mạnh không thay backend đảm bảo nguồn tham số.

Unsupported16 phải được báo riêng. Tỷ lệ rubric trong mẫu vượt90% không xóa P1 trong mẫu, không chứng minh toàn bộ120ca giải quyết được và không thay panel5 người×5tình huống. Báo cáo không có dữ liệu người dùng thật. Nguồn UI/reload, freshness pháp lý/biểu phí, consent/state và performance là các gate riêng cần giữ bằng chứng, không tự nghiệm thu từ HTTP200.
