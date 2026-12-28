# Thí nghiệm tìm kiếm bằng crop từng người

## Mục tiêu

So sánh truy vấn cùng prompt trên hai cách lập chỉ mục:

- `image`: một embedding cho toàn ảnh, collection `visual_images_v1`.
- `person`: một embedding cho mỗi bbox người, collection `visual_persons_openimages100_instances_v2`.

Hai collection dùng cùng CLIP image encoder/text encoder. Top-K và threshold giống nhau; khác biệt nằm ở vùng ảnh được encode.

## Cách tạo crop

Thí nghiệm dùng person bbox trong Open Images validation CSV. Indexer bỏ `IsGroupOf=1` vì đó là một khung bao nhóm, không phải một người; cũng bỏ depiction. Sau lọc còn **224 crops thuộc 75/100 ảnh**. Có **30 group boxes** và **7 depictions** bị bỏ.

## Smoke test

Prompt:

> Hai người ở ngoài trời cạnh một chiếc xe một bánh: một người mặc áo đỏ và quần đen đang đặt chân lên xe, người kia đội mũ bảo hiểm, mặc áo khoác đỏ và quần xám.

Tham số: `top_k=5`, `score_threshold=0.24`, filter `media_types=image`.

| Chế độ | Hạng của ảnh mục tiêu `oi_2c209664cc9be9e6` | Ghi chú |
| --- | ---: | --- |
| Toàn ảnh | 4, score 0.267 | Có trong Top-5. |
| Crop từng người | Không có trong Top-5 | Ảnh mục tiêu không có bbox cá nhân sau khi loại group box. |

## Hybrid phiên bản đầu và nguyên nhân thứ hạng giảm

Để không làm mất ảnh chưa có crop cá nhân, UI/API có thêm `hybrid`: tìm trong crop và toàn ảnh, gom theo `asset_id`, giữ score cao nhất cho mỗi ảnh. UI ghi rõ hit đến từ `person crop` hay `toàn ảnh fallback`.

Với prompt “Người đội mũ bảo hiểm, mặc áo đỏ, đang cầm xe một bánh”, `top_k=20`, threshold `0.24`:

- Baseline toàn ảnh: ảnh mục tiêu hạng 2, score 0.263.
- Crop thuần: ảnh mục tiêu không có trong kết quả vì không có crop cá nhân được index.
- Hybrid: ảnh mục tiêu xuất hiện hạng 9, score 0.263, nguồn `image` (fallback toàn ảnh).

Hybrid phiên bản đầu gộp cosine thô giữa crop và toàn ảnh. Dù cùng CLIP, hai collection có vùng nhìn và phân phối điểm khác nhau; một crop khác đạt 0.273 có thể đứng trên ảnh toàn khung mục tiêu 0.263. Vì vậy ảnh mục tiêu bị tụt từ hạng 2 xuống hạng 9.

## Hybrid baseline-first sau khi sửa

Hybrid mới giữ nguyên Top-K và thứ tự từ collection toàn ảnh; chỉ khi baseline trả ít hơn K, hệ thống mới thêm các ảnh mới tìm qua crop. Với cùng prompt và `top_k=20`, threshold `0.24`:

- Baseline toàn ảnh: mục tiêu hạng 2, score 0.262582.
- Crop thuần: mục tiêu không xuất hiện; không có bbox cá nhân được index.
- Hybrid baseline-first: mục tiêu hạng 2, score 0.262582; các crop chỉ bổ sung phía sau baseline.

Đây là bảo đảm không làm xấu thứ hạng baseline và là smoke test một query, không phải bằng chứng tăng Recall@5. Để đo tăng Recall, cần Ground Truth đủ corpus và detector tạo bbox cho ảnh đang thiếu.

Trước khi loại `IsGroupOf`, ảnh mục tiêu nằm hạng 6 (score 0.268), nhưng bbox `[0, 0.036, 1, 0.744]` bao gần toàn bộ nhóm người. Nó không phải crop riêng một người và không nên được tính là person-crop đúng nghĩa.

## Kết luận

Thí nghiệm này **chưa chứng minh crop tốt hơn baseline**. Nó cho thấy chất lượng bbox là điều kiện cần: crop chỉ hoạt động nếu mỗi người cần tìm có bbox riêng đủ chính xác. Với ảnh mục tiêu, Open Images chỉ cung cấp bbox nhóm, nên crop pipeline không thể lập chỉ mục riêng hai người trong ảnh đó.

Để thử crop đúng trên các ảnh thiếu bbox cá nhân, bước tiếp theo là dùng person detector để tạo bbox, rồi index lại vào collection mới. Không dùng kết quả smoke test này làm Recall@5; bộ Ground Truth đầy đủ chưa được gán.
