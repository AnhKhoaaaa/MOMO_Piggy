# Quy trình nội bộ: chuẩn bị source nộp thi

Dành cho người phụ trách mã nguồn của đội. README gốc và THIRD_PARTY_NOTICES.md
là tài liệu cho người nhận bài. Thư mục này không được đưa vào ZIP.

## Chốt phiên bản

1. Hoàn tất review và CI; merge PR theo quy trình của nhóm.
2. Lấy commit đã chốt từ develop, kiểm tra working tree sạch.
3. Nếu xuất bản từ nhánh PR chưa merge, ghi rõ commit và trạng thái PR khi bàn giao.

## Tạo gói

Từ Git checkout sạch, sau khi commit các thay đổi:

```bash
python3 scripts/build_submission.py --output /tmp/piggy-source.zip
```

ZIP chứa source, test cần thiết, cấu hình mẫu, tài liệu chạy và khai báo giấy phép.
Script dùng git archive, áp dụng export-ignore trong .gitattributes, bỏ log và từ chối
file môi trường thật, private key, database hay dependency đã cài.
Mã commit và SHA-256 từng file nằm trong SUBMISSION_MANIFEST.json.

## Kiểm tra trước bàn giao

- Giải nén vào thư mục mới; kiểm tra file bắt buộc, liên kết tài liệu và cấu hình Compose.
- Kiểm tra checksum/manifest và quét key, mật khẩu trước khi gửi.
- Chạy migration/test trong môi trường riêng; không dùng database production.
- Không gửi API key vận hành trong source. Hướng dẫn điền key riêng nằm trong phần cài đặt README.
- Ghi commit, checksum ZIP và kết quả kiểm tra trong báo cáo nội bộ.
- Gửi đúng ZIP cuối cho trưởng nhóm; nếu nộp lại, gửi đủ các thành phần theo yêu cầu BTC.

Checklist điều phối và bằng chứng kiểm tra: ../SUBMISSION_HANDOFF.md.
