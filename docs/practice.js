"use strict";

// تُقرأ الأسئلة من الدليل نفسه، وتبقى حالة التدريب في ذاكرة الصفحة فقط.
(() => {
  const questions = [];
  for (const heading of document.querySelectorAll(".study h3")) {
    const page = heading.closest(".study");
    const answer = heading.nextElementSibling;
    if (!answer?.matches("p")) continue;
    const copy = heading.cloneNode(true);
    copy.querySelector(".qno")?.remove();
    const topic = page.querySelector("h1").textContent.trim();
    questions.push({topic, page, question: copy.textContent.trim(), answer});
  }
  if (!questions.length) return;

  function element(parent, tag, text, className) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (className) item.className = className;
    parent.append(item);
    return item;
  }

  const panel = document.createElement("aside");
  panel.id = "practice";
  panel.setAttribute("aria-label", "التدريب على المناقشة");
  document.body.prepend(panel);
  element(document.head, "style", `
    @media print { #practice { display:none!important } }
    @media screen {
      #practice [hidden] {display:none!important}
      #practice {max-width:210mm;margin:24px auto 14px;background:white;border-radius:14px;overflow:hidden}
      #practice .row {display:flex;gap:10px;align-items:center;flex-wrap:wrap}
      #practice .banner {padding:18px 24px;background:var(--ink);color:white;justify-content:space-between}
      #practice .banner strong {font-size:20px}
      #practice .banner small {display:block;color:#c8dfeb;font-size:15px}
      #practice button,#practice select,#practice input {font:inherit;color:inherit;background:white;
        border:1px solid var(--line);border-radius:8px;padding:8px 13px;min-height:44px;max-width:100%}
      #practice button {cursor:pointer;font-weight:bold}
      #practice button:hover:not(:disabled) {filter:brightness(.94)}
      #practice button:disabled {opacity:.5;cursor:default}
      #practice .banner button {background:#97e7d6;color:var(--ink);border:0}
      #practice .primary {background:var(--teal);color:white;border:0}
      #practice :focus-visible {outline:3px solid #169997;outline-offset:2px}
      #practice .content {padding:20px 24px}
      #practice label {flex:1 1 230px;min-width:0;font-weight:bold}
      #practice select,#practice input {display:block;width:100%;font-weight:400;margin-top:5px}
      #practice .status {justify-content:space-between;margin-top:18px;color:var(--slate);font-size:15px}
      #practice progress {display:block;width:100%;height:7px;accent-color:var(--teal);margin:8px 0 13px}
      #practice h2 {color:var(--ink);font-size:21px;margin:0 0 16px}
      #practice .solution {background:#eff8f6;padding:14px;border-right:3px solid var(--teal);
        margin-bottom:18px;overflow-wrap:anywhere}
      #practice code {max-width:100%;overflow-wrap:anywhere}
      #practice a {margin-inline-start:auto}
      @media(max-width:800px){#practice{margin:0 0 14px;border-radius:0}
        #practice .banner,#practice .content{padding:16px 14px}}
    }
  `);

  const number = n => n.toLocaleString("ar-EG");
  const banner = element(panel, "div", "", "row banner");
  const intro = element(banner, "div");
  element(intro, "strong", "تدرّب على المناقشة");
  element(intro, "small", "عدد الأسئلة " + number(questions.length) + ". أجب بصوتك ثم قارن إجابتك بالدليل.");
  const start = element(banner, "button", "ابدأ التدريب");
  const content = element(panel, "div", "", "content");
  content.id = "practice-body";
  content.hidden = true;
  start.setAttribute("aria-controls", content.id);
  start.setAttribute("aria-expanded", "false");
  start.onclick = () => {
    content.hidden = !content.hidden;
    start.setAttribute("aria-expanded", String(!content.hidden));
    start.textContent = content.hidden ? "افتح التدريب" : "طيّ التدريب";
  };

  const filters = element(content, "div", "", "row");
  const topics = element(element(filters, "label", "الموضوع"), "select");
  topics.add(new Option("كل الموضوعات", ""));
  for (const topic of new Set(questions.map(q => q.topic))) topics.add(new Option(topic, topic));
  const search = element(element(filters, "label", "بحث في الأسئلة والأجوبة"), "input");
  search.type = "search";
  search.placeholder = "مثلاً التشفير أو AES";

  const live = element(content, "div");
  live.setAttribute("aria-live", "polite");
  const status = element(live, "div", "", "row status");
  const topic = element(status, "span");
  const count = element(status, "strong");
  const progress = element(live, "progress");
  progress.setAttribute("aria-label", "موضع السؤال في المجموعة");
  const title = element(live, "h2");
  const solution = element(live, "div", "", "solution");
  solution.id = "practice-solution";
  const actions = element(content, "div", "", "row");
  const reveal = element(actions, "button", "", "primary");
  reveal.setAttribute("aria-controls", solution.id);
  const previous = element(actions, "button", "السابق");
  const next = element(actions, "button", "التالي");
  const shuffle = element(actions, "button", "ترتيب عشوائي");
  const link = element(actions, "a", "انتقل إلى صفحة السؤال");
  let deck = [];
  let index = 0;

  function showAnswer(visible) {
    solution.hidden = !visible;
    reveal.textContent = visible ? "إخفاء الجواب" : "إظهار الجواب";
    reveal.setAttribute("aria-expanded", String(visible));
  }

  function display(position) {
    index = position;
    const item = deck[index];
    showAnswer(false);
    progress.hidden = actions.hidden = status.hidden = !item;
    if (!item) {
      title.textContent = "لا توجد أسئلة مطابقة. جرّب كلمة أخرى أو اختر كل الموضوعات.";
      return;
    }
    topic.textContent = item.topic;
    count.textContent = "السؤال " + number(index + 1) + " من " + number(deck.length);
    progress.max = deck.length;
    progress.value = index + 1;
    title.textContent = item.question;
    solution.replaceChildren(item.answer.cloneNode(true));
    link.href = "#" + item.page.id;
    previous.disabled = index === 0;
    next.disabled = index === deck.length - 1;
    shuffle.disabled = deck.length < 2;
  }

  const normalize = text => text.toLowerCase().replace(/[\u064B-\u065Fـ]/g, "").replace(/[أإآ]/g, "ا");
  function filter() {
    const term = normalize(search.value.trim());
    deck = questions.filter(item => (!topics.value || item.topic === topics.value)
      && normalize(item.question + " " + item.answer.textContent).includes(term));
    display(0);
  }

  reveal.onclick = () => showAnswer(solution.hidden);
  previous.onclick = () => display(index - 1);
  next.onclick = () => display(index + 1);
  // ترتيب جديد للمجموعة كلها، دون تكرار السؤال أثناء التقدّم فيها.
  shuffle.onclick = () => {
    for (let i = deck.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [deck[i], deck[j]] = [deck[j], deck[i]];
    }
    display(0);
  };
  topics.onchange = search.oninput = filter;
  filter();
})();
