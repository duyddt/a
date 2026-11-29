# Báo cáo: tốc độ và độ mượt trước và sau khi tách service AI

Ngày đo: 2026-11-29. Script đo nằm ngoài repo. Cách đo được mô tả dưới đây để lặp lại được.

## Cách đo

- **Máy:** Windows 11, Docker Desktop (WSL2): 16 nhân logic, 8 GB RAM cho Docker. PostgreSQL 16 chạy trong container, DB thử `review_ui` gồm 2 văn bản ND254_2026 và ND255_2026.
- **Trước khi tách:** image build từ commit `cb515a2`. Một container web có Tesseract, OCR chạy ngay trong tiến trình web. `OCR_WORKERS=4`.
- **Sau khi tách:** container `web` (không có Tesseract) gọi container `ai` qua HTTP trong mạng Docker. `OCR_WORKERS=4`. Đo hai cấu hình:
  - (a) không giới hạn CPU của `ai`;
  - (b) `ai` giới hạn 2 CPU (`docker update --cpus 2`, tương đương `AI_CPUS=2` trong compose).
- **Lúc rảnh:** mỗi trang gọi 20 lần, sau một lần làm nóng. Lấy trung vị (p50) và p95, đơn vị ms.
- **Tải lên:** PDF scan 16 trang (trang 5–20 của ND254, không có lớp chữ nên phải OCR cả 16 trang). Thời gian tính từ lúc gửi tới khi nhận chuyển hướng tới văn bản mới, gồm OCR, tách cấu trúc và lưu DB.
- **Độ mượt:** trong lúc OCR, một luồng khác liên tục mở đơn vị (HTMX) và ảnh trang chưa có bộ đệm, như một người soát đang làm việc. Đo độ trễ của các yêu cầu đó.

## Kết quả

### Lúc rảnh (ms, p50 / p95)

| Trang | Trước | Sau |
|---|---|---|
| `/healthz` | 4,0 / 17,0 | 5,1 / 26,2 |
| Trang chủ | 41,3 / 76,4 | 41,9 / 59,3 |
| Danh sách văn bản | 43,5 / 62,2 | 41,6 / 59,5 |
| Màn hình thẩm định ND254 | 162,0 / 191,2 | 160,5 / 191,3 |
| Chọn đơn vị (HTMX) | 124,5 / 296,8 | 113,4 / 141,1 |
| Ảnh trang chưa có bộ đệm | 242,5 / 276,0 | 236,6 / 284,6 |
| Ảnh trang đã có bộ đệm | 70,2 / 96,7 | 66,6 / 87,1 |

Hai bên chênh trong khoảng dao động giữa các lần đo (±10%). Các trang này không gọi service AI, nên không đổi là đúng.

### Tải lên PDF scan 16 trang, và độ mượt trong lúc OCR

| | Trước | Sau (a): AI không giới hạn | Sau (b): AI 2 CPU |
|---|---|---|---|
| Thời gian tải lên + OCR | 12,17 s | 12,26 s (+0,7%) | 24,11 s (gấp đôi) |
| Độ trễ khi đang OCR (p50 / p95 / max, ms) | 173 / 261 / 357 | 176 / 264 / 299 | **114 / 210 / 245** |
| Lỗi trong lúc OCR | 0 | 0 | 0 |
| CPU cao nhất của tiến trình web | 464% | **69%** | 103% |
| RAM của tiến trình web | 243–541 MiB | **77–98 MiB** | 107–110 MiB |
| CPU / RAM của service AI | (nằm trong web) | 403% / 187–428 MiB | 200% / 189–493 MiB |

## Nhận xét

1. **Tốc độ xử lý gần như không đổi.**
   - Gọi service AI qua HTTP chỉ thêm khoảng 0,1 giây cho một văn bản 16 trang (gửi PDF qua mạng nội bộ, trả JSON).
   - Thời gian OCR khoảng 12 giây chiếm gần hết thời gian tải lên.
   - Các trang không dùng AI có tốc độ như cũ.
2. **Web nhẹ hơn hẳn.**
   - Trước khi tách, OCR chạy trong tiến trình web nên web chiếm tới 4,6 nhân CPU và 0,5 GB RAM khi có người tải PDF scan.
   - Sau khi tách, web chỉ dùng tối đa khoảng 0,7 nhân và khoảng 100 MB.
   - Image web nhỏ hơn: 303 MB, trước là 453 MB.
3. **Độ mượt phụ thuộc vào việc chia CPU.**
   - Khi `ai` không bị giới hạn và chạy cùng máy, độ trễ trong lúc OCR như trước (p50 khoảng 175 ms), vì hai bên vẫn tranh nhân CPU của cùng một máy.
   - Khi giới hạn `ai` ở 2 CPU, web mượt như lúc rảnh (p50 114 ms, p95 210 ms), đổi lại OCR chậm gấp đôi.
   - Trước khi tách không chỉnh được như vậy, vì OCR và web nằm chung một tiến trình.
4. **Khuyến nghị khi lên server:**
   - Đặt `AI_CPUS` khoảng một nửa số nhân và `OCR_WORKERS` bằng `AI_CPUS`, để người soát luôn mượt.
   - Nếu cần OCR nhanh hơn, chuyển service `ai` sang máy riêng (`DOCKER_AI_SERVICE_URL`, xem `deploy/README.md`, mục 7). Khi đó web không bị ảnh hưởng chút nào.

## Lỗi phát hiện khi kiểm thử sau tái cấu trúc

- Không có lỗi chức năng:
  - 316 test đạt, gồm bộ PostgreSQL và 76 test của service AI.
  - `docker compose up` cả 3 service đều healthy.
  - Luồng tải PDF scan qua compose: OCR, lưu toạ độ chữ và tô vàng đúng dòng.
- Hai điểm đã sửa trong lúc làm:
  - PDF hỏng làm service AI ghi cả traceback vào log. Nay chỉ ghi một dòng cảnh báo, và trả 400 "PDF hỏng hoặc không đọc được".
  - Biến `AI_SERVICE_URL` trong `.env` (dùng khi chạy local) sẽ lọt vào container `web` của compose. Nay compose dùng biến riêng `DOCKER_AI_SERVICE_URL`.
