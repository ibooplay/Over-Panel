<p align="center">
  <img src="docs/images/banner-fa.webp" alt="Over-Panel: سرور، مشتری، نماینده و ربات فروش تلگرام، همه توی یک پنل" width="100%">
</p>

<p align="center">
  <a href="docs/releases/v1.7.7.md"><img src="https://img.shields.io/badge/version-1.7.7-d6a63a?style=flat-square&labelColor=1b1d22" alt="آخرین نسخه"></a>
  <a href="https://github.com/ibooplay/Over-Panel/releases"><img src="https://img.shields.io/github/downloads/ibooplay/Over-Panel/total?style=flat-square&label=downloads&labelColor=1b1d22&color=d6a63a" alt="دانلودها"></a>
  <a href="https://github.com/ibooplay/Over-Panel/stargazers"><img src="https://img.shields.io/github/stars/ibooplay/Over-Panel?style=flat-square&label=stars&labelColor=1b1d22&color=d6a63a" alt="ستاره‌ها"></a>
  <a href="https://t.me/OveralTeam"><img src="https://img.shields.io/badge/telegram-OveralTeam-d6a63a?style=flat-square&labelColor=1b1d22&logo=telegram&logoColor=white" alt="کانال تلگرام"></a>
</p>

<p align="center">
  <a href="README.md">English</a> &nbsp;|&nbsp;
  <b>فارسی</b> &nbsp;|&nbsp;
  <a href="docs/guide.fa.md">راهنما</a> &nbsp;|&nbsp;
  <a href="docs/API.md">API</a> &nbsp;|&nbsp;
  <a href="CHANGELOG.md">تغییرات</a>
</p>

<div dir="rtl">

## نصب

این دستور را با کاربر `root` روی یک سرور خام اوبونتو ۲۰.۰۴ به بالا یا دبیان ۱۱ به بالا (amd64) اجرا کنید:

