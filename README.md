# MYD BizData

پلتفرم مستقل گردآوری، استانداردسازی، اعتبارسنجی و ارائه داده‌های عمومی کسب‌وکارها.

## هدف محصول
MYD BizData یک محصول داده‌محور و قابل تجاری‌سازی است؛ نه یک اسکریپر عمومی. هر بازار یا منبع از طریق استخراج‌کننده مستقل به هسته مشترک داده متصل می‌شود. منشأ، مجوز، زمان مشاهده و کیفیت داده باید قابل ردیابی باشد.

## اصول پایه
- استقلال Adapterها: خرابی یا تغییر یک منبع نباید سایر منابع را متوقف کند.
- اولویت با APIها و منابع رسمی و مجاز؛ استخراج وب فقط در چهارچوب مجوز و شرایط استفاده منبع.
- ثبت provenance برای هر داده و حتی‌الامکان برای هر فیلد.
- رعایت نرخ درخواست، کش، backoff و شناسایی شفاف کلاینت.
- تفکیک مجوز نرم‌افزار از مجوز داده.
- عدم دور زدن احراز هویت، paywall، CAPTCHA یا کنترل‌های ضدربات.
- عدم جمع‌آوری اطلاعات شخصی غیرضروری.

## معماری هدف
- هسته: Python، مدل داده استاندارد، نرمال‌سازی، رفع تکرار، اعتبارسنجی و ثبت تغییرات.
- استخراج: Scrapy برای HTTP crawling؛ Playwright فقط برای منابع مجاز و واقعاً نیازمند مرورگر.
- داده: PostgreSQL؛ افزونه PostGIS برای داده‌های مکانی.
- API: FastAPI.
- اجرای پس‌زمینه: ابتدا workerهای ساده و قابل مشاهده؛ افزودن Redis/Celery فقط با اثبات نیاز.
- استقرار: Docker پس از تثبیت مسیر توسعه.

## وضعیت توسعه
- [x] ایجاد مخزن مستقل
- [x] ممیزی مستندات و مجوزهای اولیه منابع مرجع
- [x] تست واحد و compileall هسته روی Python 3.11، 3.12 و 3.13 در GitHub Actions
- [x] اجرای هر دو migration و تست Repository روی PostgreSQL 16 در GitHub Actions (۳ نسخه Python)
- [ ] تثبیت تصمیم‌های فنی نهایی
- [x] فاز یک: Business Data Core و CI موفق روی Python 3.11 تا 3.13
- [x] فاز دو: پیاده‌سازی Extractor SDK و افزودن تست‌های async
- [x] تأیید CI فاز دو روی Python 3.11، 3.12 و 3.13 (۲۸ تست و compileall موفق در هر نسخه)
- [x] فاز سه: Adapter اولیه OpenStreetMap پیاده‌سازی شد؛ CI سه نسخه موفق؛ فعال‌سازی endpoint عملیاتی منوط به بررسی مستقل سیاست سرویس‌دهنده است
- [x] فاز چهار: پنل فارسی، API جست‌وجو، فیلتر صنف/شهر/منطقه، نقشه، جزئیات و خروجی CSV/XLSX؛ تست‌های PostgreSQL واقعی در CI
- [x] فاز پنج: ingestion تراکنشی و idempotent، صف و زمان‌بندی PostgreSQL، Worker مستقل، تاریخچه تغییرات، سلامت منبع و CLI؛ تست PostgreSQL واقعی در CI
- [ ] فاز شش: اتصال داده آگهی‌های دیوار، Job چندکلمه‌ای و وضعیت تماس؛ در حال اجرا و وابسته به نمونه JSON واقعی و مسیر مجاز شماره

## هسته داده (فاز یک)
- مدل استاندارد کسب‌وکار و شناسه UUID
- منشأ داده در سطح فیلد و ارتباط رکوردهای منبع
- رجیستری منبع با دروازه بررسی مجوز و شرایط استفاده
- نرمال‌سازی فارسی/عربی، اعتبارسنجی و fingerprint قطعی تکراری‌ها
- schema اولیه PostgreSQL و تست‌های واحد

جزئیات: [گزارش فاز یک](docs/PHASE-1-CORE.md)

