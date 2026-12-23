# نسخه Android / Termux

این نسخه برای مرورگر موبایل طراحی شده و به Chromium دسکتاپ یا Playwright نیاز ندارد. استخراج در همان تب و مبدأ صفحه با یک bookmarklet انجام می‌شود؛ فایل JSON مستقیماً در پوشه Downloads مرورگر ذخیره خواهد شد.

## قابلیت‌ها
- استخراج metadata، canonical، لینک‌ها و ساختار فرم‌ها بدون مقادیر واردشده
- DOM درختی با CSS selector، ویژگی‌ها، متن مستقیم و وضعیت نمایش
- متن قابل‌مشاهده و HTML رندرشده (با سقف حجم)
- JSON-LD و اسکریپت‌های JSON تعبیه‌شده
- پوشاندن پیش‌فرض شماره تلفن، ایمیل، کلیدهای حساس و query parameterهای حساس
- خروجی با قرارداد پایه schema_version=1.0 مشترک با نسخه Windows
- بدون ورود خودکار، کلیک، ارسال فرم یا دور زدن CAPTCHA و کنترل دسترسی

## محدودیت مهم اندروید
Bookmarklet فقط وضعیت فعلی صفحه را می‌بیند. پاسخ‌های XHR/Fetch که پیش از اجرای آن دریافت شده‌اند در دسترس نیستند؛ بنابراین network_json در این نسخه خالی است. برای capture شبکه از ابتدای بارگذاری، بعداً می‌توان یک userscript اختیاری و جداگانه اضافه کرد؛ این قابلیت را نباید با استخراج فعلی اشتباه گرفت.

## نصب و اجرا
۱. ابزارهای پایه را نصب و شاخه آماده را دریافت کنید:

    pkg update
    pkg install git python
    git clone --depth 1 --branch tool/page-json-inspector-cross-platform https://github.com/mydsoftware/myd-bizdata.git
    cd myd-bizdata/tools/page-json-inspector-android

۲. در Termux فضای ذخیره‌سازی مشترک را فعال کنید:
   
    termux-setup-storage

۳. فایل capture_bookmarklet.js را کپی کنید. در صورت نصب برنامه Termux:API و بسته آن، می‌توانید از دستور termux-clipboard-set < capture_bookmarklet.js استفاده کنید؛ در غیر این صورت محتوای فایل را با cat capture_bookmarklet.js نمایش دهید و کپی کنید. این فایل یک URL از نوع javascript: است، نه فایل جاوااسکریپت معمولی.

۴. در مرورگر موبایل یک Bookmark جدید بسازید:
- نام: MYD Page JSON Inspector
- آدرس: تمام محتوای فایل capture_bookmarklet.js

اگر مرورگر هنگام ذخیره، پیشوند javascript: را حذف کرد، هنگام ویرایش Bookmark آن را دوباره در ابتدای آدرس قرار دهید. بعضی مرورگرها اجرای bookmarklet را محدود می‌کنند؛ در آن مرورگر از یک مرورگر سازگار با bookmarklet استفاده کنید.

۵. صفحه‌ای را که مجاز به بررسی آن هستید باز کنید، سپس Bookmark ساخته‌شده را اجرا کنید. فایل JSON در Downloads ذخیره می‌شود.

۶. برای بررسی فایل در Termux:
   
    pkg install python
    python ~/storage/shared/Download/validate_capture.py ~/storage/shared/Download/page-structure-....json

فایل validate_capture.py در همان پوشه مخزن موجود است. مسیر واقعی فایل خروجی را به دستور اعتبارسنجی بدهید.


## روش جایگزین برای Kiwi Browser (پیشنهادی)

اگر Bookmarklet در مرورگر اجرا نشد یا صفحه فقط Reload شد، از افزونه محلی استفاده کنید:
`kiwi-extension/README.fa.md`

این افزونه از `activeTab` و `chrome.scripting` استفاده می‌کند و اجرای آن از پنجره افزونه انجام می‌شود؛ دیگر نیازی به اجرای URL طولانی `javascript:` از نوار آدرس نیست. فایل ZIP افزونه را از Artifacts اجرای CI دریافت کنید؛ در Kiwi به Extensions بروید، Developer mode را روشن کنید و گزینه `+ (from .zip/.crx/.user.js)` را بزنید. راهنمای کامل در `kiwi-extension/README.fa.md` است.

## قرارداد خروجی
ساختار top-level با نسخه Windows مشترک است: schema_version, tool, captured_at, page, metadata, dom, visible_text, links, forms, embedded_json, network_json, javascript_errors, html_snapshot و html_truncated.

فیلدهای مخصوص محیط در tool.platform و capture_notes ثبت می‌شوند. تفاوت قابلیت‌ها صریح است و داده شبکه ساختگی تولید نمی‌شود.

## حریم خصوصی و استفاده مجاز
- هیچ cookie، هدر احراز هویت، localStorage یا sessionStorage خوانده یا ذخیره نمی‌شود.
- مقادیر ورودی فرم‌ها جمع‌آوری نمی‌شوند.
- پوشاندن داده حساس فعال است و در این نسخه گزینه خاموش‌کردن آن وجود ندارد.
- فقط صفحاتی را بررسی کنید که اجازه دسترسی و بررسی آن‌ها را دارید. خروجی را پیش از اشتراک‌گذاری بازبینی کنید.
