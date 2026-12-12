"use strict";

// لا نعرض محتوى البريد بوصفه HTML. حتى الروابط تُعرض كنص فقط.
const byId = id => document.getElementById(id);
const main = document.querySelector("main");
const form = byId("scanForm");
let currentId = null;
let isolated = false;
let pendingDelete = null;

const levels = {
  low: ["خطر منخفض", "مؤشرات محدودة", "تحقّق من المصدر قبل مشاركة أي بيانات."],
  review: ["تحتاج مراجعة", "رسالة مشبوهة", "راجع المرسل من خلال قناة رسمية للمصرف."],
  high: ["خطر مرتفع", "عُزلت الرسالة محلياً", "تجنّب فتح الروابط أو مشاركة بياناتك."]
};

function node(tag, text) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
}

function hexLines(value) {
  return value ? value.match(/.{1,32}/g).join("\n") : "";
}

async function api(path, options = {}) {
  const headers = {"X-Mirsad": "1"};
  if (typeof options.body === "string") headers["Content-Type"] = "application/json";
  const response = await fetch("/api/" + path, {...options, headers, cache: "no-store"});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "تعذّر تنفيذ العملية.");
  return data;
}

// طلب واحد في كل مرة حتى لا تُحفظ الرسالة مرتين بسبب نقرة متكررة.
async function run(action) {
  if (main.inert) return;
  byId("error").hidden = true;
  main.inert = true;
  document.querySelector("nav").inert = true;
  try {
    await action();
  } catch (error) {
    byId("error").hidden = false;
    byId("error").textContent = error instanceof TypeError || error instanceof SyntaxError
      ? "تعذّر الاتصال بالخادم المحلي. تأكّد من أن مرصاد يعمل ثم أعد المحاولة."
      : error.message;
    window.scrollTo(0, 0);
  } finally {
    main.inert = false;
    document.querySelector("nav").inert = false;
  }
}

