"""Tạo trang local để gán Ground Truth cho Visual Retrieval.

Trang HTML được sinh từ corpus manifest và danh sách query. Người gán nhãn
duyệt từng ảnh cho từng query; trang xuất JSONL theo đúng schema evaluator.
"""
import argparse
import json
import os
from pathlib import Path


PAGE_TEMPLATE = r'''<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
  <title>TrustRAG · Gán Ground Truth</title>
  <style>
    :root{font-family:system-ui,Segoe UI,sans-serif;color:#18212b;background:#f4f7f5}
    body{margin:0}header{position:sticky;top:0;background:#fff;border-bottom:1px solid #dce4df;padding:14px 22px;z-index:2}
    h1{font-size:20px;margin:0 0 8px}p{margin:6px 0}.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
    select,button,input{font:inherit;padding:8px;border:1px solid #b8c8bf;border-radius:6px;background:#fff}
    button{cursor:pointer;background:#126b4d;color:white;border:0}button.secondary{background:#e7eee9;color:#174d39}
    #query-text{font-weight:650;margin:12px 0 4px}.hint{font-size:13px;color:#47564e}.progress{font-weight:600;margin-left:auto}
    main{padding:16px 22px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
    article{background:#fff;border:1px solid #dce4df;border-radius:8px;overflow:hidden}.preview{height:225px;background:#edf1ee;display:grid;place-items:center}
    img{max-width:100%;max-height:225px;object-fit:contain}.body{padding:10px}.asset{font-family:ui-monospace,monospace;font-size:13px;font-weight:700}
    .meta{font-size:12px;color:#53645b;overflow-wrap:anywhere;margin:5px 0 8px}.label{width:100%;box-sizing:border-box}.note{width:100%;box-sizing:border-box;margin-top:6px}
    .relevant{border-color:#20a56c;box-shadow:0 0 0 2px #20a56c inset}.unknown{border-color:#e4a72d;box-shadow:0 0 0 2px #e4a72d inset}
    .non_relevant{opacity:.82}.empty{padding:16px;color:#665}
  </style>
</head>
<body>
<header>
  <h1>Gán Ground Truth Visual Retrieval</h1>
  <div class="hint">Mỗi query cần đánh dấu đủ 100 ảnh. Relevant = có ít nhất một người khớp toàn bộ thuộc tính trên cùng người. Unknown = thiếu bằng chứng. Không xem thứ hạng model khi gán nhãn.</div>
  <div class="toolbar" style="margin-top:10px">
    <label>Query <select id="query-select"></select></label>
    <button id="save-draft" class="secondary">Tải bản nháp</button>
    <label class="secondary">Nạp bản nháp <input id="load-draft" type="file" accept="application/json"></label>
    <button id="export-jsonl">Xuất JSONL</button>
    <span class="progress" id="progress"></span>
  </div>
  <p id="query-text"></p><div class="hint" id="query-group"></div><div class="hint" id="status"></div>
</header>
<main><div class="grid" id="cards"></div></main>
<script id="annotation-data" type="application/json">__DATA__</script>
<script>
const DATA = JSON.parse(document.querySelector('#annotation-data').textContent)
const SELECT = document.querySelector('#query-select')
const CARDS = document.querySelector('#cards')
const STATUS = document.querySelector('#status')
const PROGRESS = document.querySelector('#progress')
const state = DATA.initial || {}
const storageKey = 'trustrag-visual-gt-v1:' + DATA.corpus_sha256
try { Object.assign(state, JSON.parse(localStorage.getItem(storageKey) || '{}')) } catch (_) {}

for (const query of DATA.queries) {
  const option = document.createElement('option')
  option.value = query.query_id
  option.textContent = query.query_id + ' · ' + query.query
  SELECT.append(option)
}

function bucket(queryId) { return state[queryId] ||= {} }
function saveLocal() {
  try { localStorage.setItem(storageKey, JSON.stringify(state)); STATUS.textContent = 'Đã lưu tiến độ trong trình duyệt.' }
  catch (_) { STATUS.textContent = 'Trình duyệt không cho lưu tự động; hãy bấm Tải bản nháp để backup.' }
}
function render() {
  const query = DATA.queries.find(item => item.query_id === SELECT.value)
  const labels = bucket(query.query_id)
  document.querySelector('#query-text').textContent = query.query
  document.querySelector('#query-group').textContent = 'Nhóm query: ' + (query.query_group || 'chưa phân nhóm')
  CARDS.replaceChildren()
  for (const asset of DATA.assets) {
    const current = labels[asset.asset_id] || {}
    const card = document.createElement('article')
    if (current.judgement) card.classList.add(current.judgement)
    const preview = document.createElement('div'); preview.className = 'preview'
    const image = document.createElement('img'); image.src = asset.image_src; image.loading = 'lazy'; image.alt = asset.asset_id
    preview.append(image)
    const body = document.createElement('div'); body.className = 'body'
    const id = document.createElement('div'); id.className = 'asset'; id.textContent = asset.asset_id
    const meta = document.createElement('div'); meta.className = 'meta'
    meta.textContent = [asset.title, asset.candidate_signals, 'bbox người gợi ý: ' + asset.suggested_person_box_count].filter(Boolean).join(' · ')
    const label = document.createElement('select'); label.className = 'label'
    label.innerHTML = '<option value="">Chưa gán nhãn</option><option value="relevant">Relevant — có người khớp query</option><option value="non_relevant">Non-relevant — không khớp</option><option value="unknown">Unknown — thiếu bằng chứng</option>'
    label.value = current.judgement || ''
    label.addEventListener('change', () => {
      labels[asset.asset_id] ||= {}
      labels[asset.asset_id].judgement = label.value
      card.classList.remove('relevant','non_relevant','unknown')
      if (label.value) card.classList.add(label.value)
      updateProgress(); saveLocal()
    })
    const note = document.createElement('input'); note.className = 'note'; note.placeholder = 'Ghi chú (tùy chọn)'; note.value = current.note || ''
    note.addEventListener('change', () => { labels[asset.asset_id] ||= {}; labels[asset.asset_id].note = note.value; saveLocal() })
    body.append(id, meta, label, note); card.append(preview, body); CARDS.append(card)
  }
  updateProgress()
}
function updateProgress() {
  const labels = bucket(SELECT.value)
  const completed = DATA.assets.filter(asset => labels[asset.asset_id]?.judgement).length
  PROGRESS.textContent = `${completed}/${DATA.assets.length} ảnh đã gán`
}
SELECT.addEventListener('change', render)
document.querySelector('#save-draft').addEventListener('click', () => {
  const blob = new Blob([JSON.stringify(state, null, 2)], {type:'application/json'})
  const link = document.createElement('a'); link.href = URL.createObjectURL(blob); link.download = 'visual-gt-draft.json'; link.click(); URL.revokeObjectURL(link.href)
})
document.querySelector('#load-draft').addEventListener('change', async event => {
  const file = event.target.files[0]; if (!file) return
  try { Object.assign(state, JSON.parse(await file.text())); saveLocal(); render() }
  catch (_) { STATUS.textContent = 'File nháp JSON không hợp lệ.' }
})
document.querySelector('#export-jsonl').addEventListener('click', () => {
  try {
    const rows = DATA.queries.map(query => {
      const labels = bucket(query.query_id)
      const missing = DATA.assets.filter(asset => !labels[asset.asset_id]?.judgement)
      if (missing.length) throw new Error(`${query.query_id}: còn ${missing.length} ảnh chưa gán.`)
      const relevant = DATA.assets.filter(asset => labels[asset.asset_id].judgement === 'relevant').map(asset => asset.asset_id)
      const unknown = DATA.assets.filter(asset => labels[asset.asset_id].judgement === 'unknown').map(asset => asset.asset_id)
      if (!relevant.length && unknown.length) throw new Error(`${query.query_id}: không có relevant nhưng còn unknown; cần xem lại trước khi gọi là no-relevant.`)
      if (!relevant.length && !unknown.length && query.no_relevant_candidate !== true) throw new Error(`${query.query_id}: không có ảnh relevant. Chỉ dùng no-relevant nếu query được tạo để kiểm tra trường hợp này.`)
      return {
        query_id: query.query_id,
        split: relevant.length ? 'dev' : 'dev_no_relevant',
        query: query.query,
        query_group: query.query_group || undefined,
        judged_asset_ids: DATA.assets.map(asset => asset.asset_id),
        relevant_asset_ids: relevant,
        unknown_asset_ids: unknown,
      }
    })
    const positives = rows.filter(row => row.split === 'dev').length
    const negatives = rows.filter(row => row.split === 'dev_no_relevant').length
    if (!DATA.initial && (positives < 3 || negatives < 2)) throw new Error(`Development set cần ít nhất 3 query có relevant và 2 no-relevant; hiện có ${positives} và ${negatives}.`)
    const content = rows.map(row => JSON.stringify(row)).join('\n') + '\n'
    const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([content], {type:'application/x-ndjson'})); link.download = DATA.initial ? 'route-train-reviewed.jsonl' : 'queries-dev.jsonl'; link.click(); URL.revokeObjectURL(link.href)
    STATUS.textContent = `Đã xuất ${rows.length} queries: ${positives} có relevant, ${negatives} no-relevant.`
  } catch (error) { STATUS.textContent = error.message }
})
render()
</script>
</body></html>'''


