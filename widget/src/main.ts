// Minimal co-pilot floating widget stub.
// POSTs to /v1/chat and renders the returned status/answer.

const CHAT_URL = '/v1/chat'

function createWidget(): void {
  const button = document.createElement('button')
  button.textContent = 'Ask co-pilot'
  button.style.cssText = [
    'position:fixed', 'bottom:24px', 'right:24px', 'z-index:9999',
    'padding:12px 20px', 'background:#4f46e5', 'color:#fff',
    'border:none', 'border-radius:24px', 'cursor:pointer', 'font-size:14px',
    'box-shadow:0 4px 12px rgba(79,70,229,.4)',
  ].join(';')
  document.body.appendChild(button)

  const panel = document.createElement('div')
  panel.style.cssText = [
    'display:none', 'position:fixed', 'bottom:76px', 'right:24px',
    'width:320px', 'background:#fff', 'border:1px solid #e5e7eb',
    'border-radius:12px', 'padding:16px', 'z-index:9999',
    'box-shadow:0 4px 16px rgba(0,0,0,.1)', 'font-family:sans-serif',
  ].join(';')
  panel.innerHTML = [
    '<div id="cp-output" style="min-height:60px;margin-bottom:10px;font-size:13px;color:#374151;"></div>',
    '<input id="cp-input" placeholder="Ask something…"',
    ' style="width:100%;box-sizing:border-box;padding:8px 10px;',
    'border:1px solid #d1d5db;border-radius:6px;font-size:13px;"/>',
  ].join('')
  document.body.appendChild(panel)

  button.addEventListener('click', () => {
    panel.style.display = panel.style.display === 'none' ? 'block' : 'none'
  })

  const input = panel.querySelector('#cp-input') as HTMLInputElement
  const output = panel.querySelector('#cp-output') as HTMLDivElement

  input.addEventListener('keydown', async (e: KeyboardEvent) => {
    if (e.key !== 'Enter' || !input.value.trim()) return
    const message = input.value.trim()
    input.value = ''
    output.textContent = 'Thinking…'

    try {
      const res = await fetch(CHAT_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, host_context: {} }),
      })
      const data = await res.json()
      if (data.answer) {
        output.textContent = data.answer
      } else if (data.question) {
        output.textContent = data.question
      } else {
        output.textContent = `[${data.status}]`
      }
    } catch {
      output.textContent = 'Error: could not reach co-pilot'
    }
  })
}

createWidget()
