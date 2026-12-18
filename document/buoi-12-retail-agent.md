# Buổi 12 — Agent đổi trả đầu tiên của TrustRAG

**Mục tiêu** là giải thích được vì sao khi khách hỏi “Tôi muốn trả lại một chiếc áo trong đơn này”, hệ thống biết đơn nào, chọn đúng món, tìm đúng chính sách và tính ra 25 USD. Cuối bài bạn sẽ tự kiểm tra được lúc nào SQLite thật sự đổi trạng thái đơn.

## 1. Thực hành trước khi đọc code

Chạy các dòng sau trong cùng PowerShell của VS Code. Dùng lại Qwen GGUF ở buổi 6. Mỗi lần chạy khối này, GUID tạo tên file mới. Giữ nguyên biến `$db` để tiếp tục cùng dữ liệu. Lệnh init trên file cũ giữ lại đơn đã xác nhận.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$db = "store/buoi12-$([guid]::NewGuid().ToString('N')).sqlite3"
$email = 'an@example.test'
& $py -X utf8 -m trustrag.cli retail --db $db init
$agentArgs = @('-X','utf8','-m','trustrag.cli','--backend','tfidf','retail','--db',$db,'agent','--email',$email,'--session','hoc12','--trace')
& $py @agentArgs
```

`@agentArgs` truyền lần lượt các phần tử của mảng làm tham số cho Python. Khi thấy dấu nhắc `Bạn`, gõ **từng dòng**, chờ kết quả rồi mới nhập dòng sau.

```text
Xem đơn #1042
Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền?
```

1. Lượt đầu có route order. Tìm TEE-S trong hai món. Đơn có 2 áo và 1 cốc.
2. Lượt sau có route preview. Tìm `trace.memory.order_id` và `trace.proposal.action`. Mã #1042 được lấy từ Memory. Qwen chọn return.
3. Đọc `policy` và `sources[0].path`. Đoạn trích từ hoan_tien.md giải thích phải tính theo giá đã thanh toán. Điểm score là độ tương đồng với truy vấn.
4. So `preview.items[0].paid_unit_cents` với `preview.refund_cents`. Giá mua 2500 cent × 1 = 2500 cent, tức 25 USD. Giá hiện tại của áo S là 2700 cent. Xem [demo.sql](../trustrag/data/retail/demo.sql).
5. Kiểm tra `order_status` là delivered và `expected_status` là return requested. SQLite đã lưu nháp trong retail_requests. Đơn vẫn ở trạng thái đã giao.

**Kiểm tra Memory qua lần khởi động mới.** Gõ `/exit` rồi chạy lại trong PowerShell.

```powershell
& $py @agentArgs '/history'
& $py -X utf8 -m trustrag.cli retail --db $db order --email $email '#1042'
& $py @agentArgs
```

Trong lịch sử, tìm câu trả lời có `/confirm`. Nếu đã kiểm tra đúng đơn, món, số lượng, phương thức và tiền, hãy sao chép **cả lệnh /confirm kèm mã vừa nhận** vào dấu nhắc Bạn. Đừng dùng mã của phiên khác.

- Lần đầu nhận confirmed. Xem `receipt.order_status`.
- Lặp lại chính dòng đó nhận blocked. Mã chờ đã bị gỡ khỏi phiên.
- Gõ `Xem đơn #1042`. Agent đọc lại đơn và báo đã yêu cầu trả hàng.
- Gõ `/exit` để trở về PowerShell. Dùng lại lệnh retail order bên trên để so với trạng thái trước đó.

## 2. Đổi hàng và ca từ chối

Mở lại `& $py @agentArgs`. Nhập lần lượt vào Agent.

| Câu nhập | Quan sát dự kiến |
|---|---|
| Chính sách hoàn tiền khi trả hàng như thế nào? | policy, đọc đoạn trích và đường dẫn |
| Đơn #1043 trả 1 TEE-S được không? | order_not_delivered vì pending |
| Xem đơn #2042 | not_found vì đơn thuộc Bình |
| Đổi 1 TEE-S sang TEE-M của đơn #1044 | preview, trả thêm 8 USD |
| /reset | Bỏ ngữ cảnh đang chọn, giữ lịch sử |
| /history | Xem các lượt gần đây |
| /exit | Trở lại PowerShell |

Với #1044, giá áo M là 3300 cent. Trừ 2500 cent đã trả cho áo S còn 800 cent. Nếu muốn thử xác nhận đổi hàng, dùng lệnh kèm mã ngay sau preview, trước /reset. Trạng thái sau đó là exchange requested. Muốn làm lại trên đơn đã xác nhận, tạo file mới ở mục 1.

## 3. Đọc code theo đường đi của một lượt

Mở [retail_cli.py](../trustrag/trustrag/retail_cli.py) tại `_run_agent`. Trong chế độ tương tác, một đối tượng Qwen được dùng lại. Khi truyền câu hỏi ngay trên dòng lệnh, chương trình chạy một lượt rồi thoát. Cả hai đều dùng cùng Memory nếu file, email và tên phiên giống nhau.

