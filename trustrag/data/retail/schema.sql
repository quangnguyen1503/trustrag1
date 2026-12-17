-- Email mẫu dùng để tra khách, còn ID làm khóa liên kết với đơn và phương thức thanh toán.
CREATE TABLE IF NOT EXISTS customers (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE
);

-- Mỗi phương thức thuộc một khách. Số dư lưu theo cent để tính chính xác bằng số nguyên.
CREATE TABLE IF NOT EXISTS payment_methods (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    kind TEXT NOT NULL CHECK (kind IN ('card', 'paypal', 'gift_card')),
    balance_cents INTEGER NOT NULL DEFAULT 0 CHECK (balance_cents >= 0),
    UNIQUE (id, customer_id)
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers(id),
    status TEXT NOT NULL CHECK (status IN (
        'pending', 'processed', 'delivered', 'cancelled', 'return requested', 'exchange requested'
    )),
    original_payment_id TEXT NOT NULL,
    -- Khóa ngoại ghép bảo đảm phương thức gốc thuộc đúng chủ đơn.
    FOREIGN KEY (original_payment_id, customer_id) REFERENCES payment_methods(id, customer_id),
    UNIQUE (id, customer_id)
);

-- Nhiều biến thể có thể cùng product_id, ví dụ áo cỡ S và áo cỡ M.
CREATE TABLE IF NOT EXISTS variants (
    id TEXT PRIMARY KEY,
    product_id TEXT NOT NULL,
    label TEXT NOT NULL,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    available INTEGER NOT NULL CHECK (available IN (0, 1))
);

-- Lưu giá tại lúc mua để giá danh mục thay đổi vẫn tính đúng tiền hoàn theo giao dịch cũ.
CREATE TABLE IF NOT EXISTS order_items (
    order_id TEXT NOT NULL REFERENCES orders(id),
    item_id TEXT NOT NULL REFERENCES variants(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    paid_unit_cents INTEGER NOT NULL CHECK (paid_unit_cents >= 0),
    PRIMARY KEY (order_id, item_id)
);

-- Bản xem trước lưu chi tiết dưới dạng JSON. confirmed_at có giá trị khi khách đã xác nhận.
CREATE TABLE IF NOT EXISTS retail_requests (
    id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    details TEXT NOT NULL,
    confirmed_at TEXT,
    FOREIGN KEY (order_id, customer_id) REFERENCES orders(id, customer_id)
);

-- Có thể xem trước nhiều phương án cho một đơn. SQLite chỉ cho phép một phương án được xác nhận.
CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_request_per_order
ON retail_requests(order_id) WHERE confirmed_at IS NOT NULL;
