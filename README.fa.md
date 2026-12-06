<div dir="rtl">

[فارسی](README.fa.md) | [English](README.md) | [تغییرات نسخه](CHANGELOG.md) | [مستندات API](API.md)

<p align="center">
  <picture>
    <img alt="Over-Panel" src="./media/logo.png" width="220">
  </picture>
</p>

<div align="center">

# Over-Panel

**یک پنل وب پیشرفته و سریع • ساخته شده بر روی هسته Xray-Core**  
**مجهز به تانل گیمینگ Over-Tun v6.0، سیستم Smart Direct، پورتال نمایندگی و شخصی‌سازی زنده ساب**

[![Release](https://img.shields.io/github/v/release/ibooplay/Over-Panel.svg?style=flat-square&color=e2be5b)](https://github.com/ibooplay/Over-Panel/releases)
[![Downloads](https://img.shields.io/github/downloads/ibooplay/Over-Panel/total.svg?style=flat-square&color=38bdf8)](https://github.com/ibooplay/Over-Panel/releases)
[![Stars](https://img.shields.io/github/stars/ibooplay/Over-Panel.svg?style=flat-square&color=34d399)](https://github.com/ibooplay/Over-Panel/stargazers)
[![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-a78bfa.svg?style=flat-square)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-@it4ebii-26A5E4.svg?style=flat-square&logo=telegram&logoColor=white)](https://t.me/it4ebii)

</div>

> **سلب مسئولیت:** این پروژه صرفاً جهت مدیریت شبکه، یادگیری و ارتباطات شخصی توسعه داده شده است. لطفاً از آن برای مقاصد غیرقانونی استفاده نکنید. مسئولیت نحوه استفاده بر عهده کاربر است.

**اگر این پروژه برای شما مفید بود، با دادن یک ستاره از توسعه آن حمایت کنید** :star2:

**USDT (TRC20):** `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz`

---

## نصب و ارتقا سریع

دستور زیر را با دسترسی `root` روی سرور اجرا کنید:

<div dir="ltr">

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh)
```

</div>

برای آپدیت نسخه فعلی (با حفظ کامل دیتابیس، کاربران و تنظیمات):

<div dir="ltr">

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh)
```

</div>

---

## گواهی SSL و چنددامنه

<details>
  <summary>برای جزئیات دریافت گواهی SSL و تنظیم دامنه کلیک کنید</summary>

### ۱. استودیوی Domains & SSL (داخل پنل)

در **Over-Panel** می‌توانید برای هر بخش دامنه و گواهی SSL مجزا تنظیم کنید:

- دامنه اختصاصی **پنل مدیریت**
- دامنه مجزا برای **لینک‌های سابسکریپشن**
- دامنه اختصاصی **پورتال نمایندگی (`/reseller`)**
- دامنه **ربات فروش** و **درگاه پرداخت**

### ۲. دریافت خودکار SSL با ACME (حین نصب یا از ترمینال)

1. اطمینان حاصل کنید که رکورد `A` دامنه به آی‌پی سرور متصل است و پورت `80` آزاد می‌باشد.
2. حین اجرای `install.sh` گزینه **Let's Encrypt** را انتخاب کنید یا دستور `over-panel` را در ترمینال اجرا نمایید.
3. گواهی‌ها در مسیر `/root/cert/<your-domain>/` ذخیره و به‌صورت خودکار روی پنل ست می‌شوند.

### ۳. دریافت دستی با Certbot

<div dir="ltr">

```sh
apt-get install certbot -y
certbot certonly --standalone --agree-tos --register-unsafely-without-email -d yourdomain.com
certbot renew --dry-run
```

</div>

</details>

---

## نصب و ارتقا دستی

<details>
  <summary>برای جزئیات نصب دستی از طریق Release کلیک کنید</summary>

#### مراحل اجرا

1. دانلود آخرین نسخه بسته فشرده از گیت‌هاب:

<div dir="ltr">

```sh
ARCH=$(uname -m)
case "${ARCH}" in
  x86_64|amd64) OP_ARCH="amd64" ;;
  aarch64|arm64) OP_ARCH="arm64" ;;
  *) echo "Unsupported arch: ${ARCH}"; exit 1 ;;
esac

wget -O over-panel-linux-${OP_ARCH}.tar.gz \
  https://github.com/ibooplay/Over-Panel/releases/latest/download/over-panel-linux-${OP_ARCH}.tar.gz
```

</div>

2. استخراج فایل‌ها، اعطای دسترسی اجرا و راه‌اندازی سرویس `systemd`:

<div dir="ltr">

```sh
systemctl stop over-panel 2>/dev/null || true
rm -rf /tmp/op-manual && mkdir -p /tmp/op-manual /usr/local/over-panel /etc/over-panel
tar -xzf over-panel-linux-${OP_ARCH}.tar.gz -C /tmp/op-manual
cp -rf /tmp/op-manual/over-panel/* /usr/local/over-panel/
chmod +x /usr/local/over-panel/over-panel /usr/local/over-panel/bin/xray-linux-* 2>/dev/null || true
cp -f /usr/local/over-panel/over-panel.sh /usr/bin/over-panel && chmod +x /usr/bin/over-panel
cp -f /usr/local/over-panel/over-tun.sh /usr/local/bin/over-tun && chmod +x /usr/local/bin/over-tun
systemctl daemon-reload
systemctl enable --now over-panel
```

</div>

</details>

---

## تنظیمات Nginx (پراکسی معکوس)

<details>
  <summary>برای مشاهده کانفیگ Reverse Proxy و زیرمسیر ساب کلیک کنید</summary>

#### پراکسی معکوس پنل

<div dir="ltr">

```nginx
location / {
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header Range $http_range;
    proxy_set_header If-Range $http_if_range;
    proxy_redirect off;
    proxy_pass http://127.0.0.1:2053;
}
```

</div>

#### زیرمسیر سابسکریپشن (`/sub`)

- مطمئن شوید مسیر ساب در تنظیمات پنل با بلوک Nginx یکسان است.

<div dir="ltr">

```nginx
location /sub {
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header Host $http_host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header Range $http_range;
    proxy_set_header If-Range $http_if_range;
    proxy_redirect off;
    proxy_pass http://127.0.0.1:2053;
}
```

</div>

</details>

---

## دستورات مدیریت و ترمینال

<details>
  <summary>برای مشاهده لیست دستورات CLI و سرویس‌ها کلیک کنید</summary>

| دستور | توضیح |
|---|---|
| `over-panel` | باز کردن منوی تعاملی مدیریت پنل |
| `over-tun` | باز کردن منوی CLI تانل گیمینگ Over-Tun v6.0 |
| `systemctl status over-panel` | بررسی وضعیت اجرای سرویس اصلی پنل |
| `systemctl status overpanel-direct-watch.timer` | بررسی وضعیت Watchdog ترمیم خودکار Smart Direct |
| `cat /etc/over-panel/install-result.env` | نمایش نام کاربری، رمز عبور و آدرس اولیه پنل |

</details>

---

## سیستم‌عامل‌های پیشنهادی

- Ubuntu 20.04 / 22.04 / 24.04 LTS
- Debian 11 / 12

## معماری‌های پشتیبانی‌شده

<details>
  <summary>برای جزئیات معماری‌های پردازنده کلیک کنید</summary>

- **amd64 (`x86_64`)**: پشتیبانی کامل و آماده در Release رسمی برای تمام سرورهای VPS و اختصاصی لینوکس.
- **arm64 (`aarch64`)**: پشتیبانی ساختار نصاب (در حال آماده‌سازی برای نسخه‌های آتی Release).

</details>

## زبان‌ها

پنل از **۱۰ زبان** با سوییچ لحظه‌ای RTL/LTR و نوار تغییر زبان و تم مستقیم در صفحه لاگین پشتیبانی می‌کند:

- فارسی
- انگلیسی
- عربی
- ترکی
- روسی
- چینی
- اسپانیایی
- فرانسوی
- آلمانی
- اوکراینی

---

## ویژگی‌ها

- **پشتیبانی کامل از پروتکل‌های Xray-Core:** مدیریت کامل VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC)، VMess، Trojan، Shadowsocks 2022، WireGuard، AmneziaWG، Hysteria2 و TUIC v5.
- **استودیوی Over-Tun v6.0:** مدیریت تانل‌های کم‌پینگ چندسروره مخصوص گیمینگ و انتقال ترافیک پایدار، همراه با تست زنده پینگ/سرعت و کنترل اسپوف.
- **سیستم Smart Direct & Gaming:** تولید آنی فایل `.conf` برای WireGuard و AmneziaWG همراه با پایشگر خودکار ۳ دقیقه‌ای (`overpanel-direct-watch.timer`) جهت ترمیم خودکار در صورت اختلال.
- **پورتال نمایندگی (`/reseller`):** مدیریت چندنماینده با کنترل دقیق سهمیه حجم و تاریخ انقضا (`overpanel-reseller-sync.timer`)، احراز هویت دومرحله‌ای (2FA) و برندینگ اختصاصی صفحه ساب هر نماینده.
- **شخصی‌سازی زنده ساب مالک (`/panel/sub-customizer`):** پیش‌نمایش زنده در نمای موبایل و دسکتاپ، ۶ تم اختصاصی صفحه ساب، دکمه پشتیبانی و کانال تلگرام، بنر اطلاعیه، کنترل نمایش QR و متن فوتر دلخواه.
- **محدودیت هوشمند IP و HWID:** اعمال دقیق محدودیت اتصال هم‌زمان سازگار با سرورهای تانل‌شده از طریق سرویس `overpanel-iplimit.timer`.
- **۶ تم لوکس و رابط کاربری مدرن:** شامل تم‌های Gold، Cyan، Emerald، Crimson، Amethyst و تم روشن Ivory.
- **بهینه‌سازی حداکثری سرعت:** کش حافظه‌ای Go برای صفحه ساب و نشست‌های ادمین (SHA-256)، پراگماهای SQLite WAL برای جلوگیری از قفل دیتابیس و رندر بهینه رابط کاربری.

---

## حمایت و کیف‌پول‌ها

در صورت تمایل برای حمایت از توسعه **Over-Panel** می‌توانید از طریق ولت‌های زیر اقدام کرده و رسید تراکنش را به [@it4ebii](https://t.me/it4ebii) ارسال کنید:

| ارز | شبکه | آدرس کیف‌پول |
|---|---|---|
| **TON** | TON Network | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRX** | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **USDT** | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB** | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

---

## تاریخچه ستاره‌ها

<div align="center">
<a href="[https://www.star-history.com/#ibooplay/Over-Panel&Date](https://www.star-history.com/#ibooplay/Over-Panel&Date)">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="[https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date&theme=dark](https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date&theme=dark)" />
   <source media="(prefers-color-scheme: light)" srcset="[https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date](https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date)" />
   <img alt="نمودار تاریخچه ستاره‌ها" src="[https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date](https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date)" />
 </picture>
</a>
</div>

---

## لایسنس

تمامی حقوق برای **Over-Panel (ibooplay)** محفوظ است (**All Rights Reserved**).  
برای مطالعه شرایط استفاده و محدودیت‌ها، فایل [LICENSE](LICENSE) را ببینید.

</div>
