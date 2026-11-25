# Hướng dẫn Deploy AWS ($20 Budget) & AgentCore Runtime

1. **Compute (Web + API):** Chạy `docker compose up -d --build` trên 1 EC2 `t3.small` hoặc `t3.medium` (region `ap-southeast-1`) kèm Caddy reverse proxy tự cấp chứng chỉ HTTPS.
2. **AI Runtime:** Kết nối `LLM_PROVIDER=bedrock` với IAM Role cấp quyền `bedrock:InvokeModel` cho `anthropic.claude-3-5-sonnet-*` và `anthropic.claude-3-5-haiku-*`, đóng gói Agent Orchestrator tương thích Amazon Bedrock AgentCore Runtime.
3. **Kiểm soát chi phí:** Đặt AWS Billing Alarm ở mức `$10` và `$15` ngay khi khởi tạo server.