Tiếp theo mở [retail_agent.py](../trustrag/trustrag/retail_agent.py). Bắt đầu ở `RetailAgent.turn`, sau đó đi theo thứ tự dưới đây.

| Hàm | Biến nên xem khi đặt breakpoint | Câu hỏi để tự kiểm tra |
|---|---|---|
| AgentTurn.__init__ | last, self.state | Mã đơn ở lượt trước được khôi phục thế nào? |
| plan | data, plan | Qwen chọn order, policy, return, exchange hay unsupported? |
| inspect_order | order, labels | Tài khoản có đơn này không? Đơn đã giao chưa? |
| policy | query, found | Tài liệu nào được truy xuất? |
| selection | numbers, codes | “một chiếc áo” được ghép với TEE-S thế nào? |
| preview | draft | Số tiền và mã nháp do hàm nào trả về? |
| save | self.confirm_id, self.previous_id | Khi nào lệnh ghi được chấp nhận? |

**RAG.** Khi hỏi chính sách chung, truy vấn là câu hỏi gốc. Với yêu cầu đổi hoặc trả, Agent chuyển ý định thành câu tìm kiếm chuẩn trong QUERIES. `_ask_policy` lập chỉ mục TF-IDF từ 6 tài liệu Markdown, lấy top 1 với ngưỡng 0,15 và trích đoạn. Đọc `trace.policy_query` để hiểu vì sao câu tìm kiếm khác câu người dùng. Trích đoạn có thể chưa sát. Hàm `_quote` trong [retail.py](../trustrag/trustrag/retail.py) mới quyết định điều kiện và tiền. Khi sửa chính sách phải đồng bộ cả code và test.

**Memory.** [memory.py](../trustrag/trustrag/memory.py) lưu từng lượt trong chat_turns cùng file SQLite Retail. Khóa phiên kết hợp loại ứng dụng, email và tên phiên. Agent đọc trạng thái gần nhất từ cột standalone dưới dạng JSON gồm mã đơn, thao tác đang thiếu thông tin và mã nháp nếu có. Lệnh /history hiển thị tối đa 20 lượt. /reset bỏ liên kết nháp của Agent, không xóa hàng dữ liệu hay vô hiệu hóa lệnh retail confirm độc lập.

**Tool Calling.** Qwen trả JSON theo schema chỉ có trường action. Python ghép các công cụ đọc đơn, tìm chính sách và tạo bản nháp. Phần tách mã hàng, số lượng và phép tính do Python đảm nhiệm. Cú pháp `*self.draft_args` trải một tuple thành các đối số order_id, action, selections, payment_id cho retail.preview. Với ca trả áo, giá trị lần lượt là `"#1042"`, `"return"`, `["TEE-S"]`, `"CARD-AN"`.

**Xác nhận.** Qwen không có lựa chọn confirm. Python đối chiếu lệnh trực tiếp với mã đang chờ của phiên. Retail kiểm tra lại chủ đơn, giá và trạng thái trong giao dịch. Nếu có lượt khác chen vào, Memory phát hiện previous_id đã cũ, giao dịch hoàn tác cả thay đổi đơn lẫn lịch sử. Mở lại /history trước khi thử tiếp.

## 4. Tự kiểm tra

```powershell
& $py -X utf8 -m pytest tests/test_retail_agent.py -q
& $py -X utf8 -m pytest -q
```

Đọc [test_retail_agent.py](../trustrag/tests/test_retail_agent.py). Mock thay đầu ra Qwen để chủ động tạo các tình huống khó. RAG TF-IDF, Memory và SQLite chạy thật. Thử tìm test đổi giá từ 3300 lên 3500 cent giữa preview và confirm. Dự đoán vì sao hệ thống trả quote_changed và đơn vẫn delivered.

**Bài tập.** Trên DB mới, thử đổi 1 TEE-S sang TEE-L của #1044, sau đó thử TEE-XL. Đáp án mong đợi lần lượt là hoàn 4 USD và từ chối vì XL không khả dụng. Đối chiếu bảng variants trong demo.sql.

## 5. Giới hạn bản học tập

- Một mã hàng mỗi yêu cầu, số lượng từ 1 đến 99, ưu tiên mã rõ ràng. Với câu thiếu dữ kiện hãy nêu lại đầy đủ hành động, số lượng và mã hàng. Agent mặc định dùng phương thức thanh toán gốc.
- Qwen có thể phân loại sai. Cách tách tên món dựa trên từ đầu của nhãn nên cần kiểm tra bản nháp. Yêu cầu mới hoặc chuyển đơn có thể thay bản nháp đang chọn.
- Email là danh tính mẫu do người chạy CLI tự khai. Lịch sử và mã nháp lưu dạng rõ. Chỉ dùng dữ liệu mẫu, tránh chia sẻ file hoặc trace.
- Chỉ ghi yêu cầu đổi trả trong SQLite. Không hoàn tiền, trừ tiền, gửi thư hay vận chuyển thật.
