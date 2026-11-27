# Thí nghiệm phân rã câu hỏi (27/11/2026)

Nhánh này bật `retrieval.decompose: true`. Hệ thống ở nhánh `tuan4` để tắt.

Chạy:

    uv run python experiments/phanRa/select.py
    DEEPIO_STORE=alpha uv run python experiments/phanRa/abBench.py
    DEEPIO_STORE=beta uv run python experiments/phanRa/abBench.py

`select.py` chọn các câu được phân rã trong bộ v2 (15 câu: 8 alpha, 7 beta). `abBench.py` chạy bench có LLM hai lượt, tắt và bật phân rã. Kết quả ghi vào `data/bench/phanRa/`.

Kết quả ngày 27/11:

|  | Tắt | Bật |
|---|---|---|
| Câu đúng | 11/15 | 11/15 |
| Trích dẫn đúng trang | 21/24 | 20/23 |
| Độ trễ trung vị | 18,4 s | 29,5 s |

Bước tìm kiếm đã tìm đủ nguồn ngay cả khi tắt phân rã. 4 câu sai còn lại đều hỏng sau bước tìm kiếm:
- a017: thiếu số biểu đồ trong kho;
- a124: mô hình từ chối dù ngữ cảnh đủ;
- q170: hỏi tổng nhưng chỉ liệt kê;
- q113: đọc sai biểu đồ.
