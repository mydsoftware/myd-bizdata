from __future__ import annotations

import json
import re
import threading
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


APP_TITLE = "استخراج ساختار صفحه و JSON"
MAX_DOM_NODES = 6000
MAX_SCRIPT_BYTES = 1_500_000
MAX_NETWORK_BYTES = 1_500_000
MAX_HTML_BYTES = 3_000_000
MAX_TEXT_CHARS = 1_000_000

SENSITIVE_KEY = re.compile(
    r"(phone|mobile|telephone|email|e-mail|password|passwd|token|secret|"
    r"authorization|cookie|session|national.?id|کد.?ملی|تلفن|موبایل|ایمیل|رمز)",
    re.IGNORECASE,
)
PHONE_LIKE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
EMAIL_LIKE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
SECRET_QUERY_KEYS = re.compile(
    r"(token|key|auth|session|password|secret|signature|code|phone|mobile|email)", re.IGNORECASE
)


def validate_url(value: str) -> str:
    value = value.strip()
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("آدرس باید کامل و با http:// یا https:// شروع شود.")
    if parsed.username or parsed.password:
        raise ValueError("قرار دادن نام کاربری یا رمز در URL مجاز نیست.")
    return value


def safe_url(value: str) -> str:
    parsed = urlparse(value)
    query = []
    for key, item in parse_qsl(parsed.query, keep_blank_values=True):
        query.append((key, "[REDACTED]" if SECRET_QUERY_KEYS.search(key) else item))
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


def redact_value(value, key: str = "", enabled: bool = True):
    if not enabled:
        return value
    if SENSITIVE_KEY.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {str(k): redact_value(v, str(k), enabled) for k, v in value.items()}
    if isinstance(value, list):
        return [redact_value(item, key, enabled) for item in value]
    if isinstance(value, str):
        value = EMAIL_LIKE.sub("[EMAIL_REDACTED]", value)
        return PHONE_LIKE.sub("[PHONE_REDACTED]", value)
    return value


DOM_EXTRACTOR_JS = r"""
() => {
  const MAX_NODES = 6000;
  let count = 0;

  function cssPath(el) {
    if (!el || el.nodeType !== 1) return "";
    if (el.id) return "#" + CSS.escape(el.id);
    const parts = [];
    let node = el;
    while (node && node.nodeType === 1 && parts.length < 8) {
      let part = node.tagName.toLowerCase();
      if (node.parentElement) {
        const siblings = Array.from(node.parentElement.children)
          .filter(x => x.tagName === node.tagName);
        if (siblings.length > 1) part += ":nth-of-type(" + (siblings.indexOf(node) + 1) + ")";
      }
      parts.unshift(part);
      node = node.parentElement;
    }
    return parts.join(" > ");
  }

  function directText(el) {
    return Array.from(el.childNodes)
      .filter(n => n.nodeType === Node.TEXT_NODE)
      .map(n => (n.textContent || "").trim())
      .filter(Boolean)
      .join(" ")
      .slice(0, 1000);
  }

  function walk(el, depth) {
    if (!el || count >= MAX_NODES) return null;
    count += 1;
    const attrs = {};
    for (const attr of Array.from(el.attributes || [])) {
      const name = attr.name.toLowerCase();
      if (name.startsWith("on") || name === "value" || name === "style") continue;
      attrs[attr.name] = attr.value.slice(0, 1000);
    }
    const rect = el.getBoundingClientRect();
    const item = {
      tag: el.tagName.toLowerCase(),
      selector: cssPath(el),
      attributes: attrs,
      text: directText(el),
      visible: !!(rect.width || rect.height) && getComputedStyle(el).visibility !== "hidden",
      depth,
      children: []
    };
    if (depth < 40) {
      for (const child of Array.from(el.children)) {
        if (count >= MAX_NODES) break;
        const result = walk(child, depth + 1);
        if (result) item.children.push(result);
      }
    }
    return item;
  }

  const metadata = Array.from(document.querySelectorAll("meta")).map(m => ({
    name: m.getAttribute("name"),
    property: m.getAttribute("property"),
    http_equiv: m.getAttribute("http-equiv"),
    content: (m.getAttribute("content") || "").slice(0, 4000)
  }));

  const links = Array.from(document.querySelectorAll("a[href]")).map(a => ({
    text: (a.innerText || a.textContent || "").trim().slice(0, 1000),
    href: a.href,
    rel: a.rel || null,
    target: a.target || null
  }));

  const forms = Array.from(document.forms).map(form => ({
    action: form.action || location.href,
    method: (form.method || "get").toUpperCase(),
    enctype: form.enctype || null,
    fields: Array.from(form.elements).map(field => ({
      tag: field.tagName.toLowerCase(),
      type: field.type || null,
      name: field.name || null,
      id: field.id || null,
      required: !!field.required,
      placeholder: field.getAttribute("placeholder"),
      aria_label: field.getAttribute("aria-label")
    }))
  }));

  const embedded_json = [];
  for (const script of Array.from(document.scripts)) {
    const type = (script.type || "").toLowerCase();
    const id = script.id || "";
    const isJson = type.includes("json") ||
      ["__NEXT_DATA__", "__NUXT_DATA__", "initial-state", "app-state"].includes(id);
    if (!isJson) continue;
    const raw = (script.textContent || "").trim();
    if (!raw || raw.length > 1500000) {
      embedded_json.push({id, type, parse_status: raw ? "skipped_size_limit" : "empty"});
      continue;
    }
    try {
      embedded_json.push({
        id: id || null,
        type: type || null,
        parse_status: "ok",
        data: JSON.parse(raw)
      });
    } catch (error) {
      embedded_json.push({
        id: id || null,
        type: type || null,
        parse_status: "invalid_json",
        error: String(error).slice(0, 300)
      });
    }
  }

  const root = document.body || document.documentElement;
  return {
    title: document.title,
    language: document.documentElement.lang || null,
    charset: document.characterSet || null,
    canonical: document.querySelector('link[rel="canonical"]')?.href || null,
    metadata,
    links,
    forms,
    embedded_json,
    visible_text: (document.body?.innerText || "").slice(0, 1000000),
    dom: root ? walk(root, 0) : null,
    dom_node_count: count,
    dom_truncated: count >= MAX_NODES
  };
}
"""


