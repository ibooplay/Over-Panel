<div dir="rtl">

<p align="center">
  <img src="media/logo.png" width="126" alt="لوگوی Over-Panel">
</p>

<h1 align="center">Over-Panel (اور پنل)</h1>

<p align="center">
  <strong>پنل مستقل، فوق‌سریع و حرفه‌ای مدیریت هسته Xray-Core همراه با تانل هوشمند گیمینگ، پورتال نمایندگی، ربات فروش و شخصی‌سازی زنده صفحه اشتراک</strong>
</p>

<p align="center">
  <a href="https://github.com/ibooplay/Over-Panel/releases/latest">
    <img src="https://img.shields.io/github/v/release/ibooplay/Over-Panel?style=for-the-badge&color=e2be5b&label=Release" alt="آخرین نسخه">
  </a>
  <a href="https://github.com/ibooplay/Over-Panel/releases">
    <img src="https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=for-the-badge&color=38bdf8&label=Downloads" alt="تعداد دانلود">
  </a>
  <a href="https://github.com/ibooplay/Over-Panel/stargazers">
    <img src="https://img.shields.io/github/stars/ibooplay/Over-Panel?style=for-the-badge&color=34d399&label=Stars" alt="ستاره‌های گیت‌هاب">
  </a>
  <a href="https://t.me/it4ebii">
    <img src="https://img.shields.io/badge/Telegram-@it4ebii-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="تلگرام مالک">
  </a>
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;|&nbsp; <strong>فارسی</strong>
</p>

---

## نصب و آپدیت تک‌خطی

دستور زیر را با دسترسی `root` روی سرورهای **Ubuntu 20.04 / 22.04 / 24.04** یا **Debian 11 / 12** (`amd64` / `arm64`) اجرا کنید:

<div dir="ltr">

```bash
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh)
```

</div>

برای به‌روزرسانی پنل فعلی به آخرین نسخه (بدون تغییر در دیتابیس، اینباندها و کاربران):

<div dir="ltr">

```bash
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh)
```

</div>

---

## امکانات کلیدی Over-Panel v1.0.0

- **پشتیبانی کامل از تمام پروتکل‌های Xray-Core:** شامل VLESS (REALITY / XTLS-Vision / XHTTP / WebSocket / gRPC)، VMess، Trojan، Shadowsocks 2022، WireGuard، AmneziaWG، Hysteria2 و TUIC v5.
- **استودیوی تانل هوشمند Over-Tun v6.0:** راه‌اندازی گرافیکی تانل‌های کم‌پینگ گیمینگ (FRP، WireGuard، udp2raw FakeTCP، WSS) با تست خودکار پینگ و سرعت.
- **اتصال مستقیم هوشمند و گیمینگ (Smart Direct):** خروجی آماده `.conf` برای WireGuard/AmneziaWG همراه با نگهبان خودکار بررسی و ترمیم (`overpanel-direct-watch.timer`).
- **پورتال اختصاصی نمایندگی (`/reseller`):** مدیریت کامل ریسلرها با کنترل خودکار حجم و انقضا، ورود دومرحله‌ای (2FA)، اطلاعیه‌ها و برندینگ جداگانه هر نماینده.
- **شخصی‌سازی زنده صفحه سابسکریپشن برای مالک (`/panel/sub-customizer`):** شبیه‌ساز لحظه‌ای موبایل و دسکتاپ برای تغییر نام برند، آپلود لوگو، انتخاب بین ۶ تم واقعی ساب، دکمه پشتیبانی و کانال تلگرام، اطلاعیه، کادر QR و متن فوتر.
- **مدیریت دامنه‌ها و SSL مجزا:** صدور خودکار گواهی Let's Encrypt برای پنل اصلی، لینک ساب، پورتال نمایندگی، ربات فروش و درگاه OverPay.
- **رابط کاربری اجرایی با ۶ تم لوکس و ۱۰ زبان زنده:** شامل تم‌های طلایی، آبی اقیانوسی، زمردی، یاقوتی، بنفش و تم روشن مرواریدی (**Ivory**) با انتخابگر زبان و تم حتی در صفحه ورود.
- **معماری فوق‌سریع و بهینه:** کش حافظه‌ای Go برای صفحه اشتراک و احراز هویت ادمین، هدر کش دائمی فایل‌های استاتیک، بهینه‌سازی SQLite WAL و رندرینگ بدون لگ مرورگر.
- **پشتیبان‌گیری Over-Backup و مهاجرت خودکار دیتابیس:** خروجی برندشده `Over-Backup.db` با قابلیت بازیابی و مهاجرت خودکار بکاپ‌های SQLite.

---

## دستورات مدیریت در ترمینال

| دستور | کاربرد |
|---|---|
| `over-panel` | باز کردن منوی تعاملی مدیریت پنل (شروع، توقف، ریستارت، لاگ‌ها و تنظیمات) |
| `over-tun` | باز کردن منوی خط فرمان تانل هوشمند Over-Tun v6.0 |
| `systemctl status over-panel` | بررسی وضعیت زنده سرویس پنل |
| `cat /etc/over-panel/install-result.env` | مشاهده مشخصات ورود ساخته‌شده در نصب اولیه |

---

## حمایت از توسعه Over-Panel

حمایت مالی شما انگیزه و پشتوانه اصلی ادامه توسعه، آپدیت‌های منظم و نگهداری سرورهای تست پروژه است. پس از انتقال، می‌توانید رسید تراکنش را مستقیم برای مالک پروژه به آیدی [@it4ebii](https://t.me/it4ebii) در تلگرام ارسال کنید.

| شبکه | ارز | آدرس کیف‌پول |
|---|---|---|
| **TON Network** | `TON` | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRON (TRC20)** | `TRX` | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **TRON (TRC20)** | `USDT` | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB Smart Chain (BEP20)** | `BNB` | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

</div>
