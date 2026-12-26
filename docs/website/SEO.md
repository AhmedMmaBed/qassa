# الظهور في جوجل ومحركات الذكاء الاصطناعي (SEO و GEO)

نتايج SEO بتاخد شهور، ومحدش يقدر يضمن ترتيب معين أو عدد زباين. الشغل هنا بيشيل اللي كان مانع جوجل يفهم الموقع.

## 1. المشاكل اللي اتلقت (23 ديسمبر 2026)

| الأثر | المشكلة | الحل |
|---|---|---|
| عالي | الصفحة الرئيسية بتوصل فاضية، والمحتوى محتاج JavaScript | HTML جاهز وقت البناء |
| عالي | مفيش وصف ولا canonical، والعنوان "Qassa POS" بس | عنوان ووصف خاص لكل صفحة |
| عالي | الإنجليزي على نفس رابط العربي | `/en` مع hreflang |
| عالي | مفيش صفحات لكل نوع صالون | 5 صفحات هبوط × لغتين |
| متوسط | أي رابط غلط بيرجع 200، ومعاه `sitemap.xml` و `llms.txt` | 404 حقيقي، والملفات موجودة |
| متوسط | الموبايل بيحمّل لوحة التحكم كلها عشان صفحة تسويق | حوالي 73KB بدل 333KB |
| متوسط | Cloudflare قافل زواحف تدريب الذكاء الاصطناعي | قرار المالك، القسم 5 |
| قليل | `www.kuw1.com` و `qassa.kuw1.com` بيعرضوا نفس الموقع | canonical على `https://kuw1.com` |

### السرعة قبل وبعد
نسخة محلية، محاكاة Pixel 7، شبكة 1.6Mbps بتأخير 150ms، ومعالج أبطأ 4 مرات، والرقم هو الوسيط من 3 مرات. دي أرقام معمل، مش زوار حقيقيين.

| | قبل | بعد `/` | بعد `/barber-pos` |
|---|---|---|---|
| أول ظهور (FCP) | 1.9 ث | 0.8 ث | 0.6 ث |
| أكبر عنصر (LCP) | 2.5 ث | 0.8 ث | 0.6 ث |
| اهتزاز الصفحة (CLS) | 0.141 | 0 | 0 |
| حجم التحميل | 333KB | 74KB | 73KB |

## 2. بيشتغل إزاي

- `frontend/site/` فيه القوالب والمحتوى. `npm run build` بيطلّع `frontend/site-dist/`، والـ nginx بيقدمه على دومين المنصة بس.
- **الأسعار:** الصفحة فيها مكان فاضي، والـ nginx بيملاه (SSI) من `/api/v1/public/site/<lang>/<part>` ساعة الطلب، وبيحتفظ بالنسخة دقيقة. لو السيرفر وقع بيعرض آخر سعر معروف.
- اللي مسجل دخوله بيفتح `/` يلاقي لوحة التحكم، والزائر بيلاقي الموقع.
- **صفحة جديدة:** ضيف الاسم في `config.ts` والمحتوى باللغتين في `content.ts`. الـ sitemap واللينكات بيتحدّثوا لوحدهم.
- **شاشة جديدة في التطبيق:** ضيف أول جزء من مسارها في قايمة `deploy/nginx.conf.template`، والاختبار بيفشل لو اتنست.
- **المدونة:** `BLOG_LIVE` في `config.ts` بيحط لينكاتها في الهيدر والفوتر والـ sitemap و `llms.txt`.
- **مصدر الطلب من المدونة:** زرار المقال بيفتح `/?from=blog/<slug>#signup` (أو `/en?...`)، والفورم بيكتب اسم المقال في آخر الرسالة (`src/leadSource.ts`).
- **الـ service worker:** بيحفظ للكاشير الصفحة اللي عليها `X-Qassa-Shell: 1` بس. ما تحطش الهيدر ده على صفحة عامة.
- الاختبارات: `deploy/test_nginx.py` و `backend/tests/test_site_parts.py`.

## 3. مصدر كل كلام في صفحات الهبوط

| الكلام | الكود |
|---|---|
| الطابور والزيارة من غير موعد | `booking/models.py`، `frontend/src/pages/Bookings.tsx` |
| أكتر من خدمة وموظف، ومنع التعارض | `booking/services/appointments.py` (قيد `apptitem_no_overlap`) |
| الأوقات المتاحة كل 15 دقيقة | `booking/services/slots.py`، `staff/services/availability.py` |
| الإلغاء لحد ساعة قبل الموعد | `customers/api/app.py` (`CANCEL_BEFORE`) |
| التأكيد والتذكير (1–48 ساعة) و"حان الموعد" | `notifications/auto.py`، `notifications/models.py` |
| العمولة والبقشيش | `staff/services/commissions.py`، `staff/services/tips.py` |
| الباقات والنقاط وعيد الميلاد | `loyalty/models.py`، `loyalty/services/points.py` |
| البيع من غير إنترنت | `pos/services/offline.py` |
| السعر المفتوح والسعر بتاريخ والصور | `catalog/models.py` |
| ملفات الأطفال وملاحظاتهم واستيراد Excel | `customers/models.py`، `customers/services/importer.py` |
| الأقساط، المخزون، المشتريات | `pos/services/installments.py`، `inventory/models.py` |

