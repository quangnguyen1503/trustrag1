const $ = selector => document.querySelector(selector)
const files = $('#files'), upload = $('#upload'), uploadStatus = $('#upload-status')
const drop = $('#drop'), uploaded = $('#uploaded'), results = $('#results')
$('#threshold').addEventListener('input', () => { $('#threshold-value').textContent = Number($('#threshold').value).toFixed(2) })
$('#rerank-weight').addEventListener('input', () => { $('#rerank-weight-value').textContent = Number($('#rerank-weight').value).toFixed(2) })
function syncRerank() {
  const active = $('#rerank').checked
  const useVlm = $('#vlm').checked
  if (active || useVlm) $('#granularity').value = 'image'
  $('#granularity').disabled = active || useVlm
  $('#vlm-min').disabled = !useVlm
  $('#adaptive').disabled = !useVlm
  if (!useVlm) $('#adaptive').checked = false
  $('#vlm-pixels').disabled = !useVlm
  $('#vlm-weight').disabled = !useVlm
  const limit = $('#vlm-limit')
  limit.disabled = !useVlm
  const k = Number($('#top-k').value)
  for (const option of limit.options) option.disabled = Number(option.value) < k
  if (Number(limit.value) < k) limit.value = String(k)
  $('#rerank-weight').disabled = !active
  $('#verify-shirt').disabled = !active
  if (!active) $('#verify-shirt').checked = false
}
$('#rerank').addEventListener('change', syncRerank)
$('#vlm').addEventListener('change', syncRerank)
$('#top-k').addEventListener('change', syncRerank)
// Khóa phạm vi thử nghiệm bằng cấu hình dùng khi học. Bỏ chọn để so với margin.
$('#learned-router').addEventListener('change', () => {
  if (!$('#learned-router').checked) return
  for (const key of ['vlm','adaptive','rerank','verify-shirt']) $('#' + key).checked = true
  for (const [key, value] of Object.entries({
    'top-k':5, threshold:0.22, 'rerank-weight':0.75, 'vlm-limit':10, 'vlm-pixels':131072, 'vlm-weight':1
  })) $('#' + key).value = String(value)
  $('#threshold-value').textContent = '0.22'
  $('#rerank-weight-value').textContent = '0.75'
  syncRerank()
})
for (const key of ['vlm','adaptive','rerank','verify-shirt','top-k','threshold','rerank-weight','vlm-limit','vlm-pixels','vlm-weight']) {
  $('#' + key).addEventListener('change', () => { $('#learned-router').checked = false })
}

// Điểm chênh lệch dùng để quyết định ngân sách, không phải xác suất đúng.
function showRouting(data, k) {
  const decision = data.routing
  if (!decision) return
  const explanation = {
    learned_skip: 'Router học giữ nguyên thứ tự CLIP',
    learned_head: 'Router học chọn chấm Top-5',
    learned_all: 'Router học chọn chấm toàn bộ ứng viên',
    empty: 'Không còn ứng viên sau truy xuất và lọc',
    single: 'Chỉ có một ảnh, không cần xếp lại',
    required_filter: 'Cần kiểm tra ngưỡng VLM trên từng ứng viên',
    zero_weight: 'Trọng số Qwen bằng 0 và không đặt ngưỡng VLM',
    close_cutoff: 'Có ảnh ngoài Top-K sát điểm, mở rộng danh sách',
    close_lead: 'Hai ảnh đầu sát điểm, chỉ xếp lại nhóm đầu',
    separated: 'Các hạng cần kiểm tra đã tách biệt, giữ thứ tự CLIP'
  }
  const parts = [
    explanation[decision.reason],
    `Qwen chấm ${data.vlm_scored}/${decision.available} ảnh`
  ]
  if (decision.lead_gap != null) parts.push(`Chênh hạng 1–2 ${decision.lead_gap.toFixed(5)}`)
  if (k > 1 && decision.cutoff_gap != null) parts.push(`Chênh hạng ${k}–${k + 1} ${decision.cutoff_gap.toFixed(5)}`)
  $('#routing').textContent = parts.join(' · ')
  $('#routing').hidden = false
}
syncRerank()

