# deep.io

## Ràng buộc bắt buộc

- `documents/` chỉ chứa một tệp: `documents/architecture.html`, sơ đồ kiến trúc hiện tại của hệ thống.
- Sơ đồ kiến trúc phải luôn được cập nhật khi có thay đổi: mọi thay đổi về module, lớp, endpoint API, luồng nạp tài liệu hoặc hỏi đáp, nơi lưu trữ, mô hình hoặc khoá cấu hình ảnh hưởng tới luồng đều phải sửa `documents/architecture.html` trong cùng lần thay đổi, kèm tăng phiên bản kiến trúc và ngày cập nhật ở đầu trang.

## Quy ước mã nguồn

- Tên biến, hàm, phương thức, tham số, trường dữ liệu, tên module và khoá cấu hình YAML viết camelCase; tên lớp viết PascalCase; hằng số viết UPPER_CASE.
- Không viết chú thích hay docstring trong mã nguồn.
- Không đưa dữ liệu, dataset hoặc bộ đánh giá cũ từ betaSOCBot vào dự án; `data/` chỉ sinh ra lúc chạy và không đưa vào git.
- Giao diện dùng logo deep.io (wordmark nét đen, dấu chấm đỏ `#C83538`, chữ "o" là quả cầu hai nửa đỏ trắng quay quanh trục dọc).

## Lệnh

- `make setup`, `make serve`, `make test`, `make lint`.
