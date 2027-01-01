import { b } from '../config'

/** Words of the frame around the pages: header, footer, form, buttons. */
export const UI = {
  skip: b('انتقل إلى المحتوى', 'Skip to content'), home: b('الرئيسية', 'Home'), menu: b('القائمة', 'Menu'), main: b('القائمة الرئيسية', 'Main menu'), crumbs: b('مسار الصفحة', 'Breadcrumb'),
  products: b('المنتجات', 'Products'), solutions: b('القطاعات', 'Solutions'), pricing: b('الأسعار', 'Pricing'), resources: b('الموارد', 'Resources'), company: b('الشركة', 'Company'),
  inDrawer: b('المتوقع في الدرج', 'Expected in the drawer'), inSafe: b('في الخزنة', 'In the safe'), figures: b('مثال بأرقام توضيحية', 'An example with sample figures'),
  sell: b('البيع', 'Sell'), manage: b('الإدارة', 'Manage'), grow: b('النمو', 'Grow'), monitor: b('المتابعة', 'Monitor'), shops: b('المتاجر', 'Shops'), salons: b('الصالونات', 'Salons'), every: b('لكل الأنشطة', 'Any business'),
  allProducts: b('كل المنتجات', 'All products'), allSolutions: b('كل القطاعات', 'All solutions'), blog: b('المدونة', 'Blog'),
  other: b('English', 'العربية'), login: b('تسجيل الدخول', 'Log in'), demo: b('احجز عرضًا', 'Book a demo'), start: b('ابدأ الآن', 'Get started'),
  bookFree: b('احجز عرضًا تجريبيًا مجانيًا', 'Book a Free Demo'), explore: b('اكتشف المنصة', 'Explore the Platform'), sales: b('تحدّث مع المبيعات', 'Talk to sales'),
  register: b('سجّل اهتمامك', 'Register interest'), seePrices: b('اطّلع على الأسعار', 'See pricing'), learn: b('اعرف المزيد عن', 'More about'),
  soon: b('قريبًا', 'Coming soon'), preview: b('شاشة من نسخة الاختبار، ببيانات تجريبية', 'A screen from the test version, with sample data'), sample: b('شاشة حقيقية من النظام، ببيانات تجريبية', 'A real screen, with sample data'),
  faq: b('أسئلة شائعة', 'Common questions'), pricesDown: b('تعذّر عرض الأسعار الآن. اترك بياناتك وسنرسلها لك.', 'Prices can’t be shown right now. Leave your details and we’ll send them.'),
  privacy: b('سياسة الخصوصية', 'Privacy policy'), del: b('حذف الحساب', 'Delete account'), rights: b('كل الحقوق محفوظة', 'All rights reserved'), legal: b('قانوني', 'Legal'), support: b('المساعدة', 'Help'), language: b('اللغة', 'Language'),
  former: b('KUW1 هو الاسم الجديد لنظام «قصّة» للصالونات.', 'KUW1 is the new name for the Qassa salon system.'),
  nfTitle: b('الصفحة غير موجودة', 'Page not found'), nfSub: b('قد يكون الرابط قديمًا أو فيه خطأ.', 'The link may be old or mistyped.'),
  from: b('تبدأ الباقات من {from} شهريًا، وأول {trial} يومًا مجانًا.', 'Plans start from {from} a month, and the first {trial} days are free.'), example: b('مثال', 'Example'), related: b('اقرأ أيضًا', 'Read next'),
  ctaH: b('جاهز تدير أعمالك بطريقة أذكى؟', 'Ready to Run Your Business Smarter?'), ctaP: b('عرض قصير على حالات من عملك، بالعربية أو الإنجليزية، ودون التزام.', 'A short demo using cases from your own business, in Arabic or English, with no commitment.'),
}
export const FORM = {
  title: b('اطلب عرضًا أو تجربة', 'Request a demo or trial'), sub: b('نتصل بك لتحديد الموعد. الحقول التي عليها «اختياري» يمكنك تركها.', 'We call to agree a time. You can skip the fields marked optional.'), optional: b('اختياري', 'optional'),
  name: b('الاسم الكامل', 'Full name'), company: b('اسم الشركة أو النشاط', 'Company name'), phone: b('رقم الجوال', 'Mobile number'), phoneHelp: b('8 أرقام للكويت، أو ابدأ برمز الدولة لغيرها', '8 digits for Kuwait, or start with the country code'),
  email: b('البريد الإلكتروني', 'Email'), industry: b('نوع النشاط', 'Type of business'), branches: b('عدد الفروع', 'Number of branches'), system: b('النظام الحالي', 'Current system'), method: b('كيف نتواصل معك؟', 'How should we contact you?'),
  plan: b('الباقة', 'Plan'), notSure: b('غير متأكد بعد', 'Not sure yet'), product: b('المنتج الذي يهمك', 'Product you are interested in'), allOf: b('المنصة كاملة', 'The whole platform'), notes: b('ملاحظات', 'Notes'), choose: b('اختر', 'Choose'),
  send: b('أرسل الطلب', 'Send request'), sending: b('جارٍ الإرسال…', 'Sending…'),
  consent: b('نستخدم بياناتك للتواصل معك بخصوص هذا الطلب، ونحفظ معها الصفحة والموقع اللذين جئت منهما.', 'We use your details to contact you about this request, and save the page and site you came from with them.'),
  sentT: b('وصلنا طلبك', 'We got your request'), sentD: b('سيتواصل معك فريقنا على الرقم الذي أدخلته.', 'Our team will contact you on the number you gave.'),
  required: b('هذا الحقل مطلوب', 'This field is required'), badPhone: b('اكتب 8 أرقام، أو الرقم كاملًا مع رمز الدولة مثل ‎+966…', 'Enter 8 digits, or the full number with its country code, like +966…'), badEmail: b('اكتب بريدًا صحيحًا مثل name@example.com', 'Enter a valid email, like name@example.com'), needEmail: b('اكتب بريدك لأنك اخترت التواصل بالبريد', 'Add your email, since you chose to be contacted by email'), badBranches: b('اكتب رقمًا من 1 إلى 999', 'Enter a number from 1 to 999'),
  throttled: b('أرسلت طلبات كثيرة. حاول مرة أخرى بعد ساعة.', 'Too many requests from here. Try again in an hour.'), network: b('تعذّر الاتصال. بياناتك ما زالت هنا، فتأكد من الإنترنت وأرسل مرة أخرى.', 'Could not connect. Your details are still here: check your connection and send again.'), unknown: b('لم يُحفظ الطلب. راجع الحقول وأرسل مرة أخرى.', 'The request was not saved. Check the fields and send again.'),
}
/** Codes are stored with the lead (backend: Lead.Industry, Lead.ContactMethod, Lead.Product). */
export const INDUSTRIES: [string, ReturnType<typeof b>][] = [
  ['salon_men', b('صالون رجالي أو حلاقة', 'Barbershop or men’s salon')], ['salon_women', b('صالون نسائي', 'Women’s salon')], ['salon_kids', b('صالون أطفال', 'Kids’ salon')],
  ['retail', b('محل تجزئة', 'Retail shop')], ['supermarket', b('بقالة أو سوبرماركت', 'Grocery or supermarket')], ['wholesale', b('جملة أو توزيع', 'Wholesale or distribution')], ['other', b('نشاط آخر', 'Something else')]]
