"""Lọc thử nghiệm theo màu áo. Chỉ đọc ảnh và bbox đã index, không dùng nhãn."""
from functools import lru_cache
from pathlib import Path
import re
import unicodedata

import numpy as np
from PIL import Image


def shirt_color(query):
    """Chỉ nhận mô tả áo có màu rõ ràng. Bỏ qua phủ định, lựa chọn và nhiều áo."""
    text = " ".join(unicodedata.normalize("NFC", query).casefold().split())
    if re.search(r"\b(không|chẳng|trừ|hoặc|hay)\b", text) or len(re.findall(r"\báo\b", text)) != 1:
        return None
    match = re.search(
        r"\báo(?: khoác| phông| thun| sơ mi| len| thể thao)?(?: màu)? "
        r"(đỏ|cam|vàng|tím|xanh neon|xanh lá|xanh dương|đen|trắng)\b", text
    )
    return match[1] if match else None


@lru_cache(maxsize=128)
def _thumbnail(path, modified_ns):
    """Giữ ảnh nhỏ trong RAM. Thời điểm sửa file làm đổi khóa cache khi thay ảnh."""
    with Image.open(path) as image:
        image.draft("RGB", (200, 200))
        image.thumbnail((320, 320))
        return image.convert("RGB")


def _fraction(region, color):
    """Đổi RGB sang HSV để tách sắc màu, độ bão hòa và độ sáng."""
    hsv = np.asarray(region.convert("HSV"))
    hue = hsv[:, :, 0].astype(float) * (360 / 255)
    saturation, value = hsv[:, :, 1], hsv[:, :, 2]
    if color == "đen":
        return (value < 65).mean()
    if color == "trắng":
        return ((saturation < 50) & (value >= 190)).mean()
    if color == "xanh neon":
        return ((hue >= 75) & (hue < 165) & (saturation >= 150) & (value >= 185)).mean()
    # Đỏ nằm ở cả hai đầu vòng màu. Loại vùng xám hoặc quá tối.
    if color == "đỏ":
        mask = (hue < 15) | (hue >= 345)
    else:
        low, high = {
            "cam": (15, 40), "vàng": (40, 70), "xanh lá": (70, 165),
            "xanh dương": (190, 260), "tím": (260, 300),
        }[color]
        mask = (hue >= low) & (hue < high)
    return (mask & (saturation > 100) & (value > 75)).mean()


def matching_crops(path, crops, color):
    """Trả các crop đủ màu áo. None loại ảnh, danh sách rỗng giữ ảnh thiếu bbox.

    Vùng thân chỉ là ước lượng hình học. Không dùng màu quần, túi hoặc mũ
    để kết luận người đó khớp đầy đủ mô tả.
    """
    path = Path(path)
    image = _thumbnail(path, path.stat().st_mtime_ns)
    matches = []
    has_box = False
    for crop in crops:
        box = (crop.payload or {}).get("bbox")
        if not box or len(box) != 4:
            continue
        x, y, right, bottom = box
        if not (0 <= x < right <= 1 and 0 <= y < bottom <= 1):
            continue
        w, h = right - x, bottom - y
        # Giữ 70% chiều ngang ở giữa, từ 20% đến 55% chiều cao bbox.
        torso = image.crop((
            (x + 0.15 * w) * image.width, (y + 0.20 * h) * image.height,
            (right - 0.15 * w) * image.width, (y + 0.55 * h) * image.height,
        ))
        if min(torso.size) < 3:
            continue
        has_box = True
        if _fraction(torso, color) >= 0.10:
            matches.append(crop)
    if has_box:
        return matches or None
    # Không có bbox đủ lớn thì chỉ loại ảnh gần như không có màu cần tìm.
    return [] if _fraction(image, color) >= 0.005 else None
