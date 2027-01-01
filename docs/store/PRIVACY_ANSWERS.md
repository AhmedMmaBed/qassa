# إجابات الخصوصية للمتجرين

مأخوذة من اللي الكود بيعمله فعلًا. لو اتضافت أداة تحليل أو إعلانات أو إشعارات لازم تتحدّث، ومعاها ملفات `PrivacyInfo.xcprivacy`.

إجابات عامة للتطبيقات الثلاثة:
- Privacy policy: `https://kuw1.com/privacy`
- Tracking / advertising ID / ads: **No**
- Data shared with third parties: **No**. واتساب والاستضافة ومزوّد الدفع مقدمين خدمة بيشتغلوا لحسابنا.
- Encrypted in transit: **Yes** (HTTPS)
- كل البيانات مرتبطة بالمستخدم (Linked to the user)، والغرض **App functionality**.

## تطبيق الحجز

| البيان | Google Data safety | Apple App Privacy | إجباري؟ | المصدر في الكود |
|---|---|---|---|---|
| اسم العميل وأسماء الأطفال | Personal info › Name | Contact Info › Name | أيوه | `screens/login.dart` |
| رقم الموبايل | Personal info › Phone number | Contact Info › Phone Number | أيوه | `screens/login.dart` |
| الموقع التقريبي | Location › Approximate location | Location › Coarse Location | لأ | `main.dart`: دقة منخفضة ومقرّبة لخانتين عشريتين |
| المواعيد والفواتير | Financial info › Purchase history | Purchases › Purchase History | أيوه | `api.dart` |
| ملاحظة للصالون | App activity › Other user-generated content | User Content › Other User Content | لأ | `screens/book.dart` |

- Processed ephemerally (الموقع): **No**. ما بيتحفظش في الحساب، بس بيتبعت في عنوان الطلب وممكن يفضل في سجلات السيرفر.
- Account creation: **Username and other authentication** (رقم وكود).
- Delete account URL: `https://kuw1.com/delete-account`
- Target audience: **18+** بس. الأهل هم اللي بيحجزوا، والتطبيق مش موجّه للأطفال.

## الكاشير

| البيان | Google Data safety | Apple App Privacy | إجباري؟ |
|---|---|---|---|
| اسم الموظف وعملاء الصالون | Name | Name | أيوه |
| إيميل الموظف | Email address | Email Address | لأ (أو الموبايل) |
| موبايل الموظف وعملاء الصالون | Phone number | Phone Number | لأ |
| رقم المستخدم | User IDs | User ID | أيوه |
| رقم الجهاز المسجّل عند الصالون | Device or other IDs | Device ID | لأ |
| المبيعات والمشتريات | Purchase history | Purchase History | أيوه |
| الملاحظات | Other user-generated content | Other User Content | لأ |
| قياسات مكتبة الباركود (أندرويد بس) | App info and performance › Diagnostics، و Device or other IDs. الغرض Analytics | مفيش | أيوه |

- الكاميرا لقراءة باركود المنتجات بس. الصورة بتتقري على الجهاز وما بتتحفظش ولا بتتبعت، فـ Photos and videos = **No**.
- على أندرويد قارئ الباركود هو ML Kit من جوجل، وبيبعت لجوجل طراز الجهاز وإصدار النظام والتطبيق ورقم تثبيت وسرعة وأخطاء. مشفّرة، و ML Kit ما بينقلهاش لطرف تالت. المصدر: https://developers.google.com/ml-kit/android-data-disclosure
- Account creation: **My app does not allow users to create an account**. الصالون هو اللي بيضيف موظفيه.
- Location: **No**. البلوتوث للطابعة بس.
- Target audience: **18+**.

## الإدارة (KUW1)

نفس جدول الكاشير، والفرق:
- رقم الجهاز: رقم ينشئه التطبيق لنفسه، ومعاه طراز الجهاز ونظامه وإصدار التطبيق وآخر استخدام. **Device or other IDs / Device ID**، لقايمة «الأجهزة المسجَّلة بحسابك».
- الإيميل أو الموبايل وكلمة المرور ورمز التحقق للدخول. كلمة المرور ما بتتحفظش على الجهاز.
- الكاميرا وقارئ الباركود: نفس إجابة الكاشير.
- الإشعارات وهو مقفول مش شغالة. لما تشتغل لازم يتضاف عنوان الإشعار هنا وفي `PrivacyInfo.xcprivacy`.
- Account creation: لأ. Location: لأ. Target audience: 18+.

## أسئلة تانية

| السؤال | الإجابة |
|---|---|
| Content rating / Age rating | مفيش عنف ولا قمار ولا محتوى جنسي ولا شات بين المستخدمين. النتيجة المتوقعة Everyone و 4+ |
| Google › Financial features | ولا واحدة |
| Google › Health / Government / News | لأ |
| Apple › Export compliance | HTTPS عادي بس (`ITSAppUsesNonExemptEncryption = false`) |
| Apple › Sign in with Apple | مش مطلوب، مفيش دخول بحساب خارجي |
| Apple › EU trader status | المالك يجاوب حسب صفته. لو النشر في الخليج بس، ما تختارش دول الاتحاد الأوروبي |
