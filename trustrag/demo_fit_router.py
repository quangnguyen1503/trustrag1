"""Chạy từ thư mục chứa .venv. Chỉ đọc dữ liệu, không ghi đè router."""
import json
import warnings
from pathlib import Path

import numpy as np
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.utils.class_weight import compute_sample_weight

from trustrag.visual.learned import FEATURES, MODEL


def main():
    """Theo dõi một hệ số trong quá trình học trên cả 12 câu."""
    rows = json.loads(Path("store/visual-reports/route-labels.json").read_text("utf8"))
    i = next(i for i, row in enumerate(rows) if row["query_id"] == "route_train_8")
    j = FEATURES.index("spread")
    y = np.array([row["action"] for row in rows])
    z = StandardScaler().fit_transform([row["x"] for row in rows])
    weights = compute_sample_weight("balanced", y)
    # Ban đầu mọi logit bằng 0, nên xác suất mỗi lớp là 1/3.
    # Đây là đạo hàm theo đúng một hệ số, cột spread của lớp all.
    contributions = weights * (1 / 3 - (y == "all")) * z[:, j]
    print("Câu 8, nhãn", y[i], "và đặc trưng chuẩn hóa", z[i])
    print("Đóng góp câu 8", contributions[i])
    print("Đóng góp các câu khác", contributions.sum() - contributions[i])
    print("Gradient trung bình", contributions.sum() / weights.sum())
    penalty = {"alpha": 1 / 0.3} if "alpha" in LogisticRegression().get_params() else {"C": 0.3}
    print("Vòng   w_spread_all   P(all)   P(head)   P(skip)   Lỗi câu 8   Mục tiêu chung")
    # Mỗi lần đều học từ đầu, chỉ thay giới hạn vòng lặp để xem các mốc.
    for limit in range(1, 501):
        clf = LogisticRegression(**penalty, class_weight="balanced", max_iter=limit)
        with warnings.catch_warnings():
            # Cố ý dừng sớm ở các vòng đầu để quan sát.
            warnings.simplefilter("ignore", ConvergenceWarning)
            clf.fit(z, y)
        if clf.n_iter_[0] < limit:
            break
        p = clf.predict_proba(z)
        targets = np.searchsorted(clf.classes_, y)
        loss = -np.log(p[np.arange(len(y)), targets])
        # Trung bình có trọng số cộng mức phạt L2, không phạt bias.
        objective = np.average(loss, weights=weights) + (clf.coef_**2).sum() / (2 * 0.3 * weights.sum())
        print(f"{limit:4} {clf.coef_[0,j]:13.5f}", *(f"{v:9.4f}" for v in p[i]),
              f"{loss[i]:10.4f} {objective:12.4f}")
    saved = json.loads(MODEL.read_text("utf8"))
    print("Thuật toán", getattr(clf, "solver_", clf.solver))
    print("Khớp model đã lưu", np.allclose(saved["coef"], clf.coef_) and
          np.allclose(saved["intercept"], clf.intercept_))


if __name__ == "__main__":
    main()
