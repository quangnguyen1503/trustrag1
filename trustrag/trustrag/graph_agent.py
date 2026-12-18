"""Buổi 14. Đồ thị ReAct, lưu checkpoint SQLite và tạm dừng chờ khách xác nhận."""
from copy import deepcopy
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .react_agent import ReactAgent, ReactTurn
from .retail_agent import AgentTurn


class GraphState(TypedDict):
    """Mỗi node trả về những trường cần cập nhật. Không lưu model vào checkpoint."""
    question: str
    work: dict
    action: str | None
    output: dict
    nodes: list[str]


class GraphTurn(ReactTurn):
    def choose(self):
        """plan() của buổi 12 kiểm tra đầu vào. Đồ thị sẽ chạy vòng lặp sau."""
        self.start_loop()

    def snapshot(self):
        """Chỉ mang dữ liệu nghiệp vụ cần thiết qua các cạnh của đồ thị."""
        fields = ("previous_id", "state", "steps", "result", "draft_args",
                  "observations", "order", "proposal", "error")
        data = {key: getattr(self, key, None) for key in fields}
        # Không lưu danh sách phương thức, số dư và biến thể không dùng tới.
        if data["order"]:
            data["order"] = {k: data["order"][k] for k in ("id", "status", "items", "original_payment_id")}
        return data


class GraphAgent(ReactAgent):
    def __init__(self, db, email, session, llm, search, *, max_steps=5):
        """Tách phiên graph khỏi phiên ReAct thường, kể cả khi tên phiên trùng nhau."""
        super().__init__(db, email, session, llm, search, max_steps=max_steps)
        self.key = "graph:" + self.key
        self.checkpoints = db.with_name(db.name + ".graph.sqlite3")
        self.config = {"configurable": {"thread_id": self.key}}

    def restore(self, state):
        """Tái tạo lượt từ dữ liệu thuần. Sao chép để tránh sửa checkpoint trước."""
        turn = GraphTurn(self, state["question"])
        for field, value in deepcopy(state["work"]).items():
            setattr(turn, field, value)
        return turn

    def prepare(self, state):
        """Đọc Memory, kiểm tra mã đơn và khởi tạo dữ liệu cho vòng lặp."""
        turn = GraphTurn(self, state["question"])
        turn.plan()
        return {"work": turn.snapshot(), "nodes": ["prepare"]}

    def decide(self, state):
        """Một lần gọi Qwen. Chọn công cụ hoặc kết luận bằng dữ kiện đã có."""
        turn = self.restore(state)
        action = turn.decide()
        return {"work": turn.snapshot(), "action": action, "nodes": state["nodes"] + ["decide"]}

    def tool(self, state):
        """Chạy đúng một công cụ đã qua kiểm tra của buổi 13."""
        turn = self.restore(state)
        turn.run_tool(state["action"])
        if "route" not in turn.result and len(turn.steps["loop"]) >= self.max_steps:
            turn.reply("step_limit", "Đã hết số bước. Chưa tạo bản nháp mới.")
        return {"work": turn.snapshot(), "nodes": state["nodes"] + ["tool"]}

    def save_turn(self, state):
        """Ghi nháp trước khi tạm dừng, tránh tạo lại nháp khi người dùng quay về."""
        turn = self.restore(state)
        return {"output": turn.save(True), "nodes": state["nodes"] + ["save_turn"]}

    def approval(self, state):
        """LangGraph chạy lại node này từ đầu lúc resume. Trước interrupt chỉ đọc."""
        draft = state["output"]["preview"]
        command = interrupt({"request_id": draft["request_id"], "answer": state["output"]["answer"]})
        if command not in ("/reset", "/confirm " + draft["request_id"]):
            raise ValueError("Lệnh không khớp với bản xem trước.")
        # Kiểm tra lại phiên, quyền sở hữu và giá qua code buổi 12. Không gọi Qwen.
        turn = AgentTurn(self, command)
        turn.plan()
        return {"output": turn.save(False), "nodes": state["nodes"] + ["approval"]}

    def build(self, saver):
        """Đọc các cạnh để hiểu khi nào lặp, dừng hoặc chờ người dùng."""
        graph = StateGraph(GraphState)
        for node in (self.prepare, self.decide, self.tool, self.save_turn, self.approval):
            graph.add_node(node.__name__, node)

        def after_read(state):
            # Lỗi, thiếu mã hoặc /reset đã có kết quả, không cần gọi model.
            return "save_turn" if "route" in state["work"]["result"] else "decide"

        graph.add_edge(START, "prepare")
        graph.add_conditional_edges("prepare", after_read)
        graph.add_conditional_edges("decide", lambda s: "tool" if s["action"] else "save_turn")
        graph.add_conditional_edges("tool", after_read)
        graph.add_conditional_edges("save_turn", lambda s: "approval" if "preview" in s["output"] else END)
        graph.add_edge("approval", END)
        return graph.compile(checkpointer=saver)

    def turn(self, question, trace=False, *, on_step=None):
        """Mở lại checkpoint bằng cùng thread_id, kể cả từ tiến trình Python mới."""
        question = question.strip()
        with SqliteSaver.from_conn_string(str(self.checkpoints)) as saver:
            graph = self.build(saver)
            current = graph.get_state(self.config)
            waiting = bool(current.interrupts)
            if question == "/status":
                if not waiting:
                    return {"route": "idle", "answer": "Không có yêu cầu đang chờ."}
                state = current.values
            elif waiting:
                code = current.values["output"]["preview"]["request_id"]
                if question not in ("/reset", "/confirm " + code):
                    return {"route": "blocked", "answer": "Đang chờ xác nhận. Xem /status hoặc bỏ nháp bằng /reset."}
                state = graph.invoke(Command(resume=question), self.config)
            elif question.startswith("/confirm"):
                return {"route": "blocked", "answer": "Phiên không có checkpoint chờ xác nhận."}
            else:
                # Ghi đè tất cả các trường để quan sát lượt trước không lọt vào lượt mới.
                initial = {"question": question, "work": {}, "action": None, "nodes": [], "output": {}}
                if on_step is None:
                    state = graph.invoke(initial, self.config)
                else:
                    # Buổi 18. Chỉ phát tên node và công cụ, không gửi toàn bộ checkpoint.
                    for update in graph.stream(initial, self.config, stream_mode="updates"):
                        for node, change in update.items():
                            if node in ("prepare", "decide", "tool", "save_turn"):
                                step = {"node": node}
                                if node in ("decide", "tool"):
                                    last = change["work"]["steps"]["loop"][-1]
                                    step["action"] = last["action"]
                                    if node == "tool":
                                        step["ok"] = ("observation" in last and
                                                      "error" not in last["observation"])
                                on_step(step)
                    state = graph.get_state(self.config).values
            out = deepcopy(state["output"])
            paused = bool(graph.get_state(self.config).interrupts)
            if paused:
                out["route"] = "awaiting_confirmation"
                out["hint"] = "Dùng /status để xem lại hoặc /reset để bỏ nháp."
            if trace:
                out.setdefault("trace", {}).update(nodes=state["nodes"] + (["approval:pause"] if paused else []),
                                                   interrupted=paused)
            else:
                out.pop("trace", None)
            return out
