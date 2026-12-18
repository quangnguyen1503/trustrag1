"""Buổi 16. Kiểm thử hai tiến trình qua stdio, không tải Qwen."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

pytest.importorskip("mcp.server.fastmcp")
from buoi_16_mcp import make_agent
from trustrag import retail
from trustrag.mcp_client import open_client

AN = "an@example.test"


@pytest.fixture(scope="module")
def client():
    """Dùng chung tiến trình chỉ đọc để các ca không tốn thời gian khởi động lại."""
    with TemporaryDirectory() as folder:
        db = Path(folder) / "mcp demo.sqlite3"
        retail.init_demo(db)
        with open_client(db, AN) as connection:
            yield connection


def test_discovery(client):
    # Hỏi server thật, tránh trường hợp client lọc mất một tool ghi được đăng ký nhầm.
    tools = client.portal.call(client.session.list_tools).tools
    assert {t.name for t in tools} == {"get_order", "search_policy", "quote_return", "quote_exchange"}
    assert client.tools["get_order"].inputSchema["required"] == ["order_id"]
    assert all("email" not in t.inputSchema["properties"] for t in tools)


def test_order_and_policy(client):
    order = client.call("get_order", order_id="#1042")
    assert order["status"] == "delivered"
    assert "CARD-AN" not in str(order)
    assert any(i["item_id"] == "TEE-S" and i["quantity"] == 2 for i in order["items"])
    found = client.call("search_policy", query="Hoàn tiền khi trả hàng theo giá đã thanh toán")
    assert found["sources"][0]["path"].endswith("hoan_tien.md")


def test_quotes(client):
    args = dict(order_id="#1042", item_id="TEE-S", quantity=1)
    assert client.call("quote_return", **args)["refund_cents"] == 2500
    assert client.call("quote_exchange", replacement="TEE-M", **args)["charge_cents"] == 800
    assert client.call("get_order", order_id="#1042")["status"] == "delivered"


@pytest.mark.parametrize("order,code", [("#2042", "order_not_found"), ("#1043", "order_not_delivered")])
def test_business_errors(client, order, code):
    with pytest.raises(retail.RetailError) as error:
        client.call("quote_return", order_id=order, item_id="TEE-S", quantity=1)
    assert error.value.code == code


def test_forbidden_and_invalid(client):
    with pytest.raises(ValueError):
        client.call("confirm")
    with pytest.raises(ValueError):
        client.call("get_order", order_id="#2042", email="binh@example.test")
    with pytest.raises(ValueError):
        client.call("quote_return", order_id="#1042", item_id="TEE-S", quantity=0)


def test_graph_over_stdio():
    """Qwen giả lập, MCP và DB thật. Xác nhận chỉ diễn ra tại Host."""
    pytest.importorskip("langgraph.checkpoint.sqlite")
    with TemporaryDirectory() as folder:
        db = Path(folder) / "agent.sqlite3"
        retail.init_demo(db)
        with open_client(db, AN) as rpc:
            model = Mock()
            model.structured.side_effect = [{"action": a} for a in
                                           ("get_order", "search_policy", "quote_return", "finish")]
            agent = make_agent(rpc, db, AN, "test16", model)
            out = agent.turn("Trả 1 TEE-S đơn #1042, hoàn bao nhiêu tiền?")
            assert out["route"] == "awaiting_confirmation"
            assert out["preview"]["refund_cents"] == 2500
            assert [c["tool"] for c in rpc.calls] == ["get_order", "search_policy", "quote_return"]
            rpc.calls.clear()
            assert agent.turn("/confirm " + out["preview"]["request_id"])["route"] == "confirmed"
            assert not rpc.calls
        with closing(retail._connect(db, read_only=True)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM retail_requests").fetchone()[0] == 1
