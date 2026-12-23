# افزونه Kiwi برای Android

این افزونه جایگزین bookmarklet است؛ کد capture را با مجوز `activeTab` و از طریق `chrome.scripting` در تب فعال اجرا می‌کند. به ورود، کوکی‌ها، localStorage، ارسال فرم یا دور زدن CAPTCHA دسترسی نمی‌گیرد.

## نصب در Kiwi

1. پوشه `kiwi-extension` را روی گوشی دریافت و از حالت فشرده خارج کنید؛ ساختار پوشه باید شامل `manifest.json`، `popup.html`، `popup.js` و `capture.js` باشد.
2. در Kiwi آدرس `kiwi://extensions` را باز کنید.
3. Developer mode را فعال کنید.
4. گزینه Load unpacked را بزنید و خود پوشه `kiwi-extension` را انتخاب کنید.
5. صفحه آگهی موردنظر را باز کنید.
6. از منوی Extensions افزونه MYD Page JSON Inspector را باز کنید و «استخراج و ذخیره JSON» را بزنید.
7. فایل با نام `page-structure-*.json` در Downloads ذخیره می‌شود.

اگر نسخه Kiwi گزینه Load unpacked را ارائه نمی‌کند، این روش در آن نسخه قابل نصب نیست؛ از نصب APK یا افزونه ناشناس خودداری کنید.

## محدودیت‌ها

- فقط DOM رندرشده و JSONهای تعبیه‌شده در صفحه را ثبت می‌کند.
- پاسخ‌های XHR/Fetch قبلی را ثبت نمی‌کند.
- فیلدهای حساس و شماره تلفن/ایمیل طبق منطق redaction پوشانده می‌شوند.
- برای هر صفحه باید کاربر خودش افزونه را اجرا کند.
