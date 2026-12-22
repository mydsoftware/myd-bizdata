# گزارش فاز چهار — پنل، جست‌وجو، نقشه و خروجی

## هدف
ساخت یک رابط عملیاتی فارسی برای مرور بانک اطلاعات کسب‌وکارها و یک API خواندنی متصل به PostgreSQL، بدون تغییر مدل دامنه و Adapterهای قبلی.

## قابلیت‌های پیاده‌سازی‌شده
- داشبورد واکنش‌گرا با آمار کل کسب‌وکارها، رکوردهای geocoded، تعداد صنف‌ها و شهرها.
- جست‌وجوی نام، دسته‌بندی، شهر، نشانی و تلفن؛ ارقام فارسی/عربی در ورودی جست‌وجو نرمال می‌شوند.
- فیلتر دسته‌بندی، شهر، منطقه، کشور و وضعیت فعال در API؛ فیلترهای دسته‌بندی/شهر/منطقه در رابط کاربری نیز فعال‌اند.
- صفحه‌بندی حداکثر ۱۰۰ رکورد در هر درخواست و مرتب‌سازی با allowlist.
- جزئیات کسب‌وکار همراه با رکوردهای منبع و provenance فیلدها.
- نقشه Leaflet برای نمایش رکوردهای دارای مختصات؛ آدرس tile و attribution از متغیرهای `MAP_TILE_URL` و `MAP_TILE_ATTRIBUTION` دریافت می‌شوند.
- خروجی CSV با UTF-8 BOM و Excel با ستون‌های فارسی.
- سقف خروجی ۱۰٬۰۰۰ رکورد برای جلوگیری از exportهای بسیار بزرگ.
- محافظت در برابر CSV/Excel formula injection و حفظ نوع عددی مختصات.
- Repository مبتنی بر psycopg و queryهای پارامتری.
- migration دوم برای indexهای جست‌وجو، فیلتر و مختصات.
- تست‌های API با fake repository برای تست سریع و تست‌های یکپارچه repository روی PostgreSQL واقعی در CI.
- GitHub Actions سرویس PostgreSQL 16 را بالا می‌آورد، هر دو migration را واقعاً اجرا می‌کند و سپس تست‌های جست‌وجو، فیلتر، جزئیات، provenance، آمار و facetها را روی دیتابیس اجرا می‌کند.

## API
- `GET /` — رابط داشبورد
- `GET /health` — سلامت فرایند API
- `GET /api/v1/stats` — آمار کلی
- `GET /api/v1/facets` — مقادیر دسته‌بندی و شهر
- `GET /api/v1/businesses` — جست‌وجو، فیلتر، صفحه‌بندی و bbox
- `GET /api/v1/businesses/{business_id}` — جزئیات، منابع و provenance
- `GET /api/v1/businesses/export.csv` — خروجی CSV
- `GET /api/v1/businesses/export.xlsx` — خروجی Excel
- `/docs` — مستندات تعاملی OpenAPI

## نصب و اجرا
1. `python -m pip install -e ".[dev]"`
2. اجرای `migrations/0001_initial.sql` و سپس `migrations/0002_dashboard_search_indexes.sql` روی PostgreSQL.
3. تنظیم `DATABASE_URL` با DSN معتبر.
4. اجرای `myd-bizdata --host 127.0.0.1 --port 8000`.
5. بازکردن `http://127.0.0.1:8000`.

## مرزهای عملیاتی و امنیتی
- هیچ داده ساختگی به‌عنوان داده واقعی نمایش داده نمی‌شود؛ بدون DATABASE_URL یا migration، endpointهای داده پاسخ 503 می‌دهند.
- migrationها به‌صورت خودکار هنگام startup اجرا نمی‌شوند.
- اجرای migration روی PostgreSQL واقعی و تست end-to-end با داده واقعی در این فاز انجام نشده است.
- پنل در MVP فعلی احراز هویت/مجوزدهی ندارد و نباید بدون لایه دسترسی در اینترنت عمومی منتشر شود.
- پیش‌فرض توسعه از tile.openstreetmap.org استفاده می‌کند. سرور tile عمومی OSM بدون SLA و ظرفیت محدود دارد؛ برای محصول تجاری/ترافیک بالا باید `MAP_TILE_URL` و attribution یک ارائه‌دهنده مجاز یا زیرساخت self-hosted تنظیم شود. tileهای عمومی نباید bulk-prefetch یا برای استفاده آفلاین دانلود شوند.
- این فاز فقط خواندن/جست‌وجو و export را ارائه می‌کند؛ ویرایش و مدیریت داده، حساب کاربران و اشتراک در فازهای بعد است.

## معیارهای خروج
- [x] رابط فارسی و واکنش‌گرا
- [x] جست‌وجو، فیلتر، مرتب‌سازی و صفحه‌بندی
- [x] نمایش نقشه‌ای رکوردهای دارای مختصات
- [x] نمایش جزئیات و provenance
- [x] CSV و XLSX و محافظت formula injection
- [x] API و repository PostgreSQL
- [x] migration indexها
- [x] تست API با fake repository
- [x] تست واقعی migrationها و Repository روی PostgreSQL 16 در CI
- [ ] اتصال به دیتابیس عملیاتی/محیط استقرار و آزمون end-to-end با داده واقعی
- [ ] احراز هویت و مجوزدهی پیش از استقرار عمومی
