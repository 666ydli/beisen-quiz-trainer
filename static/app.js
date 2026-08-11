const STORAGE_KEY = 'beisen-quiz-progress-v1';
const PAGE_SIZE = 50;

const state = {
  categories: [],
  currentCategory: '全部',
  list: [],
  index: 0,
  navPage: 0,
  currentQuestion: null,
  progress: loadProgress(),
};

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? '').replace(/[&<>"]/g, (ch) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[ch]));
}

function loadProgress() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch (_) {
    return {};
  }
}

function saveProgress() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state.progress));
}

function getRecord(questionId) {
  return state.progress[String(questionId)] || null;
}

function setRecord(questionId, record) {
  state.progress[String(questionId)] = {
    answered: true,
    correct: Boolean(record.correct),
    choice: record.choice,
    answer: record.answer,
    analysis: record.analysis || '暂无解析。',
    updatedAt: new Date().toISOString(),
  };
  saveProgress();
}

function clearRecord(questionId) {
  delete state.progress[String(questionId)];
  saveProgress();
}

function clearAllRecords() {
  state.progress = {};
  saveProgress();
}

async function getJSON(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

async function init() {
  const data = await getJSON('/api/categories');
  state.categories = [{ name: '全部', count: data.total }, ...data.categories];
  $('dbStatus').textContent = `已载入 ${data.total} 题`;
  renderCategories();
  await loadList('全部');
}

function renderCategories() {
  $('categoryList').innerHTML = state.categories.map(c => `
    <button class="category-btn ${c.name === state.currentCategory ? 'active' : ''}" data-category="${escapeHtml(c.name)}">
      <span>${escapeHtml(c.name)}</span><span class="badge">${c.count}</span>
    </button>
  `).join('');
  document.querySelectorAll('.category-btn').forEach(btn => {
    btn.addEventListener('click', () => loadList(btn.dataset.category));
  });
}

async function loadList(category) {
  state.currentCategory = category;
  renderCategories();
  const data = await getJSON(`/api/questions?category=${encodeURIComponent(category)}`);
  state.list = data.questions;
  state.index = 0;
  state.navPage = 0;
  renderProgress();
  renderQuestionNav();
  if (state.list.length) await loadQuestion(0);
}

async function loadQuestion(index) {
  if (!state.list.length) return;
  state.index = Math.max(0, Math.min(index, state.list.length - 1));
  state.navPage = Math.floor(state.index / PAGE_SIZE);
  const id = state.list[state.index].id;
  const data = await getJSON(`/api/question?id=${id}`);
  state.currentQuestion = data.question;
  renderQuestion();
  renderQuestionNav();
}

function totalPages() {
  return Math.max(1, Math.ceil(state.list.length / PAGE_SIZE));
}

function answeredCount() {
  return state.list.reduce((count, q) => getRecord(q.id) ? count + 1 : count, 0);
}

function renderProgress() {
  const answered = answeredCount();
  const total = state.list.length;
  $('currentIndex').textContent = answered;
  $('totalCount').textContent = total;
  $('progressBar').style.width = `${total ? answered / total * 100 : 0}%`;
}

function getNavStatus(questionId) {
  const record = getRecord(questionId);
  if (!record || !record.answered) return 'pending';
  return record.correct ? 'correct' : 'wrong';
}

function renderQuestionNav() {
  renderProgress();
  const total = state.list.length;
  const pages = totalPages();
  state.navPage = Math.max(0, Math.min(state.navPage, pages - 1));
  const start = state.navPage * PAGE_SIZE;
  const end = Math.min(start + PAGE_SIZE, total);
  $('pageInfoNav').textContent = `第 ${state.navPage + 1} / ${pages} 页`;
  $('pagePrevBtn').disabled = state.navPage <= 0;
  $('pageNextBtn').disabled = state.navPage >= pages - 1;
  if (!total) {
    $('questionNav').innerHTML = '<div class="empty-nav">暂无题目</div>';
    return;
  }
  $('questionNav').innerHTML = state.list.slice(start, end).map((q, offset) => {
    const absoluteIndex = start + offset;
    const status = getNavStatus(q.id);
    const mark = status === 'correct' ? '✅' : (status === 'wrong' ? '❌' : '');
    const title = `第 ${absoluteIndex + 1} 题${q.source_number ? `｜原题号 ${q.source_number}` : ''}`;
    return `
      <button class="qnum-btn ${status} ${absoluteIndex === state.index ? 'active' : ''}" data-index="${absoluteIndex}" title="${escapeHtml(title)}">
        <span>${absoluteIndex + 1}</span>
        ${mark ? `<em>${mark}</em>` : ''}
      </button>
    `;
  }).join('');
  document.querySelectorAll('.qnum-btn').forEach(btn => {
    btn.addEventListener('click', () => loadQuestion(Number(btn.dataset.index)));
  });
}

function renderQuestion() {
  const q = state.currentQuestion;
  const current = state.index + 1;
  const record = getRecord(q.id);
  renderProgress();
  $('prevBtn').disabled = state.index === 0;
  $('nextBtn').disabled = state.index >= state.list.length - 1;
  $('retryBtn').disabled = !record;
  $('categoryTag').textContent = q.category;
  $('pageInfo').textContent = `PDF 第 ${q.page_start}${q.page_end !== q.page_start ? '-' + q.page_end : ''} 页`;
  const numText = q.source_number ? `原题号 ${q.source_number}` : `题库序号 ${q.seq}`;
  $('questionTitle').textContent = `${numText}`;
  $('stem').textContent = q.stem || '（该题主要内容见下方截图）';
  $('images').innerHTML = (q.images || []).map(src => `<img src="/${escapeHtml(src)}" alt="题目截图" loading="lazy" />`).join('');
  $('options').innerHTML = (q.options || []).map(o => `
    <button class="option-btn" data-key="${escapeHtml(o.key)}">
      <span class="option-key">${escapeHtml(o.key)}</span>
      <span>${escapeHtml(o.text || o.key)}</span>
    </button>
  `).join('');
  document.querySelectorAll('.option-btn').forEach(btn => {
    btn.addEventListener('click', () => submitAnswer(btn.dataset.key));
  });
  $('result').className = 'result hidden';
  $('result').textContent = '';
  if (record) applyAnswerState(record);
}

function applyAnswerState(record) {
  document.querySelectorAll('.option-btn').forEach(btn => {
    btn.disabled = true;
    if (btn.dataset.key === record.answer) btn.classList.add('correct');
    if (btn.dataset.key === record.choice && !record.correct) btn.classList.add('wrong');
  });
  $('retryBtn').disabled = false;
  const box = $('result');
  box.className = `result ${record.correct ? 'ok' : 'bad'}`;
  box.textContent = `${record.correct ? '回答正确 ✅' : '回答错误 ❌'}\n你的答案：${record.choice}　正确答案：${record.answer}\n\n解析：\n${record.analysis || '暂无解析。'}`;
}

async function submitAnswer(choice) {
  if (!state.currentQuestion) return;
  const existing = getRecord(state.currentQuestion.id);
  if (existing) return;
  const qid = state.currentQuestion.id;
  const data = await getJSON('/api/answer', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ id: qid, choice }),
  });
  const record = {
    correct: data.correct,
    choice: data.choice,
    answer: data.answer,
    analysis: data.analysis || '暂无解析。',
  };
  setRecord(qid, record);
  applyAnswerState(getRecord(qid));
  renderQuestionNav();
}

