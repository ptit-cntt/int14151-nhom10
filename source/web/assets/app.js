// DocQA web client: gọi API cùng origin (/api) - trên Cloudflare Pages được proxy
// bởi Pages Function, khi chạy local được FastAPI phục vụ trực tiếp.
(() => {
  const API_BASE = '/api';
  const SUGGESTED_QUESTIONS = [
    'Mỗi học phần có khối lượng bao nhiêu tín chỉ?',
    'Sinh viên bị cảnh báo kết quả học tập trong trường hợp nào?',
    'Điều kiện để được xét công nhận tốt nghiệp là gì?',
    'Chuẩn đầu ra tiếng Anh đối với sinh viên đại trà là bao nhiêu?',
    'Thời gian tối đa hoàn thành chương trình đào tạo là bao lâu?',
  ];
  const ADMIN_TOKEN_KEY = 'docqa.adminToken';

  const elements = {
    messages: document.getElementById('messages'),
    welcome: document.getElementById('welcome'),
    composer: document.getElementById('composer'),
    question: document.getElementById('question'),
    sendButton: document.getElementById('send-btn'),
    suggestions: document.getElementById('suggestions'),
    docList: document.getElementById('doc-list'),
    docCount: document.getElementById('doc-count'),
    statusDot: document.getElementById('status-dot'),
    systemInfo: document.getElementById('system-info'),
    uploadForm: document.getElementById('upload-form'),
    uploadFile: document.getElementById('upload-file'),
    uploadStatus: document.getElementById('upload-status'),
    adminToken: document.getElementById('admin-token'),
    sidebar: document.getElementById('sidebar'),
    menuButton: document.getElementById('menu-btn'),
    template: document.getElementById('message-template'),
  };

  function readStorage(key) {
    try { return sessionStorage.getItem(key) || ''; } catch { return ''; }
  }
  function writeStorage(key, value) {
    try { sessionStorage.setItem(key, value); } catch { /* storage bị chặn: bỏ qua */ }
  }

  function createMessage(role) {
    const node = elements.template.content.firstElementChild.cloneNode(true);
    node.classList.add(role);
    node.querySelector('.msg-role').textContent = role === 'user' ? 'Bạn' : 'Trợ lý DocQA';
    elements.welcome?.remove();
    elements.messages.appendChild(node);
    return node;
  }

  function scrollToBottom() {
    elements.messages.scrollTop = elements.messages.scrollHeight;
  }

  function renderSources(container, sources) {
    container.replaceChildren();
    sources.forEach((source) => {
      const details = document.createElement('details');
      const summary = document.createElement('summary');
      const location = [`trang ${source.page ?? '?'}`, source.article].filter(Boolean).join(' - ');
      summary.textContent = `[${source.index}] ${source.source} (${location}) - độ liên quan ${source.score.toFixed(2)}`;
      const snippet = document.createElement('p');
      snippet.textContent = source.snippet;
      details.append(summary, snippet);
      container.appendChild(details);
    });
  }

  function renderFooter(container, { question, answer, meta }) {
    container.replaceChildren();
    const info = document.createElement('span');
    const seconds = meta.timings_ms ? (meta.timings_ms.total / 1000).toFixed(1) : '?';
    info.textContent = `${meta.llm || ''} | prompt ${meta.prompt_version || ''} | ${seconds}s`;
    container.appendChild(info);
    ['up', 'down'].forEach((rating) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = rating === 'up' ? 'Hữu ích' : 'Chưa đúng';
      button.addEventListener('click', async () => {
        container.querySelectorAll('button').forEach((b) => { b.disabled = true; });
        button.classList.add('active');
        try {
          await fetch(`${API_BASE}/feedback`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question, answer, rating }),
          });
        } catch (error) {
          console.error('Gửi feedback lỗi', error);
        }
      });
      container.appendChild(button);
    });
  }

  async function askQuestion(question) {
    const userMessage = createMessage('user');
    userMessage.querySelector('.msg-body').textContent = question;
    const botMessage = createMessage('bot');
    botMessage.classList.add('pending');
    const body = botMessage.querySelector('.msg-body');
    scrollToBottom();
    elements.sendButton.disabled = true;

    let answer = '';
    const meta = {};
    try {
      const response = await fetch(`${API_BASE}/chat/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      });
      if (!response.ok || !response.body) {
        const detail = await response.json().catch(() => ({}));
        throw new Error(detail.detail || `HTTP ${response.status}`);
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop();
        lines.filter(Boolean).forEach((line) => {
          const event = JSON.parse(line);
          if (event.type === 'sources') {
            Object.assign(meta, { llm: event.llm, prompt_version: event.prompt_version });
            renderSources(botMessage.querySelector('.msg-sources'), event.sources);
          } else if (event.type === 'token') {
            botMessage.classList.remove('pending');
            answer += event.text;
            body.textContent = answer;
          } else if (event.type === 'done') {
            meta.timings_ms = event.timings_ms;
            // Câu từ chối không dựa trên tài liệu nào: bỏ danh sách nguồn để tránh hiểu nhầm
            if (event.refused) botMessage.querySelector('.msg-sources').replaceChildren();
          } else if (event.type === 'error') {
            throw new Error(event.message);
          }
        });
        scrollToBottom();
      }
      renderFooter(botMessage.querySelector('.msg-foot'), { question, answer, meta });
    } catch (error) {
      botMessage.classList.add('error');
      body.textContent = `Không thể trả lời lúc này: ${error.message}`;
    } finally {
      botMessage.classList.remove('pending');
      elements.sendButton.disabled = false;
      scrollToBottom();
    }
  }

  async function loadDocuments() {
    try {
      const response = await fetch(`${API_BASE}/documents`);
      const documents = await response.json();
      elements.docCount.textContent = documents.length;
      elements.docList.replaceChildren(...documents.map((doc) => {
        const item = document.createElement('li');
        item.textContent = doc.source;
        const detail = document.createElement('small');
        detail.textContent = `${doc.pages} trang, ${doc.chunks} đoạn`;
        item.appendChild(detail);
        return item;
      }));
    } catch {
      elements.docList.innerHTML = '<li class="muted">Không tải được danh sách</li>';
    }
  }

  async function checkStatus() {
    try {
      const response = await fetch(`${API_BASE}/ready`);
      const data = await response.json();
      const isReady = response.ok;
      elements.statusDot.className = `status-dot ${isReady ? 'ok' : 'err'}`;
      elements.statusDot.title = isReady ? 'Hệ thống sẵn sàng' : (data.detail || 'Chưa sẵn sàng');
      if (isReady) {
        elements.systemInfo.textContent =
          `LLM: ${data.llm} | Embedding: ${data.embedding} | ${data.chunks} đoạn | Nhóm 10 - INT14151`;
      }
    } catch {
      elements.statusDot.className = 'status-dot err';
    }
  }

  async function uploadDocument(event) {
    event.preventDefault();
    const file = elements.uploadFile.files[0];
    const token = elements.adminToken.value.trim();
    if (!file || !token) {
      elements.uploadStatus.textContent = 'Cần chọn file và nhập admin token.';
      return;
    }
    writeStorage(ADMIN_TOKEN_KEY, token);
    const formData = new FormData();
    formData.append('file', file);
    elements.uploadStatus.textContent = 'Đang xử lý...';
    try {
      const response = await fetch(`${API_BASE}/documents`, {
        method: 'POST', headers: { 'X-Admin-Token': token }, body: formData,
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
      elements.uploadStatus.textContent = `Đã nạp ${data.source}: ${data.chunks} đoạn.`;
      elements.uploadForm.reset();
      elements.adminToken.value = token;
      loadDocuments();
      checkStatus();
    } catch (error) {
      elements.uploadStatus.textContent = `Lỗi: ${error.message}`;
    }
  }

  function init() {
    SUGGESTED_QUESTIONS.forEach((text) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = text;
      button.addEventListener('click', () => {
        elements.sidebar.classList.remove('open');
        askQuestion(text);
      });
      item.appendChild(button);
      elements.suggestions.appendChild(item);
    });

    elements.composer.addEventListener('submit', (event) => {
      event.preventDefault();
      const question = elements.question.value.trim();
      if (question.length < 2 || elements.sendButton.disabled) return;
      elements.question.value = '';
      askQuestion(question);
    });
    elements.question.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        elements.composer.requestSubmit();
      }
    });
    elements.menuButton.addEventListener('click', () => elements.sidebar.classList.toggle('open'));
    elements.uploadForm.addEventListener('submit', uploadDocument);
    elements.adminToken.value = readStorage(ADMIN_TOKEN_KEY);

    checkStatus();
    loadDocuments();
  }

  init();
})();
