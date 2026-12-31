"""Ngày 01 • Chạy từ thư mục chứa .venv. Không cần bật API hoặc tải model."""
import asyncio
from types import SimpleNamespace

from trustrag.visual.schemas import VisualSearchRequest
from trustrag.visual.service import VisualSearchService


def collect_scores(candidates: list) -> list[float]:
    """Bài 1. Viết lại dòng dưới bằng for và append, giữ nguyên thứ tự."""
    # Đây là cách viết hiện tại ở VisualSearchService.search().
    return [item[2]["score"] for item in candidates]


class DemoEncoder:
    """Đóng vai CLIP. Service chỉ cần đối tượng có phương thức encode_text."""

    def encode_text(self, query):
        print("1. Query nhận được:", query)
        return [1.0, 0.0]


class DemoRepository:
    """Giả lập các điểm đã xếp hạng để tập trung vào luồng Python."""

    def search(self, vector, filters, limit, score_threshold):
        # Mỗi tuple gồm ID ảnh và điểm. Hai điểm đầu cùng thuộc ảnh A.
        rows = [("A", 0.90), ("A", 0.85), ("B", 0.70), ("C", 0.50)]
        points = []
        for index, (asset_id, score) in enumerate(rows):
            if score >= score_threshold:
                # SimpleNamespace cho phép đọc point.payload và point.score như ở service.
                point = SimpleNamespace(id=index, score=score, payload={"asset_id": asset_id})
                points.append(point)
        print("2. ID từ kho:", [p.payload["asset_id"] for p in points[:limit]])
        return points[:limit]


async def main():
    """Ghép hai đối tượng mô phỏng với hàm search thật của TrustRAG."""
    service = VisualSearchService(DemoEncoder(), DemoRepository(), "day01-demo")
    request = VisualSearchRequest(
        query="Người mặc áo đỏ.", top_k=2, vlm_candidates=4,
        vlm_rerank=True, adaptive=True, score_threshold=0.22,
    )
    # Đặt breakpoint ở đây, nhấn F11 để theo dõi search trong service.py.
    result = await service.search(request)
    print("3. Quyết định:", result.routing.reason, "| Số ảnh Qwen chấm:", result.vlm_scored)
    print("4. Kết quả:", [(hit.asset_id, hit.score) for hit in result.results])

    # Bài 2. Trước khi đổi top_k thành 3, thử viết ra danh sách mới trên giấy.
    assert result.vlm_scored == 0
    expected = [("A", 0.90), ("B", 0.70), ("C", 0.50)]
    assert [(h.asset_id, h.score) for h in result.results] == [
        pair for pair in expected if pair[1] >= request.score_threshold
    ][:request.top_k]

    # Kiểm tra riêng hàm bạn viết với cấu trúc tuple giống service.py.
    # Điểm cố ý không xếp giảm dần để phát hiện nếu bạn vô tình sắp xếp lại.
    sample = [(None, "image", {"score": s}) for s in (0.7, 0.9, 0.7)]
    assert collect_scores(sample) == [0.7, 0.9, 0.7], "Kiểm tra thứ tự và điểm trùng."
    assert collect_scores([]) == [], "Danh sách rỗng phải cho kết quả rỗng."
    print("Đạt kiểm tra luồng search và hàm collect_scores.")


if __name__ == "__main__":
    asyncio.run(main())