files.addEventListener('change', () => {
  upload.disabled = files.files.length === 0
  uploadStatus.textContent = files.files.length ? `${files.files.length} ảnh đã chọn` : 'Chưa chọn ảnh'
})
for (const eventName of ['dragenter', 'dragover']) drop.addEventListener(eventName, event => {
  event.preventDefault(); drop.classList.add('drag')
})
for (const eventName of ['dragleave', 'drop']) drop.addEventListener(eventName, event => {
  event.preventDefault(); drop.classList.remove('drag')
})
drop.addEventListener('drop', event => {
  files.files = event.dataTransfer.files
  files.dispatchEvent(new Event('change'))
})

upload.addEventListener('click', async () => {
  const selected = [...files.files]
  if (!selected.length) return
  upload.disabled = true
  for (let i = 0; i < selected.length; i++) {
    const file = selected[i]
    if (file.size > 12 * 1024 * 1024) { uploadStatus.textContent = `${file.name}: vượt giới hạn 12 MB`; continue }
    uploadStatus.textContent = `Đang encode và index ${i + 1}/${selected.length}: ${file.name}`
    const params = new URLSearchParams({camera_id: $('#camera').value, tags: $('#tags').value})
    if ($('#captured').value) params.set('captured_at', new Date($('#captured').value).toISOString())
    try {
      const response = await fetch(`/visual/upload?${params}`, {method:'POST', headers:{'Content-Type':file.type || 'application/octet-stream'}, body:file})
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || 'Không tải được ảnh.')
      const item = document.createElement('span'); item.textContent = `${file.name} ✓ ${data.asset_id.slice(0,8)}`; uploaded.prepend(item)
    } catch (error) { uploadStatus.textContent = `${file.name}: ${error.message}` }
  }
  uploadStatus.textContent = `Đã xử lý ${selected.length} ảnh. Có thể tìm kiếm ngay.`; upload.disabled = false
})

