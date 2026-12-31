"""Bài thực hành Logistic Regression 3 lớp. Chạy trực tiếp, không ghi file model."""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "store/visual-reports/route-labels.json"
C = 0.3  # Càng nhỏ, mức phạt trọng số lớn càng mạnh, giống router hiện tại.


def prepare(rows):
    """Bước 1. Mỗi dòng là một câu, mỗi cột là một đặc trưng."""
    X = np.array([r["x"] for r in rows], dtype=float)
    names = np.array([r["action"] for r in rows])
    classes, y, counts = np.unique(names, return_inverse=True, return_counts=True)
    # Ví dụ all có chỉ số 0 nên hàng tương ứng trong ma trận đơn vị là [1, 0, 0].
    Y = np.eye(len(classes))[y]
    std = X.std(axis=0)
    Z = (X - X.mean(axis=0)) / np.where(std == 0, 1, std)
    # Mỗi lớp có tổng trọng số như nhau dù số mẫu từng lớp khác nhau.
    weights = len(X) / (len(classes) * counts[y])
    return X, Z, names, classes, Y, weights


def softmax(scores):
    """Bước 2. Mỗi hàng có tổng xác suất bằng 1. Trừ max để exp không tràn."""
    shifted = scores - scores.max(axis=1, keepdims=True)
    exp_scores = np.exp(shifted)
    return exp_scores / exp_scores.sum(axis=1, keepdims=True)


def cross_entropy(scores, Y):
    """Bước 3. Trả về -log P(lớp đúng) của từng câu, chưa lấy trung bình."""
    # Tính log(softmax) trực tiếp từ logits để tránh log(0) khi P quá nhỏ.
    shifted = scores - scores.max(axis=1, keepdims=True)
    log_probs = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
    return -(Y * log_probs).sum(axis=1)


def objective(Z, Y, weights, W, b):
    """Bước 4. Tính mục tiêu cần giảm và đạo hàm theo 18 trọng số, 3 bias."""
    scores = Z @ W.T + b  # (12, 6) @ (6, 3) -> (12, 3)
    P = softmax(scores)
    total = weights.sum()
    # Khớp regularization L2 của sklearn. Chỉ phạt W, không phạt b.
    loss = (weights @ cross_entropy(scores, Y) + (W * W).sum() / (2 * C)) / total
    # Mỗi hàng đóng góp vào gradient theo trọng số của câu đó.
    error = (P - Y) * weights[:, None] / total
    dW = error.T @ Z + W / (C * total)
    db = error.sum(axis=0)
    return loss, dW, db


def fit_numpy(Z, Y, weights, lr=0.3, tol=1e-9, max_steps=5000, watch=None):
    """Bước 5. Full-batch Gradient Descent dùng cả tập ở mỗi bước."""
    W = np.zeros((Y.shape[1], Z.shape[1]))
    b = np.zeros(Y.shape[1])
    for step in range(max_steps + 1):
        loss, dW, db = objective(Z, Y, weights, W, b)
        done = max(abs(dW).max(), abs(db).max()) < tol
        if watch is not None and (done or step in (0, 1, 2, 5, 10, 50, 100)):
            p = softmax(Z[[watch]] @ W.T + b)[0]
            print(f"{step:5} {loss:12.8f} {W[0,3]:12.7f} {dW[0,3]:12.7f}", p)
        if done:
            return W, b, step
        if step == max_steps:
            break
        W -= lr * dW
        b -= lr * db
    raise RuntimeError("Chưa hội tụ. Kiểm tra lr và max_steps.")


def main():
    """So sánh với cấu hình thật của TrustRAG, chỉ đọc các tệp đã có."""
    rows = json.loads(DATA.read_text(encoding="utf8"))
    X, Z, names, classes, Y, weights = prepare(rows)
    i = next(i for i, row in enumerate(rows) if row["query_id"] == "route_train_8")
    np.set_printoptions(precision=6, suppress=True)
    print("X", X.shape, "Y", Y.shape, "thứ tự lớp", classes)
    print("Câu 8 sau chuẩn hóa", Z[i], "nhãn", Y[i])
    print(" Bước   Mục tiêu    W_all_spread   Gradient     P(all, head, skip) câu 8")
    W, b, steps = fit_numpy(Z, Y, weights, watch=i)

    # Bước 6. Chỉ tới đây mới cần sklearn để làm đối chứng độc lập.
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    penalty = {"alpha": 1 / C} if "alpha" in LogisticRegression().get_params() else {"C": C}
    Z_ref = StandardScaler().fit_transform(X)
    clf = LogisticRegression(**penalty, solver="lbfgs", class_weight="balanced", max_iter=500).fit(Z_ref, names)
    np.testing.assert_array_equal(classes, clf.classes_)
    p = softmax(Z @ W.T + b)
    ref = clf.predict_proba(Z_ref)
    pred, expected = classes[p.argmax(axis=1)], clf.predict(Z_ref)
    for title, w, bias, probs, labels, n in [
        ("NumPy", W, b, p, pred, steps),
        ("sklearn", clf.coef_, clf.intercept_, ref, expected, clf.n_iter_[0]),
    ]:
        loss = objective(Z, Y, weights, w, bias)[0]
        print(f"{title}: {n} bước, mục tiêu {loss:.10f}, đúng {(labels == names).sum()}/{len(names)}")
        print("Câu 8", probs[i], "W[all, spread]", w[0, 3])
    print("Số dự đoán trùng nhau", (pred == expected).sum())
    print("Sai lệch lớn nhất W, bias, xác suất", abs(W-clf.coef_).max(),
          abs(b-clf.intercept_).max(), abs(p-ref).max())
    for row, actual, a, s in zip(rows, names, pred, expected):
        print(row["query_id"], "nhãn", actual, "NumPy", a, "sklearn", s)


if __name__ == "__main__":
    main()
