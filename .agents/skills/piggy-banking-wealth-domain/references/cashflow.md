# Dòng tiền và khả năng góp

## Ba số tiền trả lời ba câu hỏi

| Khái niệm | Dùng để trả lời |
|---|---|
| Khoản dư bền vững | Thu ổn định trừ nghĩa vụ định kỳ, chi thiết yếu biến động và phần dự trù cho hóa đơn có thể biết trước. Dùng để ước tính sức góp dài hạn. |
| Khoản dư kỳ này | Ngân sách dành cho việc góp của kỳ hiện tại, sau các khoản phát sinh của kỳ, hóa đơn còn phải trả theo lịch và khoản góp đã thực hiện. |
| Số dư khả dụng | Tiền nguồn có thể trích ngay theo sổ cái. Ở hệ thống có giữ chỗ, ghi nhận khoản giữ chỗ và giao dịch chờ theo quy tắc nguồn dữ liệu. |

Khi lập lịch chuyển, cân đối theo ngày đến hạn. Tháng có dư 2 triệu vẫn có thể thiếu tiền nếu tiền thuê nhà đến hạn trước ngày nhận lương. Trả nợ tối thiểu và các khoản thiết yếu là nghĩa vụ. Phần trả nợ thêm, duy trì quỹ dự phòng và góp mục tiêu là các lựa chọn đánh đổi theo chi phí nợ, tính cấp thiết và thanh khoản. Hóa đơn đóng theo quý/năm có thể dự trù theo tháng, đồng thời dùng ngày đến hạn để kiểm tra thanh khoản thực tế. Chỉ tính một lần trong mỗi thước đo.

## Nhận diện dòng tiền

- **Chuyển giữa các tài khoản của cùng người dùng** là dịch chuyển tài sản trong phạm vi các tài khoản đang phân tích. Ưu tiên cờ nội bộ hoặc mã liên kết đáng tin cậy, sau đó mới ghép cặp theo chủ sở hữu, hướng trái nhau, số tiền, thời điểm và nguồn. Số tiền giống nhau chỉ là tín hiệu. Ghép một-một. Phí chuyển là chi phí riêng. Nếu chỉ thấy một vế và chưa xác nhận chủ sở hữu, giữ dấu hiệu thiếu dữ liệu.
- **Thẻ, hoàn tiền, khoản vay:** nếu dữ liệu có giao dịch mua thẻ, loại khoản thanh toán dư nợ khỏi phép tính chi tiêu đó, nhưng vẫn xét ngày trả nợ khi kiểm tra thanh khoản tài khoản. Ghép khoản hoàn/đảo bút toán với giao dịch gốc để giảm chi tương ứng. Tiền vay giải ngân, bán tài sản hoặc hoàn ứng không tạo thu nhập ổn định. Với trả góp, phân biệt tổng giá giao dịch và nghĩa vụ phải trả từng kỳ.
- **Tách danh mục khỏi tính định kỳ:** tiền ăn có thể lặp lại nhưng vẫn biến động. Chi phí cố định cần bằng chứng về nghĩa vụ hoặc hợp đồng. Khi chưa rõ, giữ chi ra trong tổng chi thận trọng, để thu vào chưa xác minh ngoài thu ổn định, đưa giao dịch giá trị cao vào nhóm hỏi lại. Ưu tiên nhãn người dùng đã xác nhận, kế đến luật cá nhân, tín hiệu từ mô tả và chu kỳ, rồi đến phân loại theo lô của AI. Giao dịch đã xác thực là chuyển nội bộ không được coi là thu nhập/chi tiêu vì một nhãn tự do.
- **Cửa sổ quan sát:** lấy ngày và tháng Việt Nam (UTC+7) qua `planning_date()`. Theo dõi độ phủ riêng với số tiền. Tháng thiếu sao kê hoặc còn dang dở chưa đủ căn cứ để kết luận thu nhập bằng 0 hoặc giảm mạnh. Một tháng đầy đủ có thu bằng 0 là tín hiệu thật. Khi lịch sử quá ngắn, hiển thị kỳ quan sát và cho sửa ước tính. Khi áp dụng quy tắc thu nhập thất thường, bảo vệ mẫu số 0 và chỉ lấy min từ các tháng phù hợp với định nghĩa độ phủ.
- **Chi một lần:** gắn ID giao dịch hoặc định danh giả định và tháng tác động. Loại khoản đã xác minh khỏi cơ sở chi định kỳ, giữ lại trong lịch sử chi và chỉ trừ vào ngân sách kỳ chịu tác động. Cùng khoản chi xuất hiện trong chat và sao kê thì khớp hoặc hỏi người dùng trước khi cộng hai lần. Phân biệt “đã chi”, “dự định chi”, và “thử nếu chi”.

## Hợp đồng và kiểm tra Piggy

[CashflowService](../../../../backend/app/services/cashflow_service.py) hiện lấy cửa sổ trong policy gồm cả tháng hiện tại. Nguồn lịch sử tính `safe_surplus_vnd` bằng chi sinh hoạt của tháng cao nhất trong cửa sổ, còn `expense_var_avg_vnd` là trung bình. Nguồn nhập tay dùng số người dùng khai và trừ biến cố nhập tay trong kỳ nếu có. `ONE_OFF` xuất hiện như lựa chọn trong thẻ hỏi lại, chưa phải danh mục chi lưu bền vững trong schema hiện tại. Khi chỉ sửa UI, trình bày đúng phạm vi các trường đang có. Khi task yêu cầu tách dư bền vững và dư kỳ này, bổ sung ngữ nghĩa từ Core rồi kiểm tra solver, UI và execution cùng sử dụng đúng mốc. Cửa sổ 3 tháng, ngưỡng biến động 25%, min thu nhập khi vượt ngưỡng và độ làm tròn đều là quy tắc policy hoặc heuristic hiện tại, không phải chuẩn áp dụng cho mọi hồ sơ.

- **Chuyển nội bộ và hoàn tiền:** chuyển 2 triệu vào ví rồi mua 600.000 đ, được hoàn 100.000 đ. Nếu đủ dữ liệu ghép, khoản chi ròng là 500.000 đ. Chuyển ví không sinh thu hoặc chi. Dòng tiền khả dụng từng tài khoản vẫn đổi theo các vế đã ghi sổ.
- **Chi đột xuất:** với dư bền vững 2 triệu và khoản sửa xe 3 triệu được ghi một lần, kỳ này có thể góp 0 đ, kỳ sau vẫn dự kiến 2 triệu nếu các giả định giữ nguyên. Tháng sau không mang lại khoản trừ 3 triệu.
- **Thiếu dữ liệu:** lương tháng này chưa về và mới qua ngày 5. Dùng thông tin đó khi xem khả năng chi hôm nay, đồng thời tránh giảm dự báo thu định kỳ xuống 0 chỉ vì sao kê chưa đủ tháng.

Tham chiếu về tính thời điểm và phân biệt thu đều, thu theo mùa, thu một lần. [CFPB Your Money, Your Goals](https://www.consumerfinance.gov/consumer-tools/educator-tools/your-money-your-goals/toolkit/).
