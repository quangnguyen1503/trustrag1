// Buổi 18. Dùng DOM thuần để bạn có thể theo dõi từ nút Gửi tới HTTP.
const $ = selector => document.querySelector(selector)
const input = $('textarea'), messages = $('#messages')
const icons = {
  plus: 'M12 4v16M4 12h16', panel:'M3 4h18v16H3zM9 4v16',
  box:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M7 5l9 5',
  back:'M8 4L3 9l5 5M3 9h12a6 6 0 0 1 0 12h-5',
  swap:'M3 7h17l-4-4M21 17H4l4 4', arrow:'M6 18 18 6M6 6h12v12',
  send:'M12 20V4m-7 7 7-7 7 7', chat:'M3 4h18v13H9l-6 4z',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3'
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('width','19')
  svg.setAttribute('height','19')
  svg.setAttribute('aria-hidden','true')
  // Chỉ dùng đường nét SVG cố định từ bảng icons.
  svg.innerHTML = '<path fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round" d="'+icons[name]+'"/>'
  return svg
}
document.querySelectorAll('[data-icon]').forEach(el => el.prepend(icon(el.dataset.icon)))
document.querySelectorAll('.cards button').forEach(el => {
  const arrow = icon('arrow')
  arrow.classList.add('arrow')
  el.append(arrow)
  el.onclick = () => ask(el.dataset.question)
})

// Nội dung người dùng và nội dung API luôn đi qua textContent.
function add(parent, tag, text, css='') {
  const el = document.createElement(tag)
  el.className = css
  el.textContent = text
  parent.append(el)
  return el
}
function bottom() { $('#scroll').scrollTop = $('#scroll').scrollHeight }
function reportError(error) { add(messages, 'div', error.message, 'error'); bottom() }
function describeError(data) {
  const detail = data.detail
  if (Array.isArray(detail)) return detail[0].msg
  return detail?.message || detail || data.message || 'Không nhận được phản hồi.'
}
async function api(path, data) {
  const res = await fetch('/api/'+path, data === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)
  })
  const result = await res.json()
  if (!res.ok) throw new Error(describeError(result))
  return result
}

// Trình duyệt giữ danh sách tên phiên. Lịch sử và nháp thật nằm trong SQLite.
const storageKey = 'trust-retail-v18'
const sessions = JSON.parse(localStorage.getItem(storageKey) || '[]')
let active, busy = false, pending = false
function lock(value) {
  busy = value
  input.disabled = busy || pending
  input.placeholder = pending ? 'Hãy xác nhận hoặc bỏ bản nháp ở trên.' : 'Nhập câu hỏi về đơn hàng của bạn…'
  $('#send').disabled = input.disabled || !input.value.trim()
  document.querySelectorAll('aside button,.cards button,.actions button').forEach(b => b.disabled = busy)
}
function renderNav() {
  $('#sessions').replaceChildren()
  for (const item of sessions) {
    const b = add($('#sessions'),'button','',item === active ? 'active' : '')
    b.append(icon('chat'))
    add(b,'span',item.title)
    b.title = item.title
    b.onclick = () => select(item)
  }
  localStorage.setItem(storageKey, JSON.stringify(sessions))
}
function toggle() { document.body.classList.toggle('fold') }
$('#toggle').onclick = $('#shade').onclick = toggle
$('#new').onclick = () => select(null)

function answer(out) {
  const el = add(messages,'div',out.answer,'bot')
  if (out.sources?.length) {
    const info = add(el,'details','')
    add(info,'summary','Nguồn · '+out.sources.map(s => s.path || s.id).join(', '))
    add(info,'p',out.policy || 'Nguồn được lưu cùng lịch sử hội thoại.')
  }
}
async function select(item) {
  if (busy) return
  if (matchMedia('(max-width:900px)').matches) document.body.classList.remove('fold')
  active = item || {id:'chat-'+crypto.randomUUID(), title:'Cuộc trò chuyện mới'}
  input.value = ''
  input.style.height = 'auto'
  messages.replaceChildren()
  pending = false
  $('#welcome').hidden = !!item
  renderNav()
  lock(true)
  try {
    if (!item) return
    const path = 'sessions/'+item.id
    const history = await api(path+'/history')
    for (const row of history) {
      const label = row.question.startsWith('/confirm ') ? 'Xác nhận yêu cầu' :
                    row.question === '/reset' ? 'Bỏ bản nháp' : row.question
      add(messages,'div',label,'user')
      answer(row)
    }
    const status = await api(path+'/status')
    if (status.preview) showDraft(status.preview)
    $('#welcome').hidden = messages.childElementCount > 0
  } catch (e) { reportError(e) }
  finally { lock(false); bottom() }
}

