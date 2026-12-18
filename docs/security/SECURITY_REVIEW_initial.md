# تقرير مراجعة أمنية — قصّة POS (Qassa)

> **التاريخ:** 2026-12-18
> **النطاق:** الكود على `main` عند commit `62df97b` (نسخة قراءة).
> **المنهج:** فحص ساكن (SAST) + فحص تبعيات (SCA) + فحص أسرار على كامل git history + مراجعة يدوية للأجزاء الحساسة.
> **لم يُنفَّذ:** فحص ديناميكي حي على `kuw1.com` (شبكة الجلسة مقيّدة، وتجنّبًا لضرب production)، ومراجعة عميقة لتطبيق Flutter، والتأكد الفعلي من إلغاء توكن Coolify القديم (يحتاج وصولك للوحة Coolify).

---

## الخلاصة التنفيذية

الكود **مبني بوعي أمني عالي**. العزل بين الشركات، والمصادقة (OTP/PIN/MFA)، والتحقق من الـ webhook، وسلامة الكاشير الأوفلاين — كلها مصمّمة بشكل متين. الفحوصات الأوتوماتيكية رجعت نضيفة (مفيش `eval/exec/pickle/subprocess`، ولا SQL injection، ولا أسرار متهاردة في التاريخ).

**أهم حاجة عملية للتنفيذ فورًا:** تحديث تبعيتين فيهم ثغرات معروفة (Django و Pillow)، لأن Pillow بيعالج صور ووثائق المستخدمين.

| # | الخطورة | البند | الحالة |
|---|---------|-------|--------|
| F1 | متوسطة | Django 5.2.18 فيه 11 CVE | يُحدَّث لـ 5.2.20 |
| F2 | متوسطة | Pillow 12.3.0 فيه ثغرات معالجة صور كثيرة | يُحدَّث لـ 13.0.0 |
| F3 | متوسطة (dev) | Vite فيه ثغرة حرجة (RCE في سيرفر التطوير) | يُحدَّث؛ الأثر على بيئة التطوير فقط |
| F4 | منخفضة | react-router/react-router-dom (ثغرات SSR) | يُحدَّث؛ التطبيق SPA فالأثر محدود |
| F5 | منخفضة | رابط وثيقة KYC غير مصادق صالح 7 أيام | تقصير المدة + استخدام مرة واحدة |
| F6 | منخفضة/معلومة | فحص الدومين يُتخطّى على host المنصة في endpointين عامّين | مراجعة |

---

## نقاط القوة المؤكَّدة (مهمة توثّق إنها اتفحصت)

- **العزل بين الشركات (multi-tenant):** `TenantManager` بيرفض يشغّل أي query من غير tenant context، وبيفلتر أوتوماتيك بالـ tenant. منع الحفظ لـ tenant مختلف. **composite FK على مستوى PostgreSQL** بيمنع أي مرجع عابر للشركات. دفاع في العمق حقيقي. (`backend/apps/tenancy/scoping.py`, `backend/apps/core/db.py`)
- **بوابة X-Tenant:** الـ tenant بيتحدّد من membership نشط بس، مش من الـ body أبدًا؛ جلسة PIN مربوطة بصالونها وفرعها؛ الـ subdomain مايقدرش يتصرف على tenant تاني؛ ودعم المنصة قراءة فقط. (`backend/apps/tenancy/api/base.py`)
- **RBAC:** كل فيوهات الـ tenant بتعرّف `required_permissions` لكل method (تطابق 1:1 عبر كل الملفات).
- **OTP العملاء:** كود عشوائي آمن (`secrets`)، مخزّن hashed بـ Argon2، 5 محاولات بـ `select_for_update`، حد 3 أكواد/10 دقايق، توكن موقّع من Django. (`backend/apps/customers/services/otp.py`)
- **PIN الكاشير:** مصادقة الجهاز بـ HMAC، قفل تصاعدي لكل موظف، سقف ساعي للجهاز، وقفل صف ضد التخمين المتوازي. (`backend/apps/tenancy/api/pin.py`)
- **webhook الدفع (KlickPay):** HMAC-SHA256 على الـ body الخام + timestamp (ضد التزوير والـ replay). (`backend/apps/payments/api/views.py:266`)
- **الكاشير الأوفلاين:** سر جهاز 256-bit، HMAC-SHA256 بمقارنة ثابتة الزمن، **والسيرفر بيعيد التسعير ومابيثقش في إجمالي العميل**، idempotent، ومنع إعادة التسلسل. (`backend/apps/pos/services/offline.py`)
- **إعدادات Django:** `SECRET_KEY` بيرفض الإقلاع في production من غير env؛ كوكيز secure/httponly/SameSite؛ HSTS؛ `X-Frame DENY`؛ Argon2؛ throttling مظبوط على proxy count.
- **`ALLOWED_HOSTS=["*"]`** مقصودة ومُحيَّدة بـ `HostMiddleware` اللي بيرفض أي host مش معروف بـ 400. (`backend/apps/platform/middleware.py`)
- **مفيش أسرار متهاردة** في الكود أو في كامل git history.

