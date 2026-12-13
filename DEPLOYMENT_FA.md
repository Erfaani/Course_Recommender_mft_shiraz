# راهنمای استقرار روی VPS

این راهنما سامانه پیشنهاد دوره مجتمع فنی تهران شیراز را روی یک سرور مجازی (VPS) تازه بالا می‌آورد. همه دستورها با فایل‌های همین مخزن (`docker-compose.yml`، `.env.example` و `deploy/`) هماهنگ‌اند. دستورها را به ترتیب اجرا کنید.

> **قرارداد این راهنما:** هر جا `recommender.example.com` آمده، دامنه خودتان را بگذارید. دستورهای روی سرور از پوشه `/opt/mft-recommender` اجرا می‌شوند.

## فهرست

1. [نیازمندی‌های سرور](#۱-نیازمندیهای-سرور)
2. [سیستم‌عامل پیشنهادی](#۲-سیستمعامل-پیشنهادی)
3. [اتصال SSH و کاربر امن](#۳-اتصال-ssh-و-کاربر-امن)
4. [به‌روزرسانی اولیه، فایروال و Swap](#۴-بهروزرسانی-اولیه-فایروال-و-swap)
5. [نصب Docker](#۵-نصب-docker)
6. [نصب Docker Compose](#۶-نصب-docker-compose)
7. [ساخت پوشه پروژه](#۷-ساخت-پوشه-پروژه)
8. [دریافت کد از گیت‌هاب](#۸-دریافت-کد-از-گیتهاب)
9. [ساخت فایل `.env` تولید](#۹-ساخت-فایل-env-تولید)
10. [تنظیم دامنه و DNS](#۱۰-تنظیم-دامنه-و-dns)
11. [Reverse proxy (nginx)](#۱۱-reverse-proxy-nginx)
12. [ساخت imageها](#۱۲-ساخت-imageها)
13. [راه‌اندازی سرویس‌ها](#۱۳-راهاندازی-سرویسها)
14. [Migrationها](#۱۴-migrationها)
15. [فایل‌های static](#۱۵-فایلهای-static)
16. [کاربر مدیر و همگام‌سازی اول دوره‌ها](#۱۶-کاربر-مدیر-و-همگامسازی-اول-دورهها)
17. [فعال‌کردن HTTPS](#۱۷-فعالکردن-https)
18. [بررسی سلامت](#۱۸-بررسی-سلامت)
19. [دیدن لاگ‌ها](#۱۹-دیدن-لاگها)
20. [راه‌اندازی دوباره سرویس‌ها](#۲۰-راهاندازی-دوباره-سرویسها)
21. [به‌روزرسانی بعد از commit جدید](#۲۱-بهروزرسانی-بعد-از-commit-جدید)
22. [پشتیبان‌گیری و بازگردانی پایگاه‌داده](#۲۲-پشتیبانگیری-و-بازگردانی-پایگاهداده)
23. [پشتیبان‌گیری از فایل‌ها و volumeها](#۲۳-پشتیبانگیری-از-فایلها-و-volumeها)
24. [عیب‌یابی](#۲۴-عیبیابی)
25. [پایش RAM، CPU و دیسک](#۲۵-پایش-ram-cpu-و-دیسک)

---

## ۱. نیازمندی‌های سرور

| منبع | حداقل | پیشنهادی | توضیح |
|---|---|---|---|
| CPU | ۲ هسته | ۲ تا ۴ هسته | ساخت بردار (embedding) روی CPU انجام می‌شود |
| RAM | ۲ گیگابایت + ۲ گیگابایت Swap | ۴ گیگابایت | API با مدل زبانی بارگذاری‌شده حدود ۶۰۰ تا ۸۰۰ مگابایت مصرف می‌کند |
| دیسک | ۱۵ گیگابایت | ۲۵ گیگابایت SSD | image بک‌اند حدود ۲ گیگابایت است (PyTorch CPU + مدل) |
| شبکه | IP ثابت عمومی | | پورت‌های ۸۰ و ۴۴۳ باید باز باشند |

سرویس‌ها و سقف حافظه هر کدام (در `docker-compose.yml`):

| سرویس | کار | سقف RAM | سقف CPU |
|---|---|---|---|
| `postgres` | پایگاه‌داده | 512M | 1.0 |
| `redis` | فقط شمارنده‌های محدودیت نرخ | 96M | 0.25 |
| `api` | Django + مدل embedding | 1536M | 1.5 |
| `scheduler` | همگام‌سازی شبانه با سایت مجتمع | 1536M | 1.0 |
| `web` | Next.js | 320M | 0.5 |
| `nginx` | reverse proxy و HTTPS | 64M | 0.5 |
| `certbot` | تمدید گواهی (پس از فعال‌کردن HTTPS) | 128M | 0.25 |

این سقف‌ها حداکثرند، نه مصرف دائمی. مصرف واقعی در حالت عادی بسیار کمتر است (بخش ۲۵).

هیچ سرویس پولی یا کلید API لازم نیست. مدل زبانی (`paraphrase-multilingual-MiniLM-L12-v2`) هنگام ساخت image دانلود و داخل آن ذخیره می‌شود و در زمان اجرا به اینترنت نیازی ندارد.

## ۲. سیستم‌عامل پیشنهادی

**Ubuntu Server 24.04 LTS** (یا 22.04 LTS). دستورهای این راهنما برای Ubuntu نوشته شده‌اند. Debian 12 هم با همین دستورها کار می‌کند (به‌جای `ubuntu` در آدرس مخزن Docker بنویسید `debian`).

## ۳. اتصال SSH و کاربر امن

از رایانه خودتان:

```bash
ssh root@SERVER_IP
```

یک کاربر غیر root بسازید و به آن دسترسی sudo بدهید:

```bash
adduser deploy
usermod -aG sudo deploy
```

اگر کلید SSH دارید، آن را برای کاربر جدید کپی کنید (روی رایانه خودتان):

```bash
ssh-copy-id deploy@SERVER_IP
```

پس از اینکه مطمئن شدید ورود با کلید کار می‌کند، ورود root و رمز عبور را ببندید. روی سرور فایل `/etc/ssh/sshd_config` را ویرایش کنید:

```text
PermitRootLogin no
PasswordAuthentication no
```

و سرویس را دوباره بارگذاری کنید:

```bash
sudo systemctl reload ssh
```

> قبل از بستن نشست فعلی، در یک ترمینال دیگر با `ssh deploy@SERVER_IP` امتحان کنید که ورود کار می‌کند.

از این به بعد با کاربر `deploy` وارد شوید.

## ۴. به‌روزرسانی اولیه، فایروال و Swap

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install git curl ca-certificates ufw unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
sudo timedatectl set-timezone Asia/Tehran
```

فایروال: فقط SSH، HTTP و HTTPS باز باشند. PostgreSQL و Redis هیچ پورتی روی سرور باز نمی‌کنند، پس نیازی به قانون برای آن‌ها نیست.

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

> Docker پورت‌هایی را که خودش منتشر می‌کند (اینجا فقط ۸۰ و ۴۴۳ برای nginx) مستقیم در iptables باز می‌کند و ufw آن‌ها را نمی‌بندد. به همین دلیل در `docker-compose.yml` هیچ سرویسی جز nginx پورت منتشر نمی‌کند.

**Swap** (روی سرورهای ۲ تا ۴ گیگابایتی لازم است؛ ساخت image و اولین بارگذاری مدل حافظه زیادی می‌خواهند):

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf
sudo sysctl --system
```

## ۵. نصب Docker

از مخزن رسمی Docker:

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker deploy
```

یک بار خارج و دوباره وارد شوید تا عضویت در گروه `docker` اعمال شود، سپس:

```bash
docker run --rm hello-world
```

> **اگر سرور در ایران است:** ممکن است دسترسی به Docker Hub، PyPI، `download.pytorch.org` یا Hugging Face محدود باشد. دو راه دارید:
> 1. در `/etc/docker/daemon.json` یک registry mirror داخلی که ارائه‌دهنده سرورتان معرفی می‌کند تنظیم کنید و `sudo systemctl restart docker` بزنید.
> 2. imageها را روی رایانه دیگری بسازید و منتقل کنید (بخش ۱۲، «ساخت روی رایانه دیگر»).

## ۶. نصب Docker Compose

Compose نسخه ۲ به‌صورت افزونه `docker-compose-plugin` در مرحله قبل نصب شد. بررسی:

```bash
docker compose version
```

> در این راهنما همیشه `docker compose` (با فاصله) استفاده می‌شود، نه `docker-compose` قدیمی.

## ۷. ساخت پوشه پروژه

```bash
sudo mkdir -p /opt/mft-recommender
sudo chown deploy:deploy /opt/mft-recommender
```

## ۸. دریافت کد از گیت‌هاب

```bash
git clone https://github.com/Erfaani/Course_Recommender_mft_shiraz.git /opt/mft-recommender
cd /opt/mft-recommender
```

اگر مخزن خصوصی است، یک Deploy key (فقط‌خواندنی) در تنظیمات مخزن گیت‌هاب اضافه کنید و با آدرس SSH (`git@github.com:Erfaani/Course_Recommender_mft_shiraz.git`) clone کنید.

## ۹. ساخت فایل `.env` تولید

```bash
cp .env.example .env
chmod 600 .env
```

سه رمز قوی بسازید:

```bash
openssl rand -base64 48   # برای SECRET_KEY
openssl rand -base64 24   # برای POSTGRES_PASSWORD
openssl rand -base64 18   # برای FIRST_ADMIN_PASSWORD
```

سپس `.env` را با `nano .env` ویرایش کنید. مقدارهایی که **حتماً** باید عوض شوند:

| متغیر | مقدار |
|---|---|
| `DOMAIN` | `recommender.example.com` (بدون `https://`) |
| `ALLOWED_HOSTS` | همان دامنه |
| `CORS_ORIGINS` | `https://recommender.example.com` |
| `SECRET_KEY` | خروجی اول `openssl` |
| `POSTGRES_PASSWORD` | خروجی دوم |
| `FIRST_ADMIN_EMAIL` | ایمیل مدیر |
| `FIRST_ADMIN_PASSWORD` | خروجی سوم |

برای اولین راه‌اندازی این‌ها را **همان‌طور که هست** بگذارید (در بخش ۱۷ عوض می‌شوند):

```text
NGINX_SITE=http
HTTPS_ENABLED=false
#COMPOSE_PROFILES=tls
```

نکته‌ها:

- اگر هر کدام از `SECRET_KEY`، `POSTGRES_PASSWORD` یا `FIRST_ADMIN_PASSWORD` هنوز با `CHANGE_ME` شروع شود، API در حالت production **عمداً بالا نمی‌آید**.
- فایل `.env` هرگز نباید commit شود (در `.gitignore` هست).
- هیچ کلید API در `.env` لازم نیست و هیچ متغیری با پیشوند `NEXT_PUBLIC_` حاوی راز نیست؛ فقط `NEXT_PUBLIC_API_URL=/api` به مرورگر می‌رسد.
- `POSTGRES_PASSWORD` را **پیش از اولین اجرا** تعیین کنید. Postgres رمز را فقط هنگام ساخت اولیه volume می‌خواند؛ عوض‌کردن آن بعداً در `.env` کافی نیست (بخش ۲۴).

## ۱۰. تنظیم دامنه و DNS

در پنل DNS دامنه یک رکورد A بسازید:

| نوع | نام | مقدار | TTL |
|---|---|---|---|
| A | `recommender` (یا `@` برای خود دامنه) | `SERVER_IP` | 300 |

اگر سرور IPv6 دارد یک رکورد AAAA هم اضافه کنید. بررسی (چند دقیقه تا چند ساعت طول می‌کشد):

```bash
dig +short recommender.example.com
```

باید IP سرور را برگرداند. تا این کار انجام نشده، گرفتن گواهی HTTPS ممکن نیست.

> **اگر پشت CDN (مثل Cloudflare یا ابرآروان) هستید:** در `.env` مقدار `TRUSTED_PROXY_COUNT=2` بگذارید تا محدودیت نرخ بر اساس IP واقعی کاربر حساب شود، و برای صدور گواهی اول، پروکسی CDN را موقتاً خاموش کنید.

## ۱۱. Reverse proxy (nginx)

nginx داخل Compose اجرا می‌شود و تنها سرویسی است که پورت باز می‌کند. پیکربندی‌اش در مخزن است و نیازی به نصب nginx روی خود سرور نیست:

| فایل | کار |
|---|---|
| `deploy/nginx/nginx.conf` | تنظیمات اصلی: gzip، محدودیت نرخ، سقف حجم درخواست (۱ مگابایت)، کش کاتالوگ |
| `deploy/nginx/templates/http.conf.template` | سایت روی HTTP، برای شروع و صدور گواهی |
| `deploy/nginx/templates/https.conf.template` | سایت روی HTTPS با هدایت خودکار HTTP به HTTPS |
| `deploy/nginx/snippets/security-headers.conf` | هدرهای امنیتی (CSP، HSTS روی HTTPS، nosniff و ...) |
| `deploy/nginx/snippets/app-locations.conf` | مسیرها: `/api/` به Django، بقیه به Next.js |

متغیر `NGINX_SITE` در `.env` تعیین می‌کند کدام قالب استفاده شود و `DOMAIN` داخل آن قرار می‌گیرد.

محدودیت‌های نرخ به‌ازای هر IP:

| مسیر | محدودیت nginx | محدودیت Django |
|---|---|---|
| `/api/v1/recommendations` | ۳۰ در دقیقه (burst ۱۰) | `THROTTLE_RECOMMEND=30/min` |
| ورود، ثبت‌نام، تمدید توکن | ۱۰ در دقیقه (burst ۵) | `THROTTLE_AUTH=20/min` |
| بقیه | ۳۰۰ در دقیقه (burst ۶۰) | پاسخ‌ها: `THROTTLE_WRITE=240/min` |

درخواست بیش از حد پاسخ `429` می‌گیرد.

## ۱۲. ساخت imageها

```bash
cd /opt/mft-recommender
docker compose build
```

اولین ساخت بسته به سرعت اینترنت ۱۰ تا ۳۰ دقیقه طول می‌کشد (دانلود PyTorch نسخه CPU و مدل). image بک‌اند فقط یک بار ساخته می‌شود و `api` و `scheduler` هر دو از همان استفاده می‌کنند.

**ساخت روی رایانه دیگر** (وقتی سرور به منابع دانلود دسترسی ندارد). روی رایانه‌ای با Docker و دسترسی کامل، در پوشه مخزن:

```bash
docker compose build
docker save mft-recommender-backend:latest mft-recommender-web:latest | gzip > mft-images.tar.gz
scp mft-images.tar.gz deploy@SERVER_IP:/opt/mft-recommender/
```

و روی سرور:

```bash
cd /opt/mft-recommender
gunzip -c mft-images.tar.gz | docker load
docker pull postgres:17-alpine && docker pull redis:7-alpine && docker pull nginx:1.27-alpine
```

> `NEXT_PUBLIC_API_URL` هنگام ساخت داخل کد مرورگر قرار می‌گیرد. مقدار پیش‌فرض `/api` به دامنه وابسته نیست، پس image ساخته‌شده روی هر دامنه‌ای کار می‌کند.

## ۱۳. راه‌اندازی سرویس‌ها

```bash
docker compose up -d
docker compose ps
```

ترتیب بالا آمدن خودکار است: `postgres` و `redis` → `api` (migration، seed و بارگذاری مدل؛ تا ۳ دقیقه) → `scheduler` و `web` → `nginx`. صبر کنید تا ستون STATUS همه سرویس‌ها `healthy` شود:

```bash
watch -n 5 docker compose ps
```

(با `Ctrl+C` خارج شوید.)

## ۱۴. Migrationها

**خودکار:** سرویس `api` در هر بار شروع `migrate` و `seed_data` را اجرا می‌کند (`RUN_MIGRATIONS=1`). سرویس `scheduler` این کار را نمی‌کند تا دو فرایند هم‌زمان روی یک migration نروند.

اجرای دستی یا بررسی:

```bash
docker compose exec api python manage.py showmigrations
docker compose exec api python manage.py migrate
```

> قبل از به‌روزرسانی‌ای که migration دارد، از پایگاه‌داده پشتیبان بگیرید (بخش ۲۲).

## ۱۵. فایل‌های static

`collectstatic` هنگام **ساخت image** اجرا می‌شود و فایل‌ها (فقط برای Django Admin) با whitenoise از داخل همان image سرو می‌شوند؛ کاری لازم نیست. فایل‌های Next.js هم داخل image `web` هستند. سایت آپلود کاربر ندارد و تصویرهای دوره‌ها از خود سایت مجتمع (`mftshiraz.ir`) نمایش داده می‌شوند.

## ۱۶. کاربر مدیر و همگام‌سازی اول دوره‌ها

**مدیر:** در اولین شروع، کاربری با `FIRST_ADMIN_EMAIL` و `FIRST_ADMIN_PASSWORD` ساخته می‌شود. ورود به داشبورد مدیریت: `https://recommender.example.com/admin`.

یک مدیر دیگر هم می‌توانید بسازید:

```bash
docker compose exec api python manage.py createsuperuser
```

**دوره‌ها:** پایگاه‌داده در ابتدا خالی است. همگام‌سازی شبانه ساعت ۳ بامداد (به وقت تهران) خودکار انجام می‌شود، ولی بار اول را دستی اجرا کنید. این کار دوره‌ها را از سایت مجتمع می‌خواند و بردارشان را می‌سازد (چند دقیقه):

```bash
docker compose exec scheduler python manage.py sync_courses
```

بررسی:

```bash
docker compose exec api python manage.py shell -c "from catalog.models import Course; print(Course.objects.count())"
curl -s http://localhost/health -H "Host: recommender.example.com"
```

در خروجی `/health` مقدار `courses_indexed` باید نزدیک `courses_active` باشد. API فهرست جدید را خودش از دیسک بارگذاری می‌کند و نیازی به راه‌اندازی دوباره نیست.

## ۱۷. فعال‌کردن HTTPS

پیش‌نیاز: DNS به سرور اشاره کند (بخش ۱۰) و سایت روی `http://recommender.example.com` باز شود.

**۱. صدور گواهی** (ایمیل خودتان را بگذارید):

```bash
docker compose run --rm --entrypoint certbot certbot certonly --webroot -w /var/www/certbot -d recommender.example.com --email you@example.com --agree-tos --no-eff-email
```

**۲. تغییر `.env`:**

```text
NGINX_SITE=https
HTTPS_ENABLED=true
COMPOSE_PROFILES=tls
CORS_ORIGINS=https://recommender.example.com
```

`HTTPS_ENABLED=true` کوکی‌ها را `Secure` می‌کند.

**۳. اعمال:**

```bash
docker compose up -d
```

این کار `nginx` و `api` را با تنظیمات جدید دوباره می‌سازد و سرویس `certbot` را برای تمدید خودکار (دو بار در روز بررسی) بالا می‌آورد. nginx هر ۱۲ ساعت پیکربندی را دوباره بارگذاری می‌کند تا گواهی تمدیدشده را بردارد.

**بررسی:**

```bash
curl -I http://recommender.example.com      # باید 301 به https بدهد
curl -I https://recommender.example.com     # باید 200 بدهد
docker compose run --rm --entrypoint certbot certbot renew --dry-run
```

## ۱۸. بررسی سلامت

| آدرس | چه چیزی را بررسی می‌کند |
|---|---|
| `https://DOMAIN/nginx-health` | خود nginx |
| `https://DOMAIN/health` | Django، پایگاه‌داده و تعداد دوره‌های فعال و ایندکس‌شده |
| `docker compose ps` | وضعیت healthcheck همه سرویس‌ها |

```bash
curl -s https://recommender.example.com/health
docker compose ps
```

نمونه پاسخ سالم `/health`:

```json
{"status": "ok", "version": "1.0.0", "environment": "production", "database": true, "vector_store": true, "embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "llm_provider": "local", "courses_active": 132, "courses_indexed": 132}
```

healthcheckها: `api` آدرس `/health` را می‌خواند، `web` مسیر داخلی `/api/health` خودش را، و `scheduler` هر دقیقه یک فایل heartbeat را به‌روز می‌کند که اگر بیش از ۳ دقیقه کهنه شود، سرویس unhealthy می‌شود.

## ۱۹. دیدن لاگ‌ها

```bash
docker compose logs -f api            # لاگ زنده API
docker compose logs --tail 200 scheduler
docker compose logs -f nginx          # درخواست‌ها (JSON)
docker compose logs --since 1h        # همه سرویس‌ها، یک ساعت اخیر
```

لاگ‌ها به‌صورت خودکار چرخانده می‌شوند (هر سرویس حداکثر ۳ فایل ۱۰ مگابایتی)، پس دیسک را پر نمی‌کنند. لاگ‌های API در قالب JSON هستند (`LOG_JSON=true`).

## ۲۰. راه‌اندازی دوباره سرویس‌ها

```bash
docker compose restart api            # یک سرویس
docker compose restart                # همه
docker compose up -d                  # پس از تغییر .env یا docker-compose.yml
docker compose down                   # توقف همه (داده‌ها در volumeها می‌مانند)
```

> `docker compose down -v` **volumeها و کل پایگاه‌داده را پاک می‌کند**. فقط وقتی بزنید که واقعاً همین را می‌خواهید.

همه سرویس‌ها `restart: unless-stopped` دارند، پس پس از ری‌استارت سرور خودشان بالا می‌آیند.

## ۲۱. به‌روزرسانی بعد از commit جدید

```bash
cd /opt/mft-recommender
./scripts/backup-db.sh
git pull
docker compose build
docker compose up -d
docker compose ps
```

`api` در شروع migrationهای جدید را اعمال می‌کند. پاک‌کردن imageهای قدیمی:

```bash
docker image prune -f
```

**اگر `EMBEDDING_MODEL` عوض شده باشد،** بردارهای قبلی با مدل جدید قابل مقایسه نیستند و باید همه دوباره ساخته شوند:

```bash
docker compose exec scheduler python manage.py reindex --force
```

**بازگشت به نسخه قبل:**

```bash
git log --oneline -5
git checkout <commit-قبلی>
docker compose build && docker compose up -d
```

(اگر نسخه جدید migration داشته، قبل از برگشت پایگاه‌داده را هم از پشتیبان بازگردانید.)

## ۲۲. پشتیبان‌گیری و بازگردانی پایگاه‌داده

**پشتیبان دستی:**

```bash
cd /opt/mft-recommender
chmod +x scripts/backup-db.sh
./scripts/backup-db.sh
```

فایل در `backups/db-تاریخ-ساعت.dump` ذخیره می‌شود و ۱۴ نسخه آخر نگه داشته می‌شوند.

**پشتیبان خودکار هر شب ساعت ۲:۳۰** (قبل از همگام‌سازی ساعت ۳):

```bash
crontab -e
```

و این خط را اضافه کنید:

```text
30 2 * * * cd /opt/mft-recommender && ./scripts/backup-db.sh >> backups/backup.log 2>&1
```

**نسخه‌ای بیرون از سرور هم نگه دارید**؛ پشتیبان روی همان دیسک در برابر خرابی سرور محافظت نمی‌کند. روی رایانه خودتان:

```bash
scp deploy@SERVER_IP:/opt/mft-recommender/backups/db-*.dump ./
```

**بازگردانی** (مقدار `mft` و `mft_recommender` را اگر در `.env` عوض کرده‌اید تغییر دهید):

```bash
docker compose stop api scheduler
docker compose exec -T postgres pg_restore -U mft -d mft_recommender --clean --if-exists --no-owner < backups/db-20261213-023000.dump
docker compose start api scheduler
docker compose exec scheduler python manage.py reindex
```

دستور آخر ایندکس بردارها را با دوره‌های بازگردانده‌شده هماهنگ می‌کند.

## ۲۳. پشتیبان‌گیری از فایل‌ها و volumeها

| volume | محتوا | پشتیبان لازم است؟ |
|---|---|---|
| `postgres_data` | پایگاه‌داده | بله، با `backup-db.sh` (بخش ۲۲)، نه با کپی پوشه |
| `vector_store` | ایندکس FAISS | نه؛ با `manage.py reindex` از پایگاه‌داده ساخته می‌شود |
| `letsencrypt` | گواهی‌های HTTPS | اختیاری؛ در صورت از دست رفتن دوباره صادر می‌شود |
| `certbot_www`، `nginx_cache` | موقت | نه |

مدل زبانی داخل image است و پشتیبان نمی‌خواهد. سایت آپلود کاربر (media) ندارد. فایل `.env` را جداگانه و در جای امن (مثلاً مدیر رمز) نگه دارید:

```bash
docker run --rm -v mft-recommender_letsencrypt:/data -v "$PWD/backups":/backup alpine tar czf /backup/letsencrypt.tar.gz -C /data .
```

## ۲۴. عیب‌یابی

| نشانه | علت محتمل | راه‌حل |
|---|---|---|
| `api` بالا نمی‌آید و در لاگ `CHANGE_ME` یا `SECRET_KEY` دیده می‌شود | راز پیش‌فرض در `.env` | بخش ۹ |
| `api` مدت زیادی `starting` می‌ماند | بارگذاری مدل یا کمبود RAM | `docker compose logs api`؛ Swap را بررسی کنید (بخش ۴) |
| `password authentication failed` | `POSTGRES_PASSWORD` پس از ساخت volume عوض شده | رمز قبلی را برگردانید، یا با `docker compose exec postgres psql -U mft -d mft_recommender -c "ALTER USER mft PASSWORD 'رمز-جدید';"` رمز را در پایگاه‌داده هم عوض کنید |
| خطای `400 Bad Request` | دامنه در `ALLOWED_HOSTS` نیست | `.env` را اصلاح و `docker compose up -d` |
| خطای CORS یا CSRF در مرورگر | `CORS_ORIGINS` با آدرس سایت (http/https) یکی نیست | `.env` را اصلاح و `docker compose up -d` |
| ورود مدیر کار نمی‌کند فقط روی HTTP | کوکی Secure روی HTTP | تا قبل از HTTPS، `HTTPS_ENABLED=false` باشد |
| nginx بالا نمی‌آید: `cannot load certificate` | `NGINX_SITE=https` پیش از صدور گواهی | `NGINX_SITE=http`، `docker compose up -d`، سپس بخش ۱۷ |
| certbot خطای `unauthorized` / `connection` می‌دهد | DNS هنوز منتشر نشده یا پورت ۸۰ بسته است | `dig`، `sudo ufw status`، خاموش کردن موقت پروکسی CDN |
| پاسخ `429` | محدودیت نرخ | طبیعی است؛ در صورت نیاز `THROTTLE_*` را بالا ببرید و اگر پشت CDN هستید `TRUSTED_PROXY_COUNT=2` |
| `502 Bad Gateway` | `api` یا `web` هنوز آماده نیست یا از کار افتاده | `docker compose ps` و `docker compose logs api web` |
| پیشنهادها فقط بر اساس قواعد است و `courses_indexed` صفر است | ایندکس ساخته نشده | `docker compose exec scheduler python manage.py reindex` |
| همگام‌سازی خطای اتصال می‌دهد | دسترسی سرور به `mftshiraz.ir` | `docker compose exec scheduler python -c "import urllib.request; print(urllib.request.urlopen('https://mftshiraz.ir', timeout=10).status)"` |
| سرویسی با `OOMKilled` متوقف شده | کمبود حافظه | `docker inspect --format '{{.State.OOMKilled}}' <container>`؛ Swap اضافه کنید یا سرور را ارتقا دهید |
| `bad interpreter` در لاگ بک‌اند | پایان خط ویندوزی در اسکریپت | image را دوباره بسازید؛ Dockerfile این را خودکار اصلاح می‌کند |

دسترسی مستقیم به پایگاه‌داده (فقط از داخل سرور؛ از بیرون باز نیست):

```bash
docker compose exec postgres psql -U mft -d mft_recommender
```

## ۲۵. پایش RAM، CPU و دیسک

```bash
docker stats --no-stream          # مصرف هر سرویس
free -h                           # RAM و Swap کل سرور
df -h /                           # فضای دیسک
docker system df                  # فضای imageها، volumeها و cache ساخت
uptime                            # بار CPU
```

مصرف اندازه‌گیری‌شده در حالت عادی (پس از بارگذاری مدل، بدون ترافیک سنگین):

| سرویس | حالت عادی | اوج (اولین همگام‌سازی کامل) |
|---|---|---|
| `api` | ~۷۴۰ مگابایت | ~۷۶۰ مگابایت |
| `scheduler` | ~۶۵ مگابایت | ~۱۱۰۰ مگابایت (هنگام ساخت بردارها) |
| `postgres` | ~۶۰ مگابایت | ~۶۵ مگابایت |
| `web` | ~۵۰ مگابایت | ~۵۰ مگابایت |
| `nginx` | ~۱۳ مگابایت | |
| `redis` | ~۶ مگابایت | |
| **جمع** | **حدود ۹۵۰ مگابایت** | **حدود ۲ گیگابایت** |

این عددها با `docker stats` روی همین پیکربندی و ۱۳۷ دوره فعال اندازه‌گیری شده‌اند. پاسخ یک درخواست پیشنهاد کامل (با نقشه‌راه) از پشت nginx حدود ۰٫۶ ثانیه طول کشید. دیسک: image بک‌اند حدود ۲٫۲ گیگابایت (PyTorch و کتابخانه‌ها ۱٫۶ گیگابایت، مدل ۴۶۰ مگابایت)، image فرانت حدود ۳۳۰ مگابایت، ایندکس بردارها کمتر از ۱ مگابایت.

نکته‌ها:

- بیشترین مصرف مال `api` است، چون مدل embedding در حافظه می‌ماند. هر worker اضافه gunicorn (`GUNICORN_WORKERS`) یک نسخه دیگر از مدل بارگذاری می‌کند (حدود ۵۰۰ مگابایت)؛ برای ترافیک بیشتر اول `GUNICORN_THREADS` را بالا ببرید.
- `scheduler` در حالت عادی کم مصرف است و فقط هنگام ساخت بردارها (شبانه) برای چند دقیقه مدل را در یک فرایند جدا بارگذاری می‌کند و پس از آن حافظه آزاد می‌شود.
- پاک‌سازی دوره‌ای فضای Docker:

```bash
docker image prune -f
docker builder prune -f --filter until=168h
```
