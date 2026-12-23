# ابزار چندسکویی استخراج ساختار صفحه و JSON

این ابزار یک snapshot ساختاریافته از صفحه‌ای که مجاز به بررسی آن هستید تولید می‌کند. قرارداد پایه JSON در Windows و Android یکسان است؛ روش capture متناسب با سیستم‌عامل فرق می‌کند.

## انتخاب محیط اجرا
- **Windows:** رابط دسکتاپ Tkinter و Chromium از طریق Playwright؛ استخراج DOM، JSON تعبیه‌شده و پاسخ‌های JSON مربوط به XHR/Fetch همان مبدأ.
- **Android / Termux:** bookmarklet در مرورگر موبایل؛ استخراج DOM فعلی، metadata، لینک‌ها، فرم‌ها، JSON تعبیه‌شده و HTML. فایل مستقیماً در Downloads ذخیره می‌شود. راهنما و فایل‌ها در tools/page-json-inspector-android/README.fa.md هستند.

هر دو نسخه از schema_version=1.0 و فیلدهای پایه یکسان استفاده می‌کنند. نسخه Android به‌دلیل محدودیت مرورگر موبایل، پاسخ‌های قبلی XHR/Fetch را ثبت نمی‌کند و network_json آن خالی است؛ این تفاوت در tool.platform و capture_notes روشن می‌شود.

## قابلیت‌های نسخه Windows
- مشخصات صفحه، metadata و canonical
- DOM درختی شامل تگ، ویژگی‌های مهم، متن مستقیم، مسیر CSS و فرزندان
- متن قابل‌مشاهده، لینک‌ها و ساختار فرم‌ها (بدون مقدار فیلدها)
- JSONهای تعبیه‌شده و پاسخ‌های JSON درخواست‌های XHR/Fetch همان مبدأ
- خطاهای JavaScript و HTML رندرشده با سقف حجم
- پوشاندن پیش‌فرض مقادیر حساس

## محدوده و حریم خصوصی
- فقط URLهای HTTP و HTTPS پذیرفته می‌شوند.
- هیچ ورود، کلیک، ارسال فرم یا دور زدن CAPTCHA، محدودیت نرخ، paywall یا کنترل ضدربات انجام نمی‌شود.
- کوکی‌ها، هدرهای احراز هویت، localStorage و sessionStorage ذخیره نمی‌شوند.
- خروجی ممکن است شامل محتوای شخصیِ قابل‌مشاهده باشد؛ پیش از ارسال فایل آن را بازبینی کنید.

## نصب در Windows
    cd tools\\page-json-inspector
    py -3.14 -m venv .venv
    .\\.venv\\Scripts\\Activate.ps1
    python -m pip install -r requirements.txt
    python -m playwright install chromium
    python app.py

در صورت نیاز به mirror:
    python -m pip install -i https://mirror-pypi.runflare.com/simple -r requirements.txt

## Android / Termux
راهنمای نصب bookmarklet، ذخیره JSON و اعتبارسنجی فایل:
tools/page-json-inspector-android/README.fa.md

## قرارداد خروجی
فیلدهای پایه عبارت‌اند از: schema_version, tool, captured_at, page, metadata, dom, visible_text, links, forms, embedded_json, network_json, javascript_errors, html_snapshot, html_truncated.

این ابزار crawler یا Adapter نیست و به دیتابیس/صف MYD BizData یا مخزن Divar Browser وابستگی ندارد.
