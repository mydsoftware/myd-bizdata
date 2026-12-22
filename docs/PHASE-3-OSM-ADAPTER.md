# گزارش فاز سه — Adapter اولیه OpenStreetMap

## هدف و دامنه
در این مرحله نخستین Adapter واقعی برای داده‌های مکانی کسب‌وکارها با استفاده از OpenStreetMap و Overpass API افزوده شد. Adapter مستقل از Scrapy و کتابخانه HTTP خاص است و از قرارداد async فاز دو پیروی می‌کند.

## پیاده‌سازی
- `src/myd_bizdata/adapters/osm.py`: ساخت منبع، اعتبارسنجی endpoint و bbox، تولید Overpass QL محدود به محدوده، ارسال POST با User-Agent مشخص، تبدیل عناصر OSM به Business و BusinessSource.
- `src/myd_bizdata/adapters/__init__.py`: صادرات عمومی Adapter.
- `tests/test_osm_adapter.py`: تست قرارداد، تبدیل، provenance، hash، bbox، فیلتر عناصر ناقص، review gate و رفتار HTTP 429.

## سیاست منبع و محدودیت عملیاتی
- مجوز داده: Open Database License 1.0 (ODbL).
- Attribution: `© OpenStreetMap contributors` همراه با لینک صفحه کپی‌رایت/مجوز.
- مجوز داده OSM و شرایط سرویس‌دهنده Overpass دو موضوع مستقل هستند. ساخت منبع به‌صورت پیش‌فرض `enabled=False` و `reviewed_at=None` است.
- برای فعال‌سازی باید اپراتور endpoint، شرایط استفاده، اجازه استفاده تجاری در صورت نیاز، سقف مصرف و سیاست نگهداری داده را بررسی کند و سپس منبع تأییدشده را به رجیستری بدهد.
- endpoint پیش‌فرض عمومی hard-code نشده است. سرور اصلی `overpass-api.de` برای بار تجاری/تکرارشونده مناسب نیست؛ استفاده تجاری باید به سرویس‌دهنده‌ای با اجازه روشن یا نمونه self-hosted منتقل شود.
- درخواست‌ها در هر نمونه Adapter با قفل async سریالی می‌شوند و از مسیر rate limiter فاز دو عبور می‌کنند؛ User-Agent هویت برنامه را اعلام می‌کند. برای جلوگیری از هم‌پوشانی بین پردازه‌ها/سرورها باید یک worker فعال برای endpoint در نظر گرفته شود؛ rate limiter فعلی توزیع‌شده نیست.
- پاسخ HTTP 429 و 406 در Adapter به‌عنوان خطای دائمی برای جلوگیری از retry خودکار و فشار بیشتر روی endpoint متوقف می‌شود. اپراتور باید سرویس را متوقف، سیاست را بررسی و پیش از اجرای مجدد cooldown اعلام‌شده را رعایت کند.
- query با bbox محدود، فهرست کلیدهای allowlist و سقف تعداد عناصر تولید می‌شود؛ هیچ جست‌وجوی جهانی یا پیمایش بی‌مرز وجود ندارد.

## مدل داده و provenance
- هر عنصر دارای نام و شناسه OSM معتبر به Business تبدیل می‌شود.
- شناسه رکورد منبع از نوع/شناسه OSM ساخته می‌شود و URL مستقیم عنصر ثبت می‌گردد.
- hash SHA-256 از JSON خام هر عنصر برای کنترل تغییرات بعدی نگهداری می‌شود.
- برای هر فیلد استخراج‌شده FieldProvenance با source_id، observed_at، source_record_id، source_url و license_id ثبت می‌شود.
- عناصر فاقد نام یا شناسه معتبر حذف می‌شوند؛ عناصر فاقد مختصات قابل نگهداری‌اند ولی مختصات جعل نمی‌شود.
- فیلدهای تماس فقط از تگ‌های عمومی OSM خوانده می‌شوند.

## تست و محدودیت
تست‌ها کاملاً mock/offline هستند و هیچ درخواست شبکه‌ای به سرویس OSM یا Overpass ارسال نمی‌کنند. اجرای واقعی migration، ذخیره در PostgreSQL و آزمون endpoint عملیاتی در این فاز انجام نشده است. تا زمان بررسی و ثبت شرایط سرویس‌دهنده، Adapter برای اجرا در محیط عملیاتی فعال نیست.

## مراجع رسمی
- OSM Copyright & Licence: https://www.openstreetmap.org/copyright
- OSMF Attribution Guidelines: https://osmfoundation.org/wiki/Licence/Attribution_Guidelines
- Overpass API usage guidance: https://wiki.openstreetmap.org/wiki/Overpass_API
- Overpass public instance policy/limitations: https://dev.overpass-api.de/overpass-doc/en/preface/commons.html

## معیارهای خروج
- [x] Adapter مستقل و قابل‌پیکربندی
- [x] رعایت Source Registry review gate
- [x] ثبت ODbL و attribution
- [x] ثبت provenance سطح فیلد و hash رکورد خام
- [x] bbox محدود و tag allowlist
- [x] User-Agent اختصاصی و rate limiter
- [x] توقف محافظه‌کارانه در 429/406
- [x] تست‌های آفلاین و mock
- [ ] اجرای واقعی endpoint پس از تأیید شرایط سرویس‌دهنده
- [ ] ذخیره‌سازی و آزمون migration PostgreSQL
- [ ] Adapter دوم از یک دایرکتوری صنفی با مجوز مستقل
