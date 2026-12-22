# گزارش فاز پنج — ورود پایدار داده، Worker، زمان‌بندی و پایش

## هدف
ساخت مسیر عملیاتی و قابل بازیابی برای تبدیل خروجی Adapterها به داده پایدار PostgreSQL، بدون افزودن وابستگی توزیع‌شده غیرضروری.

## قابلیت‌های پیاده‌سازی‌شده

### ۱. پایگاه داده و صف
- migration سوم: ستون endpoint ثبت‌شده منبع، attributes کسب‌وکار، صف extraction job، schedule، run history، source health و business change history.
- صف دارای وضعیت‌های queued/running/succeeded/failed، زمان اجرا، سقف تلاش، قفل Worker و lease است.
- claim اتمیک با `FOR UPDATE SKIP LOCKED` برای پشتیبانی از چند Worker.
- lease منقضی‌شده به صف برمی‌گردد؛ کار با تلاش تمام‌شده failed می‌شود.
- زمان‌بندی در PostgreSQL نگهداری می‌شود و Worker موعدها را به job تبدیل می‌کند.

### ۲. Ingestion تراکنشی و idempotent
- خروجی batch هر Adapter در یک تراکنش ذخیره می‌شود.
- پیش از ساخت Business، کلید یکتای `(source_id, source_record_id)` بررسی می‌شود؛ اجرای مجدد رکوردی با شناسه Business جدید، Business قبلی را به‌روزرسانی می‌کند.
- فیلدهای null منبع، مقدار قبلی را پاک نمی‌کنند.
- attributes به‌صورت JSONB نگهداری می‌شود.
- شمارنده‌های inserted/updated/unchanged در هر run ذخیره می‌شوند.
- provenance مشاهده‌ها ذخیره می‌شود؛ unique index از ثبت دوباره همان مشاهده جلوگیری می‌کند.
- فقط مقادیر تغییرکرده در `business_change_history` ثبت می‌شوند؛ مقدار قبل/بعد، source و زمان مشاهده مشخص است.

### ۳. Worker و سیاست منبع
- Worker مستقل با شناسه، polling، lease، retry و ثبت نتیجه.
- خطاهای دائمی، خطای قرارداد و منبع تأییدنشده دوباره صف نمی‌شوند.
- خطاهای موقت پس از retry داخلی SDK می‌توانند با backoff در سطح Job دوباره اجرا شوند.
- source_id در Adapter باید با Job برابر باشد.
- اگر Adapter دارای endpoint باشد، endpoint آن باید دقیقاً با endpoint ثبت‌شده و بازبینی‌شده منبع برابر باشد.
- ثبت OSM از CLI، منبع را disabled و بدون reviewed_at درج می‌کند؛ فعال‌سازی خودکار وجود ندارد.

### ۴. پایش
- تاریخچه اجرای هر منبع، وضعیت، زمان، مدت، تعداد رکورد و خطا.
- سلامت منبع، آخرین موفقیت/شکست و شمار شکست‌های متوالی.
- CLI برای نمایش وضعیت و API خواندنی `GET /api/v1/ops/status`.
- جزئیات Business اکنون تاریخچه تغییر فیلدها را نیز برمی‌گرداند.

## فرمان‌های اصلی

```bash
myd-bizdata-jobs register-osm --endpoint https://YOUR-APPROVED-ENDPOINT/api/interpreter --policy-url https://PROVIDER.example/terms
myd-bizdata-jobs enqueue openstreetmap.overpass
myd-bizdata-jobs worker --once
myd-bizdata-jobs worker
myd-bizdata-jobs schedule openstreetmap.overpass --every-seconds 86400
myd-bizdata-jobs status
```

ثبت OSM فقط metadata را اضافه می‌کند و منبع را غیرفعال نگه می‌دارد. پس از بررسی مستقل Terms، مجاز بودن کاربرد تجاری، نرخ و ظرفیت provider، اپراتور باید `enabled=TRUE` و `reviewed_at` را در رجیستری ثبت کند. تنظیم `MYD_OSM_ENDPOINT` باید دقیقاً با `endpoint_url` ذخیره‌شده برابر باشد. متغیرهای bbox و شهر نیز برای Adapter الزامی هستند.

## تست و ممیزی
- تست واحد Worker: موفقیت، شکست دائمی، Adapter غایب و صف خالی.
- تست یکپارچه PostgreSQL: idempotency با شناسه Business جدید، ثبت تاریخچه تغییر و جلوگیری از claim هم‌زمان job.
- تست زمان‌بندی: enqueue یک‌باره schedule موعدرسیده.
- GitHub Actions سرویس PostgreSQL 16 را بالا می‌آورد و migrationهای 0001، 0002 و 0003 را اجرا می‌کند.
- تست‌ها روی Python 3.11، 3.12 و 3.13 اجرا می‌شوند.
- هیچ درخواست زنده به Overpass یا منبع بیرونی در تست‌ها انجام نمی‌شود.

## محدودیت‌های آگاهانه
- Redis/Celery اضافه نشده؛ صف PostgreSQL برای بار اولیه کافی و قابل مشاهده است.
- زمان‌بندی با polling Worker انجام می‌شود؛ برای اجرا شدن schedule باید حداقل یک Worker پیوسته فعال باشد.
- سیاست تعارض چندمنبعی هنوز ساده است: مقدار غیرتهی منبع جدید می‌تواند مقدار موجود را به‌روزرسانی کند. اولویت منبع/اعتماد فیلدها باید در مرحله بعد با قواعد دامنه‌ای پیاده‌سازی شود.
- فیلد null به معنی حذف داده نیست؛ حذف/غیرفعال‌شدن کسب‌وکار از منبع نیازمند سیاست مستقل و شواهد معتبر است.
- endpoint پایش فعلی احراز هویت ندارد؛ پیش از انتشار عمومی باید محافظت شود.
- اتصال دیتابیس عملیاتی کاربر و فعال‌سازی هر endpoint واقعی انجام نشده است.
- مدیریت تعارض دو Worker با lease انجام می‌شود؛ عملیات طولانی‌تر از lease باید lease تمدیدشونده در فاز مقیاس‌پذیری دریافت کند.

## معیارهای خروج
- [x] migration صف، زمان‌بندی، run history، source health و field history
- [x] ذخیره‌سازی تراکنشی و idempotent
- [x] ثبت provenance و تغییرات واقعی
- [x] Worker مستقل و claim اتمیک
- [x] retry و بازیابی lease
- [x] ثبت منبع OSM به‌صورت disabled و endpoint pinning
- [x] CLI برای enqueue، schedule، worker و status
- [x] API پایش و تاریخچه در جزئیات
- [x] تست PostgreSQL واقعی در CI
- [ ] استقرار و اتصال به PostgreSQL عملیاتی
- [ ] بازبینی و فعال‌سازی endpoint مشخص توسط اپراتور
- [ ] سیاست تعارض چندمنبعی و حذف/غیرفعال‌سازی داده
- [ ] احراز هویت endpointهای عملیاتی