</div>

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/install.sh)
```

<div dir="rtl">

آدرس، نام کاربری و رمز پنل در پایان نصب نشان داده می‌شود. برای آپدیت، بدون از دست رفتن کاربرها و تنظیمات:

</div>

```sh
bash <(curl -Ls https://raw.githubusercontent.com/ibooplay/Over-Panel/main/update.sh)
```

<div dir="rtl">

## نگاهی به پنل

<details>
<summary><b>نمای کلی</b>: مصرف، سرعت و اتصال‌های سرور، زنده</summary>
<br>
<img src="docs/images/overview-fa.webp" alt="نمای کلی" width="100%">
</details>

<details>
<summary><b>کلاینت‌ها</b>: چه کسی آنلاین است، حجم چه کسی رو به پایان است و شارژ از همان پنجره</summary>
<br>
<img src="docs/images/clients-fa.webp" alt="کلاینت‌ها" width="100%">
</details>

<details>
<summary><b>ورودی‌ها</b>: همه‌ی پورت‌ها و پروتکل‌ها، همراه آدرس تانلی که کاربر از آن وصل می‌شود</summary>
<br>
<img src="docs/images/inbounds-fa.webp" alt="ورودی‌ها" width="100%">
</details>

<details>
<summary><b>وارپ</b>: با یک کلید، کل ترافیک یا فقط سایت‌های انتخابی از کلودفلر رد می‌شود</summary>
<br>
<img src="docs/images/warp-fa.webp" alt="وارپ" width="100%">
</details>

<details>
<summary><b>پروکسی تلگرام</b>: کانال خودتان بالای گفتگوها، همراه تعداد آنلاین</summary>
<br>
<img src="docs/images/telegram-fa.webp" alt="پروکسی تلگرام" width="100%">
</details>

<details>
<summary><b>نمایندگان</b>: هر نماینده سهمیه، اعتبار و پنل خصوصی خودش را دارد</summary>
<br>
<img src="docs/images/resellers-fa.webp" alt="نمایندگان" width="100%">
</details>

<details>
<summary><b>API نماینده</b>: نماینده ربات فروش خودش را با یک آدرس و یک کلید وصل می‌کند</summary>
<br>
<img src="docs/images/api-fa.webp" alt="API نماینده" width="100%">
</details>

<details>
<summary><b>روی گوشی</b>: پنل، کنار مینی‌اپی که مشتری‌ها داخل تلگرام می‌بینند</summary>
<br>
<img src="docs/images/phones-fa.webp" alt="روی گوشی" width="100%">
</details>

<details>
<summary><b>شش تم</b>: یکی از آن‌ها روشن است؛ یازده زبان با پشتیبانی راست‌به‌چپ</summary>
<br>
<img src="docs/images/themes.webp" alt="شش تم" width="100%">
</details>

## چه کارهایی می‌کند

| | |
| :-- | :-- |
| **پروتکل‌ها** | VLESS (Reality، Vision، XHTTP، WebSocket، gRPC)، VMess، Trojan، Shadowsocks 2022، Hysteria2، TUIC v5، WireGuard، AmneziaWG، MTProto |
| **پروکسی تلگرام** | ساخت در چند ثانیه، با کانال اسپانسر خودتان، سقف نفر و حجم و روز، همه روی یک پورت، همراه تعداد نفر و اتصال زنده |
| **کلاینت‌ها** | محدودیت حجم، روز و دستگاه، شروع از اولین اتصال، گروه‌بندی، کارهای گروهی، سابقه‌ی اتصال با دستگاه و آی‌پی، صفحه‌ی اشتراک با برند خودتان و QR |
| **نمایندگان** | پنل و آدرس اختصاصی، سهمیه و اعتبار، ورود دومرحله‌ای، ظاهر دلخواه صفحه‌ی اشتراک، API برای ربات خودشان |
| **ربات فروش** | فروش و تمدید در تلگرام با کارت به کارت، کیف پول یا درگاه، همراه مینی‌اپ، نماینده، تخفیف، تیکت و بک‌آپ. با سرورهای 3x-ui، مرزبان و پاسارگاد هم کار می‌کند |
| **تانل** | Over-Tun برای گیم و مسیر ایران به خارج که هنگام قطعی خودش راهش را عوض می‌کند، فایل مستقیم WireGuard و AmneziaWG، آدرس جدا برای هر ورودی |
| **دامنه و SSL** | دامنه‌ی جدا برای پنل، نمایندگی، اشتراک و ربات، با گواهی رایگان که خودش تمدید می‌شود |
| **پایداری و امنیت** | ورودی خراب خاموش می‌شود و Xray روشن می‌ماند، محدودیت IP سازگار با تانل، آدرس خصوصی برای هر پنل |

## تازه‌های ۱.۷

- **مسیرهای پشتیبان (۱.۷.۶):** تا سه کانفیگ TCP مستقیم دیگر برای هر کاربر که با TLS واقعی از سرورهای ایران تست می‌شوند. مسیری که قطع شود خودش پورتش را عوض می‌کند. این کانفیگ‌ها از تانل هم رد می‌شوند و یک مسیر هم از کلودفلر ساخته می‌شود.
- **تانل ضد قطعی (۱.۷.۵):** وقتی راه سرور ایران قطع شود، تانل در حدود یک دقیقه خودش به راه دیگری می‌رود: TLS، TLS روی پورت دوم، WSS یا QUIC.
- **پروکسی تلگرام (۱.۷.۴):** ساخت در چند ثانیه، با کانال خودتان بالای گفتگوهای کاربران، محدودیت جدا برای هر پروکسی، همه روی یک پورت و با تست از ایران. روش کار در [راهنما](docs/guide.fa.md#پروکسی-تلگرام) آمده است.
- **تون‌پیز (۱.۷.۴):** درگاه تازه‌ی ربات فروش که برای فروشگاه‌های تأییدشده شماره کارت را داخل خود ربات نشان می‌دهد.
- **همه‌ی کلاینت‌ها در یک فهرست (۱.۷.۲):** بدون باز کردن ورودی. برچسب کوچک هر کلاینت می‌گوید از کدام ورودی استفاده می‌کند و موقع ساخت کاربر فقط ورودی‌ها را تیک می‌زنید.
- **پنجره‌ی تازه‌ی ویرایش کلاینت (۱.۷.۲):** حجم، زمان و تعداد کاربر جلوی چشم، بقیه در بخش کشویی.
- **آموزش ویدیویی (۱.۷.۲):** داخل منوی پنل و در [یوتیوب](https://www.youtube.com/@OveralTeam).
- **دانلود مستقیم برای تانل (۱.۷.۱):** آپلود از سرور ایران، دانلود مستقیم از سرور خارج. با دکمه‌ی جدا روی ورودی‌های XHTTP (۱.۷.۲)، با بررسی از ایران و تست همان لحظه.
- **اتصال‌های هر کلاینت:** دکمه‌ی «!» دستگاه، برنامه، آی‌پی، ساعت وصل و قطع و جمع زمان را زنده نشان می‌دهد. نماینده هم برای کلاینت‌های خودش می‌بیند.
- **دستگاه‌های محدودشده** ساعت شروع و شمارش معکوس زنده تا رفع محدودیت دارند.
- **صفحه‌ی اشتراک تازه** با ظاهر خود پنل و بخش کشویی دستگاه‌های متصل.
- **ربات فروش:** پلن وایرگارد، پلن اختصاصی و تغییر پروتکل دوباره کار می‌کنند.
- **ظاهر قدیمی** روی اینترنت ضعیف برنمی‌گردد و تعداد کلاینت‌ها دو برابر نشان داده نمی‌شود.

فهرست کامل در یادداشت نسخه‌های [۱.۷.۷](docs/releases/v1.7.7.md)، [۱.۷.۶](docs/releases/v1.7.6.md)، [۱.۷.۵](docs/releases/v1.7.5.md)، [۱.۷.۴](docs/releases/v1.7.4.md)، [۱.۷.۲](docs/releases/v1.7.2.md)، [۱.۷.۱](docs/releases/v1.7.1.md) و [۱.۷.۰](docs/releases/v1.7.0.md) است.

## اتصال ربات نماینده

1. نماینده در پنل خودش **تنظیمات پنل** و بعد **اتصال ربات (API)** را باز می‌کند و کلید می‌سازد.
2. در ربات، یک سرور از نوع **سنایی (3x-ui)** با آدرس و نام کاربری همان صفحه اضافه می‌کند. رمز، همان کلید است.
3. پلن‌ها را روی **پورت اشتراکی** می‌سازد و شماره‌ی اینباند را از فهرست همان صفحه برمی‌دارد.

برنامه‌نویس‌ها می‌توانند مستقیم از [API](docs/API.md) استفاده کنند.

## دستورها

| دستور | |
| :-- | :-- |
| `over-panel` | منوی پنل: راه‌اندازی مجدد، لاگ، گواهی، رمز تازه، آپدیت |
| `over-tun` | منوی تانل |
| `cat /etc/over-panel/install-result.env` | نام کاربری، رمز و آدرس اولیه |

گواهی SSL، گذاشتن nginx جلوی پنل و نصب یک نسخه‌ی مشخص در [راهنما](docs/guide.fa.md) آمده است.

## حمایت از پروژه

یک ستاره کمک می‌کند بقیه هم پیدایش کنند. برای کمک به هزینه‌ها، هر مبلغی خواستید بفرستید و رسید را به [@it4ebii](https://t.me/it4ebii) بدهید:

| ارز | شبکه | آدرس |
| :-- | :-- | :-- |
| USDT | TRON (TRC20) | `TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz` |
| TRX | TRON (TRC20) | `TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9` |
| TON | TON | `UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV` |
| BNB | BNB Smart Chain (BEP20) | `0x3c1ec67272F12A538E714CaBb74e079A115E1f7f` |

</div>

<p align="center">
  <a href="https://www.star-history.com/#ibooplay/Over-Panel&Date">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date&theme=dark">
      <img src="https://api.star-history.com/svg?repos=ibooplay/Over-Panel&type=Date" alt="نمودار ستاره‌ها" width="640">
    </picture>
  </a>
</p>

---

<div dir="rtl">

این پروژه برای مدیریت شبکه، یادگیری و استفاده‌ی شخصی ساخته شده و مسئولیت رعایت قانون با استفاده‌کننده است. تمام حقوق برای Over-Panel (ibooplay) محفوظ است؛ [لایسنس](LICENSE) را ببینید.

</div>
