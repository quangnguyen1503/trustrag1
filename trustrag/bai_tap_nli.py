"""Bài 1. Bạn đóng vai bộ kiểm tra bằng chứng. Chạy riêng, không thay đổi RAG."""

import json
from pathlib import Path


# __file__ là đường dẫn của file Python này. parent là thư mục chứa nó.
DATA = Path(__file__).resolve().parent / "data"
LABELS = {"1": "Entailment (suy ra được)", "2": "Contradiction (mâu thuẫn)",
          "3": "Neutral (chưa đủ căn cứ)"}


def load_exercises():
    """Đọc câu hỏi và câu nguồn thật. Các kết luận bên dưới do người soạn bài đặt ra."""
    lines = (DATA / "eval/golden.jsonl").read_text(encoding="utf-8").splitlines()
    questions = {}
    for line in lines:
        if line.strip():
            row = json.loads(line)  # Biến một dòng JSON thành từ điển Python.
            questions[row["id"]] = row["question"]

    # Chọn đúng một câu nguồn để người học biết mình được phép dựa vào đâu.
    travel = (DATA / "docs/cong_tac_phi.md").read_text(encoding="utf-8").splitlines()
    purchase = (DATA / "docs/mua_sam.md").read_text(encoding="utf-8").splitlines()
    meal = next(line for line in travel if line.startswith("Mức khoán tiền ăn"))
    approval = next(line for line in purchase if line.startswith("Khoản mua sắm trên"))

    # Mỗi bộ gồm mã câu, bằng chứng, kết luận cần xét, nhãn chuẩn và lời giải.
    exercises = [
        ("q06", meal, "Mức khoán tiền ăn trong nước là 300.000 đồng/ngày.", "1",
         "Khớp cả phạm vi, khoản tiền và đơn vị thời gian."),
        ("u05", meal, "Mức khoán tiền ăn ở nước ngoài là 300.000 đồng/ngày.", "3",
         "Quy định trong nước vẫn có thể đúng dù mức ở nước ngoài cao hơn, thấp hơn hoặc bằng nó."),
        ("q06", meal, "Mức khoán tiền ăn trong nước là 500.000 đồng/ngày.", "2",
         "Cùng phạm vi và cùng loại định mức nhưng hai con số khác nhau."),
        ("u05", meal, "Mức khoán tiền ăn trong nước là 300.000 đồng/ngày.", "1",
         "Kết luận đúng theo nguồn. Nhưng hãy xem lại người dùng hỏi về nơi nào."),
        ("q25", approval, "Đơn mua thiết bị 120 triệu phải thông qua hội đồng mua sắm.", "1",
         "120 lớn hơn 100 nên thuộc phạm vi áp dụng của điều khoản."),
        ("u11", approval, "Đơn mua thiết bị 150 triệu bắt buộc phải tạm ứng.", "3",
         "Điều khoản xác định bên duyệt, chưa cho biết nghĩa vụ tạm ứng."),
    ]
    return questions, exercises


def choose(options):
    """Lặp lại nếu người học gõ nhầm phím. input trả về chuỗi nên dùng '1' thay vì 1."""
    while True:
        choice = input("Bạn chọn " + "/".join(options) + " > ").strip()
        if choice in options:
            return choice
        print("Hãy nhập một số trong danh sách.")


def main():
    """Chấm từng lượt bằng nhãn soạn sẵn. Chưa gọi mô hình AI."""
    questions, exercises = load_exercises()
    score = 0
    # enumerate đánh số từ 1. Các biến bên trái nhận lần lượt từng phần của bộ dữ liệu.
    for i, (qid, premise, hypothesis, expected, reason) in enumerate(exercises, start=1):
        print(f"\nLượt {i} ({qid}) • {questions[qid]}")
        print("P |", premise)
        print("H |", hypothesis)
        print("Chỉ xét P và H. 1 = suy ra được, 2 = mâu thuẫn, 3 = chưa đủ căn cứ")
        answer = choose(LABELS)
        if answer == expected:
            score += 1
            print("Đúng!")
        else:
            print("Thử đối chiếu lại. Nhãn chuẩn là", LABELS[expected])
        print(reason)

        if i == 4:
            print("Câu hỏi phụ. Có nên gửi nguyên H cho người hỏi u05? 1 = có, 2 = không")
            if choose(["1", "2"]) == "2":
                print("Đúng!")
            else:
                print("Hãy đọc lại phạm vi người dùng hỏi.")
            print("H nói về trong nước. Người dùng hỏi nước ngoài. Cần tìm thêm nguồn hoặc từ chối.")
    print(f"\nBạn đúng {score}/{len(exercises)} cặp NLI. Câu phụ chấm riêng.")


if __name__ == "__main__":
    # Chỉ mở bài tập khi chạy trực tiếp file này.
    main()
