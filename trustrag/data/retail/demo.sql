-- ON CONFLICT DO NOTHING giúp chạy lại `retail init` mà giữ dữ liệu đã có.
INSERT INTO customers (id, email) VALUES
    ('AN', 'an@example.test'), ('BINH', 'binh@example.test')
ON CONFLICT (id) DO NOTHING;

-- An có thẻ quà tặng 500 cent để thử nhánh thiếu số dư khi đổi sang món đắt hơn.
INSERT INTO payment_methods (id, customer_id, kind, balance_cents) VALUES
    ('CARD-AN', 'AN', 'card', 0), ('PAYPAL-AN', 'AN', 'paypal', 0),
    ('GIFT-AN', 'AN', 'gift_card', 500), ('CARD-BINH', 'BINH', 'card', 0)
ON CONFLICT (id) DO NOTHING;

-- #1042 dùng để thử trả một phần. #1043 chưa giao. #1044 dùng để thử đổi. #2042 thuộc Bình.
INSERT INTO orders (id, customer_id, status, original_payment_id) VALUES
    ('#1042', 'AN', 'delivered', 'CARD-AN'), ('#1043', 'AN', 'pending', 'CARD-AN'),
    ('#1044', 'AN', 'delivered', 'CARD-AN'), ('#2042', 'BINH', 'delivered', 'CARD-BINH')
ON CONFLICT (id) DO NOTHING;

INSERT INTO variants (id, product_id, label, price_cents, available) VALUES
    ('TEE-S', 'TEE', 'Áo thun cỡ S', 2700, 1), ('TEE-M', 'TEE', 'Áo thun cỡ M', 3300, 1),
    ('TEE-L', 'TEE', 'Áo thun cỡ L', 2100, 1), ('TEE-XL', 'TEE', 'Áo thun cỡ XL', 3400, 0),
    ('MUG-W', 'MUG', 'Cốc màu trắng', 1800, 1), ('MUG-B', 'MUG', 'Cốc màu xanh', 2000, 1)
ON CONFLICT (id) DO NOTHING;

-- Giá lúc mua của TEE-S là 2500 cent, còn danh mục hiện tại ghi 2700 cent.
INSERT INTO order_items (order_id, item_id, quantity, paid_unit_cents) VALUES
    ('#1042', 'TEE-S', 2, 2500), ('#1042', 'MUG-W', 1, 1800), ('#1043', 'TEE-S', 1, 2500),
    ('#1044', 'TEE-S', 1, 2500), ('#2042', 'MUG-W', 1, 1800)
ON CONFLICT (order_id, item_id) DO NOTHING;
