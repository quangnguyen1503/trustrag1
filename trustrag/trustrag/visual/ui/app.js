const $ = selector => document.querySelector(selector)
const files = $('#files'), upload = $('#upload'), uploadStatus = $('#upload-status')
const drop = $('#drop'), uploaded = $('#uploaded'), results = $('#results')
$('#threshold').addEventListener('input', () => { $('#threshold-value').textContent = Number($('#threshold').value).toFixed(2) })
$('#rerank-weight').addEventListener('input', () => { $('#rerank-weight-value').textContent = Number($('#rerank-weight').value).toFixed(2) })
$('#rerank').addEventListener('change', () => {
  // Reranker dùng ảnh toàn khung làm candidate source; tự chọn baseline để tránh nhầm.
  if ($('#rerank').checked) $('#granularity').value = 'image'
})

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
  button.disabled = true; status.textContent = $('#rerank').checked ? 'Đang tìm ứng viên rồi chấm lại bằng crop người…' : 'Đang mã hóa query và tìm trong Qdrant…'; results.replaceChildren()
  const filters = {media_types:['image']}, camera = $('#filter-camera').value.trim(), tag = $('#filter-tag').value.trim()
  if (camera) filters.camera_ids = [camera]
  if (tag) filters.tags = [tag]
  try {
    const response = await fetch('/visual/search', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({query:$('#query').value,top_k:Number($('#top-k').value),score_threshold:Number($('#threshold').value),granularity:$('#granularity').value,rerank:$('#rerank').checked,rerank_weight:Number($('#rerank-weight').value),filters})})
    const data = await response.json()
    if (!response.ok) throw new Error(data.detail || 'Search thất bại.')
    const rankingLabel = data.ranking_method === 'clip_crop_max' ? 'CLIP crop-max reranker' : data.ranking_method === 'clip_crop_boost' ? 'CLIP weighted crop reranker' : 'CLIP cosine baseline'
    status.textContent = `${data.results.length} kết quả · ${rankingLabel} · ${data.model_id}`
    if (!data.results.length) { const empty=document.createElement('div');empty.className='empty';empty.textContent='Chưa tìm thấy ảnh phù hợp. Hãy thử query khác hoặc bỏ bớt filter.';results.append(empty) }
    for (const hit of data.results) {
      const card=document.createElement('article');card.className='card'
      const img=document.createElement('img');img.src=hit.thumbnail_uri || hit.media_uri;img.alt=hit.asset_id;img.loading='lazy'
      const info=document.createElement('div');info.className='card-info'
      const title=document.createElement('b');title.textContent=hit.asset_id
      const score=document.createElement('span');score.textContent=Number(hit.score).toFixed(3)
      const meta=document.createElement('small');meta.textContent=[hit.metadata.camera_id,...(hit.metadata.tags||[]),hit.captured_at].filter(Boolean).join(' · ')
      info.append(title,score,meta)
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
      } else if ($('#granularity').value === 'hybrid') {
        const source=document.createElement('small')
        source.textContent='Nguồn vector: toàn ảnh (giữ thứ hạng baseline)'
        info.append(source)
      }
      card.append(img,info);results.append(card)
    }
  } catch(error) { status.textContent=error.message } finally { button.disabled=false }
})
