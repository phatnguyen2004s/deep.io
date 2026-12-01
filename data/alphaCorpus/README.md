# Bộ đánh giá

| Bộ | Tệp | Số câu | Dùng khi |
|---|---|---|---|
| alphagold | `alphagold.json` | 67 | Mọi thí nghiệm (`make benchGold`) |
| alpha | `questionsV2.json` | 147 | Đánh giá cuối cùng (`make benchAlpha`) |

Các bộ còn lại được giữ nguyên để tra lại kết quả cũ, không dùng cho thí nghiệm mới:
`questions.json`, `questionsV1.json`, `questionsV1extra.json`, `questionsMini.json` và toàn bộ `../betaCorpus/questions*.json`.

alphagold lấy từ alpha theo lịch sử chấm điểm (`deep.io_docs/alphaGold/chonGold.py`):

- `saiMai`: sai ở ít nhất 3/4 lần chạy alpha đầy đủ.
- `chapChon`: sai 1–2/4 lần.
- `deVo`: chỉ sai ở lần chạy cũ, lệch truy hồi top-5, hoặc trượt top-8 ở ≥3 cách chia đoạn.
- `neo`: chưa sai lần nào, giữ để phủ đủ use case và bắt hồi quy.

Điểm chính để so sánh là độ chính xác thô và `byTier`. Khối `weighted` chỉ ước lượng mức điểm alpha.
