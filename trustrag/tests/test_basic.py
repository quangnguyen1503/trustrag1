from trustrag.cache import SemanticCache
from trustrag.chunking import chunk_text, clean_markdown, split_sentences
from trustrag.embedding import Embedder


def test_split_sentences():
    # Kiểm tra tách câu sau dấu câu và chỗ xuống dòng. assert làm test thất bại nếu giá trị khác dự kiến.
    assert split_sentences("A b. C d!\nE f") == ["A b.", "C d!", "E f"]


def test_chunk_respects_max_and_overlap():
    # Dùng 20 câu để tạo nhiều đoạn, rồi kiểm tra câu cuối đoạn trước xuất hiện đầu đoạn sau.
    text = " ".join(f"Câu số {i} có độ dài vừa phải." for i in range(20))
    chunks = chunk_text(text, max_chars=80, overlap_sents=1)
    assert len(chunks) > 1
    # câu cuối của chunk trước phải xuất hiện đầu chunk sau (overlap)
    last_sentence = split_sentences(chunks[0])[-1]
    assert chunks[1].startswith(last_sentence)


def test_clean_markdown():
    # Ký hiệu đầu dòng bị bỏ. Nội dung văn bản và dấu xuống dòng được giữ để tách đoạn tiếp.
    assert clean_markdown("# Tiêu đề\n- ý một\n* ý hai") == "Tiêu đề\ný một\ný hai"


def test_cache_hit_miss_and_namespace():
    # Kiểm tra ba trường hợp: câu đã lưu, câu khác chủ đề và cùng câu ở nhóm khác.
    emb = Embedder("tfidf").fit(["nghỉ phép năm bao nhiêu ngày", "mật khẩu tối thiểu bao nhiêu ký tự"])
    cache = SemanticCache(emb, threshold=0.8)
    cache.put("nghỉ phép năm bao nhiêu ngày", "12 ngày", namespace="a")
    # get() trả hai giá trị. Dấu _ ở đây nhận điểm vì test chỉ kiểm tra câu trả lời.
    ans, _ = cache.get("nghỉ phép năm bao nhiêu ngày", namespace="a")
    assert ans == "12 ngày"
    miss, _ = cache.get("mật khẩu tối thiểu bao nhiêu ký tự", namespace="a")
    assert miss is None
    other, _ = cache.get("nghỉ phép năm bao nhiêu ngày", namespace="b")  # namespace khác không được thấy
    assert other is None
