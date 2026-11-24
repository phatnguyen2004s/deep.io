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

## Đánh giá

Có hai corpus, mỗi corpus nạp vào một kho riêng bằng biến `DEEPIO_STORE`. Biến này chuyển SQLite, Qdrant, ảnh trang và bản phân tích sang `data/stores/<tên>/`.

- **betaCorpus** (`data/betaCorpus`): 42 tài liệu tự tạo, sinh tất định bằng `deepio bench corpus` với số liệu giả lập. Kèm gold gồm 56 bảng, 30 biểu đồ, 3 hình và 111 câu hỏi. Trong đó 43 câu thuộc bộ v0 (phần chỉnh), số còn lại giữ kín.
- **alphaCorpus** (`data/alphaCorpus`): 41 tài liệu an ninh thực tế tải từ nguồn công khai, 33 tài liệu tiếng Việt. Manifest ghi nguồn từng tệp. Gold gồm 85 câu hỏi đã kiểm chứng tự động trên trang gốc, 5 bảng và 4 biểu đồ.

```bash
make corpus
make bench
make benchAlpha
```

Kết quả ghi vào `data/bench/beta` và `data/bench/alpha`; JSON toàn corpus nằm ở `data/export/<tên>`. Lệnh `deepio bench retrieval` đo riêng khâu truy hồi theo từng phương pháp: dense, sparse, hybrid RRF, hybrid kèm thực thể, hybrid + rerank.

Muốn so với MinerU, chạy MinerU cục bộ trên thư mục `pdfView` của từng corpus. Thư mục này chứa bản PDF của mọi tài liệu, kể cả bản dựng từ DOCX:

```bash
mineru-kit parse data/betaCorpus/pdfView -o data/bench/beta/mineru -f middle_json --tier basic --ocr-mode txt --disable-image-analysis
```
