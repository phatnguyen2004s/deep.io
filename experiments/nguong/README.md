# Thí nghiệm chọn ngưỡng (27/11/2026)

So sánh 6 cách đặt ngưỡng trên điểm xếp hạng lại, với 341 câu của bộ v2.

Các cách so sánh:
- không ngưỡng;
- IQR rồi lấy trung vị, trung bình hoặc Q3;
- trung bình kiểu Cohere;
- ngưỡng theo ràng buộc và ngưỡng tương đối.

Mỗi cách được dùng theo hai kiểu: ngưỡng theo câu hỏi và ngưỡng theo đoạn.

Chạy, cần có bench v2 trong data/bench/v2:

    DEEPIO_STORE=alpha uv run python experiments/nguong/retrieve.py
    DEEPIO_STORE=beta uv run python experiments/nguong/retrieve.py
    uv run python experiments/nguong/simulate.py
    uv run python experiments/nguong/crossValidate.py

Kết quả ghi vào data/bench/nguong/ (không đưa vào git).

Kết luận:
- Ngưỡng theo câu hỏi không cách nào tốt hơn hiện tại (87,7% đúng).
- Ngưỡng tương đối 0,5 cho đoạn bỏ được 39% đoạn nhiễu, chỉ mất 3/291 đoạn đúng.
- Hệ thống (nhánh tuan4) giữ cấu hình không ngưỡng.
