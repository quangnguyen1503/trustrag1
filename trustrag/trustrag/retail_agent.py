"""Buổi 12. Agent đổi trả có giới hạn, chạy từng lượt trong CLI."""
import json
import re

from . import retail
from .memory import Memory
from .order_tools import STATUS, object_schema

# Model chọn ý định. Danh sách này cố ý không có confirm.
ACTIONS = ["order", "policy", "return", "exchange", "unsupported"]
SCHEMA = object_schema(action={"type": "string", "enum": ACTIONS})
PROMPT = (
    'Phân loại câu mới, trả JSON có trường action. order để xem đơn hoặc trạng thái. '
    'policy khi hỏi quy định chung. return khi muốn trả món hoặc tính tiền hoàn cho món cụ thể. '
    'exchange khi đổi sang món khác. Nếu chỉ bổ sung chi tiết cho thao tác đang hỏi thì dùng '
    'thao tác đó. Chọn unsupported nếu muốn xác nhận, hủy, từ chối hoặc ngoài phạm vi.'
)
QUERIES = {"return": "Hoàn tiền khi trả hàng theo giá đã thanh toán",
           "exchange": "Đổi sang biến thể khác và trả chênh lệch"}


def selection(question, order, action):
    """Đọc một dòng hàng từ câu hỏi, ví dụ 'đổi 1 TEE-S sang TEE-M'."""
    text = question.upper()
    # Không lấy số trong #1042 làm số lượng. Không tự đoán khi có nhiều số.
    words = re.sub(r"#[0-9]+", "", text)
    numbers = re.findall(r"\b(?:[0-9]+|MỘT|HAI|BA)\b", words)
    if len(numbers) != 1 or re.search(r"[-+.,]\d", words):
        return None
    quantity = int({"MỘT": "1", "HAI": "2", "BA": "3"}.get(numbers[0], numbers[0]))
    if not 1 <= quantity <= 99:
        return None

    # Ưu tiên mã cụ thể. Chấp nhận tên ngắn như “áo” nếu đơn chỉ có một loại áo.
    codes = re.findall(r"\b[A-Z0-9]+-[A-Z0-9]+\b", text)
    if not codes or (action == "exchange" and len(codes) == 1 and "SANG" in text
                     and codes[0] in text.split("SANG", 1)[1]):
        matches = [i["item_id"] for i in order["items"]
                   if re.search(r"\b" + re.escape(i["label"].upper().split()[0]) + r"\b", text)]
        if len(matches) != 1:
            return None
        codes.insert(0, matches[0])
    if len(codes) != (2 if action == "exchange" else 1):
        return None
    # Retail nhận một phần tử cho mỗi đơn vị hàng.
    return ["=".join(codes)] * quantity


class RetailAgent:
    def new_turn(self, question):
        """Buổi 13 thay lớp xử lý một lượt, giữ chung bộ nhớ và giao dịch."""
        return AgentTurn(self, question)

    def __init__(self, db, email, session, llm, search):
        """Tách lịch sử theo tài khoản và phiên trong chính DB Retail."""
        if not session.strip() or not db.is_file():
            raise retail.RetailError("setup", "Cần tên phiên và database đã chạy retail init.")
        self.db, self.email = db, email
        self.key = json.dumps(["retail", email.strip().lower(), session.strip()])
        self.memory = Memory(db)
        self.llm, self.search = llm, search

    def history(self):
        """Đọc tối đa 20 lượt gần nhất của phiên này."""
        return self.memory.history(self.key)

    def turn(self, question, trace=False):
        """Mỗi lượt có bộ nhớ làm việc riêng. Không giữ khóa khi chờ Qwen."""
        turn = self.new_turn(question.strip())
        turn.plan()
        return turn.save(trace)


