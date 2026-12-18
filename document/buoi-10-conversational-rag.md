# Buổi 10 — Conversational RAG và bộ nhớ SQLite

Mục tiêu là kiểm tra xem hệ thống có hiểu câu nối tiếp, đổi chủ đề, giữ riêng từng phiên và lấy lại lịch sử sau khi khởi động lại hay không. Bài này dùng CLI cục bộ, không thay đổi API hoặc cơ sở dữ liệu đổi trả.

## 1. Mở PowerShell trong VS Code

```powershell
cd C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m trustrag.cli --backend tfidf chat --session hoc10
```

Trong dấu nhắc `Bạn >`, nhập lần lượt từng dòng sau.

```text
Tôi đi công tác trong nước thì được hỗ trợ bao nhiêu tiền ăn?
Vậy nếu đi 5 ngày thì sao?
Còn nước ngoài thì sao?
/history
/exit
```

Ghi lại câu ở dòng **Truy vấn** trước khi đọc câu trả lời. Câu thứ hai phải chứa tiền ăn, trong nước và 5 ngày. Câu thứ ba giữ số ngày và đổi phạm vi. Tài liệu chỉ có định mức trong nước nên phải từ chối.

## 2. Khởi động lại

Sau khi mở Terminal mới, vào lại thư mục trustrag và khai báo lại biến `$py`. Chạy các lệnh dưới đây.

```powershell
& $py -X utf8 -m trustrag.cli --backend tfidf chat --session hoc10 'Còn trong nước thì sao?'
& $py -X utf8 -m trustrag.cli --backend tfidf chat --session nguoi-khac 'Vậy nếu đi 5 ngày thì sao?'
& $py -X utf8 -m trustrag.cli history --session hoc10 --limit 4
```

Phiên hoc10 nhớ 5 ngày và tính 1.500.000 đồng. Phiên mới cần hỏi lại. Nếu tên phiên đã có dữ liệu, hãy chọn tên mới để kiểm tra trạng thái trống. Lệnh `history` không tải model.

## 3. Quan sát SQLite

Mặc định file nằm tại `store/chat.sqlite3`. Thêm `--db store/ten-khac.sqlite3` sau lệnh chat hoặc history để chọn file riêng. Các câu hỏi và đáp án được lưu dạng văn bản, không mã hóa. Session ID chỉ là khóa phân nhóm. Người đọc được file có thể đọc mọi phiên.

```powershell
$rows = & $py -X utf8 -m trustrag.cli history --session hoc10 | ConvertFrom-Json
$rows | Format-Table id,route,question,standalone -Wrap
& $py -X utf8 -c "import sqlite3; db=sqlite3.connect('file:store/chat.sqlite3?mode=ro',uri=True); print(db.execute('SELECT session_id, COUNT(*) FROM chat_turns GROUP BY session_id').fetchall()); db.close()"
```

Để xem dữ liệu mẫu của bài do trợ lý đã chạy, dùng `history --session an --db store/buoi10-demo.sqlite3`. Hai phiên mẫu còn lại là `binh` và `phep`.

## 4. Đọc code theo luồng

1. [cli.py](../trustrag/trustrag/cli.py) khởi tạo RAG và Memory. Nếu bỏ trống câu hỏi, vòng lặp giữ các model trong tiến trình đến khi nhập /exit.
2. [memory.py](../trustrag/trustrag/memory.py) tạo bảng nếu chưa có. Mỗi hàng là một lượt hoàn chỉnh. WHERE session_id=? lọc phiên, ORDER BY id DESC LIMIT ? lấy các dòng gần nhất. Python đảo lại thứ tự để đọc theo thời gian.
3. [conversation.py](../trustrag/trustrag/conversation.py) lấy ba lượt gần nhất. Luật đổi số ngày, địa điểm và số tiền nhìn vào câu độc lập gần nhất. Thiếu chủ đề thì hỏi lại. Mẫu nhận diện hữu hạn, chưa hiểu mọi địa danh hay cách diễn đạt.
4. [local_llm.py](../trustrag/trustrag/local_llm.py) có thể dùng Qwen cho các câu nối tiếp ngoài mẫu. Mỗi câu hỏi trước được giới hạn ở 400 ký tự. Lịch sử câu trả lời không được dùng làm căn cứ chính sách.
5. [rag.py](../trustrag/trustrag/rag.py) truy xuất lại với câu độc lập. Chat bỏ qua semantic cache. [meal_verification.py](../trustrag/trustrag/meal_verification.py) lấy đơn giá từ tài liệu và tính tổng bằng Python cho số ngày nguyên viết bằng chữ số. Bật --verify-meals để chấm thêm đơn giá bằng NLI.
6. Memory.append ghi cả câu gốc, câu viết lại, câu trả lời và nguồn sau khi RAG thành công. Nếu có lượt mới xen vào trong cùng phiên, chương trình báo xung đột để tránh ghi kết quả dựa trên ngữ cảnh cũ.

## 5. Thử Qwen viết lại câu hỏi

```powershell
& $py -X utf8 -m trustrag.cli --backend tfidf chat --session phep10 --local-llm --rewrite-llm
```

```text
Nhân viên chính thức có bao nhiêu ngày phép năm?
Vậy nếu có thâm niên 10 năm thì được cộng thêm bao nhiêu?
/exit
```

Kỳ vọng câu viết lại còn giữ 10 năm và nói rõ cộng thêm ngày phép. Kiểm tra quy tắc mỗi 5 năm cộng 1 ngày. Model có thể viết sai nên hãy đối chiếu cả câu truy vấn. Cờ --local-llm dùng Qwen cho nhánh sinh, --rewrite-llm bật thêm bước viết lại khi nhận diện câu nối tiếp. Có thể dùng thêm --rerank --match-amount để thử đổi số tiền mua sắm. Không đưa thông tin nhạy cảm vào bản demo.

## 6. Tự kiểm thử

```powershell
& $py -m pytest tests/test_conversation.py -v
& $py -m pytest -q
```

Thử chuyển từ tiền ăn sang hỏi nghỉ phép rồi hỏi “Vậy đi 5 ngày thì sao?” khi tắt viết lại bằng Qwen. Hệ thống cần yêu cầu làm rõ thay vì kéo nhầm đơn giá từ chủ đề đã qua. Đặt breakpoint tại chat_turn, rewrite và Memory.append để xem history, standalone, route và result.