---

## التفاصيل والإصلاحات

### F1 — Django 5.2.18 (متوسطة)
`backend/requirements.txt`. 11 ثغرة معروفة (منها مشاكل DoS وفي لوحة admin). **الإصلاح:** رفع لـ `Django==5.2.20` (أحدث تصحيح على نفس السلسلة، بدون كسر).

### F2 — Pillow 12.3.0 (متوسطة — الأهم عمليًا)
Pillow بيعالج صور الخدمات ووثائق KYC اللي بيرفعها المستخدمون، فده سطح هجوم حقيقي (ثغرات heap overflow / use-after-free / DoS في فك ترميز الصور). **الإصلاح:** رفع لـ `Pillow==13.0.0`.

### F3 — Vite (حرجة لكن على التطوير فقط)
`frontend` — `vite` ضمن `devDependencies`. الثغرة "RCE في سيرفر التطوير المكشوف على الشبكة" تخص `vite dev` بس، مش الإنتاج (اللي ملفات ثابتة). **الإصلاح:** `npm update vite` (أو للنسخة المرقّعة)، وعدم تشغيل `vite dev --host` على شبكة غير موثوقة.

### F4 — react-router / react-router-dom (منخفضة)
ثغرات تخص SSR (DoS + prototype pollution في turbo-stream). التطبيق SPA مش SSR، فالأثر محدود، لكن يُفضّل التحديث للنسخة المرقّعة (7.18.5+).

### F5 — رابط وثيقة KYC العام (منخفضة)
`PublicOfficerFileView` بيدّي رابط موقّع (غير مصادق) لوثيقة هوية صالح **7 أيام**. الرابط مستحيل تخمينه، لكنه لو اتسرّب من واتساب الضابط (إعادة توجيه/سكرين شوت) يفتح هوية حقيقية. **التحسين:** تقصير المدة (مثلًا 24–48 ساعة) + جعل الرابط يُستخدم مرة واحدة + إضافة `Content-Disposition` يمنع الفتح داخل المتصفح لو ماكانش ضروري. (`backend/apps/payments/api/views.py:513`)

### F6 — تخطّي فحص الدومين على host المنصة (منخفضة/معلومة)
في `PublicServiceImageView` و`_device`، الشرط `request.domain_tenant_id and ...` معناه إن الفحص بيُتخطّى لما الطلب ييجي على host المنصة (مش subdomain صالون). أثر صورة الخدمة = تسريب صورة تسويقية عامة (ضعيف)، و`_device` لسه محمي بسر HMAC. **التحسين:** على host المنصة، إمّا رفض الـ endpointين دول أو إلزام مُعرّف صالون صريح. (`backend/apps/catalog/api/views.py:220`, `backend/apps/tenancy/api/pin.py:54`)

---

## خطوات تشغيلية مطلوبة منك (مش في الكود)
1. **إلغاء توكن Coolify القديم** والتأكد إنه بيرجّع 401 (من لوحة Coolify ← Keys & Tokens).
2. **حذف `E2E_PASSWORD` / `SEED_PASSWORD`** من Coolify بعد إنشاء الحسابات الحقيقية.
3. **ضبط SMTP** عشان نسيت الباسورد والدعوات.
4. التأكد إن `QASSA_OTP_ECHO` و`DJANGO_DEBUG` مطفيين في production.

---

## للفحص الديناميكي (المرحلة الجاية)
أقدر أنصّب نسخة محلية بـ docker-compose وأشغّل OWASP ZAP baseline عليها (من غير أي مساس بـ `kuw1.com`)، وأعمل مراجعة أعمق لتطبيق Flutter. قولّي تحب نبدأ.