مش مذكور عن قصد: الزيارة المنزلية (علامة على الخدمة بس)، وعربون الحجز أونلاين (محتاج تفعيل بوابة الدفع)، وتوسعة المتاجر.

## 4. خطوات المالك

1. **بيانات التواصل:** لوحة المنصة ← الإعدادات. الواتساب والإيميل فاضيين دلوقتي، فالزائر قدامه الفورم بس.
2. **Google Search Console:** ادخل `search.google.com/search-console` ← Add property ← Domain ← `kuw1.com` ← حط سجل TXT في Cloudflare DNS ← Verify. بعدها Sitemaps ← `https://kuw1.com/sitemap.xml`، و URL Inspection ← Request indexing للصفحة الرئيسية و `/en`. اتأكد كمان إن إعداد ميزات الذكاء الاصطناعي في البحث سامح للموقع.
3. **Bing Webmaster Tools:** ادخل `bing.com/webmasters` ← Import from Google Search Console.
4. **Google Business Profile:** بس لو بتقابل العملاء وجهًا لوجه في مكتب أو بتروح لهم. النشاط الأونلاين بالكامل غالبًا مش مؤهل. صفحة الشروط ما فتحتش وقت المراجعة، فراجعها قبل التسجيل: `support.google.com/business/answer/3038177`. ما تكتبش عنوان وهمي.
5. **بعد 4 أسابيع:** افتح تقرير Performance وشوف الناس بتبحث بإيه.

## 5. Cloudflare وزواحف الذكاء الاصطناعي (قرار المالك)

| النوع | الزواحف | فايدتها | الوضع 23 ديسمبر 2026 |
|---|---|---|---|
| بحث | OAI-SearchBot، Claude-SearchBot، PerplexityBot | الظهور في إجابات ChatGPT و Claude و Perplexity | طلب بنفس الاسم رجع 200 |
| بطلب المستخدم | ChatGPT-User، Claude-User، Perplexity-User | فتح الصفحة لما حد يسأل عنها | مش مقفولين في robots.txt |
| تدريب | GPTBot، ClaudeBot، CCBot، Google-Extended | تعليم النماذج الجاية | مقفولين في robots.txt، و GPTBot رجع 403 |

الاختبار كان بتقليد الاسم بس، فمش دليل كامل على معاملة الزاحف الأصلي.

- **أ) سيب الوضع زي ما هو (المقترح للبداية):** البحث مفتوح والتدريب مقفول. OpenAI بتقول إن قفل GPTBot مش بيأثر على بحث ChatGPT.
- **ب) افتح التدريب كمان:** ممكن النماذج الجاية تعرف اسم قصّة من غير بحث، بس مفيش ضمان، ومحتواك هيُستخدم في التدريب.
- **ج) اقفل الكل:** هيقلل ظهورك في إجابات الذكاء الاصطناعي. مش مناسب لهدفك.

المكان: Cloudflare ← Security Settings ← Bot traffic ← AI Crawler and Agent access policies. اتأكد إن Search و Agent على Allow. Cloudflare بيحط كلامه فوق `robots.txt` بتاعنا، والاتنين بيشتغلوا مع بعض.

جوجل بتقول إن `llms.txt` مش مطلوب للظهور عندها، فهو إضافة لأدوات تانية. وبطّلت تعرض نتيجة الأسئلة الشائعة المميزة من مايو 2026، ونجوم التطبيقات محتاجة تقييمات حقيقية، فمفيش نجوم.

المصادر: [OpenAI](https://developers.openai.com/api/docs/bots) · [Anthropic](https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler) · [Perplexity](https://docs.perplexity.ai/guides/bots) · [Google](https://developers.google.com/search/docs/appearance/ai-features) · [Cloudflare robots.txt](https://developers.cloudflare.com/bots/additional-configurations/managed-robots-txt/) · [Cloudflare AI bots](https://developers.cloudflare.com/bots/additional-configurations/block-ai-bots/)

## 6. القياس (اقتراح، مفيش حاجة اتركبت)

1. **Search Console:** مجاني ومن غير كود في الموقع.
2. **مصدر كل طلب تواصل:** نحفظ مع الفورم الصفحة اللي اتبعت منها، واسم الموقع اللي جه منه الزائر، وعلامة الحملة (utm). يظهروا في شاشة الطلبات. من غير cookies، ومحتاج سطر في سياسة الخصوصية.
3. **إحصائيات زوار:** Cloudflare Web Analytics أو Plausible، من غير إعلانات. محتاج موافقة المالك وتعديل السياسة قبل التشغيل.

ملاحظة: سياسة الخصوصية الحالية مش بتذكر بيانات فورم التواصل (الاسم والجوال والصالون) ولا مدة حفظها. يُفضّل تتضاف.
