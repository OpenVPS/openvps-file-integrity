# openvps-file-integrity

أداة بتعمل مانيفست checksums لملفاتك، وبعد كده بتتأكد إن مفيش حاجة اتغيرت: ملف اتعدّل، ملف اختفى، أو ملف جديد ظهر. مفيدة لملفات الإعدادات على السيرفر وللـ deploy اللي بيغيّر حاجة من غير ما حد ياخد باله. بايثون 3 بدون مكتبات.

Keeps a checksum manifest of your files and tells you when one changed, went missing, or appeared. Useful for config directories on a box, or for catching a deploy that quietly touched a file. Pure Python 3, no dependencies.

## التثبيت / Install

```bash
git clone https://github.com/OpenVPS/openvps-file-integrity.git
cd openvps-file-integrity
```

## الاستخدام / Usage

```bash
# 1) اعمل المانيفست الأول (مرة واحدة، وقت ما الملفات سليمة)
python3 file_integrity.py --init --manifest /var/lib/integrity/nginx.json /etc/nginx

# 2) بعد كده افحص في أي وقت
python3 file_integrity.py --manifest /var/lib/integrity/nginx.json /etc/nginx

# استثني ملفات معينة
python3 file_integrity.py --init --manifest m.json /etc/nginx --exclude '*.log' --exclude 'sites-enabled/*'

# JSON للماكينة
python3 file_integrity.py --manifest m.json /etc/nginx --json
```

مثال مخرجات / Example output:

```text
CHANGED  nginx.conf
         expected 5891b5b522d5df08
         actual   a948904f2f0f479b
MISSING  sites-enabled/shop.conf
NEW      sites-enabled/blog.conf

summary: 12 ok, 1 changed, 1 missing, 1 new
DRIFT: 2 files differ from the manifest
```

## الخيارات / Options

- `--init`: يكتب المانيفست من الملفات الحالية / write the manifest.
- `--manifest PATH`: ملف المانيفست (الافتراضي `integrity.json`).
- `--exclude GLOB`: يتخطى المسارات اللي تطابق الباترن، بيتكرر / skip matching paths, repeatable.
- `--strict-new`: يعتبر الملفات الجديدة انحراف برضه / count new files as drift.
- `--json`: مخرجات JSON / JSON output.

## أكواد الخروج / Exit codes

- `0`: كل الملفات المسجّلة زي ما هي / every recorded file matches.
- `1`: فيه تغيير أو نقص (أو ملفات جديدة مع `--strict-new`) / drift.
- `2`: المانيفست مش مقروء أو بايظ / the manifest is unreadable or malformed.

## كل يوم / Daily from cron

```cron
0 3 * * * cd /opt/openvps-file-integrity && python3 file_integrity.py --manifest /var/lib/integrity/nginx.json /etc/nginx --json
```

## إزاي بيشتغل / How it works

المانيفست ملف JSON فيه لكل ملف مساره بالنسبة للمسار اللي بتبديه، وحجمه، وsha256 بتاعه. الفحص بيحسب البصمة تاني ويقارن. الملفات اللي مش في المانيفست بتظهر NEW (مش انحراف إلا لو استخدمت `--strict-new`). الـ symlinks بتتخطى افتراضياً، والملفات اللي مش مقروءة بتتنبّه وتتخطى. الملفات المخفية زي `.env` بتتحسب، فلو مش عايزها استثنيها بـ `--exclude`.

The manifest is a JSON file holding, for each file, its path relative to the directory you gave, its size and its sha256. Verification re-hashes and compares. Files that are not in the manifest show as NEW, which is not drift unless you pass `--strict-new`. Symlinks are skipped by default, and unreadable files are reported and skipped. Hidden files such as `.env` are covered, so exclude them with `--exclude` if you do not want them.

## الترخيص / License

MIT