def build_annotation_page(manifest_path, queries_path, output_path):
    """Đọc manifest/query config và sinh trang gán nhãn độc lập."""
    manifest_path = Path(manifest_path).resolve()
    output_path = Path(output_path).resolve()
    assets = []
    asset_ids = set()
    for line_number, line in enumerate(manifest_path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        asset_id = str(row.get("asset_id", ""))
        if not asset_id or asset_id in asset_ids:
            raise ValueError(f"Manifest dòng {line_number}: asset_id thiếu hoặc trùng.")
        asset_ids.add(asset_id)
        image_path = Path(row["path"])
        if not image_path.is_absolute():
            image_path = manifest_path.parent / image_path
        if not image_path.is_file():
            raise ValueError(f"Manifest dòng {line_number}: không thấy ảnh {image_path}")
        assets.append({
            "asset_id": asset_id,
            "image_src": Path(os.path.relpath(image_path, output_path.parent)).as_posix(),
            "title": row.get("title", ""),
            "candidate_signals": ", ".join(row.get("tags", [])) if isinstance(row.get("tags", []), list) else str(row.get("tags", "")),
            "suggested_person_box_count": row.get("suggested_person_box_count", "chưa có"),
        })

    draft = Path(queries_path).suffix == ".jsonl"
    if draft:
        from .visual_eval import load_queries
        queries = load_queries(queries_path, asset_ids)
    else:
        queries = json.loads(Path(queries_path).read_text(encoding="utf-8-sig"))
    if not isinstance(queries, list) or not queries:
        raise ValueError("Queries config phải là JSON list có ít nhất một prompt.")
    seen_queries = set()
    for item in queries:
        if not item.get("query_id") or not item.get("query"):
            raise ValueError("Mỗi query cần query_id và query.")
        if item["query_id"] in seen_queries:
            raise ValueError(f"query_id bị trùng: {item['query_id']}")
        seen_queries.add(item["query_id"])

    corpus_hash = __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest()
    data = {"assets": assets, "queries": queries, "corpus_sha256": corpus_hash}
    if draft:
        # Tách dữ liệu duyệt router khỏi tiến độ gán nhãn Dev trong trình duyệt.
        data["corpus_sha256"] += ":" + __import__("hashlib").sha256(Path(queries_path).read_bytes()).hexdigest()
        data["initial"] = {
            q["query_id"]: {
                key: {"judgement": "relevant" if key in q["relevant_asset_ids"]
                      else "unknown" if key in q.get("unknown_asset_ids", []) else "non_relevant"}
                for key in asset_ids
            } for q in queries
        }
        data["queries"] = [dict(q, query_group="Nhãn nháp AI · cần duyệt trước khi dùng chính thức") for q in queries]
    serialized = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(PAGE_TEMPLATE.replace("__DATA__", serialized), encoding="utf-8")
    return len(assets), len(queries)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="trustrag-visual-ground-truth")
    parser.add_argument("--manifest", required=True, help="Corpus JSONL chứa asset_id và path ảnh")
    parser.add_argument("--queries", required=True, help="JSON list các query development")
    parser.add_argument("--output", default="data/visual/eval/annotate-dev.html")
    args = parser.parse_args(argv)
    asset_count, query_count = build_annotation_page(args.manifest, args.queries, args.output)
    print(f"Đã tạo trang gán nhãn cho {query_count} queries × {asset_count} ảnh: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
