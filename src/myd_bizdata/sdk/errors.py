"""خطاهای استاندارد چرخه اجرای Adapter."""


class ExtractionError(Exception):
    """پایه خطاهای قابل‌شناسایی در SDK."""


class RetryableExtractionError(ExtractionError):
    """خطای موقتی که تکرار اجرای Adapter برای آن مجاز است."""


class PermanentExtractionError(ExtractionError):
    """خطای دائمی؛ مانند پاسخ منع دسترسی یا پیکربندی نامعتبر."""


class SourceNotApprovedError(ExtractionError):
    """منبع در رجیستری ثبت نشده یا بررسی مجوز آن تکمیل نشده است."""


class AdapterContractError(ExtractionError):
    """خروجی Adapter با قرارداد مشترک SDK سازگار نیست."""


class ExtractionFailed(ExtractionError):
    def __init__(self, source_id: str, attempts: int, cause: Exception) -> None:
        self.source_id = source_id
        self.attempts = attempts
        self.cause = cause
        super().__init__(
            f"استخراج منبع {source_id!r} پس از {attempts} تلاش ناموفق ماند: {cause}"
        )