$('#search-form').addEventListener('submit', async event => {
  event.preventDefault()
  const button = $('#search'), status = $('#search-status')
  button.disabled = true
  results.replaceChildren()
  $('#routing').hidden = true
  const started = performance.now()
  const updateStatus = () => {
    const seconds = Math.floor((performance.now() - started) / 1000)
    status.textContent = $('#vlm').checked ? `Đang tìm ảnh và xử lý xếp hạng… ${seconds} giây` : 'Đang tìm ảnh…'
  }
  updateStatus()
  const timer = setInterval(updateStatus, 1000)
  const filters = {media_types:['image']}, camera = $('#filter-camera').value.trim(), tag = $('#filter-tag').value.trim()
  if (camera) filters.camera_ids = [camera]
  if (tag) filters.tags = [tag]
  try {
    const request = {
      query: $('#query').value, top_k: Number($('#top-k').value), filters,
      score_threshold: Number($('#threshold').value), granularity: $('#granularity').value,
      rerank: $('#rerank').checked, rerank_weight: Number($('#rerank-weight').value),
      verify_shirt_color: $('#verify-shirt').checked,
      vlm_rerank: $('#vlm').checked, vlm_candidates: Number($('#vlm-limit').value),
      adaptive: $('#adaptive').checked,
      learned_router: $('#learned-router').checked,
      vlm_max_pixels: Number($('#vlm-pixels').value), vlm_weight: Number($('#vlm-weight').value),
      vlm_min_score: $('#vlm').checked && $('#vlm-min').value !== '' ? Number($('#vlm-min').value) : null
    }
    const response = await fetch('/visual/search', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(request)})
    const data = await response.json()
    if (!response.ok) throw new Error(Array.isArray(data.detail) ? data.detail[0].msg : data.detail || 'Tìm ảnh thất bại.')
    const rankingLabel = {
      vlm_fusion: `CLIP + ${data.vlm_weight * 100}% Qwen · ${data.vlm_scored} ảnh đã chấm trong ${((performance.now() - started)/1000).toFixed(1)} giây`,
      qwen3_vl: `Qwen đã chấm ${data.vlm_scored} ảnh trong ${((performance.now() - started)/1000).toFixed(1)} giây`,
      clip_crop_max: 'CLIP crop-max reranker', clip_crop_boost: 'CLIP weighted crop reranker', cosine: 'CLIP cosine'
    }[data.ranking_method]
    const colorLabel = data.shirt_color ? `Lọc áo ${data.shirt_color}`
      : request.verify_shirt_color ? 'Không nhận ra màu áo được hỗ trợ, đã bỏ qua lọc màu' : ''
    const fastTime = data.routing && !data.vlm_scored ? `${Math.round(performance.now() - started)} ms` : ''
    status.textContent = [`${data.results.length} kết quả`, rankingLabel, fastTime, colorLabel].filter(Boolean).join(' · ')
    showRouting(data, request.top_k)
    status.title = [data.model_id, data.vlm_model].filter(Boolean).join(' · ')
    if (!data.results.length) { const empty=document.createElement('div');empty.className='empty';empty.textContent='Chưa tìm thấy ảnh phù hợp. Hãy thử query khác hoặc bỏ bớt filter.';results.append(empty) }
    for (const hit of data.results) {
      const card=document.createElement('article');card.className='card'
      const img=document.createElement('img');img.src=hit.thumbnail_uri || hit.media_uri;img.alt=hit.asset_id;img.loading='lazy'
      const info=document.createElement('div');info.className='card-info'
      const title=document.createElement('b');title.textContent=hit.asset_id
      const score=document.createElement('span')
      const label = data.ranking_method === 'vlm_fusion' ? (data.vlm_weight ? 'Kết hợp ' : 'CLIP ') : 'VLM '
      score.textContent=(hit.vlm_score == null ? '' : label) + Number(hit.score).toFixed(3)
      const meta=document.createElement('small');meta.textContent=[hit.metadata.camera_id,...(hit.metadata.tags||[]),hit.captured_at].filter(Boolean).join(' · ')
      info.append(title,score,meta)
      if (hit.vlm_score != null) {
        const before = document.createElement('small')
        before.textContent = `Hạng ${hit.retrieval_rank} → ${results.childElementCount + 1} · Trước VLM ${hit.retrieval_score.toFixed(3)} · Qwen ${hit.vlm_score.toFixed(3)}`
        info.append(before)
      }
      if (hit.image_score != null) {
        const detail = document.createElement('small')
        const cropScore = hit.crop_score == null ? 'không có' : hit.crop_score.toFixed(3)
        detail.textContent = `Toàn ảnh ${hit.image_score.toFixed(3)} · Crop ${cropScore} · Trọng số ${data.rerank_weight}`
        info.append(detail)
      }
      if (hit.color_source) {
        const region = document.createElement('small')
        region.textContent = hit.color_source === 'torso' ? 'Đã kiểm tra màu vùng thân trên' : 'Thiếu khung người, chỉ kiểm tra màu toàn ảnh'
        info.append(region)
      }
      if (hit.metadata.attribution || hit.metadata.license) {
        const provenance=document.createElement('small')
        provenance.textContent=[hit.metadata.attribution,hit.metadata.license].filter(Boolean).join(' · ')
        info.append(provenance)
      }
      if (hit.metadata.source_url) {
        try {
          const sourceUrl = new URL(hit.metadata.source_url)
          if (sourceUrl.protocol === 'http:' || sourceUrl.protocol === 'https:') {
            const source=document.createElement('a');source.href=sourceUrl.href;source.target='_blank';source.rel='noopener noreferrer'
            source.textContent='Mở nguồn ảnh ↗';info.append(source)
          }
        } catch (_) { /* URL nguồn không hợp lệ thì chỉ bỏ link, vẫn hiển thị ảnh. */ }
      }
      if (hit.object_id && hit.bbox) {
        const crop=document.createElement('small')
        crop.textContent=`Person crop: ${hit.object_id} · bbox ${hit.bbox.map(value => Number(value).toFixed(2)).join(', ')}`
        info.append(crop)
      } else if (request.granularity === 'hybrid') {
        const source=document.createElement('small')
        source.textContent='Nguồn vector: toàn ảnh (giữ thứ hạng baseline)'
        info.append(source)
      }
      card.append(img,info);results.append(card)
    }
  } catch(error) { status.textContent=error.message } finally { clearInterval(timer); button.disabled=false }
})
