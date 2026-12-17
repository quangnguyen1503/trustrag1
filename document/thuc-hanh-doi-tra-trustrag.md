# TrustRAG — Thực hành nghiệp vụ đổi trả đơn hàng

Khách An muốn trả một áo trong đơn `#1042`. Trong bài này, bạn sẽ tra đơn, chọn mặt hàng, xem dự kiến hoàn tiền, xác nhận và kiểm tra trạng thái cuối trong SQLite.

Luồng lấy các quy tắc về quyền sở hữu, đơn đã giao, phương thức thanh toán và xác nhận từ retail của τ-bench. TrustRAG dùng dữ liệu giả lập tự soạn, tra khách bằng email mẫu và dùng một phương thức thanh toán gốc cho mỗi đơn. Chính sách retail dựa vào trạng thái đơn để cho phép đổi trả. Số tiền trong bài là USD và mọi cập nhật diễn ra trong SQLite của bài tập. [Chính sách retail của τ-bench](https://github.com/sierra-research/tau2-bench/blob/main/data/tau2/domains/retail/policy.md)

## 1. Tạo cơ sở dữ liệu của buổi thực hành

Mở PowerShell trong `trustrag`. Các lệnh dùng Python trong `.venv` đã cài thư viện của dự án. Dùng một tệp SQLite riêng cho mỗi lần thực hành để có dữ liệu ban đầu.

```powershell
$trustragPython = '.\.venv\Scripts\python.exe'
& $trustragPython --version
$db = "store/retail-lab-$([guid]::NewGuid().ToString('N')).sqlite3"
& $trustragPython -X utf8 -m trustrag.cli retail --db $db init
```

SQLite dùng sáu bảng. `customers` giữ email. `payment_methods` giữ phương thức của từng khách. `orders` giữ chủ đơn, trạng thái và phương thức thanh toán gốc. `order_items` giữ số lượng và giá đã trả. `variants` giữ giá và khả dụng hiện tại. `retail_requests` lưu bản xem trước và thời điểm xác nhận.

## 2. Tra đúng đơn và xác định mặt hàng

```powershell
& $trustragPython -X utf8 -m trustrag.cli retail --db $db order --email an@example.test '#1042'
```

Hãy đọc `status`, `original_payment_id`, `items` và `payment_methods`. Đơn `#1042` đã giao, có hai áo `TEE-S` với giá lúc mua là 2.500 cent/áo và một cốc `MUG-W`. Giá áo trong danh mục hiện tại là 2.700 cent. Phương thức gốc là `CARD-AN`. Khi tra đơn, SQL luôn lọc theo cả mã đơn lẫn khách hàng. Email trong bài là khóa tra khách trên máy cục bộ. Một dịch vụ dùng với tài khoản thật cần xác thực phiên đăng nhập.

Thử tra cùng mã đơn với `--email binh@example.test`. Kết quả `order_not_found` dùng chung cho cả đơn không tồn tại và đơn thuộc tài khoản khác.

## 3. Xem trước việc trả một áo

```powershell
$draft = & $trustragPython -X utf8 -m trustrag.cli retail --db $db preview --email an@example.test '#1042' --action return --item TEE-S --payment CARD-AN | ConvertFrom-Json
$draft | ConvertTo-Json -Depth 8
```

Python kiểm tra đơn `delivered`, mã `TEE-S` thuộc đơn, số lượng hợp lệ và nơi nhận tiền hoàn. Mỗi `--item TEE-S` đại diện cho một áo. `refund_cents` bằng `2500` vì giao dịch mua ghi 25 USD cho một áo. Với trả hàng, nơi nhận tiền có thể là phương thức gốc hoặc một thẻ quà tặng của cùng khách. `sources` chỉ đến các điều khoản tương ứng trong thư mục `data/retail/policy/`.

Bạn sẽ thấy `request_status` là `awaiting_confirmation` và nhận một `request_id`. SQLite đã có bản xem trước. Tra đơn lần nữa sẽ thấy đơn vẫn ở `delivered`.

## 4. Xác nhận và đối chiếu trạng thái cuối

Hai lệnh dưới đây xác nhận yêu cầu và cho bạn xem lại đơn. Đối chiếu đơn, món, số lượng, phương thức và tiền dự kiến trước khi chạy.

```powershell
& $trustragPython -X utf8 -m trustrag.cli retail --db $db confirm --email an@example.test $draft.request_id --yes
& $trustragPython -X utf8 -m trustrag.cli retail --db $db order --email an@example.test '#1042'
```

Khi xác nhận, Python đọc lại bản xem trước và kiểm tra lại đơn, mặt hàng, giá và phương thức. Nếu chi tiết thay đổi, bạn cần tạo bản xem trước mới. Khi điều kiện vẫn hợp lệ, một giao dịch SQLite cập nhật đơn sang `return requested` và ghi `confirmed_at`. Gửi lại cùng `request_id` trả lại kết quả đã ghi. Nếu hai bản xem trước của cùng đơn được xác nhận đồng thời, chỉ một yêu cầu được ghi nhận.

`return requested` nghĩa là đã tiếp nhận yêu cầu. Việc nhận hàng, gửi email và chuyển tiền là những bước vận hành sau đó. Tương tự, `exchange requested` ghi nhận yêu cầu đổi. [Cách τ-bench kiểm tra trạng thái cuối](https://github.com/sierra-research/tau2-bench/blob/main/docs/evaluation.md)

## 5. Thử đổi hàng và các nhánh từ chối

Đơn `#1044` cũng của An và có một áo `TEE-S`. Tạo bản xem trước đổi sang `TEE-M` bằng cách dùng `--action exchange --item 'TEE-S=TEE-M'`. Sau đó đổi từng tham số và tự dự đoán kết quả trước khi chạy.

| Trường hợp | Kết quả dự kiến | Điều đang kiểm tra |
| --- | --- | --- |
| `#1044`, `TEE-S=TEE-M`, `CARD-AN` | `charge_cents = 800` | 3.300 cent giá mẫu mới trừ 2.500 cent đã trả. |
| `#1044`, `TEE-S=TEE-L`, `CARD-AN` | `refund_cents = 400` | Giá mẫu mới 2.100 cent, khách nhận lại phần chênh lệch. |
| `#1044`, `TEE-S=TEE-M`, `GIFT-AN` | `insufficient_gift_balance` | Thẻ quà tặng có 500 cent, thấp hơn 800 cent cần trả. |
| `#1044`, `TEE-S=TEE-XL` | `invalid_replacement` | Biến thể mới hiện hết hàng. |
| `#1044`, `TEE-S=MUG-B` | `invalid_replacement` | Áo và cốc là hai sản phẩm khác nhau. |
| `#1043`, trả `TEE-S` | `order_not_delivered` | Đơn còn `pending`. |
| Xác nhận bản xem trước thiếu `--yes` | `confirmation_required` | Xác nhận là điều kiện trước khi đổi trạng thái đơn. |

Tạo nhiều bản xem trước cho `#1044` để thử các phép tính. Khi đã xác nhận một yêu cầu của đơn này, dùng cơ sở dữ liệu mới để thử lại từ trạng thái `delivered`.

## 6. Xem vai trò của RAG và đọc mã

```powershell
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf retail policy 'Phương thức thanh toán gốc nhận tiền hoàn khi trả hàng?'
& $trustragPython -X utf8 -m pytest -q
```

Lệnh `retail policy` dùng bộ truy xuất sẵn có của TrustRAG để tìm và trích điều khoản tiếng Việt. Đọc `answer` và `sources` để xem đoạn nào được dùng. Ở luồng đơn hàng, Python nhận tham số có cấu trúc, đọc dữ liệu từ SQLite, áp dụng quy tắc và trả các đường dẫn điều khoản tương ứng. Bạn có thể đối chiếu ngay số tiền mà chương trình tính với số tiền lưu trong giao dịch mua.

Đọc [schema.sql](../trustrag/data/retail/schema.sql) và [demo.sql](../trustrag/data/retail/demo.sql) trước. Sau đó đọc `_quote`, `preview` và `confirm` trong [retail.py](../trustrag/trustrag/retail.py). Cuối cùng, xem [test_retail.py](../trustrag/tests/test_retail.py) để biết mỗi ví dụ kiểm tra đầu ra và trạng thái SQLite như thế nào. Một bài tự luyện là tạo một kịch bản đổi cùng lúc hai áo sang hai cỡ khác nhau rồi tự tính tổng chênh lệch trước khi chạy.
