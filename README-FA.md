# سامانه اطلاع‌رسانی کدال (Codal SMS Hub)

اطلاعیه‌های **کدال** (`codal.ir`) را برای نمادهای منتخب پایش می‌کند، داده‌های کلیدی (تاریخ مجمع، سود نقدی، افزایش سرمایه، سود/زیان هر سهم) را با راستی‌آزمایی متنی استخراج می‌کند، به مدیران بلافاصله پیامک می‌فرستد، پیش‌نویس پیامک سهامداران را در صف تایید انسانی قرار می‌دهد و در صورت فعال بودن، در کانال تلگرام منتشر می‌کند.

- **بک‌اند:** Python 3.11، FastAPI، SQLAlchemy، SQLite (یا PostgreSQL)، APScheduler
- **فرانت‌اند:** React 18، TypeScript، Vite، Tailwind CSS
- **استقرار:** یک کانتینر Docker چندمرحله‌ای روی پورت `8000`

برای مستندات انگلیسی فایل [`README.md`](./README.md) را ببینید.

---

## ساختار ریپازیتوری

```text
codal-sms-hub/
├── backend/
│   ├── app/
│   │   ├── api/            # روترهای REST (auth, dashboard, codal, symbols, announcements, audiences, history, settings)
│   │   ├── services/       # کلاینت کدال، طبقه‌بندی، خواندن HTML/PDF/Excel، استخراج، صف ارسال، زمان‌بندی، تلگرام
│   │   │   └── sms/        # درگاه‌ها: farazsms, ippanel, kavenegar, smsir, melipayamak, sandbox
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py         # اپ FastAPI، هدرهای امنیتی، CORS و سرو فایل‌های استاتیک SPA
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── security.py
│   │   ├── seed.py
│   │   ├── serializers.py
│   │   └── settings_store.py
│   ├── tests/
│   │   └── fixtures/       # PDFهای باینری تست محلی (در ایمیج Docker قرار نمی‌گیرند)
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── components/
│   │   ├── lib/
│   │   └── pages/
│   ├── index.html
│   ├── package.json
│   ├── postcss.config.js
│   ├── tailwind.config.js
│   ├── tsconfig.json
│   └── vite.config.ts
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── liara.json
├── README.md
└── README-FA.md
```

---

## معماری سیستم

1. **جمع‌آوری و استخراج (`codal_client.py`، `pipeline.py`، `content_reader.py`، `extraction.py`)**
   - دریافت اطلاعیه‌های جدید با کنترل نرخ درخواست، retry و تشخیص کپچا.
   - خواندن جداول HTML (`var datasource`)، فایل PDF (خوانش دوگانه با `pdfplumber` و `pypdf`) و فایل اکسل.
   - هیچ عددی حدس زده نمی‌شود؛ مقدارهای مبهم یا تأییدنشده خالی می‌مانند و اطلاعیه به وضعیت «نیاز به بررسی دستی» می‌رود.
2. **صف ارسال و پردازشگر پس‌زمینه (`dispatcher.py`، `jobs.py`)**
   - دو worker مستقل داخل پردازش (`codal-sync` و `sms-send`) تا بررسی کدال باعث توقف ارسال پیامک نشود.
   - ثبت وضعیت هر گیرنده در `MessageLog` پیش و پس از درخواست، همراه با `Idempotency-Key` برای درگاه‌های پشتیبان.
   - به‌دلیل وجود صف ارسال و `APScheduler` در حافظه‌ی همان پردازش، برنامه باید **فقط با یک نمونه (1 Replica)** اجرا شود.
3. **سرو یکپارچه (`main.py`)**
   - اندپوینت‌های `/api/*` با JWT محافظت می‌شوند (به‌جز `/api/health` و `/api/auth/login`).
   - خروجی build فرانت‌اند از مسیر `FRONTEND_DIST` (`/app/frontend/dist`) با محافظت در برابر خروج از مسیر و کش مناسب برای `/assets/*` سرو می‌شود.
   - **حالت تست (Sandbox)** به‌صورت پیش‌فرض روشن است تا پیش از تنظیم درگاه واقعی هیچ پیامکی ارسال نشود.

---

## متغیرهای محیطی

