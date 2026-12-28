# Bản nháp Ground Truth đã ghép để duyệt

Query `dev_red_clothing` lấy nguyên nhãn bạn đã làm. Sáu query còn lại dùng gợi ý AI dự thảo. Chưa có query nào ngoài query đỏ được người dùng xác nhận.

## Tóm tắt nhãn

| Query | Nguồn nhãn | Relevant | Unknown | Non-relevant |
|---|---|---:|---:|---:|
| `dev_red_clothing` — Người mặc áo đỏ. | Bạn | 25 | 1 | 74 |
| `dev_white_martial_arts` — Người mặc võ phục trắng đang tập võ. | AI draft — cần duyệt | 3 | 0 | 97 |
| `dev_helmet` — Người đội mũ bảo hiểm. | AI draft — cần duyệt | 11 | 3 | 86 |
| `dev_running_sportswear` — Người đang chạy bộ mặc áo thể thao. | AI draft — cần duyệt | 5 | 3 | 92 |
| `dev_red_top_black_bottom` — Người mặc áo đỏ và quần đen. | AI draft — cần duyệt | 4 | 6 | 90 |
| `dev_none_neon_cowboy` — Người mặc áo khoác xanh neon và đội mũ cao bồi trắng. | AI draft — cần duyệt | 0 | 6 | 94 |
| `dev_none_purple_yellow_bag` — Người mặc áo tím và đeo ba lô vàng. | AI draft — cần duyệt | 0 | 6 | 94 |

Nạp `visual-gt-merged-review.json` bằng nút **Nạp bản nháp** trong `annotate-dev.html`. Query đỏ sẽ giữ đúng nhãn của bạn (25 relevant, 1 unknown, 74 non-relevant). Rà lại sáu query AI; đặc biệt hai query cuối còn unknown nên cần xác nhận trước khi xuất. Sau khi rà, bấm **Xuất JSONL**.