// Tách khối SSE theo dòng trống. Một lần đọc mạng có thể chứa nửa sự kiện hoặc nhiều sự kiện.
async function stream(question, receive) {
  const response = await fetch('/api/chat/stream', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({session_id:active.id,question})
  })
  if (!response.ok) throw new Error(describeError(await response.json()))
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = '', finished = false
  while (true) {
    const {done,value} = await reader.read()
    if (done) break
    buffer += value
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()
    for (const block of blocks) {
      if (block.startsWith(':')) continue
      const [event,data] = block.split('\n')
      const name = event.slice(7)
      const payload = JSON.parse(data.slice(6))
      if (name === 'error') throw new Error(payload.message)
      if (name === 'result') finished = true
      receive(name,payload)
    }
  }
  if (!finished) throw new Error('Kết nối bị ngắt. Mở lại cuộc trò chuyện để xem trạng thái.')
}

const toolNames = {get_order:'Tra cứu đơn hàng',search_policy:'Tìm chính sách',
  quote_return:'Tính tiền hoàn',quote_exchange:'Tính chênh lệch'}
async function ask(question) {
  if (busy || pending || !question) return
  $('#welcome').hidden = true
  if (!sessions.includes(active)) {
    active.title = question.slice(0,64)
    sessions.unshift(active)
    renderNav()
  }
  input.value = ''
  input.style.height = 'auto'
  lock(true)
  add(messages,'div',question,'user')
  const log = add(messages,'details','')
  const title = add(log,'summary','Tiến trình xử lý')
  log.open = true
  const progress = add(messages,'div','Đang kết nối…','progress')
  bottom()
  try {
    await stream(question, (name, data) => {
      if (name === 'start') progress.textContent = 'Đã nhận câu hỏi…'
      if (name === 'step') {
        if (data.node === 'prepare') progress.textContent = 'Qwen đang chọn bước tiếp theo…'
        if (data.node === 'decide') progress.textContent = (toolNames[data.action] || 'Tổng hợp kết quả')+'…'
        if (data.node === 'tool') {
          add(log,'p',(data.ok ? '✓ ' : '• ')+toolNames[data.action]+(data.ok ? '' : ' · không thực hiện được'))
          progress.textContent = 'Qwen đang đọc kết quả…'
        }
        if (data.node === 'save_turn') progress.textContent = 'Đã lưu lượt hỏi.'
      }
      if (name === 'result') {
        log.open = false
        title.textContent = 'Đã gọi '+(log.childElementCount-1)+' công cụ'
        if (log.childElementCount === 1) log.remove()
        answer(data)
        if (data.preview) showDraft(data.preview)
      }
      bottom()
    })
  } catch (e) { log.open = false; reportError(e) }
  finally { progress.remove(); lock(false); bottom() }
}

// Chỉ thao tác bấm nút mới gửi approved=true. Không tự gửi lại khi mất mạng.
function showDraft(draft) {
  pending = true
  const panel = add(messages,'div','','draft')
  const change = draft.action === 'exchange'
  add(panel,'h3',(change ? 'Đổi hàng' : 'Trả hàng')+' · '+draft.order_id)
  for (const line of draft.items) {
    add(panel,'p',line.quantity+' × '+line.label+' ('+line.item_id+')'+
        (line.replacement ? ' → '+line.replacement.label+' ('+line.replacement.item_id+')' : ''))
  }
  add(panel,'p','Phương thức · '+draft.payment_method.id)
  add(panel,'strong',(draft.charge_cents ? 'Trả thêm ' : 'Hoàn dự kiến ')+
      ((draft.charge_cents || draft.refund_cents)/100).toFixed(2)+' '+draft.currency)
  const actions = add(panel,'div','','actions')
  async function decide(approved) {
    if (busy) return
    lock(true)
    try {
      const out = approved ? await api('returns/confirm',{session_id:active.id,request_id:draft.request_id,approved:true})
                           : await api('sessions/'+active.id+'/reset',{})
      panel.remove()
      pending = false
      add(messages,'div',approved ? 'Xác nhận yêu cầu' : 'Bỏ bản nháp','user')
      answer(out)
    } catch (e) {
      // Sau lỗi, chỉ hiển thị lại nháp nếu checkpoint còn chờ.
      panel.remove()
      try {
        const state = await api('sessions/'+active.id+'/status')
        pending = !!state.preview
        if (pending) showDraft(state.preview)
      } catch { pending = true }
      reportError(e)
    } finally { lock(false); bottom() }
  }
  add(actions,'button',change ? 'Xác nhận đổi hàng' : 'Xác nhận trả hàng').onclick = () => decide(true)
  add(actions,'button','Bỏ bản nháp').onclick = () => decide(false)
}
$('form').onsubmit = e => { e.preventDefault(); ask(input.value.trim()) }
input.oninput = () => { input.style.height = 'auto'; input.style.height = input.scrollHeight+'px'; lock(busy) }
input.onkeydown = e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault()
    ask(input.value.trim())
  }
}
select(sessions[0])
fetch('/health').then(r => r.json()).then(() => {
  $('#health').textContent = 'Đang hoạt động'
  $('#health').className = 'ok'
}).catch(() => $('#health').textContent = 'Mất kết nối')