function show(view) {
  byId("error").hidden = true;
  for (const button of document.querySelectorAll("[data-view]")) {
    const selected = button.dataset.view === view;
    byId(button.dataset.view + "View").hidden = !selected;
    if (selected) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  window.scrollTo(0, 0);
}

function setMode(upload) {
  byId("manual").setAttribute("aria-pressed", !upload);
  byId("uploadMode").setAttribute("aria-pressed", upload);
  byId("addresses").classList.toggle("single", upload);
  for (const name of ["sender", "subject", "body"]) {
    byId(name + "Label").hidden = upload;
    form.elements[name].disabled = upload;
  }
  byId("error").hidden = true;
  byId("fileInput").disabled = !upload;
  byId("drop").hidden = !upload;
}

function newScan() {
  currentId = null;
  form.hidden = false;
  byId("scanTitle").textContent = "فحص البريد الإلكتروني";
  byId("intro").textContent = "تحقّق من مؤشرات التصيّد في الرسائل المصرفية.";
  byId("samples").hidden = byId("waiting").hidden = false;
  for (const id of ["mailDetail", "assessment", "tag", "back"]) byId(id).hidden = true;
  show("scan");
}

function displayResult(scan, saved) {
  currentId = scan.id;
  show("scan");
  form.hidden = byId("waiting").hidden = true;
  byId("back").hidden = !saved;
  byId("samples").hidden = saved;
  byId("scanTitle").textContent = saved ? "تفاصيل الفحص المحفوظ" : "تقرير فحص البريد";
  byId("intro").textContent = "الفحص رقم " + scan.id + "  —  " + scan.created;
  byId("mailDetail").hidden = byId("assessment").hidden = false;
  byId("detailSubject").textContent = scan.subject || "بلا موضوع";
  byId("detailSender").textContent = scan.sender || "المرسل غير محدّد";
  byId("detailBody").textContent = scan.body || "لا يوجد نص قابل للعرض.";
  byId("savedPreview").open = false;
  byId("storedCipher").textContent = hexLines(scan.ciphertext);
  byId("storedNonce").textContent = scan.nonce;
  const details = byId("details");
  details.replaceChildren();
  const pairs = [
    ["نطاق المصرف", scan.bank],
    ["وجهات الروابط", scan.links.join("، ") || "لا توجد"],
    ["أسماء المرفقات", scan.attachments.join("، ") || "لا توجد"]
  ];
  for (const [label, value] of pairs) {
    const description = node("dd", value);
    description.dir = "auto";
    details.append(node("dt", label), description);
  }
  const [status, verdict, advice] = levels[scan.level];
  byId("tag").hidden = false;
  byId("tag").className = "tag " + scan.level;
  byId("tag").textContent = status;
  byId("assessment").className = scan.level;
  byId("score").textContent = scan.score;
  byId("arc").setAttribute("stroke-dasharray", scan.score + " 100");
  byId("arc").setAttribute("opacity", scan.score ? "1" : "0");
  byId("verdict").textContent = verdict;
  byId("advice").textContent = advice;
  byId("breakdown").replaceChildren(
    node("span", "القواعد " + scan.rules), node("span", "النموذج " + scan.model),
    node("span", "الحد الأعلى 100")
  );
  byId("reasons").replaceChildren(...scan.reasons.map(text => node("li", text)));
}

async function scanMessage(data) {
  const result = await api("scan", {method: "POST", body: data});
  form.reset();
  byId("fileName").textContent = "اسحب الرسالة هنا أو اختر ملفاً";
  setMode(false);
  displayResult(result, false);
}

byId("manual").onclick = () => setMode(false);
byId("uploadMode").onclick = () => setMode(true);
byId("fileInput").onchange = event => {
  byId("fileName").textContent = event.target.files[0]?.name || "اسحب الرسالة هنا أو اختر ملفاً";
};
form.onsubmit = event => {
  event.preventDefault();
  run(() => scanMessage(new FormData(form)));
};
for (const button of document.querySelectorAll("[data-example]")) {
  button.onclick = () => {
    const data = new FormData();
    data.set("sample", button.dataset.example);
    data.set("bank", "bank.example");
    run(() => scanMessage(data));
  };
}

// قائمة الفحوصات. كل سجل يحتفظ برقم مستقل حتى عند تكرار الموضوع.
function actionButton(icon, label, action, showLabel = false) {
  const button = node("button");
  button.setAttribute("aria-label", label);
  button.title = label;
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#" + icon);
  svg.append(use);
  button.append(svg);
  if (showLabel) button.append(label);
  button.onclick = action;
  return button;
}

function entry(item) {
  const row = node("article");
  row.className = "entry";
  const title = node("div");
  title.append(node("strong", item.subject || "بلا موضوع"), node("small", item.sender || "المرسل غير محدّد"));
  const tag = node("span", levels[item.level][0] + " · " + item.score);
  tag.className = "tag " + item.level;
  const actions = node("div");
  actions.className = "actions";
  actions.append(
    actionButton("eye", "عرض", () => run(async () => displayResult(await api("history/" + item.id), true)), true),
    actionButton("flask", "فتح في المختبر", () => run(() => openLab(item.id))),
    actionButton("trash", "حذف الفحص", () => {
      pendingDelete = item.id;
      byId("confirmDelete").returnValue = "";
      byId("confirmDelete").showModal();
    })
  );
  row.append(title, node("time", item.created), tag, actions);
  return row;
}

async function historyView(highOnly) {
  const {items, damaged} = await api("history");
  isolated = highOnly;
  const visible = items.filter(item => !isolated || item.level === "high");
  byId("all").setAttribute("aria-pressed", !isolated);
  byId("quarantine").setAttribute("aria-pressed", isolated);
  byId("count").textContent = (isolated ? "الرسائل المعزولة" : "نتائج الفحص") + " (" + visible.length + ")";
  byId("damage").hidden = !damaged;
  byId("damage").textContent = "عدد السجلات المستبعدة لتعذّر التحقّق من سلامتها " + damaged;
  const list = byId("entries");
  list.replaceChildren(...visible.map(entry));
  if (!visible.length) {
    const empty = node("p", isolated ? "لا توجد رسائل معزولة." : "لم يُحفظ أي فحص بعد.");
    empty.className = "empty";
    list.append(empty);
  }
  show("history");
}

byId("confirmDelete").onclose = event => {
  if (event.target.returnValue !== "delete") return;
  run(async () => {
    await api("history/" + pendingDelete, {method: "DELETE"});
    if (currentId === pendingDelete) currentId = null;
    await historyView(isolated);
  });
};
byId("all").onclick = () => run(() => historyView(false));
byId("quarantine").onclick = () => run(() => historyView(true));
byId("back").onclick = () => run(() => historyView(isolated));

// المختبر يطلب نسخة جديدة في كل تشغيل ولا يكتب في السجل.
function resetLab() {
  const empty = !byId("choice").value;
  byId("runLab").disabled = empty;
  byId("labResults").hidden = true;
  byId("labPlaceholder").hidden = false;
  byId("labPlaceholder").textContent = empty
    ? "افحص رسالة أولاً لتصبح متاحة في المختبر."
    : "نفّذ التجربة لمعاينة التشفير ونتيجة التحقّق.";
}

async function openLab(selected) {
  const {items} = await api("history");
  byId("labForm").reset();
  const choice = byId("choice");
  choice.replaceChildren();
  for (const item of items) {
    const label = "#" + item.id + " — " + (item.subject || "بلا موضوع");
    choice.add(new Option(label, item.id, false, selected === item.id));
  }
  if (!items.length) choice.add(new Option("لا توجد فحوصات", ""));
  choice.disabled = !items.length;
  resetLab();
  show("lab");
}

async function experiment() {
  const request = {
    id: Number(byId("choice").value),
    chaos: byId("chaos").checked,
    tamper: byId("tamper").checked
  };
  const result = await api("lab", {method: "POST", body: JSON.stringify(request)});
  byId("labPlaceholder").hidden = true;
  byId("labResults").hidden = false;
  byId("labStatus").className = "verification " + (result.verified ? "low" : "high");
  byId("verifiedIcon").setAttribute("href", result.verified ? "#check" : "#alert");
  byId("verified").textContent = result.verified
    ? "نجح التحقّق واستُعيدت البيانات كاملة"
    : "فشل التحقّق ورُفضت البيانات المعدّلة";
  byId("mixLine").hidden = !result.shuffled;
  byId("shuffled").textContent = hexLines(result.shuffled);
  byId("cipher").textContent = hexLines(result.ciphertext);
  byId("nonce").textContent = result.nonce;
  byId("stats").replaceChildren(
    node("span", "حجم البيانات " + result.size + " بايت"),
    node("span", "زمن التجربة " + result.elapsed_ms + " مللي ثانية")
  );
}

byId("labForm").onchange = resetLab;
byId("labForm").onsubmit = event => {
  event.preventDefault();
  run(experiment);
};
byId("openLab").onclick = () => run(() => openLab(currentId));
for (const id of ["newScan", "historyNew", "labNew"]) byId(id).onclick = newScan;
document.querySelector('[data-view="scan"]').onclick = newScan;
document.querySelector('[data-view="history"]').onclick = () => run(() => historyView(false));
document.querySelector('[data-view="lab"]').onclick = () => run(() => openLab(currentId));
