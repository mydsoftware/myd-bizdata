# گزارش فاز دو — Extractor SDK

## هدف
تعریف قرارداد مشترک برای ساخت و اجرای Adapterهای مستقل، بدون وابستگی اجباری به Scrapy، Playwright یا کتابخانه HTTP خاص.

## اجزای پیاده‌سازی‌شده
- `Extractor`: قرارداد structural برای Adapterهای async.
- `ExtractionContext`: منبع تأییدشده، شناسه اجرای یکتا، زمان شروع و metadata.
- `ExtractedRecord`: اتصال Business استاندارد به BusinessSource.
- `ExtractionReport`: گزارش نتیجه، تعداد رکورد، تعداد تلاش و مدت اجرا.
- `ExtractionRunner`: دروازه منبع، کنترل نرخ، retry و اعتبارسنجی خروجی.
- `AsyncRateLimiter`: حداقل فاصله میان شروع درخواست‌ها؛ از طریق `context.rate_limiter.acquire()` در اختیار Adapter قرار می‌گیرد تا پیش از تک‌تک درخواست‌های شبکه فراخوانی شود.
- `RetryPolicy`: exponential backoff با سقف مشخص و allowlist خطاهای قابل retry.
- خطاهای متمایز برای خطای موقت، دائمی، قرارداد Adapter و منبع تأییدنشده.
- نمونه Adapter بدون شبکه در `examples/demo_adapter.py`.
- تست‌های async برای مسیر موفق، review gate، retry، خطای دائمی، خروجی نامعتبر و محدودیت نرخ.

## قرارداد Adapter
هر Adapter باید:
1. شناسه ثابت `source_id` داشته باشد که با رجیستری منبع منطبق باشد.
2. متد async به نام `extract(context)` ارائه کند.
3. مجموعه‌ای از `ExtractedRecord` برگرداند.
4. برای هر Business، رکورد منبع با همان business_id و source_id بسازد.
5. خطاهای موقت را با `RetryableExtractionError` و خطاهای دائمی را با `PermanentExtractionError` مشخص کند.

## سیاست‌های ایمنی و کیفیت
- Adapter ثبت‌نشده یا فاقد `enabled=True` و `reviewed_at` پیش از اجرا مسدود می‌شود.
- Retry فقط برای خطاهای صریحاً retryable انجام می‌شود؛ خطاهای دائمی مانند منع دسترسی تکرار نمی‌شوند.
- نتیجه هر تلاش تا موفقیت کامل همان batch نگه داشته نمی‌شود؛ در نتیجه خروجی ناقص تلاش ناموفق به caller تحویل نمی‌شود.
- runner قبل از تحویل گزارش، منبع هر رکورد و اعتبار Business را کنترل می‌کند.
- SDK عمداً CAPTCHA، احراز هویت، paywall یا کنترل‌های ضدربات را دور نمی‌زند.
- SDK هیچ درخواست شبکه‌ای انجام نمی‌دهد؛ Adapter مسئول تعامل مجاز با منبع است.

## محدودیت‌ها و تصمیم‌های آگاهانه
- قرارداد فعلی batch-based است؛ برای منابع بسیار حجیم، streaming/checkpoint در فاز اتوماسیون و Worker بررسی می‌شود.
- rate limiter فعلاً درون‌پردازه‌ای و به‌ازای هر source در هر Runner است؛ Adapter باید آن را برای هر درخواست فراخوانی کند. محدودسازی چندپردازه‌ای/چندسروری به صف توزیع‌شده موکول است.
- timeout، circuit breaker، persistent run history و telemetry خارجی در این فاز اضافه نشده‌اند.
- هیچ Adapter زنده یا اتصال به منبع واقعی ساخته نشده است.

## تست و معیار خروج
- [x] تست‌های قرارداد، review gate، retry، خطاهای دائمی، خروجی نامعتبر و rate limiter اضافه شدند.
- [x] workflow شامل اجرای core و SDK روی Python 3.11، 3.12 و 3.13 و compileall است.
- [x] اجرای واقعی GitHub Actions — Run #39
- [x] Python 3.11: نصب پکیج، ۲۸ تست و compileall موفق
- [x] Python 3.12: نصب پکیج، ۲۸ تست و compileall موفق
- [x] Python 3.13: نصب پکیج، ۲۸ تست و compileall موفق

**وضعیت پذیرش:** پیاده‌سازی و CI فاز دو موفق است. هیچ Adapter زنده یا منبع واقعی در این فاز فعال نشده است.

## ورودی فاز سه
ساخت Adapterهای اولیه فقط برای منابع عمومی و مجاز؛ اولویت با منابعی است که Terms، مجوز و attribution آنها روشن و ثبت‌شده باشد.