function retryCurrentQuestion() {
  if (!state.currentQuestion) return;
  clearRecord(state.currentQuestion.id);
  renderQuestion();
  renderQuestionNav();
}

function resetAllQuestions() {
  if (!confirm('确定要重置整个题库的所有作答状态吗？')) return;
  clearAllRecords();
  renderQuestion();
  renderQuestionNav();
}

$('prevBtn').addEventListener('click', () => loadQuestion(state.index - 1));
$('nextBtn').addEventListener('click', () => loadQuestion(state.index + 1));
$('retryBtn').addEventListener('click', retryCurrentQuestion);
$('resetAllBtn').addEventListener('click', resetAllQuestions);
$('pagePrevBtn').addEventListener('click', () => {
  state.navPage -= 1;
  renderQuestionNav();
});
$('pageNextBtn').addEventListener('click', () => {
  state.navPage += 1;
  renderQuestionNav();
});

document.addEventListener('keydown', (e) => {
  if (['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
  if (e.key === 'ArrowLeft') $('prevBtn').click();
  if (e.key === 'ArrowRight') $('nextBtn').click();
  const key = e.key.toUpperCase();
  if (['A','B','C','D','E'].includes(key)) {
    const btn = document.querySelector(`.option-btn[data-key="${key}"]`);
    if (btn) btn.click();
  }
});

init().catch(err => {
  $('dbStatus').textContent = '加载失败';
  $('stem').textContent = err.message;
  console.error(err);
});