برای اجرای محلی، فایل `.env.example` را با نام `.env` کپی کنید. در لیارا این متغیرها را در بخش **تنظیمات ← متغیرهای محیطی** ثبت کنید.

| متغیر | ضروری | پیش‌فرض | توضیح |
| --- | --- | --- | --- |
| `ADMIN_USERNAME` | بله | `admin` | نام کاربری مدیر |
| `ADMIN_PASSWORD` | بله | *(تصادفی در لاگ)* | رمز قوی یا هش bcrypt (`$2b$...`) |
| `JWT_SECRET_KEY` | بله | *(ساخت خودکار)* | کلید تصادفی حداقل ۳۲ کاراکتر (`openssl rand -hex 32`) |
| `JWT_EXPIRE_HOURS` | خیر | `12` | مدت اعتبار نشست (ساعت) |
| `DATA_DIR` | خیر | `/app/data` | مسیر دیسک پایدار (متصل به دیسک `data` در لیارا) |
| `FRONTEND_DIST` | خیر | `/app/frontend/dist` | مسیر خروجی build فرانت‌اند |
| `DATABASE_URL` | خیر | `sqlite:////app/data/codal_sms.db` | آدرس SQLite (در صورت خالی بودن از `DATA_DIR` ساخته می‌شود) یا PostgreSQL |
| `SQLITE_JOURNAL_MODE` | خیر | `WAL` | در صورت خطای locking روی دیسک روی `DELETE` بگذارید |
| `SMS_PROVIDER` | خیر | `farazsms` | `farazsms`، `ippanel`، `kavenegar`، `smsir`، `melipayamak` |
| `SMS_USERNAME` / `SMS_API_KEY` / `SMS_SENDER` | خیر | `""` | فقط در اولین اجرا خوانده می‌شوند؛ بعداً پنل تنظیمات ملاک است |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | خیر | `""` | تنظیمات اختیاری کانال تلگرام |
| `TELEGRAM_API_BASE` / `TELEGRAM_PROXY` | خیر | `https://api.telegram.org` / `""` | نشانی واسط یا پروکسی HTTP/SOCKS برای سرور ایران |
| `CODAL_PROXY` / `CODAL_MIN_INTERVAL` | خیر | `""` / `1.5` | پروکسی و فاصله‌ی بین درخواست‌های کدال |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | خیر | `""` | سرویس اختیاری `/chat/completions` (خالی = خاموش) |
| `CORS_ORIGINS` | خیر | `""` | دامنه‌های مجاز با ویرگول (بدون `/` انتهایی) در استقرار جداگانه |
| `VITE_API_BASE_URL` | خیر | `""` | آدرس API در زمان build فرانت‌اند (در استقرار جداگانه) |
| `ENABLE_DOCS` | خیر | `false` | فعال‌سازی مستندات `/api/docs` |
| `LOG_LEVEL` | خیر | `INFO` | سطح لاگ بک‌اند |

---

## اجرا با Docker (محلی)

```bash
cp .env.example .env
# مقدارهای ADMIN_PASSWORD و JWT_SECRET_KEY را در .env وارد کنید

docker build -t codal-sms-hub .
docker run --rm --name codal-sms-hub \
  --env-file .env \
  -p 8000:8000 \
  -v "$(pwd)/data:/app/data" \
  codal-sms-hub
```

پس از اجرا: `http://localhost:8000` و بررسی سلامت: `http://localhost:8000/api/health`.

---

## توسعه‌ی محلی بدون Docker

```bash
# ترمینال ۱: بک‌اند
cd backend
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000

# ترمینال ۲: فرانت‌اند
cd frontend
npm install
npm run dev   # http://localhost:5173 (پروکسی /api به 127.0.0.1:8000)
```

اجرای تست‌ها و بررسی نوع‌ها:

```bash
cd backend && python -m pytest
cd frontend && npm run typecheck && npm run build
```

> نکته: تست `backend/tests/test_clients.py` به فایل‌های باینری `decision_word.pdf` و `decision_browser.pdf` در مسیر `backend/tests/fixtures/` اشاره دارد. این فایل‌ها در `.dockerignore` از ایمیج حذف شده‌اند.

---

