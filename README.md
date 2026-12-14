# دانشگاه شخصی — Personal University

[![CI](https://github.com/rauftrade1387-hash/PersonalUniversity-1.3.1/actions/workflows/ci.yml/badge.svg)](https://github.com/rauftrade1387-hash/PersonalUniversity-1.3.1/actions/workflows/ci.yml)

دانشگاه دیجیتال شخصی **آفلاین** با چهار رشته فعال:

| رشته | کشور | تعداد درس |
|---|---|---|
| حقوق سوریه | Syria | 11 |
| علوم سیاسی بریتانیا | UK | 8 |
| امنیت سایبری و علوم کامپیوتر | USA | 10 |
| مطالعات اطلاعاتی و امنیت ملی | USA | 8 |

> این برنامه ابزار آموزشی شخصی است و **مدرک رسمی اعطا نمی‌کند**.

## دانلود آخرین نسخه (v1.3.1)

| پلتفرم | فایل | حجم |
|---|---|---|
| اندروید (توصیه‌شده) | [PersonalUniversity-1.3.1.apk](../../releases/download/v1.3.1/PersonalUniversity-1.3.1.apk) | ۲۱ مگابایت |
| اندروید — PWA سبک | [PersonalUniversity-android-pwa-1.3.1.zip](../../releases/download/v1.3.1/PersonalUniversity-android-pwa-1.3.1.zip) | ۲۸ کیلوبایت |
| ویندوز | [PersonalUniversity-windows-1.3.1.zip](../../releases/download/v1.3.1/PersonalUniversity-windows-1.3.1.zip) | ۱۰۰ کیلوبایت |

صحت فایل‌ها: [SHA256SUMS.txt](../../releases/download/v1.3.1/SHA256SUMS.txt)

```
da329deb11e87bc919f952a26442c4f54e50bda30f458daccb26ddad76397e72  PersonalUniversity-1.3.1.apk
```

> ویندوز: بستهٔ zip **کد برنامه** است و موتور پایتون را همراه ندارد؛ نصب Python 3.10+ لازم است.

## اجرا

### اندروید — APK (توصیه‌شده)
APK را روی گوشی کپی و نصب کنید (اجازهٔ «نصب از منابع ناشناس»). موتور پایتون داخل خود APK است: **بدون اینترنت، بدون سرور، داده روی گوشی**. پیش‌نیاز: اندروید ۷.۰+ و arm64.

### اندروید — PWA (جایگزین سبک)
پوشهٔ `PersonalUniversity-android/` را میزبانی کنید و در Chrome → «Add to Home screen».

### ویندوز
1. zip را باز کنید.
2. `start.bat` (یا `Personal University.vbs`) را دوبار کلیک کنید.
3. مرورگر روی `http://127.0.0.1:8765` باز می‌شود.

### لینوکس / مک
```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python run.py --port 8765
```

## داده و پشتیبان
- داده در `store/pu.db` (SQLite، WAL) است.
- از صفحهٔ «تنظیمات» پشتیبان بسازید/بازیابی کنید؛ هر پشتیبان checksum SHA-256 دارد.

## امنیت
- پاسخ‌های آزمون در سرور ذخیره و بازسازی می‌شوند؛ کلاینت کلید پاسخ ندارد.
- همهٔ ورودی‌ها اعتبارسنجی می‌شوند و کوئری‌ها پارامتری‌اند؛ رویدادها در `store/audit.log` ثبت می‌شوند.

## ساخت و تست
```bash
python3 tools/build_android.py   # JDK 17 + Android SDK + Gradle
python3 tools/build_dist.py      # بسته‌های ویندوز و PWA
python3 tests/run_tests.py       # سرور روی :8710
```

## مشارکت و امنیت

- راهنمای مشارکت: [CONTRIBUTING.md](CONTRIBUTING.md)
- گزارش آسیب‌پذیری: [SECURITY.md](SECURITY.md)
- تاریخچهٔ نسخه‌ها: [CHANGELOG.md](CHANGELOG.md)
