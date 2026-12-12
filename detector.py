"""تحليل محلي للرسائل. لا يتصل هذا الملف بأي عنوان يرد في الرسالة."""

import csv
import math
import re
import unicodedata
from collections import Counter
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

MAX_TEXT = 100_000
MAX_EML = 2 * 1024 * 1024
SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "is.gd", "goo.gl", "ow.ly"}
RISKY_FILES = (".exe", ".bat", ".cmd", ".js", ".vbs", ".scr", ".ps1", ".lnk",
               ".hta", ".msi", ".docm", ".xlsm", ".html", ".htm", ".iso")
URL = re.compile(r"""(?:https?://|www\.)[^\s<>"'،؛]+""", re.I)


def normalize(text):
    """وحّد أشكال الألف واحذف التشكيل والتطويل قبل مقارنة الكلمات."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[\u0640\u064b-\u065f\u0670\u200b-\u200f\ufeff]", "", text)
    return re.sub("[أإآ]", "ا", text)


@lru_cache(maxsize=1)
def train():
    """احسب وزن كل كلمة مرة واحدة من الأمثلة التعليمية المتوازنة."""
    counts = {"high": Counter(), "low": Counter()}
    with Path(__file__).with_name("training.csv").open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            counts[row["label"]].update(re.findall(r"\w+", normalize(row["text"])))
    vocabulary = set(counts["high"]) | set(counts["low"])
    totals = {label: words.total() + len(vocabulary) for label, words in counts.items()}

    def probability(word, label):
        # Laplace smoothing gives unseen words a nonzero likelihood in either class.
        return (counts[label][word] + 1) / totals[label]

    return {w: math.log(probability(w, "high") / probability(w, "low")) for w in vocabulary}


def model_points(text):
    """Multinomial Naive Bayes with equal priors. Only positive evidence adds risk."""
    weights = train()
    log_odds = sum(weights.get(word, 0) for word in re.findall(r"\w+", text))
    # tanh(log_odds / 2) = 2 * P(high | text) - 1; cap the model's role.
    return round(15 * max(0, math.tanh(log_odds / 2)))


def domain(name):
    """Return an ASCII domain or an empty string for invalid input."""
    try:
        name = name.strip().rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""
    labels = name.split(".")
    if len(name) > 253 or len(labels) < 2:
        return ""
    if all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in labels):
        return name
    return ""


def sender_domain(value):
    try:
        user, _, host = parseaddr(value)[1].rpartition("@")
        return domain(host) if user else ""
    except (ValueError, IndexError, RecursionError):
        return ""


def link_domain(url):
    url = url.strip().rstrip(".,;!?)")
    if not url or url.lower().startswith(("mailto:", "tel:", "cid:")):
        return ""
    if url.startswith("//"):
        url = "https:" + url
    elif "://" not in url:
        url = "https://" + url
    try:
        parsed = urlsplit(url)
        return domain(parsed.hostname or "") if parsed.scheme in {"http", "https"} else ""
    except ValueError:
        return ""


class MailHTML(HTMLParser):
    """Extract visible text and hyperlink destinations without rendering HTML."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.destinations = set()
        self.anchor = None
        self.hidden = False
        self.mismatch = False

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head"):
            self.hidden = True
        if tag == "a" and not self.hidden:
            host = link_domain(dict(attrs).get("href") or "")
            if host:
                self.destinations.add(host)
                self.anchor = (host, len(self.parts))
        if tag in ("p", "div", "br", "li", "tr"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head"):
            self.hidden = False
        if tag == "a" and self.anchor:
            host, start = self.anchor
            label = "".join(self.parts[start:]).strip()
            shown = link_domain(label)
            if shown and shown != host:
                self.mismatch = True
            self.anchor = None


def requests_secret(text):
    """تمييز طلب السر من تحذير المستخدم من مشاركته."""
    action = (r"\b(?:ارسل|ارسال|شارك|ادخل|اعطنا|اخبرنا|زودنا|اكتب|تزويدنا|"
              r"send|share|enter|provide|reply with|confirm|submit)\b")
    secret = (r"(?:رمز|كود التحقق|كلمة (?:ال)?(?:مرور|سر)|"
              r"الرقم السري|معلومات (?:البطاقة|بطاقتك)|بيانات (?:البطاقة|بطاقتك)|"
              r"\b(?:otp|pin|cvv|password|verification code|security code|card details|one[- ]time code)\b)")
    not_request = (r"\b(?:لا|لن|عدم|تم|يمنع|تمت اعادة|never|do not|don't|don’t|don't ever|"
                   r"not to|will not ask you to|we will|we did)$")
    for match in re.finditer(action, text):
        before = text[max(0, match.start() - 40):match.start()].strip()
        if re.search(not_request, before):
            continue
        nearby = re.split(r"[\n.!?؟]", text[match.end():match.end() + 55])[0]
        if re.search(secret, nearby):
            return True
    return False


def _score(sender, subject, body, bank, reply, files, html):
    bank = domain(bank)
    if not bank:
        raise ValueError("أدخل نطاق المصرف فقط، مثل bank.example")
    sender, subject, body = sender.strip(), subject.strip(), body.strip()
    if not (body or subject or files):
        raise ValueError("الرسالة فارغة. أضف نصاً أو موضوعاً للفحص.")
    if len(sender) > 500 or len(subject) > 500 or len(reply) > 500 or len(body) > MAX_TEXT:
        raise ValueError("الحد الأقصى ٥٠٠ حرف للعنوان و١٠٠ ألف حرف للنص.")

    hosts = {link_domain(url) for url in URL.findall(body)} | html.destinations
    hosts.discard("")
    text = normalize(subject + "\n" + body)
    source = sender_domain(sender)
    reasons = []
    rules = 0

    def add(points, reason):
        nonlocal rules
        rules += points
        reasons.append(f"{reason} (+{points})")

    def matches_bank(host):
        return host == bank or host.endswith("." + bank)

    if requests_secret(text):
        add(70, "طلب إرسال بيانات حساسة أو إدخالها")
    if not source:
        add(30, "عنوان المرسل غائب أو غير صالح")
    elif not matches_bank(source):
        add(30, "نطاق المرسل مختلف عن نطاق المصرف")
    if reply and sender_domain(reply) != source:
        add(20, "نطاق الرد مختلف عن نطاق المرسل")
    if any(not matches_bank(host) for host in hosts):
        add(25, "توجد وجهة رابط خارج نطاق المصرف")
    if html.mismatch:
        add(35, "اسم النطاق المعروض يختلف عن وجهة الرابط")
    if hosts & SHORTENERS:
        add(15, "رابط مختصر يخفي وجهته النهائية")
    urgency = (r"فورا\b|عاجل|حالا\b|خلال ساعة|سيتم (?:تعليق|ايقاف|اغلاق)|"
               r"\b(?:urgent(?:ly)?|immediately|suspended|within an hour)\b")
    if re.search(urgency, text):
        add(15, "لغة استعجال أو تهديد بتعليق الحساب")
    if any(name.lower().rstrip(" .").endswith(RISKY_FILES) for name in files):
        add(35, "امتداد مرفق يستدعي الحذر")
    model = model_points(text)
    if model:
        reasons.append(f"كلمات قريبة من أمثلة الاشتباه في بيانات التدريب (+{model})")
    if not reasons:
        reasons.append("لم تظهر مؤشرات من القواعد الحالية. هذا لا يضمن سلامة الرسالة.")
    score = min(100, rules + model)
    level = "high" if score >= 70 else "review" if score >= 30 else "low"
    return dict(sender=sender, subject=subject, body=body, bank=bank, links=sorted(hosts),
                attachments=files, reasons=reasons, rules=rules, model=model, score=score, level=level)


def analyze(sender: str, subject: str, body: str, bank: str) -> dict:
    """فحص نص ملصق، مع دعم مقتطفات HTML."""
    if not all(isinstance(v, str) for v in (sender, subject, body, bank)):
        raise ValueError("الحقول النصية غير صالحة.")
    if len(body) > MAX_TEXT:
        raise ValueError("يتجاوز النص الحد المسموح وهو ١٠٠ ألف حرف.")
    html = MailHTML()
    if re.search(r"<(?:html|body|p|div|a|br)\b", body, re.I):
        try:
            html.feed(body)
            html.close()
        except (ValueError, AssertionError, OverflowError):
            raise ValueError("تعذّرت قراءة محتوى HTML.") from None
        body = "".join(html.parts)
    return _score(sender, subject, body, bank, "", [], html)


def analyze_eml(raw: bytes, bank: str) -> dict:
    """قراءة أجزاء الرسالة النصية وأسماء المرفقات دون فتح المرفقات."""
    if not isinstance(raw, bytes) or not raw or len(raw) > MAX_EML:
        raise ValueError("اختر ملف EML غير فارغ لا يتجاوز ٢ ميغابايت.")
    if not isinstance(bank, str):
        raise ValueError("نطاق المصرف غير صالح.")
    html = MailHTML()
    plain, files = [], []
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        if not msg.keys() or len(msg.get_all("From", [])) > 1:
            raise ValueError
        sender, subject, reply = (str(msg.get(key, "")) for key in ("From", "Subject", "Reply-To"))
        pending = [msg]
        while pending:
            part = pending.pop()
            filename = part.get_filename()
            if filename or part.is_attachment() or part.get_content_maintype() == "message":
                files.append(filename or "مرفق بلا اسم")
            elif part.is_multipart():
                pending.extend(reversed(list(part.iter_parts())))
            elif part.get_content_type() in ("text/plain", "text/html"):
                text = part.get_content()
                if len(text) > MAX_TEXT:
                    raise OverflowError
                if part.get_content_type() == "text/html":
                    html.feed(text)
                    html.close()
                    html.parts.append("\n")
                else:
                    plain.append(text.strip())
    except OverflowError:
        raise ValueError("يتجاوز النص الحد المسموح وهو ١٠٠ ألف حرف.") from None
    except Exception as exc:
        raise ValueError("تعذّرت قراءة ملف EML. تأكد من صيغة الرسالة وترميزها.") from exc
    # Inspect both presentations when a multipart message contains different text.
    body = "\n".join(dict.fromkeys(plain + ["".join(html.parts).strip()]))
    return _score(sender, subject, body, bank, reply, files, html)