export const METHODS: [string, ReturnType<typeof b>][] = [['phone', b('مكالمة', 'Phone call')], ['whatsapp', b('واتساب', 'WhatsApp')], ['email', b('بريد إلكتروني', 'Email')]]

export const SHOTS: Record<string, ReturnType<typeof b>> = {
  'salon-pos': b('شاشة الكاشير في KUW1: خدمات، وفاتورة بثلاث خدمات، والمبلغ المطلوب بالدينار', 'The KUW1 till: services, an invoice with three of them, and the total in Kuwaiti dinars'),
  'salon-bookings': b('شاشة الحجوزات والطابور ليوم واحد في أحد الفروع', 'Bookings and the queue for one day at a branch'),
  'salon-commissions': b('عمولات الموظفين: المستحق والمدفوع والمتبقي', 'Staff commissions: earned, paid and remaining'),
  'retail-pos': b('كاشير المتاجر: أصناف ممسوحة بالباركود وفاتورة وطرق دفع', 'Retail till: scanned items, an invoice and payment methods'),
  'retail-products': b('كتالوج منتجات المتجر بالأسعار والأرصدة', 'Shop product catalogue with prices and balances'),
  'retail-stock': b('أرصدة المخزون حسب الموقع', 'Stock balances by location'),
  'retail-rreports': b('تقارير المتاجر', 'Retail reports'),
  'retail-transfers': b('تحويلات البضاعة بين المخزن والفروع وحالة كل تحويل', 'Stock transfers between the warehouse and branches, with each one’s status'),
  'retail-expiry': b('تشغيلات البضاعة وتواريخ صلاحيتها وكمياتها', 'Batches with expiry dates and quantities'),
  'retail-purchasing': b('أوامر الشراء بموردها وقيمتها وحالتها', 'Purchase orders with supplier, value and status'),
  'retail-promotions': b('عروض المتجر وعدد مرات استخدامها', 'Shop offers and how often each was used'),
  'retail-gifts': b('كروت الهدايا وأرصدتها', 'Gift cards and their balances'),
  'retail-insights': b('تنبيهات بالبضاعة القريبة من الانتهاء والراكدة', 'Alerts on goods close to expiry and slow movers'),
  'retail-company': b('نظرة الشركة: مبيعات كل فرع اليوم والشهر', 'Company overview: each branch’s sales today and this month'),
  'retail-reports': b('مقارنة الفروع والمبيعات اليومية والأكثر مبيعًا', 'Branch comparison, daily sales and best sellers'),
  'retail-statements': b('قائمة الدخل من القيود المسجلة', 'Income statement from posted entries'),
  'retail-trial': b('ميزان المراجعة بحساباته المدينة والدائنة', 'Trial balance with debit and credit accounts'),
  'retail-cash': b('الصندوق: الورديات والمتوقع والمعدود', 'Cash drawer: shifts, expected and counted amounts'),
  'retail-loyalty': b('نقاط العملاء ومستوياتهم وآخر الحركات', 'Customer points, tiers and latest movements'),
  'retail-serials': b('الأرقام التسلسلية للأجهزة المباعة وتاريخ انتهاء ضمانها', 'Serial numbers of devices sold and when each warranty ends'),
  'retail-warranty': b('طلبات الضمان والمشكلة وحالة كل طلب', 'Warranty claims with the problem and status of each'),
  'retail-variants': b('منتجات متجر أجهزة وملابس، منها قميص بثمانية مقاسات وألوان', 'Products of a devices and clothing shop, including a shirt in eight sizes and colours'),
  'retail-treasury': b('الخزنة والتحويلات: الموجود في كل درج وخزنة، وسجل نقل النقد وحالته', 'Safe and transfers: what each drawer and safe holds, and the log of cash moves with their status'),
  'retail-approval': b('نافذة موافقة المدير برمزه على فاتورة في شاشة الكاشير', 'A manager approving an invoice with a PIN on the till screen'),
  'retail-card': b('نافذة كرت المسؤول عند الكاشير: مسح الكرت ثم الرقم السري للموافقة على مرتجع', 'The manager’s card window at the till: scan the card, then the PIN, to allow a return'),
  'retail-till': b('شاشة الكاشير وفيها أزرار المبلغ بالضبط و15 و20 دينارًا، واقتراح أصناف تُشترى معًا', 'The till with buttons for the exact amount, 15 and 20 dinars, and items often bought together'),
  'retail-tillset': b('إعدادات الكاشير: زر تشغيل وإيقاف لكل إضافة', 'Till settings: a switch for every addition'),
  'retail-units': b('وحدات منتج: باكيت من 6 بسعر تلقائي، وكرتون من 12 بسعر مكتوب', 'A product’s units: a pack of 6 at the automatic price and a carton of 12 at a typed price'),
  'retail-suppliers': b('كشف حساب مورد: المستلم والمدفوع والمرتجع والرصيد', 'A supplier’s statement: received, paid, sent back and the balance'),
  'retail-history': b('صفحة منتج وفيها كل حركة والرصيد بعدها', 'A product’s page with every movement and the balance after it'),
  'retail-rewards': b('مشتركو كارت الأختام وعدد أختام كل عميل', 'Members of a stamp card and how many stamps each one has'),
  'mobile-company': b('نظرة الشركة على شاشة الجوال: مبيعات كل فرع اليوم', 'Company overview on a phone: each branch’s sales today'),
  'mobile-reports': b('تقرير المبيعات على شاشة الجوال', 'Sales report on a phone'),
}