def _origin(url: str):
    parsed = urlparse(url)
    return parsed.scheme, parsed.hostname, parsed.port


def capture_page(url: str, wait_seconds: float = 3.0, redact: bool = True) -> dict:
    url = validate_url(url)
    network_json = []
    javascript_errors = []
    main_response = {"status": None, "url": None}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            locale="fa-IR",
            ignore_https_errors=False,
        )
        page = context.new_page()
        page.on("pageerror", lambda error: javascript_errors.append(str(error)[:2000]))

        def on_response(response):
            try:
                if response.request.resource_type not in {"xhr", "fetch"}:
                    return
                if _origin(response.url) != _origin(page.url):
                    return
                content_type = response.headers.get("content-type", "").lower()
                if "json" not in content_type:
                    return
                length = response.headers.get("content-length")
                if length and int(length) > MAX_NETWORK_BYTES:
                    network_json.append({
                        "url": safe_url(response.url),
                        "status": response.status,
                        "capture_status": "skipped_size_limit",
                    })
                    return
                body = response.body()
                if len(body) > MAX_NETWORK_BYTES:
                    network_json.append({
                        "url": safe_url(response.url),
                        "status": response.status,
                        "capture_status": "skipped_size_limit",
                    })
                    return
                parsed = json.loads(body.decode("utf-8-sig"))
                network_json.append({
                    "url": safe_url(response.url),
                    "status": response.status,
                    "content_type": content_type,
                    "capture_status": "ok",
                    "data": parsed,
                })
            except Exception as exc:
                network_json.append({
                    "url": safe_url(response.url),
                    "status": response.status,
                    "capture_status": "unavailable",
                    "reason": str(exc)[:300],
                })

        page.on("response", on_response)
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            if response:
                main_response = {"status": response.status, "url": safe_url(response.url)}
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except PlaywrightTimeoutError:
                pass
            page.wait_for_timeout(int(max(0, min(wait_seconds, 60)) * 1000))

            extracted = page.evaluate(DOM_EXTRACTOR_JS)
            final_url = page.url
            html = page.content()
            html_bytes = html.encode("utf-8")
            html_truncated = len(html_bytes) > MAX_HTML_BYTES
            if html_truncated:
                html = html_bytes[:MAX_HTML_BYTES].decode("utf-8", errors="ignore")

            result = {
                "schema_version": "1.0",
                "tool": {
                    "name": "MYD Page JSON Inspector",
                    "version": "1.1.0",
                    "platform": "windows-desktop",
                    "sensitive_value_redaction": redact,
                    "limits": {
                        "max_dom_nodes": MAX_DOM_NODES,
                        "max_embedded_script_bytes": MAX_SCRIPT_BYTES,
                        "max_network_json_bytes": MAX_NETWORK_BYTES,
                        "max_html_bytes": MAX_HTML_BYTES,
                    },
                },
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "page": {
                    "input_url": safe_url(url),
                    "final_url": safe_url(final_url),
                    "title": extracted.get("title"),
                    "language": extracted.get("language"),
                    "charset": extracted.get("charset"),
                    "canonical": safe_url(extracted["canonical"]) if extracted.get("canonical") else None,
                    "main_response": main_response,
                },
                "metadata": extracted.get("metadata", []),
                "dom": {
                    "tree": extracted.get("dom"),
                    "node_count": extracted.get("dom_node_count", 0),
                    "truncated": extracted.get("dom_truncated", False),
                },
                "visible_text": extracted.get("visible_text", ""),
                "links": extracted.get("links", []),
                "forms": extracted.get("forms", []),
                "embedded_json": extracted.get("embedded_json", []),
                "network_json": network_json,
                "javascript_errors": javascript_errors,
                "html_snapshot": html,
                "html_truncated": html_truncated,
            }
            return redact_value(result, enabled=redact)
        finally:
            context.close()
            browser.close()


class InspectorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("760x360")
        self.root.minsize(620, 320)
        self.root.option_add("*Font", "Segoe UI 10")

        self.url_var = tk.StringVar()
        self.wait_var = tk.StringVar(value="3")
        self.redact_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="آدرس صفحه را وارد کنید.")
        self._build_ui()

    def _build_ui(self):
        outer = ttk.Frame(self.root, padding=18)
        outer.pack(fill="both", expand=True)

        ttk.Label(outer, text="استخراج ساختار صفحه و JSON", font=("Segoe UI", 16, "bold")).pack(anchor="e")
        ttk.Label(
            outer,
            text="یک URL وارد کنید؛ صفحه در Chromium باز و خروجی ساختاریافته در JSON ذخیره می‌شود.",
            wraplength=700,
        ).pack(anchor="e", pady=(6, 18))

        ttk.Label(outer, text="آدرس صفحه (URL)").pack(anchor="e")
        url_entry = ttk.Entry(outer, textvariable=self.url_var, justify="left")
        url_entry.pack(fill="x", pady=(4, 12))
        url_entry.focus_set()

        options = ttk.Frame(outer)
        options.pack(fill="x", pady=4)
        ttk.Label(options, text="انتظار پس از بارگذاری (ثانیه)").pack(side="right", padx=(8, 4))
        ttk.Spinbox(options, from_=0, to=60, width=6, textvariable=self.wait_var).pack(side="right")
        ttk.Checkbutton(
            options,
            text="پوشاندن مقادیر حساس (پیشنهادی)",
            variable=self.redact_var,
        ).pack(side="right", padx=20)

        ttk.Label(
            outer,
            text="نکته: ابزار وارد حساب نمی‌شود و محدودیت‌های سایت را دور نمی‌زند. قبل از ارسال JSON، محتوای آن را بازبینی کنید.",
            wraplength=700,
        ).pack(anchor="e", pady=(12, 14))

        self.run_button = ttk.Button(outer, text="استخراج و ذخیره JSON", command=self.start_capture)
        self.run_button.pack(anchor="center", ipadx=18, ipady=6)

        ttk.Separator(outer).pack(fill="x", pady=16)
        ttk.Label(outer, textvariable=self.status_var, wraplength=700).pack(anchor="e")

    def start_capture(self):
        try:
            url = validate_url(self.url_var.get())
            wait_seconds = float(self.wait_var.get())
            if not 0 <= wait_seconds <= 60:
                raise ValueError("زمان انتظار باید بین صفر تا ۶۰ ثانیه باشد.")
        except Exception as exc:
            messagebox.showerror("ورودی نامعتبر", str(exc))
            return

        suggested = "page-structure-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
        output = filedialog.asksaveasfilename(
            title="ذخیره فایل JSON",
            initialfile=suggested,
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
        )
        if not output:
            return

        redact = self.redact_var.get()
        self.run_button.configure(state="disabled")
        self.status_var.set("در حال باز کردن صفحه و استخراج اطلاعات…")

        def worker():
            try:
                data = capture_page(url, wait_seconds, redact)
                Path(output).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                self.root.after(0, lambda: self._done(output, data))
            except Exception as exc:
                error_message = str(exc)
                self.root.after(0, lambda message=error_message: self._failed(message))

        threading.Thread(target=worker, daemon=True).start()

    def _done(self, output: str, data: dict):
        self.run_button.configure(state="normal")
        self.status_var.set(
            f"استخراج تمام شد. تعداد گره‌های DOM: {data['dom']['node_count']} | "
            f"JSONهای تعبیه‌شده: {len(data['embedded_json'])} | "
            f"پاسخ‌های JSON شبکه: {len(data['network_json'])}"
        )
        messagebox.showinfo("استخراج موفق", f"فایل JSON ذخیره شد:\n{output}")

    def _failed(self, error: str):
        self.run_button.configure(state="normal")
        self.status_var.set("استخراج با خطا متوقف شد.")
        messagebox.showerror("خطا در استخراج", error)


def main():
    root = tk.Tk()
    InspectorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
