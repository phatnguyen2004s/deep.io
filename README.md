# deep.io

Kho tri thức hỏi đáp trên tài liệu PDF, DOCX, TXT. Mọi câu trả lời đều kèm trích dẫn tới đúng trang, vùng hoặc ô bảng trong tài liệu gốc; bảng và biểu đồ được trích xuất thành dữ liệu có cấu trúc.

Sơ đồ kiến trúc: [documents/architecture.html](documents/architecture.html).

## Cài đặt và chạy (profile `mac`)

Yêu cầu: macOS Apple Silicon, `uv`, Ollama; LibreOffice để dựng trang cho tài liệu DOCX.

```bash
make setup
make models
make serve
```

Giao diện web và API chạy tại http://127.0.0.1:8000 (tài liệu API: `/docs`). Thêm tài liệu bằng nút "+" trên giao diện, lệnh `/addDocument`, hoặc:

```bash
uv run deepio ingest đường/dẫn/thư/mục
```

Hỏi từ dòng lệnh:

```bash
uv run deepio ask "Câu hỏi" --debug
```

## Cấu hình

- `configs/base.yaml`: tham số chung (truy hồi, sinh, đường dẫn dữ liệu).
- `configs/profiles/mac.yaml`, `configs/profiles/gpu.yaml`: mô hình và hạ tầng theo máy.
- Biến môi trường: `DEEPIO_PROFILE`, `DEEPIO_WARMUP=0` (tắt nạp sẵn mô hình), `DEEPIO_LOG`, và `DEEPIO__khoá__khoá_con` để ghi đè khoá cấu hình (ví dụ `DEEPIO__OLLAMA__BASE_URL` ghi đè `ollama.baseUrl`).

## Kiểm thử

```bash
make test
```
