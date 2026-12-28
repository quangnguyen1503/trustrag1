# Nhãn AI dự thảo — cần người duyệt

Đây là **bản gợi ý**, không phải Ground Truth đã chốt. Mình xem contact sheet của cả 100 ảnh và phóng lớn một số ứng viên; danh sách CLIP chỉ giúp ưu tiên ảnh cần xem, không được dùng làm nhãn thật. Tất cả 100 thẻ/query đã được điền nhãn để bạn có thể rà và sửa trong công cụ. Vì chưa phóng lớn mọi ảnh cho từng query, cần duyệt toàn bộ trước khi xuất.

Mở `annotate-dev.html`, bấm **Nạp bản nháp**, chọn `ai-draft-labels.json`, rồi rà từng ảnh. Chỉ sau khi duyệt mới bấm **Xuất JSONL**.

| Query | Relevant đề xuất | Unknown đề xuất | Non-relevant đề xuất |
|---|---:|---:|---:|
| `dev_red_clothing` — Người mặc áo đỏ. | 9 | 5 | 86 |
| `dev_white_martial_arts` — Người mặc võ phục trắng đang tập võ. | 3 | 0 | 97 |
| `dev_helmet` — Người đội mũ bảo hiểm. | 11 | 3 | 86 |
| `dev_running_sportswear` — Người đang chạy bộ mặc áo thể thao. | 5 | 3 | 92 |
| `dev_red_top_black_bottom` — Người mặc áo đỏ và quần đen. | 4 | 6 | 90 |
| `dev_none_neon_cowboy` — Người mặc áo khoác xanh neon và đội mũ cao bồi trắng. | 0 | 6 | 94 |
| `dev_none_purple_yellow_bag` — Người mặc áo tím và đeo ba lô vàng. | 0 | 6 | 94 |

## Relevant đề xuất

### `dev_red_clothing` — Người mặc áo đỏ.
Relevant: `oi_078fd57f81047cf3`, `oi_51e78d8251e33655`, `oi_2c209664cc9be9e6`, `oi_5df386da132b567b`, `oi_5b20a92677cfa018`, `oi_2ae47fa15fea397b`, `oi_fb548bd4e87c660b`, `oi_81a1d67948b23b14`, `oi_05035aff6e43506a`
Unknown: `oi_32f8b86702777556`, `oi_86197e0528183b4f`, `oi_0ab9f82f68bcb544`, `oi_5149ad60cbacc1f8`, `oi_b37aef35ec0ad8ce`

### `dev_white_martial_arts` — Người mặc võ phục trắng đang tập võ.
Relevant: `oi_72fa84a7bbae74c5`, `oi_03f1ef1359dbf0c1`, `oi_46e0e81a1a3f18f5`
Unknown: không có

### `dev_helmet` — Người đội mũ bảo hiểm.
Relevant: `oi_66b1a16de2eddedd`, `oi_55047052d7c4b4d4`, `oi_479c894da7cb8439`, `oi_92c4c71c141773b1`, `oi_31ce868de373d467`, `oi_64c9f3614d5e8168`, `oi_7a0443f82b7074d1`, `oi_2c209664cc9be9e6`, `oi_5df386da132b567b`, `oi_395939397d472c3b`, `oi_5b2e422c926f1e57`
Unknown: `oi_96845d2c94b8a965`, `oi_1300e4395f3c84da`, `oi_453e31dffb6a9cb0`

### `dev_running_sportswear` — Người đang chạy bộ mặc áo thể thao.
Relevant: `oi_75a924ca342ac5c1`, `oi_9f8d82747fe396bb`, `oi_fb548bd4e87c660b`, `oi_aa6c7c9bf1188b05`, `oi_0ab9f82f68bcb544`
Unknown: `oi_32f8b86702777556`, `oi_54e46417e46e7064`, `oi_5149ad60cbacc1f8`

### `dev_red_top_black_bottom` — Người mặc áo đỏ và quần đen.
Relevant: `oi_2c209664cc9be9e6`, `oi_2ae47fa15fea397b`, `oi_fb548bd4e87c660b`, `oi_81a1d67948b23b14`
Unknown: `oi_078fd57f81047cf3`, `oi_32f8b86702777556`, `oi_5df386da132b567b`, `oi_86197e0528183b4f`, `oi_0ab9f82f68bcb544`, `oi_5149ad60cbacc1f8`

### `dev_none_neon_cowboy` — Người mặc áo khoác xanh neon và đội mũ cao bồi trắng.
Relevant: chưa có ảnh được đề xuất
Unknown: `oi_32f8b86702777556`, `oi_453e31dffb6a9cb0`, `oi_86197e0528183b4f`, `oi_0ab9f82f68bcb544`, `oi_81a1d67948b23b14`, `oi_b37aef35ec0ad8ce`

### `dev_none_purple_yellow_bag` — Người mặc áo tím và đeo ba lô vàng.
Relevant: chưa có ảnh được đề xuất
Unknown: `oi_32f8b86702777556`, `oi_453e31dffb6a9cb0`, `oi_86197e0528183b4f`, `oi_0ab9f82f68bcb544`, `oi_81a1d67948b23b14`, `oi_b37aef35ec0ad8ce`

## Các ca mình muốn bạn xem kỹ

- Áo đỏ: màu coral/hồng, ảnh đông người, ảnh chỉ thấy một phần cơ thể (30, 81, 87, 91, 98).
- Võ phục: ba ảnh 28, 34, 76 là đề xuất relevant; xác nhận ảnh 28 có đúng tiêu chí “đang tập võ” theo quy tắc của bạn.
- Mũ bảo hiểm: ảnh 58 chỉ cầm mũ nên không được gợi ý relevant; ảnh 1/8/50 còn khó xem rõ.
- Chạy bộ: ảnh 48 ở đường chạy nhưng tư thế chạy chưa rõ; ảnh 91 cũng không rõ đang chạy.
- Áo đỏ + quần đen: ảnh 10/30/51/81/87/91 cần xem màu và xác nhận hai thuộc tính nằm trên cùng người.
- Hai query cuối chưa thể kết luận no-relevant vì mỗi query còn sáu ảnh nhóm/nhỏ được đánh dấu Unknown. Nếu bạn xác nhận tất cả không khớp, đổi chúng sang Non-relevant; khi đó công cụ mới cho xuất no-relevant.

## Corpus

Draft chỉ có 100 ID trong `manifest.jsonl`. Một số ảnh upload thử ngoài manifest xuất hiện trong kết quả Qdrant nhưng không được gán nhãn ở đây; cần lọc chúng khỏi benchmark chính thức.