class AgentTurn:
    def __init__(self, agent, question):
        """Khôi phục trạng thái từ lượt gần nhất, kể cả sau khi mở lại terminal."""
        self.agent, self.question = agent, question
        history = agent.memory.history(agent.key, limit=1)
        last = history[-1] if history else None
        self.previous_id = last["id"] if last else None
        # Cột standalone lưu ngữ cảnh dạng JSON trong phiên Retail.
        self.state = json.loads(last["standalone"]) if last else {}
        self.steps = {"memory": self.state.copy()}
        self.result = {"sources": []}
        self.draft_args = None
        self.confirm_id = None

    def reply(self, route, answer):
        """Gom câu trả lời và tên nhánh để lưu vào lịch sử một lần ở cuối."""
        self.result.update(route=route, answer=answer)

    def policy(self, query):
        """Trích dẫn đoạn do RAG tìm được. Quy tắc tính tiền do Retail kiểm tra."""
        found = self.agent.search(query)
        self.steps["policy_query"] = query
        self.result.update(policy=found["answer"], sources=found["sources"])

    def plan(self):
        """Lệnh xác nhận đi thẳng qua Python. Qwen chỉ phân loại câu tự nhiên."""
        question = self.question
        if not question or len(question) > 500:
            return self.reply("clarify", "Hãy nhập câu hỏi dài từ 1 đến 500 ký tự.")
        if question == "/reset":
            self.state.clear()
            return self.reply("reset", "Đã bỏ ngữ cảnh và bản nháp đang chọn trong phiên.")
        if question.startswith("/"):
            pending = self.state.get("pending")
            if pending and question.split() == ["/confirm", pending]:
                self.confirm_id = pending
                return
            return self.reply("blocked", "Cần /confirm kèm đúng mã bản nháp đang chờ trong phiên.")

        ids = re.findall(r"(?<!\w)#[0-9]+\b", question)
        if question.count("#") != len(ids) or len(ids) > 1:
            self.state.clear()
            return self.reply("clarify", "Hãy nhập một mã đơn dạng #1042.")
        if ids and ids[0] != self.state.get("order_id"):
            self.state = {"order_id": ids[0]}

        self.choose()

    def choose(self):
        """Buổi 12 hỏi Qwen một lần rồi đi theo nhánh nghiệp vụ cố định."""
        question = self.question
        # Không gửi mã xác nhận, email tài khoản hay thông tin thanh toán vào model.
        data = {"question": question, "order_id": self.state.get("order_id"),
                "waiting_for": self.state.get("waiting_for")}
        plan = self.agent.llm.structured(PROMPT, data, SCHEMA)
        self.steps["proposal"] = plan
        if not isinstance(plan, dict) or len(plan) != 1 or plan.get("action") not in ACTIONS:
            return self.reply("unsupported", "Đề xuất của model không hợp lệ.")
        action = plan["action"]
        if action == "policy":
            self.policy(question)
            return self.reply("policy", self.result["policy"])
        if action == "unsupported":
            return self.reply("unsupported", "Mình hỗ trợ xem đơn, chính sách và xem trước đổi trả. Dùng /reset để bỏ nháp.")
        self.inspect_order(action)

    def inspect_order(self, action):
        """Tra lại SQLite cho từng lượt, không dùng trạng thái cũ trong lời đáp."""
        self.state.pop("waiting_for", None)
        if not self.state.get("order_id"):
            self.state["waiting_for"] = action
            return self.reply("clarify", "Bạn muốn xử lý đơn nào? Hãy nêu mã đơn và yêu cầu.")
        try:
            order = retail.order_details(self.agent.db, self.agent.email, self.state["order_id"])
        except retail.RetailError as exc:
            if exc.code not in ("customer_not_found", "order_not_found"):
                raise
            self.state.clear()
            return self.reply("not_found", "Không tìm thấy đơn trong tài khoản này.")

        self.steps["order"] = {"id": order["id"], "status": order["status"]}
        labels = ", ".join(f"{i['quantity']} × {i['label']} ({i['item_id']})" for i in order["items"])
        if action == "order":
            return self.reply("order", f"Đơn {order['id']} {STATUS[order['status']]}. Đơn gồm {labels}.")

        # Thay đổi yêu cầu sẽ bỏ liên kết với bản xem trước cũ trong phiên.
        self.state.pop("pending", None)
        if order["status"] != "delivered":
            self.policy("Trạng thái đơn đã giao khi đổi trả")
            return self.reply("order_not_delivered", f"Đơn {order['id']} {STATUS[order['status']]}. Không thể đổi trả.")
        self.policy(QUERIES[action])
        items = selection(self.question, order, action)
        if not items:
            self.state["waiting_for"] = action
            return self.reply("clarify", f"Đơn gồm {labels}. Hãy ghi rõ một món và số lượng, "
                              "ví dụ trả 1 TEE-S hoặc đổi 1 TEE-S sang TEE-M.")
        self.draft_args = (order["id"], action, items, order["original_payment_id"])

    def preview(self, conn):
        """Lưu phương án và hiển thị số tiền trước khi người dùng quyết định."""
        draft = retail.preview(self.agent.db, self.agent.email, *self.draft_args, connection=conn)
        self.state["pending"] = draft["request_id"]
        self.result["preview"] = draft
        line = draft["items"][0]
        exchange = draft["action"] == "exchange"
        change = " sang " + line["replacement"]["item_id"] if exchange else ""
        verb = "Đổi" if exchange else "Trả"
        self.reply("preview", f"{verb} {line['quantity']} × {line['item_id']}{change} của {draft['order_id']}. "
                   f"Dự kiến hoàn {draft['refund_cents']/100:.2f} USD, thu thêm "
                   f"{draft['charge_cents']/100:.2f} USD qua {draft['payment_method']['id']}. "
                   f"Chưa đổi trạng thái. Nếu đồng ý, nhập /confirm {self.state['pending']}")

    def save(self, trace):
        """Chốt đơn và lịch sử cùng lúc. Nếu phiên đã đổi, SQLite hoàn tác cả hai."""
        agent = self.agent
        with retail.transaction(agent.db) as conn:
            try:
                if self.draft_args:
                    self.preview(conn)
                elif self.confirm_id:
                    saved = retail.confirm(agent.db, agent.email, self.confirm_id, yes=True, connection=conn)
                    self.state.pop("pending")
                    self.result["receipt"] = saved
                    self.reply("confirmed", f"Đơn {saved['order_id']} {STATUS[saved['order_status']]}. Chưa chuyển tiền.")
            except retail.RetailError as exc:
                self.state.pop("pending", None)
                self.reply(exc.code, str(exc))
                if exc.rule:
                    self.result["rule"] = retail.policy_source(exc.rule)
            agent.memory.append(agent.key, self.question, json.dumps(self.state), self.result,
                                self.result["route"], self.previous_id, connection=conn)
        if trace:
            self.result["trace"] = self.steps
        return self.result
