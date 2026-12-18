# Buổi 13 — Qwen tự chọn bước tiếp theo với ReAct

**Mục tiêu** là nhìn một lượt hỏi và chỉ ra công cụ nào do Qwen chọn, dữ kiện nào từ SQLite hoặc RAG và khi nào Python cho phép ghi bản nháp.

## 1. Chạy trên dữ liệu mới

PowerShell trong VS Code dùng lại Qwen GGUF của buổi 6. Mỗi lần chạy khối sau sẽ tạo tên file SQLite mới. Giữ nguyên terminal để dùng lại các biến.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$db = "store/buoi13-$([guid]::NewGuid().ToString('N')).sqlite3"
& $py -X utf8 -m trustrag.cli retail --db $db init
$base = @('-X','utf8','-m','trustrag.cli','--backend','tfidf','retail','--db',$db,'agent','--email','an@example.test','--trace')
& $py @base --session hoc13 --react
```

Sau khi thấy dấu nhắc Bạn, nhập riêng từng dòng. Chờ trả lời rồi mới gửi dòng tiếp theo.

```text
Xem đơn #1042
Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.
```

Lượt đầu tìm `trace.loop`. Một lần đọc đơn và một quyết định finish tương ứng hai lần hỏi Qwen. Lượt sau xem `trace.memory.order_id` là #1042. Đọc `trace.loop` theo thứ tự step.

| Trường | Bạn kiểm tra điều gì? |
|---|---|
| available | Python cho phép chọn hành động nào ở bước này? |
| action | Qwen đã chọn đúng một hành động nào? |
| observation | Công cụ trả về dữ kiện gì cho lần chọn sau? |
| route | Kết quả cuối của cả lượt hỏi là gì? |
| sources | RAG có trích đúng tài liệu không? |

Đơn #1042 đã giao, có hai áo TEE-S. Trả một áo được hoàn dự kiến 2500 cent, tức 25 USD theo giá mua. Đọc `sources[0].path` và đối chiếu [hoan_tien.md](../trustrag/data/retail/policy/hoan_tien.md). Nếu muốn xác nhận trên dữ liệu mẫu, kiểm tra bản xem trước rồi nhập nguyên lệnh `/confirm` kèm mã từ answer. Gõ `/reset` nếu chỉ muốn bỏ ngữ cảnh đang chọn. Lệnh reset giữ lịch sử và bản ghi nháp trong SQLite.

## 2. Đi theo code

Mở [retail_agent.py](../trustrag/trustrag/retail_agent.py) ở `RetailAgent.turn`. Cờ --react khiến CLI tạo ReactAgent. Lớp này kế thừa RetailAgent và thay `new_turn` để tạo ReactTurn. Vì thế các lệnh trực tiếp, kiểm tra mã đơn, bộ nhớ và giao dịch xác nhận tiếp tục hoạt động như buổi 12.

Mở [react_agent.py](../trustrag/trustrag/react_agent.py) và đọc theo thứ tự sau.

1. `available()` dựng danh sách hành động cho trạng thái hiện tại. Chưa đọc đơn thì không được tính tiền. Đã đọc đơn thì không gọi lại get_order trong cùng lượt.
2. `choose()` dùng vòng for với `range(1, max_steps + 1)`. Python bỏ mốc cuối nên nếu max_steps bằng 5, number lần lượt có thể nhận 1, 2, 3, 4, 5. Mỗi vòng gửi câu hỏi, mã đơn, danh sách quan sát và các lựa chọn tới Qwen. JSON Schema giới hạn trường action. Python kiểm tra lại tên và số trường.
3. `observe()` thực thi một công cụ. get_order lấy dữ kiện từ Retail, search_policy tìm đoạn Markdown, quote_return và quote_exchange gọi [estimate](../trustrag/trustrag/retail.py) với SQLite chỉ đọc. Phần tách món và số lượng dùng lại selection của buổi 12.
4. `self.observations.append(...)` thêm kết quả vào danh sách cho vòng tiếp theo. Khi bước đầu trả trạng thái delivered, bước sau có thể chọn tính tiền. Nếu công cụ trả lỗi nghiệp vụ, Agent có thể tra chính sách hoặc kết thúc với lỗi đó. Nếu sai chủ đơn, Python dừng ngay.
5. `finish()` kết luận từ dữ liệu đã thu được. Có báo giá thì chuyển tham số sang draft_args. `save()` của buổi 12 tính lại giá và lưu bản xem trước cùng lịch sử trong một giao dịch. Người dùng cần kiểm tra số tiền cuối ở preview vì giá có thể thay đổi giữa hai lần đọc.

**Hai loại bộ nhớ.** Memory lưu mã đơn và nháp qua nhiều tin nhắn theo file DB, email và session. Observations chỉ sống trong một lượt. /history xem được hỏi đáp, không phát lại chi tiết từng bước. Dùng --trace khi chạy để xem các hành động và kết quả công cụ.

## 3. Thử thay đổi mục tiêu

| Câu nhập | Điều cần quan sát |
|---|---|
| Chính sách hoàn tiền khi trả hàng như thế nào? | search_policy có thể đủ để finish |
| Đổi 1 TEE-S sang TEE-M của đơn #1044 | quote_exchange, thêm 800 cent vì 3300 − 2500 |
| Đơn #1043 trả 1 TEE-S được không? | pending, không được tạo nháp |
| Xem đơn #2042 | Đơn thuộc Bình nên An không được xem |
| /history | Kiểm tra lịch sử theo phiên |
| /exit | Trở lại PowerShell |

Qwen có thể chọn thứ tự khác hoặc dừng sớm. Hãy kiểm tra đủ nội dung người dùng yêu cầu. Ví dụ kết quả đúng tiền nhưng thiếu tài liệu khi khách yêu cầu căn cứ vẫn là thiếu sót.

## 4. So sánh với buổi 12 và thử giới hạn vòng lặp

Sau `/exit`, dùng cùng câu và hai session mới để tránh lẫn Memory.

```powershell
$q = 'Đổi 1 TEE-S sang TEE-M của đơn #1044'
& $py @base --session workflow $q
& $py @base --session react --react $q
& $py @base --session limit --react --max-steps 1 'Xem đơn #1042'
```

Buổi 12 đọc `trace.proposal`, Python chọn quy trình tiếp theo. Buổi 13 đọc `trace.loop`, Qwen chọn lại sau mỗi quan sát. Tham số --max-steps chỉ có tác dụng với --react. Giới hạn mặc định 5, được chọn 1 đến 6. Với một bước, get_order đã đọc được dữ liệu nhưng không còn lượt cho finish. Khi đó route là step_limit. Agent lưu lịch sử lượt hỏi, không tạo bản nháp mới.

## 5. Kiểm thử tự động và bài tập

```powershell
& $py -X utf8 -m pytest tests/test_react_agent.py -q
& $py -X utf8 -m pytest -q
```

Đọc [test_react_agent.py](../trustrag/tests/test_react_agent.py). Mock trả các lựa chọn Qwen cố định. SQLite và TF-IDF chạy thật. Thử giải thích vì sao `test_observe_then_decide` kỳ vọng các độ dài 0, 1, 2, 3. Trước mỗi lần gọi Qwen, số quan sát bằng số công cụ đã chạy thành công trong ví dụ này.

**Bài tập tìm lỗi RAG.** Với câu trả áo ở mục 1, nhìn `trace.policy_query`. Khi tìm trước lúc tính tiền, TF-IDF từng chọn nhầm so_huu.md vì câu dài có nhiều ý. Hàm policy_query dùng cụm “hoàn bao nhiêu” để chọn truy vấn ngắn theo chủ đề hoàn tiền. Thử cách diễn đạt khác và tự chấm ba mục riêng biệt gồm đúng nguồn, đúng số tiền, đúng điều kiện xác nhận.

**Giới hạn** của bài là một loại món mỗi yêu cầu và phương thức thanh toán gốc. Python quyết định tham số nghiệp vụ, Qwen chọn hành động trong danh sách được cấp. Email CLI chỉ mô phỏng danh tính, lịch sử và mã nháp lưu dạng rõ. Dùng dữ liệu mẫu. Agent không chuyển tiền thật.