## Extractor SDK (فاز دو)
- قرارداد async و مستقل از کتابخانه برای Adapterها
- اجرای کنترل‌شده با review gate منبع، rate limit و retry محدود
- اعتبارسنجی رکوردهای خروجی و گزارش هر اجرا
- نمونه Adapter بدون شبکه و تست‌های async

جزئیات: [گزارش فاز دو](docs/PHASE-2-EXTRACTOR-SDK.md)

## کاتالوگ منابع داده

فهرست منابع بازار ایران، وضعیت مجوز/دسترسی، اولویت توسعه و دروازه فعال‌سازی: [کاتالوگ منابع داده ایران](docs/SOURCE-CATALOG-IRAN.md)

## اسناد
- [گزارش ممیزی فاز صفر](docs/PHASE-0-AUDIT.md)
- [تصمیم‌های معماری](docs/ARCHITECTURE-DECISIONS.md)

## وضعیت مجوز
مجوز پروژه عمداً تا تعیین تکلیف مدل انتشار و اثر مجوز داده‌های ثالث انتخاب نشده است. هیچ مجوز متن‌بازی برای داده‌های استخراج‌شده به‌صورت خودکار فرض نمی‌شود.

## زبان مستندات
مستندات پروژه فارسی هستند؛ نام‌های فنی و شناسه‌های کد به شکل استاندارد انگلیسی نگه داشته می‌شوند.

## Adapter اولیه OpenStreetMap (فاز سه)

- Adapter مستقل مبتنی بر Overpass با محدوده جغرافیایی محدود (bbox) و کلیدهای تگ allowlist
- تبدیل عناصر OSM به Business و BusinessSource همراه با provenance سطح فیلد و hash رکورد خام
- ثبت ODbL و attribution؛ منبع به‌صورت پیش‌فرض غیرفعال است تا شرایط endpoint جداگانه بررسی شود
- User-Agent اختصاصی، قفل درخواست درون Adapter، rate limiter مشترک SDK و توقف محافظه‌کارانه روی HTTP 429/406
- تست‌ها کاملاً mock/offline هستند و به endpoint عمومی درخواست نمی‌فرستند

جزئیات: [گزارش فاز سه](docs/PHASE-3-OSM-ADAPTER.md)

## پنل جست‌وجو و دایرکتوری (فاز چهار)

- پنل فارسی و واکنش‌گرا با آمار بانک اطلاعات
- جست‌وجوی نام، دسته‌بندی، تلفن، نشانی و شهر؛ فیلتر دسته‌بندی/شهر/منطقه و صفحه‌بندی
- نمایش نقشه‌ای رکوردهای دارای مختصات و نمایش جزئیات به همراه منابع و provenance
- API مبتنی بر FastAPI و Repository مبتنی بر PostgreSQL
- خروجی CSV با UTF-8 BOM و Excel با سقف ۱۰٬۰۰۰ رکورد و محافظت در برابر فرمول‌های تزریقی
- migration افزوده برای indexهای جست‌وجو و فیلتر

### اجرای محلی

1. نصب وابستگی‌ها: `python -m pip install -e ".[dev]"`
2. اجرای migrationهای `migrations/0001_initial.sql` و سپس `migrations/0002_dashboard_search_indexes.sql` روی PostgreSQL.
3. اجرای migration سوم `migrations/0003_ingestion_automation.sql` پس از دو migration قبلی.
4. تنظیم متغیر محیطی `DATABASE_URL` با DSN اتصال PostgreSQL. برای نقشه در محیط production، `MAP_TILE_URL` و `MAP_TILE_ATTRIBUTION` را با مقادیر ارائه‌دهنده مجاز خود تنظیم کنید.
5. اجرا: `myd-bizdata --host 127.0.0.1 --port 8000`
6. بازکردن `http://127.0.0.1:8000`؛ مستندات API در `/docs`.

این نسخه داده آزمایشی یا fallback ساختگی ندارد. بدون DATABASE_URL یا migration، endpointهای داده پاسخ 503 می‌دهند. CI هر سه migration را روی PostgreSQL 16 اجرا و تست‌های یکپارچه Repository و ingestion را انجام می‌دهد؛ اتصال به دیتابیس عملیاتی کاربر هنوز انجام نشده است. پنل برای استقرار عمومی هنوز به احراز هویت، کنترل دسترسی و سیاست حریم خصوصی نیاز دارد؛ این موارد در فاز تجاری‌سازی انجام می‌شوند. آدرس tile و Attribution قابل پیکربندی‌اند؛ پیش‌فرض OSM فقط برای توسعه و مصرف سبک است. برای سرویس تجاری باید provider مجاز یا tile server مستقل تنظیم شود.