## استقرار روی لیارا (Docker)

### ۱. ساخت برنامه و دیسک پایدار
1. در [کنسول لیارا](https://console.liara.ir) یک برنامه با پلتفرم **Docker** در **موقعیت ایران** بسازید تا کدال و پنل‌های پیامک در دسترس باشند.
2. در بخش **دیسک‌ها**، دیسکی با نام دقیق **`data`** بسازید (۱ گیگابایت کافی است). فایل `liara.json` این دیسک را به `/app/data` متصل می‌کند.

### ۲. تنظیم متغیرهای محیطی
در **تنظیمات ← متغیرهای محیطی** موارد زیر را ثبت کنید (کلیدها را داخل `liara.json` نگذارید):
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `JWT_SECRET_KEY` (خروجی `openssl rand -hex 32`)
- `DATA_DIR=/app/data`
- `SQLITE_JOURNAL_MODE=WAL`

### ۳. اتصال به گیت‌هاب و دیپلوی

**روش الف: اتصال مستقیم گیت‌هاب در داشبورد لیارا**
1. مطمئن شوید `Dockerfile` و `liara.json` مستقیماً در ریشه‌ی ریپازیتوری هستند.
2. در تنظیمات برنامه در لیارا، حساب گیت‌هاب را متصل کرده، ریپازیتوری و برنچ اصلی (معمولاً `main`) را انتخاب کنید و روی **استقرار** بزنید.

**روش ب: دیپلوی خودکار با GitHub Actions**
توکن API لیارا را با نام `LIARA_API_TOKEN` در **Settings → Secrets and variables → Actions** ریپازیتوری قرار دهید و فایل `.github/workflows/liara.yaml` را بسازید:

```yaml
name: Deploy to Liara
on:
  push:
    branches: [main]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-node@v4
        with:
          node-version: "20"
      - env:
          LIARA_TOKEN: ${{ secrets.LIARA_API_TOKEN }}
        run: |
          npm install -g @liara/cli
          liara deploy --app YOUR_LIARA_APP_NAME --api-token="$LIARA_TOKEN" --no-app-logs
```

**روش ج: استقرار دستی با Liara CLI**
```bash
npm install -g @liara/cli
liara login
liara deploy --app YOUR_LIARA_APP_NAME
```

مقدار `build.location` در `liara.json` روی `germany` قرار دارد تا دانلود پکیج‌های `npm` و `pip` بدون محدودیت انجام شود (اجرای نهایی برنامه در ایران است). در صورت مشکل در سرور بیلد آلمان، آن را روی `iran` بگذارید.

---

## درگاه‌های پیامک پشتیبانی‌شده

| پنل | اطلاعات لازم | گزارش تحویل |
| --- | --- | --- |
| فراز اس‌ام‌اس (`farazsms`) | کلید API، شماره خط | دارد |
| IPPanel (`ippanel`) | کلید API، شماره خط | دارد |
| کاوه‌نگار (`kavenegar`) | کلید API، شماره خط | دارد |
| SMS.ir (`smsir`) | کلید API، شماره خط | دارد |
| ملی‌پیامک / فراپیامک (`melipayamak`) | نام کاربری، رمز/کلید، شماره خط | در خود پنل |

---

## رفع اشکال سریع

| مشکل | راه‌حل |
| --- | --- |
| خطای `database is locked` | `SQLITE_JOURNAL_MODE=DELETE` را تنظیم و برنامه را ری‌استارت کنید |
| پاک شدن داده‌ها پس از دیپلوی | دیسک `data` ساخته یا به `/app/data` متصل نشده است |
| خطای اتصال به کدال | موقعیت اجرای برنامه باید ایران باشد یا `CODAL_PROXY` تنظیم شود |
| محدودیت نرخ کدال (429/کپچا) | `CODAL_MIN_INTERVAL` یا بازه‌ی بررسی خودکار را افزایش دهید |
| عدم دسترسی به تلگرام | در تنظیمات ← تلگرام، نشانی واسط یا پروکسی وارد کنید |
| فراموشی رمز ورود | `ADMIN_PASSWORD` را در متغیرهای محیطی عوض کرده و برنامه را ری‌استارت کنید |
