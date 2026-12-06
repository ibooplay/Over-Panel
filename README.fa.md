<div dir="rtl">

<div align="center">

<img src="media/logo.png" width="120" alt="لوگوی Over-Panel">

# Over-Panel

**پنل پیشرفته مدیریت هسته Xray-Core همراه با تانل گیمینگ، Smart Direct، پورتال نمایندگی و شخصی‌سازی زنده ساب**

[![Release](https://img.shields.io/github/v/release/ibooplay/Over-Panel?style=flat-square&color=e2be5b)](https://github.com/ibooplay/Over-Panel/releases)
[![Downloads](https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=flat-square&color=38bdf8)](https://github.com/ibooplay/Over-Panel/releases)
[![Stars](https://img.shields.io/github/stars/ibooplay/Over-Panel?style=flat-square&color=34d399)](https://github.com/ibooplay/Over-Panel/stargazers)
[![License](https://img.shields.io/badge/License-All%20Rights%20Reserved-a78bfa?style=flat-square)](LICENSE)
[![Telegram](https://img.shields.io/badge/Telegram-@it4ebii-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://t.me/it4ebii)

[English](README.md) · [فارسی](README.fa.md) · [Changelog](CHANGELOG.md) · [API](API.md)

</div>

---

## نصب سریع

دستور زیر را با دسترسی `root` روی **Ubuntu 20.04 / 22.04 / 24.04** یا **Debian 11 / 12** (`amd64` / `arm64`) اجرا کنید:

<div dir="ltr">

```bash
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh))
```

</div>

برای آپدیت نسخه فعلی (بدون تغییر در دیتابیس و کاربران):

<div dir="ltr">

```bash
bash <(curl -Ls [https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh](https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh))
```

</div>

---

## امکانات

- **پروتکل‌های کامل Xray-Core:** پشتیبانی از VLESS (REALITY / XTLS-Vision / XHTTP / WS / gRPC)، VMess، Trojan، Shadowsocks 2022، WireGuard، AmneziaWG، Hysteria2 و TUIC v5.
- **استودیوی Over-Tun v6.0:** مدیریت تانل‌های کم‌پینگ گیمینگ با تست پینگ و سرعت و کنترل اسپوف.
- **Smart Direct:** خروجی سریع `.conf` برای WireGuard و AmneziaWG به همراه پایش و ترمیم خودکار هر ۳ دقیقه (`overpanel-direct-watch.timer`).
- **پورتال نمایندگی (`/reseller`):** مدیریت نمایندگان، کنترل حجم و انقضا، ورود دومرحله‌ای (2FA) و برندینگ اختصاصی ساب نماینده.
- **شخصی‌سازی زنده ساب مالک (`/panel/sub-customizer`):** پیش‌نمایش زنده موبایل و دسکتاپ، ۶ تم ساب، لینک پشتیبانی و کانال تلگرام، اطلاعیه، نمایش/مخفی‌سازی QR و متن فوتر.
- **چنددامنه و SSL:** تنظیم دامنه و گواهی مجزا برای پنل، لینک ساب، پنل نمایندگی، ربات فروش و درگاه پرداخت.
- **۶ تم و ۱۰ زبان:** تم‌های طلایی، آبی، زمردی، یاقوتی، بنفش و تم روشن Ivory همراه با سوئیچ زبان و تم در صفحه لاگین.
- **بهینه‌سازی سرعت:** کش حافظه‌ای Go برای صفحه ساب و احراز هویت ادمین، کش فایل‌های استاتیک، پراگماهای SQLite WAL و به‌روزرسانی بهینه رابط کاربری.

---

## دستورات ترمینال

| دستور | توضیح |
|---|---|
| `over-panel` | باز کردن منوی مدیریت پنل |
| `over-tun` | باز کردن منوی CLI تانل Over-Tun v6.0 |
| `systemctl status over-panel` | بررسی وضعیت سرویس پنل |
| `cat /etc/over-panel/install-result.env` | نمایش اطلاعات ورود و آدرس پنل |

---

## حمایت و کیف‌پول‌ها

برای حمایت از ادامه توسعه پروژه می‌توانید از طریق ولت‌های زیر اقدام کنید و رسید تراکنش را برای [@it4ebii](https://t.me/it4ebii) بفرستید.

| ارز | شبکه | آدرس ولت |
|---|---|---|
| **TON** | TON Network | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| **TRX** | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| **USDT** | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| **BNB** | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

---

## لایسنس

تمامی حقوق برای **Over-Panel (ibooplay)** محفوظ است (**All Rights Reserved**).  
برای مطالعه شرایط استفاده و محدودیت‌ها، فایل [LICENSE](LICENSE) را ببینید.

</div>