جزئیات پیاده‌سازی: [گزارش فاز چهار](docs/PHASE-4-DASHBOARD.md)

## ورود داده، صف و پایش (فاز پنج)

فاز پنج مسیر نوشتن امن داده را اضافه می‌کند: Worker خروجی Adapter تأییدشده را در یک تراکنش PostgreSQL ذخیره می‌کند؛ شناسه رکورد منبع برای اجرای مجدد پایدار است و از ساخت Business تکراری جلوگیری می‌کند. فقط فیلدهای غیرتهی منبع مقدار موجود را به‌روزرسانی می‌کنند؛ تغییرات واقعی همراه با منبع و زمان مشاهده در `business_change_history` ثبت می‌شوند.

### نصب/اجرای Worker

1. ابتدا migration سوم را اجرا کنید. صف، زمان‌بندی، تاریخچه اجرا و سلامت منابع در PostgreSQL نگهداری می‌شوند؛ Redis و Celery در نسخه پایه لازم نیستند.
2. برای ثبت metadata منبع OSM، آن را با endpoint و صفحه شرایط استفاده provider ثبت کنید. این فرمان منبع را عمداً غیرفعال نگه می‌دارد:

   `myd-bizdata-jobs register-osm --endpoint https://YOUR-APPROVED-OVERPASS-ENDPOINT/api/interpreter --policy-url https://PROVIDER.example/terms`

3. شرایط استفاده، ظرفیت، مجاز بودن کاربرد تجاری و محدودیت نرخ endpoint را مستقل بررسی کنید. فقط پس از بررسی انسانی، رکورد منبع را با endpoint دقیق ثبت‌شده فعال کنید:

   `UPDATE source_registry SET enabled=TRUE, reviewed_at=NOW() WHERE source_id='openstreetmap.overpass' AND endpoint_url='https://YOUR-APPROVED-OVERPASS-ENDPOINT/api/interpreter';`

4. تنظیمات محیطی Worker باید دقیقاً با endpoint ثبت‌شده مطابقت داشته باشند: `MYD_OSM_ENDPOINT`، `MYD_OSM_SOUTH`، `MYD_OSM_WEST`، `MYD_OSM_NORTH`، `MYD_OSM_EAST` و `MYD_OSM_CITY`. کشور با `MYD_OSM_COUNTRY_CODE` اختیاری است.
5. اجرای فوری: `myd-bizdata-jobs enqueue openstreetmap.overpass`
6. اجرای Worker یک‌باره: `myd-bizdata-jobs worker --once`؛ اجرای پیوسته: `myd-bizdata-jobs worker`.
7. زمان‌بندی نمونه روزانه: `myd-bizdata-jobs schedule openstreetmap.overpass --every-seconds 86400`. Worker پیوسته موعدها را به صف تبدیل می‌کند.
8. پایش وضعیت: `myd-bizdata-jobs status` یا `GET /api/v1/ops/status`.

**نکات عملیاتی:** منبع تأییدنشده یا Adapter با source_id/endpoint نامنطبق fail-closed می‌شود. صف با `FOR UPDATE SKIP LOCKED`، lease و retry کنترل می‌شود. migrationها هنگام startup خودکار اجرا نمی‌شوند. endpoint پایش در نسخه فعلی احراز هویت ندارد؛ API را بدون لایه دسترسی در اینترنت عمومی منتشر نکنید. CI فقط از mockها استفاده می‌کند و درخواست زنده به Overpass نمی‌فرستد.

جزئیات: [گزارش فاز پنج](docs/PHASE-5-INGESTION.md)

## فاز شش — استخراج آگهی‌های دیوار

طراحی اولیه، ممیزی Divar Browser و بررسی دسترسی‌های رسمی دیوار ثبت شده است. Adapter دیوار مستقل خواهد بود و آگهی را از موجودیت کسب‌وکار جدا نگه می‌دارد. منبع تا زمان تثبیت schema ورودی JSON و روش مجاز تماس غیرفعال می‌ماند.

جزئیات: [گزارش فاز شش](docs/PHASE-6-DIVAR.md)
