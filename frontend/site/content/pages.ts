import { b } from '../config'
import type { SitePage } from './types'

export const COMPANY: Record<string, SitePage> = {
  products: {
    name: b('المنتجات', 'Products'), teaser: b('كل منتجات KUW1', 'Every KUW1 product'), shot: undefined,
    title: b('منتجات KUW1: كاشير ومخزون ومحاسبة وولاء', 'KUW1 Products: POS, Inventory, Accounting, Loyalty'),
    desc: b('منتجات KUW1 لإدارة الأعمال في الكويت: نقاط بيع، ومخزون، ومحاسبة، وولاء، وتحليلات، ومتابعة للمالك. كلها على قاعدة بيانات واحدة.', 'KUW1 products for running a business in Kuwait: point of sale, inventory, accounting, loyalty, analytics and an owner’s view, all on one set of data.'),
    h1: b('سبعة منتجات، وسجل واحد لعملك', 'Seven products, one record of your business'),
    sub: b('لا تشتري أنظمة ثم تبحث عمن يربطها. كل منتج هنا يقرأ من البيانات نفسها ويكتب فيها.', 'No buying separate systems and then looking for someone to connect them. Every product here reads and writes the same data.'),
    blocks: [
      { k: 'tiles', h: b('اختر من أين تبدأ', 'Pick where to start'), to: ['products/pos', 'products/inventory', 'products/loyalty', 'products/analytics', 'products/accounting', 'products/business'] },
      { k: 'steps', tone: 'soft', h: b('فاتورة واحدة تمر على الجميع', 'One invoice passes through all of them'), items: [
        [b('تُباع', 'Sold'), b('الكاشير يصدر الفاتورة ويحصّلها.', 'The till issues the invoice and takes payment.')],
        [b('تُخصم', 'Taken off stock'), b('الأصناف تنقص من رصيد الفرع بتكلفتها.', 'Items leave the branch’s stock at their cost.')],
        [b('تُقيَّد', 'Posted'), b('القيد المحاسبي يُكتب وحده.', 'The journal entry writes itself.')],
        [b('تُرى', 'Seen'), b('النقاط في ملف العميل، والرقم في تقرير المالك.', 'Points in the customer’s file, and the figure in the owner’s report.')]] },
      { k: 'links', h: b('للمستودع', 'For the warehouse'), to: ['products/stock'] }],
    faq: [
      [b('هل أشتري كل منتج وحده؟', 'Do I buy each product separately?'), b('لا. الاشتراك باقة واحدة تحدد عدد الفروع والمستخدمين والمزايا المفتوحة. تفاصيلها في صفحة الأسعار.', 'No. You subscribe to one plan, which sets the number of branches and users and the features included. The pricing page has the details.')],
      [b('هل أستطيع البدء بالكاشير فقط؟', 'Can I start with the till only?'), b('نعم. ابدأ بالبيع، ثم شغّل المخزون أو الولاء عندما تكون مستعدًا.', 'Yes. Start by selling, then turn on stock or loyalty when you are ready.')]],
  },
  solutions: {
    name: b('القطاعات', 'Solutions'), teaser: b('حسب نوع نشاطك', 'By type of business'),
    title: b('حلول KUW1 حسب النشاط: صالونات ومتاجر وجملة', 'KUW1 Solutions by Industry | Kuwait'),
    desc: b('حلول KUW1 حسب نوع النشاط في الكويت: محلات التجزئة، والبقالات والسوبرماركت، والجملة، والصالونات ومحلات الحلاقة، والشركات متعددة الفروع.', 'KUW1 by type of business in Kuwait: retail shops, supermarkets, wholesale, salons and barbershops, and companies with several branches.'),
    h1: b('نبدأ من يوم عملك، لا من قائمة المزايا', 'We start from your working day, not a feature list'),
    sub: b('لكل نشاط زحمته وأخطاؤه وحساباته. اختر نشاطك وشاهد ما الذي يتغير فيه.', 'Every business has its own rush, mistakes and sums. Pick yours and see what changes.'),
    blocks: [
      { k: 'tiles', h: b('كل نشاط له صقره', 'A falcon for every trade'), to: ['solutions/retail', 'solutions/supermarkets', 'solutions/wholesale', 'barber-pos', 'ladies-salon-pos', 'kids-salon-pos'] },
      { k: 'links', tone: 'soft', h: b('تفاصيل أدق', 'More specific'), to: ['clothing-store-pos', 'electronics-store-pos', 'solutions/salons', 'salon-booking', 'salon-commissions', 'solutions/multi-branch'] }],
    faq: [
      [b('نشاطي ليس في القائمة، ماذا أفعل؟', 'My business is not listed. What now?'), b('راسلنا بوصف قصير ليوم عملك. إن لم يكن النظام مناسبًا لك فسنقول ذلك.', 'Send us a short description of your day. If the system does not suit you, we will say so.')],
      [b('أدير نشاطين مختلفين، هل يصلح؟', 'I run two different businesses. Will it work?'), b('أخبرنا بالنشاطين قبل البدء. الشاشات تُجهَّز حسب نوع النشاط، فنقول لك أفضل طريقة لفتح الحساب.', 'Tell us about both before you start. Screens are set up by type of business, so we will tell you the best way to open the account.')]],
  },
  features: {
    name: b('كل المزايا', 'All features'), teaser: b('القائمة الكاملة وحالة كل ميزة', 'The full list, with each one’s status'),
    title: b('مزايا KUW1: القائمة الكاملة وما هو متاح الآن', 'KUW1 Features: The Full List and What Is Live'),
    desc: b('كل مزايا KUW1 في صفحة واحدة: البيع والحجوزات والمخزون والحسابات والعملاء والتقارير والصلاحيات، مع توضيح المتاح اليوم والقادم.', 'Every KUW1 feature on one page: selling, bookings, stock, accounts, customers, reports and permissions, marked as available today or coming soon.'),
    h1: b('ما يفعله النظام اليوم، وما سيفعله لاحقًا', 'What it does today, and what comes next'),
    sub: b('كل سطر بلا علامة متاح الآن. وما عليه «قريبًا» لا تبنِ عليه قرارك بعد.', 'Every line without a label is available now. Do not base a decision on anything marked “Coming soon”.'),
    blocks: [
      { k: 'grid', h: b('البيع والتحصيل', 'Selling and payment'), items: [
        { t: b('الكاشير', 'Point of sale'), d: b('خدمات ومنتجات، وخصومات وكوبونات وبقشيش.', 'Services and products, discounts, coupons and tips.') },
        { t: b('طرق الدفع', 'Payment methods'), d: b('نقد وكي نت وتحويل وآجل وأقساط، وطرق تضيفها.', 'Cash, KNET, transfer, credit, instalments and methods you add.') },
        { t: b('المرتجعات', 'Returns'), d: b('إشعار دائن مرتبط بالفاتورة، كلي أو جزئي.', 'Credit notes tied to the invoice, full or partial.') },
        { t: b('الصندوق', 'Cash drawer'), d: b('ورديات وعدّ بالفئات واعتماد للفروق.', 'Shifts, counting by denomination and approved differences.') },
        { t: b('الخزنة والإيداع', 'Safe and deposits'), d: b('نقل النقد بين الدرج والخزنة والمصروف النثري والبنك، بموافقة المدير.', 'Cash moved between the drawer, safe, petty cash and bank, with a manager’s approval.') },
        { t: b('موافقة المدير', 'Manager approval'), d: b('رمز المدير على جهاز الكاشير، لفاتورة واحدة بإجماليها.', 'The manager’s PIN on the till, for one invoice at its total.'), needs: 'retail' },
        { t: b('كرت المسؤول', 'Manager’s card'), d: b('يمسحه المدير عند الكاشير ليوافق على مرتجع أو قفل وردية.', 'Scanned at the till to allow a return or the close of a shift.') },
        { t: b('الدفع بضغطة واحدة', 'One-press paying'), d: b('زر للكاش بالضبط وزر لكي نت، كل منهما ينهي الفاتورة.', 'A button for exact cash and one for KNET; each finishes the invoice.') },
        { t: b('العدّ الأعمى والفرق المسموح', 'Blind count and allowed difference'), d: b('العدّ قبل معرفة المتوقع، وحد يومي للفروق الصغيرة.', 'Counting before the expected figure shows, and a daily limit for small differences.') },
        { t: b('أزرار الكاش السريعة', 'Quick cash buttons'), d: b('المبلغ بالضبط أو 5 و10 و20، والباقي محسوب.', 'The exact amount or 5, 10 and 20, with the change worked out.') },
        { t: b('البيع دون إنترنت', 'Offline selling'), d: b('نقد وكي نت على الأجهزة المفعّلة.', 'Cash and KNET on enabled devices.') },
        { t: b('الدفع الإلكتروني', 'Online payment'), d: b('رابط دفع للعميل. ينتظر تفعيل بوابة الدفع.', 'A payment link for customers, waiting for the payment gateway to go live.'), needs: 'onlinePay' }] },
      { k: 'grid', tone: 'soft', h: b('الحجوزات والموظفون', 'Bookings and staff'), items: [
        { t: b('الحجز الإلكتروني', 'Online booking'), d: b('رابط باسم نشاطك وأوقات متاحة فعلًا.', 'A link in your name showing times that are really free.') },
        { t: b('الطابور', 'Queue'), d: b('المحجوز ومن وصل دون موعد في شاشة واحدة.', 'Bookings and walk-ins on one screen.') },
        { t: b('العمولات والبقشيش', 'Commissions and tips'), d: b('محسوبة من الفاتورة، وتُصرف نقدًا أو بتحويل أو مع الراتب.', 'Worked out from invoices, and paid in cash, by transfer or with the salary.') },
        { t: b('الدوام والإجازات', 'Shifts and days off'), d: b('تحدد من يظهر في الحجز ومتى.', 'They decide who can be booked, and when.') }] },
      { k: 'grid', h: b('المخزون والمشتريات', 'Stock and purchasing'), items: [
        { t: b('مخزون لكل فرع', 'Stock per branch'), d: b('بمتوسط التكلفة وسجل حركة كامل.', 'At average cost, with a full movement log.') },
        { t: b('الموردون', 'Suppliers'), d: b('استلام وفواتير ودفعات ومستحقات.', 'Deliveries, bills, payments and what is owed.') },
        { t: b('حسابات الموردين', 'Supplier accounts'), d: b('كشف حساب ومصادقة على الرصيد وبراءة ذمة للطباعة.', 'A statement, a balance confirmation and a clearance to print.'), needs: 'retail' },
        { t: b('سجل المنتج', 'Product history'), d: b('كل حركة بمستندها والرصيد بعدها.', 'Every movement with its document and the balance after it.'), needs: 'retail' },
        { t: b('الباركود والمقاسات', 'Barcodes and sizes'), d: b('باركود لكل وحدة ومقاس ولون.', 'A barcode for each unit, size and colour.'), needs: 'retail' },
        { t: b('الحبة والكرتون', 'Piece and carton'), d: b('سعر العبوة يتبع سعر الحبة ما لم تكتب غيره.', 'The pack price follows the piece price unless you type another.'), needs: 'retail' },
        { t: b('الاستلام بالكرتون', 'Receiving by the carton'), d: b('مسح الباركود وسعر الكرتون، وتكلفة الحبة محسوبة.', 'Scan, type the carton price, and the piece cost is worked out.'), needs: 'retail' },
        { t: b('إعادة الشراء من العميل', 'Buying back from a customer'), d: b('قطعة بعتها برقم تسلسلي تعود بسعر جديد.', 'A piece sold by serial number comes back at a new price.'), needs: 'retail' },
        { t: b('المستودعات والتحويلات', 'Warehouses and transfers'), d: b('مواقع متعددة وتحويل بينها.', 'Several locations and movement between them.'), needs: 'retail' },
        { t: b('الجرد', 'Stocktaking'), d: b('جلسات عدّ ومراجعة فروق.', 'Counting sessions and reviewed differences.'), needs: 'retail' },
        { t: b('أوامر الشراء', 'Purchase orders'), d: b('طلب واستلام جزئي وتكلفة وصول.', 'Ordering, part deliveries and landed cost.'), needs: 'retail' }] },
      { k: 'grid', tone: 'soft', h: b('الحسابات', 'Accounts'), items: [
        { t: b('قيد مزدوج تلقائي', 'Automatic double entry'), d: b('لكل بيع ومرتجع وشراء ومصروف.', 'For every sale, return, purchase and expense.') },
        { t: b('القوائم المالية', 'Financial statements'), d: b('ميزان مراجعة وقائمة دخل ومركز مالي.', 'Trial balance, income statement and balance sheet.') },
        { t: b('الأصول والإهلاك', 'Assets and depreciation'), d: b('قسط ثابت شهري.', 'Monthly, straight-line.') },
        { t: b('الإقفال', 'Closing'), d: b('شهري وسنوي.', 'By month and by year.') }] },
      { k: 'grid', h: b('العملاء', 'Customers'), items: [
        { t: b('ملف العميل', 'Customer file'), d: b('زياراته ومشترياته ورصيده وملاحظاته.', 'Visits, purchases, balance and notes.') },
        { t: b('النقاط والمستويات', 'Points and tiers'), d: b('كسب واستبدال عند الدفع.', 'Earned and redeemed at payment.') },
        { t: b('كارت الأختام', 'Stamp cards'), d: b('مكافأة بعد عدد زيارات، وكارت على هاتف العميل.', 'A reward after a number of visits, with a card on the customer’s phone.') },
        { t: b('الباقات والكوبونات', 'Packages and coupons'), d: b('جلسات مدفوعة مقدمًا وأكواد خصم.', 'Prepaid sessions and discount codes.') },
        { t: b('رسائل واتساب', 'WhatsApp messages'), d: b('تأكيد وتذكير وإيصال، بربط غير رسمي برقمك.', 'Confirmations, reminders and receipts, through an unofficial link to your number.') },
        { t: b('استيراد من إكسل', 'Excel import'), d: b('العملاء والخدمات بمعاينة قبل الحفظ.', 'Customers and services, previewed before saving.') },
        { t: b('كروت الهدايا', 'Gift cards'), d: b('بيع واستخدام على دفعات.', 'Sold once, spent in parts.'), needs: 'retail' }] },
      { k: 'grid', tone: 'soft', h: b('الإدارة والأمان', 'Management and security'), items: [
        { t: b('الأقسام والبحث', 'Sections and search'), d: b('صفحات المتجر في ثمانية أقسام، وتصل إلى أي صفحة بكتابة اسمها.', 'A shop’s pages sit in eight sections, and typing a name takes you to any of them.'), needs: 'retail' },
        { t: b('التقارير', 'Reports'), d: b('فروع وموظفون وأصناف وساعات ذروة.', 'Branches, staff, items and peak hours.') },
        { t: b('الصلاحيات', 'Permissions'), d: b('أدوار جاهزة وأدوار تصنعها.', 'Ready-made roles and ones you create.') },
        { t: b('سجل التدقيق', 'Audit log'), d: b('من فعل ماذا ومتى.', 'Who did what, and when.') },
        { t: b('الدخول بخطوتين', 'Two-step sign-in'), d: b('تطبيق مصادقة أو واتساب.', 'Authenticator app or WhatsApp.') }] }],
    faq: [
      [b('هل كل المزايا في كل الباقات؟', 'Is every feature in every plan?'), b('لا. تختلف الباقات في المزايا وعدد الفروع والمستخدمين. المقارنة الكاملة في صفحة الأسعار.', 'No. Plans differ in features, branches and users. The full comparison is on the pricing page.')],
      [b('هل تتغير هذه القائمة؟', 'Does this list change?'), b('نعم. ننقل الميزة من «قريبًا» إلى متاحة بعد وصولها إلى العملاء فعلًا.', 'Yes. A feature loses its “Coming soon” label only once customers can use it.')]],
  },
  pricing: {
    name: b('الأسعار', 'Pricing'), teaser: b('باقات شهرية بالدينار', 'Monthly plans in KWD'), form: true,
    title: b('أسعار KUW1: باقات شهرية بالدينار الكويتي', 'KUW1 Pricing: Monthly Plans in Kuwaiti Dinars'),
    desc: b('قارن باقات KUW1 الشهرية بالدينار الكويتي: عدد الفروع والمستخدمين والمزايا في كل باقة، مع فترة تجربة مجانية دون بطاقة.', 'Compare KUW1’s monthly plans in Kuwaiti dinars: branches, users and features in each one, with a free trial and no card needed.'),
    h1: b('سعر شهري واضح، بالدينار', 'A clear monthly price, in dinars'),
    sub: b('أول {trial} يومًا مجانًا ودون بطاقة. تدفع بعدها فاتورة شهرية، ولا يوجد عقد سنوي. وللمحلات دفع سنة كاملة بسعر أقل إن أرادت.', 'The first {trial} days are free, with no card. After that it is one monthly invoice, with no annual contract. Shops can choose to pay for a full year at a lower price.'),
    blocks: [
      { k: 'prices', id: 'price', h: b('الباقات', 'Plans') },
      { k: 'rows', tone: 'soft', h: b('ما يشمله السعر وما لا يشمله', 'What the price covers, and what it does not'), items: [
        { t: b('يشمل', 'Included'), d: b('استخدام النظام ضمن حدود الباقة، والتحديثات، وفتح الحساب واستيراد العملاء والخدمات من إكسل.', 'Use of the system within the plan’s limits, updates, opening the account and importing customers and services from Excel.') },
        { t: b('الأجهزة', 'Hardware'), d: b('لا يشملها السعر ولا نبيعها. يعمل النظام على جهازك الحالي، وصفحة الأجهزة تشرح المناسب.', 'Not included, and we do not sell it. The system runs on what you have, and the hardware page explains what suits it.') },
        { t: b('الدفع', 'Payment'), d: b('تحويل بنكي أو كي نت، على فاتورة شهرية، أو سنوية لباقات المحلات.', 'Bank transfer or KNET, against a monthly invoice, or a yearly one for shop plans.') },
        { t: b('التوقف', 'Leaving'), d: b('تتوقف متى شئت، ويمكنك طلب نسخة من بياناتك.', 'Stop whenever you like, and ask for a copy of your data.') }] },
      { k: 'text', h: b('أكثر من حدود الباقات؟', 'Bigger than the plans?'), paras: [
        b('إن كان لديك فروع كثيرة أو متطلبات خاصة، فاكتب ذلك في الطلب. نتفق على السعر كتابة قبل أن تبدأ، ولن تفاجئك فاتورة.', 'If you have many branches or special requirements, say so in the request. We agree the price in writing before you start, so no invoice surprises you.')] }],
    faq: [
      [b('هل توجد باقة سنوية؟', 'Is there an annual plan?'), b('الاشتراك شهري في الأصل. باقات المحلات يمكن دفعها عن سنة كاملة بسعر أقل، وتجد سعر السنة تحت السعر الشهري لكل باقة. باقات الصالونات شهرية فقط.', 'Plans are monthly. Shop plans can also be paid for a full year at a lower price, shown under each plan’s monthly price. Salon plans are monthly only.')],
      [b('ماذا يحدث بعد التجربة؟', 'What happens after the trial?'), b('نتصل بك قبل نهايتها. إن قررت الاستمرار نصدر أول فاتورة، وإن لم ترغب لا تدفع شيئًا.', 'We call you before it ends. If you continue we issue the first invoice, and if not you pay nothing.')],
      [b('هل أستطيع تغيير الباقة؟', 'Can I change plan?'), b('نعم. اطلب ذلك من فريقنا، ويُطبَّق السعر الجديد على الفاتورة التالية.', 'Yes. Ask our team, and the new price applies from the next invoice.')]],
  },
  integrations: {
    name: b('التكاملات', 'Integrations'), teaser: b('ما يرتبط به النظام اليوم', 'What it connects to today'),
    title: b('تكاملات KUW1: كي نت وواتساب وإكسل والطباعة', 'KUW1 Integrations: KNET, WhatsApp, Excel, Printing'),
    desc: b('ما يرتبط به KUW1 فعلًا اليوم: الطابعات الحرارية، وواتساب، وإكسل، ومسودة XBRL، وكيف نتعامل مع كي نت. وما لا يرتبط به بعد.', 'What KUW1 really connects to today: thermal printers, WhatsApp, Excel and draft XBRL, how KNET is handled, and what it does not connect to yet.'),
    h1: b('ما يرتبط به KUW1، وما لا يرتبط به', 'What KUW1 connects to, and what it does not'),
    sub: b('كلمة «تكامل» تُستخدم كثيرًا. هنا نشرح ما يحدث فعلًا في كل حالة.', '“Integration” is a loose word. Here is what actually happens in each case.'),
    blocks: [
      { k: 'table', h: b('الوضع اليوم', 'Where things stand'), head: [b('الخدمة', 'Service'), b('ما يحدث', 'What happens'), b('الحالة', 'Status')], rows: [
        [b('الطابعات الحرارية', 'Thermal printers'), b('طباعة مباشرة 58 و80 مم من تطبيق أندرويد، أو من المتصفح', 'Direct 58 and 80 mm printing from the Android app, or from the browser'), b('متاح', 'Available')],
        [b('واتساب', 'WhatsApp'), b('رسائل من رقم نشاطك بعد مسح رمز. الربط غير رسمي', 'Messages from your number after scanning a code. The link is unofficial'), b('متاح', 'Available')],
        [b('إكسل وCSV', 'Excel and CSV'), b('استيراد العملاء والخدمات، وتصدير التقارير', 'Import customers and services, export reports'), b('متاح', 'Available')],
        [b('XBRL', 'XBRL'), b('مسودة بيانات مالية يراجعها المدقق', 'A draft filing for your auditor to review'), b('متاح', 'Available')],
        [b('أجهزة كي نت', 'KNET terminals'), b('يسجّل الكاشير رقم الموافقة يدويًا، ثم تطابق التسويات', 'The cashier records the approval code by hand, then you match settlements'), b('دون ربط مباشر', 'No direct link')],
        [b('الدفع الإلكتروني', 'Online payment'), b('رابط دفع للعميل، ينتظر تفعيل بوابة الدفع', 'A payment link, waiting for the gateway to go live'), b('قريبًا', 'Coming soon')],
        [b('المتاجر الإلكترونية وتطبيقات التوصيل', 'Online shops and delivery apps'), b('لا يوجد ربط', 'No connection'), b('غير متاح', 'Not available')]] },
      { k: 'text', tone: 'soft', h: b('عن ربط واتساب', 'About the WhatsApp link'), paras: [
        b('الربط يتم عبر رقمك مباشرة وليس عبر واجهة ميتا الرسمية. لذلك قد توقف ميتا الرقم إذا استُخدم في رسائل مزعجة. ننصح برقم مخصص للنشاط، وبمراسلة من وافق فقط.', 'The link uses your own number and not Meta’s official interface, so Meta may ban a number used for unwanted messages. We recommend a number kept for the business, and messaging only people who agreed.')] },
      { k: 'links', h: b('اقرأ أيضًا', 'Read next'), to: ['hardware', 'security', 'products/accounting'] }],
    faq: [
      [b('هل لديكم واجهة برمجية مفتوحة؟', 'Do you have a public API?'), b('لا توجد واجهة برمجية عامة للعملاء حاليًا. أخبرنا بما تريد ربطه ونقول لك ما الممكن.', 'There is no public API for customers at the moment. Tell us what you want to connect and we will say what is possible.')],
      [b('هل أستطيع نقل بياناتي من نظامي الحالي؟', 'Can I move data from my current system?'), b('نعم، إذا استطعت تصديرها إلى إكسل. نستورد العملاء والخدمات، وتبقى الفواتير القديمة في نظامك السابق.', 'Yes, if you can export it to Excel. We import customers and services; old invoices stay in your previous system.')]],
  },
  hardware: {
    name: b('الأجهزة', 'Hardware'), teaser: b('ما تحتاجه وما جرّبناه', 'What you need and what we support'),
    title: b('أجهزة الكاشير المناسبة لنظام KUW1 في الكويت', 'POS Hardware for KUW1 in Kuwait'),
    desc: b('ما الأجهزة التي تحتاجها لتشغيل KUW1: جهاز لوحي أو حاسوب، وطابعة حرارية 58 أو 80 مم، وأين نقف من الماسحات ودرج النقود وكي نت.', 'The hardware KUW1 needs: a tablet or computer, a 58 or 80 mm thermal printer, and where we stand on scanners, cash drawers and KNET terminals.'),
    h1: b('ابدأ بالجهاز الذي عندك', 'Start with the device you already have'),
    sub: b('جهاز لوحي أو حاسوب ومتصفح حديث يكفيان للبيع. أضف الطابعة عندما تحتاج إليها.', 'A tablet or computer with a modern browser is enough to sell. Add a printer when you need one.'),
    blocks: [
      { k: 'table', h: b('فئات الأجهزة', 'Device by device'), head: [b('الجهاز', 'Device'), b('كيف يعمل مع KUW1', 'How it works with KUW1'), b('الحالة', 'Status')], rows: [
        [b('جهاز لوحي أو حاسوب', 'Tablet or computer'), b('أي متصفح حديث، وتطبيق أندرويد للأجهزة اللوحية', 'Any modern browser, plus an Android tablet app'), b('متاح', 'Available')],
        [b('طابعة إيصالات', 'Receipt printer'), b('حرارية 58 أو 80 مم تدعم ESC/POS، عبر USB أو بلوتوث أو الشبكة', '58 or 80 mm thermal with ESC/POS, over USB, Bluetooth or the network'), b('متاح', 'Available')],
        [b('ماسح باركود', 'Barcode scanner'), b('الماسحات التي تعمل كلوحة مفاتيح', 'Scanners that act as a keyboard'), b('متاح للمتاجر', 'Available for shops')],
        [b('درج النقود', 'Cash drawer'), b('يفتح عبر الطابعة', 'Opened through the printer'), b('متاح للمتاجر', 'Available for shops')],
        [b('شاشة العميل', 'Customer display'), b('شاشة ثانية تعرض الفاتورة', 'A second screen showing the invoice'), b('متاح للمتاجر', 'Available for shops')],
        [b('جهاز جرد محمول', 'Handheld for stock'), b('تطبيق KUW1 Stock', 'The KUW1 Stock app'), b('قريبًا', 'Coming soon')],
        [b('جهاز كي نت', 'KNET terminal'), b('جهاز البنك كما هو، ويُسجَّل رقم الموافقة في الفاتورة', 'Your bank’s terminal as it is; the approval code goes on the invoice'), b('دون ربط مباشر', 'No direct link')]],
        note: b('لا ننشر أسماء طرازات لأننا لم نختبر قائمة معتمدة بعد. أحضر طابعتك إلى العرض ونجرّبها معك.', 'We do not list models because we have not tested an approved list yet. Bring your printer to the demo and we will try it with you.') },
      { k: 'steps', tone: 'soft', h: b('قبل أن تشتري أي جهاز', 'Before you buy anything'), items: [
        [b('جرّب بما لديك', 'Try what you have'), b('افتح النظام في فترة التجربة على جهازك الحالي.', 'Run the trial on your current device.')],
        [b('اطبع إيصالًا', 'Print a receipt'), b('اختبر الطابعة بإيصال عربي وآخر إنجليزي.', 'Test the printer with an Arabic receipt and an English one.')],
        [b('ثم اشترِ', 'Then buy'), b('من أي مورد تختاره. لسنا مرتبطين بمورد أجهزة.', 'From any supplier you like. We are not tied to one.')]] },
      { k: 'links', h: b('اقرأ أيضًا', 'Read next'), to: ['products/pos', 'integrations', 'pricing'] }],
    faq: [
      [b('هل تبيعون الأجهزة؟', 'Do you sell hardware?'), b('لا. ننصحك بالمواصفات، وتشتري من المورد الذي تختاره.', 'No. We advise on specifications and you buy from the supplier you choose.')],
      [b('هل يعمل على الآيباد؟', 'Does it work on an iPad?'), b('نعم من المتصفح. الطباعة المباشرة على الطابعات الحرارية متاحة في تطبيق أندرويد.', 'Yes, in the browser. Direct thermal printing is in the Android app.')]],
  },
  demo: {
    name: b('احجز عرضًا', 'Book a demo'), teaser: b('عرض مجاني على بيانات تجريبية', 'A free walk-through on sample data'), form: true,
    title: b('احجز عرضًا تجريبيًا مجانيًا لنظام KUW1', 'Book a Free KUW1 Demo'),
    desc: b('احجز عرضًا مجانيًا لنظام KUW1 في الكويت. نتصل بك لتحديد الموعد، ونعرض النظام على حالات من عملك، بالعربية أو الإنجليزية.', 'Book a free KUW1 demo in Kuwait. We call to agree a time, then walk through the system using situations from your own business, in Arabic or English.'),
    h1: b('شاهد KUW1 على حالة من عملك', 'See KUW1 handle a case from your business'),
    sub: b('اترك بياناتك، ونتصل بك لتحديد موعد يناسبك. العرض مجاني ولا يلزمك بشيء.', 'Leave your details and we will call to agree a time that suits you. The demo is free and commits you to nothing.'),
    blocks: [
      { k: 'steps', h: b('كيف يسير العرض', 'How the demo goes'), items: [
        [b('مكالمة قصيرة', 'A short call'), b('نفهم نشاطك ونتفق على الموعد.', 'We learn what you do and agree a time.')],
        [b('عرض مباشر', 'A live walk-through'), b('بيع ومرتجع وإقفال وتقرير، على بيانات تجريبية.', 'A sale, a return, a closing and a report, on sample data.')],
        [b('أسئلتك', 'Your questions'), b('بما فيها ما لا يفعله النظام.', 'Including what the system does not do.')],
        [b('تجربة إن رغبت', 'A trial, if you want one'), b('نفتح لك حسابًا لمدة {trial} يومًا دون بطاقة.', 'We open an account for {trial} days, with no card.')]] }],
    faq: [
      [b('ما الذي أحضره معي؟', 'What should I bring?'), b('سؤالًا أو مشكلة حقيقية من الأسبوع الماضي، وقائمة خدماتك أو أصنافك إن كانت جاهزة.', 'A real question or problem from last week, and your list of services or items if you have one.')],
      [b('ماذا تفعلون ببياناتي؟', 'What do you do with my details?'), b('نستخدمها للتواصل معك بخصوص طلبك فقط. التفاصيل في سياسة الخصوصية.', 'We use them only to contact you about your request. The privacy policy has the details.')]],
  },
  contact: {
    name: b('تواصل معنا', 'Contact'), teaser: b('المبيعات والأسئلة العامة', 'Sales and general questions'), form: true,
    title: b('تواصل مع KUW1 في الكويت', 'Contact KUW1 in Kuwait'),
    desc: b('تواصل مع فريق KUW1 في الكويت للأسئلة عن النظام والأسعار والفروع. اترك بياناتك ونتصل بك بالعربية أو الإنجليزية.', 'Contact the KUW1 team in Kuwait with questions about the system, pricing or branches. Leave your details and we will call you, in Arabic or English.'),
    h1: b('تحدّث مع شخص يعرف النظام', 'Talk to someone who knows the system'),
    sub: b('اكتب سؤالك في الطلب. نرد على الرقم الذي تتركه وبالطريقة التي تختارها.', 'Put your question in the request. We reply on the number you leave, in the way you choose.'),
    blocks: [
      { k: 'rows', h: b('أي طريق أسرع لك؟', 'Which way is quicker for you?'), items: [
        { t: b('أنت عميل حاليًا', 'You are already a customer'), d: b('افتح تذكرة من شاشة الدعم داخل النظام، فتصلنا مع بيانات حسابك.', 'Open a ticket from the Support screen inside the system, so it reaches us with your account.') },
        { t: b('تفكر في الاشتراك', 'You are thinking of subscribing'), d: b('استخدم النموذج في هذه الصفحة.', 'Use the form on this page.') },
        { t: b('سؤال عن الخصوصية', 'A privacy question'), d: b('سياسة الخصوصية تشرح ما نحفظه وكيف تطلب حذفه.', 'The privacy policy explains what we keep and how to ask us to delete it.') }] }],
    faq: [
      [b('بأي لغة تتواصلون؟', 'Which languages do you speak?'), b('بالعربية والإنجليزية.', 'Arabic and English.')],
      [b('هل لديكم فرع أزوره؟', 'Is there an office I can visit?'), b('لا نعلن عنوانًا للزيارة حاليًا. نتواصل بالهاتف أو واتساب أو البريد ونتفق على الأنسب.', 'We do not publish a visiting address at the moment. We talk by phone, WhatsApp or email and agree what suits you.')]],
  },
  about: {
    name: b('عن KUW1', 'About'), teaser: b('من نحن وكيف نبني', 'Who we are and how we build'),
    title: b('عن KUW1: منصة إدارة أعمال من الكويت', 'About KUW1: A Business Platform from Kuwait'),
    desc: b('KUW1 منصة لإدارة الأعمال تبدأ من الكويت: بيع ومخزون وحسابات وعملاء في سجل واحد، بالعربية أولًا، وبوعود يمكن التحقق منها.', 'KUW1 is a business platform starting in Kuwait: sales, stock, accounts and customers in one record, Arabic first, with claims you can check.'),
    h1: b('KUW1: عمل واحد، وسجل واحد', 'KUW1: one business, one record'),
    sub: b('نبني برامج لأصحاب الأعمال الذين تعبوا من نظام للكاشير، وملف للمخزون، ودفتر للحسابات، ومحادثات للعملاء.', 'We build software for owners who are tired of a till here, a stock sheet there, a ledger somewhere else and customers in a chat app.'),
    blocks: [
      { k: 'text', h: b('لماذا بدأنا بالصالونات', 'Why we started with salons'), paras: [
        b('الصالون يجمع أصعب ما في العمل الصغير: موعد، وموظف بعمولة، ومنتج من المخزون، وعميل يعود. من يحل ذلك جيدًا يفهم ما يحتاجه المتجر أيضًا.', 'A salon packs the hard parts of a small business into one visit: an appointment, staff on commission, a product from stock and a customer who returns. Solve that well and you understand what a shop needs too.'),
        b('بدأنا بالصالونات ومحلات الحلاقة، ثم بنينا للمتاجر والبقالات والجملة على الأساس نفسه: الدينار، والوردية، والمخزون، والقيد.', 'We started with salons and barbershops, then built for shops, groceries and wholesalers on the same base: the dinar, the shift, the stock and the journal entry.')] },
      { k: 'rows', tone: 'soft', h: b('كيف نعمل', 'How we work'), items: [
        { t: b('العربية أولًا', 'Arabic first'), d: b('تُصمَّم الشاشة بالعربية ثم الإنجليزية، لا العكس.', 'Screens are designed in Arabic and then English, not the other way round.') },
        { t: b('الدينار بثلاث خانات', 'Three decimals, always'), d: b('الفلوس تُحسب بالفلس، دون تقريب خفي.', 'Money is worked out to the fils, with no hidden rounding.') },
        { t: b('لا نحذف التاريخ', 'History stays'), d: b('التصحيح عملية جديدة ظاهرة، لا تعديل صامت.', 'A correction is a new, visible entry, never a silent edit.') },
        { t: b('نقول ما ينقصنا', 'We say what is missing'), d: b('كل ميزة قادمة عليها علامة «قريبًا».', 'Everything not ready carries a “Coming soon” label.') }] },
      { k: 'links', h: b('اعرف أكثر', 'Find out more'), to: ['products', 'security', 'contact'] }],
    faq: [
      [b('ما علاقة KUW1 بـ «قصّة»؟', 'What is the link between KUW1 and Qassa?'), b('«قصّة» هو الاسم الذي بدأ به النظام للصالونات، وما زال يظهر داخل بعض الشاشات والتطبيقات. KUW1 هو الاسم التجاري للمنصة كلها. حسابك وبياناتك ورابط دخولك لم تتغير.', 'Qassa is the name the salon system started with, and it still appears inside some screens and apps. KUW1 is the commercial name of the whole platform. Your account, data and sign-in link have not changed.')],
      [b('هل تعملون خارج الكويت؟', 'Do you work outside Kuwait?'), b('نبدأ بالكويت. نخطط لدول الخليج لاحقًا، وليس لدينا تاريخ معلن.', 'We are starting with Kuwait. The rest of the GCC is planned for later, with no announced date.')]],
  },
  security: {
    name: b('الأمان', 'Security'), teaser: b('كيف نحمي حسابك وبياناتك', 'How your account and data are protected'),
    title: b('الأمان وحماية البيانات في KUW1', 'Security and Data Protection at KUW1'),
    desc: b('كيف يحمي KUW1 بيانات نشاطك: عزل بيانات كل شركة، وصلاحيات لكل موظف، ودخول بخطوتين، وسجل تدقيق، وما لم نحصل عليه من شهادات.', 'How KUW1 protects your data: each company kept apart, permissions per person, two-step sign-in and an audit log, plus the certifications we do not hold.'),
    h1: b('بياناتك لك، ونقول كيف نحميها', 'Your data is yours, and here is how we guard it'),
    sub: b('هذه ضوابط موجودة في النظام اليوم، لا نوايا. وفي آخر الصفحة ما لم نفعله بعد.', 'These controls exist in the system today, not in a plan. The end of the page says what we have not done yet.'),
    blocks: [
      { k: 'rows', h: b('ما يحمي حسابك', 'What protects your account'), items: [
        { t: b('عزل الشركات', 'Companies kept apart'), d: b('كل طلب مقيّد تلقائيًا بشركة صاحبه، وقاعدة البيانات ترفض أي ربط بين سجلات شركتين.', 'Every request is limited to its own company automatically, and the database refuses any link between two companies’ records.') },
        { t: b('صلاحيات دقيقة', 'Fine-grained permissions'), d: b('من يبيع، ومن يُرجع، ومن يرى التكلفة، ومن يرى الحسابات، ولكل فرع على حدة.', 'Who sells, who refunds, who sees cost and who sees the accounts, branch by branch.') },
        { t: b('دخول بخطوتين', 'Two-step sign-in'), d: b('رمز من تطبيق المصادقة أو واتساب، مع قائمة أجهزة موثوقة تلغي منها ما تشاء.', 'A code from an authenticator app or WhatsApp, with a list of trusted devices you can revoke.') },
        { t: b('كلمات المرور', 'Passwords'), d: b('لا نحفظها كنص. تُخزَّن بخوارزمية Argon2، وتُبطَّأ محاولات التخمين.', 'Never stored as text. They are kept with Argon2, and guessing attempts are slowed down.') },
        { t: b('سجل التدقيق', 'Audit log'), d: b('العمليات الحساسة مسجّلة باسم من نفذها ووقتها.', 'Sensitive actions are recorded with who did them and when.') },
        { t: b('دخول الدعم', 'Support access'), d: b('إذا احتاج فريقنا إلى رؤية حسابك، يكون الدخول للقراءة فقط، ولمدة محددة، وبسبب مكتوب ومسجّل.', 'If our team needs to look at your account, access is read-only, time-limited and logged with a written reason.') }] },
      { k: 'pairs', tone: 'soft', h: b('أخطاء يمنعها التصميم', 'Mistakes the design prevents'), heads: [b('ما قد يحدث', 'What could happen'), b('ما يمنعه', 'What stops it')], items: [
        [b('موظف يعتمد نقص صندوقه', 'Someone signs off their own shortage'), b('الاعتماد لشخص آخر حصرًا', 'Only another person can approve it')],
        [b('ضغط زر الدفع مرتين', 'The pay button is pressed twice'), b('العملية تُسجَّل مرة واحدة', 'The sale is recorded once')],
        [b('حذف فاتورة لإخفاء مبلغ', 'An invoice is deleted to hide cash'), b('لا حذف للفواتير، بل مرتجع ظاهر', 'Invoices cannot be deleted, only returned in plain sight')]] },
      { k: 'text', h: b('ما لا ندّعيه', 'What we do not claim'), paras: [
        b('لا نحمل شهادة ISO 27001 أو SOC 2 أو PCI DSS، ولم يُجرِ طرف خارجي اختبار اختراق للنظام بعد.', 'We do not hold ISO 27001, SOC 2 or PCI DSS certification, and no outside party has carried out a penetration test yet.'),
        b('لا نخزّن أرقام البطاقات. الدفع بالكي نت يتم على جهاز البنك.', 'We do not store card numbers. KNET payments happen on your bank’s terminal.'),
        b('إن كان لديك متطلبات محددة للنسخ الاحتياطي أو مكان الاستضافة، فاسألنا قبل الاشتراك ونجيبك كتابة.', 'If you have specific requirements for backups or hosting location, ask before you subscribe and we will answer in writing.')] },
      { k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['products/business', 'integrations', 'contact'] }],
    faq: [
      [b('هل يرى موظفوكم أرقام مبيعاتي؟', 'Can your staff see my sales?'), b('لا يفتح فريقنا حسابك إلا عبر دخول الدعم: للقراءة فقط، ولوقت محدد، وبسبب يُسجَّل.', 'Our team opens your account only through support access: read-only, for a limited time and with a recorded reason.')],
      [b('كيف أبلغ عن مشكلة أمنية؟', 'How do I report a security problem?'), b('أرسلها عبر صفحة التواصل واكتب «أمان» في أول الرسالة. لا ترسل كلمات مرور أو بيانات عملاء.', 'Send it through the contact page and start the message with “Security”. Do not send passwords or customer data.')],
      [b('هل أستطيع حذف بياناتي؟', 'Can I have my data deleted?'), b('نعم، صفحة حذف الحساب تشرح الخطوات وما يجب الاحتفاظ به قانونًا.', 'Yes. The account deletion page explains the steps and what the law requires to be kept.')]],
  },
  support: {
    name: b('مركز المساعدة', 'Help center'), teaser: b('كيف تحصل على المساعدة', 'How to get help'),
    title: b('مركز مساعدة KUW1 والدعم الفني', 'KUW1 Help Center and Support'),
    desc: b('كيف تحصل على مساعدة في KUW1: تذاكر الدعم داخل النظام، وحل مشاكل الدخول والطباعة وانقطاع الإنترنت، ومقالات عملية في المدونة.', 'How to get help with KUW1: support tickets inside the system, fixes for sign-in, printing and lost connections, and practical articles on the blog.'),
    h1: b('المساعدة تبدأ من هنا', 'Help starts here'),
    sub: b('جرّب الحلول السريعة أولًا. وإن لم تنفع، فافتح تذكرة من داخل النظام.', 'Try the quick fixes first. If they do not help, open a ticket from inside the system.'),
    blocks: [
      { k: 'rows', h: b('حلول سريعة', 'Quick fixes'), items: [
        { t: b('لا أستطيع الدخول', 'I can’t sign in'), d: b('استخدم «نسيت كلمة المرور» في صفحة الدخول. إن لم يصلك شيء، فاطلب من مالك الحساب إعادة تعيينها.', 'Use “Forgot password” on the sign-in page. If nothing arrives, ask the account owner to reset it.') },
        { t: b('الطابعة لا تطبع', 'The printer won’t print'), d: b('تأكد من الورق والاتصال، ثم اطبع إيصال اختبار من إعدادات الطباعة في تطبيق أندرويد.', 'Check paper and connection, then print a test receipt from the printing settings in the Android app.') },
        { t: b('انقطع الإنترنت', 'The internet is down'), d: b('إن كان الجهاز مفعّلًا للبيع دون إنترنت، فأكمل نقدًا أو كي نت. لا تمسح بيانات المتصفح قبل إرسال الإيصالات.', 'If the device is enabled for offline selling, carry on with cash or KNET. Do not clear the browser’s data before the receipts are sent.') },
        { t: b('فرق في الصندوق', 'The drawer doesn’t match'), d: b('أعد العدّ بالفئات، ثم راجع المرتجعات والمصروفات النقدية في الوردية نفسها.', 'Count again by denomination, then check cash returns and expenses in the same shift.') }] },
      { k: 'shot', shot: 'retail-help', h: b('زر «مساعدة» في كل صفحة', 'A Help button on every page'), p: b('يفحص الصفحة ويخبرك أين المشكلة وماذا تفعل، دون أن يغيّر أي بيانات. وفي الكاشير يفحص الوردية والطابعة والفواتير التي لم تُرسل.', 'It checks the page and tells you what is wrong and what to do, without changing any data. On the till it also checks the shift, the printer and invoices not sent yet.'),
        points: [b('ترسل المشكلة إلى الدعم من المكان نفسه وتتابع الرد', 'Send the problem to support from the same place and follow the answer'), b('لا تُرسل معها بيانات عملاء ولا كلمات مرور', 'No customer details or passwords are sent with it'), b('كل موظف يرى طلباته هو، والمدير يرى طلبات الشركة', 'Each employee sees their own requests; whoever manages the company sees all')] },
      { k: 'steps', tone: 'soft', h: b('افتح تذكرة مفيدة', 'Open a ticket that gets solved'), items: [
        [b('من داخل النظام', 'From inside the system'), b('من زر «مساعدة»، فتصل التذكرة مع الصفحة والفرع ونتيجة الفحص.', 'From the Help button, so the ticket arrives with the page, the branch and the check’s result.')],
        [b('رقم الفاتورة', 'The invoice number'), b('أو اسم الشاشة، ووقت حدوث المشكلة.', 'Or the name of the screen, and when it happened.')],
        [b('صورة للشاشة', 'What you saw'), b('انسخ رسالة الخطأ كما ظهرت، ودون بيانات عملاء.', 'Copy the error message as it appeared, without customer details.')]] },
      { k: 'links', h: b('اقرأ أيضًا', 'Read next'), to: ['faq', 'hardware', 'contact'] }],
    faq: [
      [b('ما ساعات الدعم؟', 'What are your support hours?'), b('لا نعلن ساعات أو مدة رد مضمونة حاليًا. اسأل فريق المبيعات عمّا يناسب ساعات عملك قبل الاشتراك.', 'We do not publish guaranteed hours or response times at the moment. Ask the sales team what fits your opening hours before you subscribe.')],
      [b('هل يوجد تدريب للموظفين؟', 'Is there staff training?'), b('في الحساب الجديد وضع تدريب تجرّب فيه البيع، ثم تُمسح بياناته عند بدء العمل الفعلي.', 'A new account starts in training mode, where you can practise selling. Its data is erased when you go live.')]],
  },
  faq: {
    name: b('الأسئلة الشائعة', 'FAQs'), teaser: b('إجابات مباشرة قبل أن تشترك', 'Straight answers before you subscribe'),
    title: b('الأسئلة الشائعة عن نظام KUW1', 'KUW1 FAQs: Straight Answers Before You Subscribe'),
    desc: b('إجابات مباشرة عن KUW1: البدء والأجهزة والمحاسبة ونقل البيانات والفروع والعمل دون إنترنت وطرق الدفع والدعم والفواتير الشهرية.', 'Straight answers about KUW1: getting started, hardware, accounting, moving your data, branches, offline use, payment methods, support and billing.'),
    h1: b('أسئلة يطرحها أصحاب الأعمال قبل الاشتراك', 'What owners ask before they subscribe'),
    sub: b('إن لم تجد سؤالك هنا فاكتبه لنا.', 'If yours is not here, send it to us.'),
    blocks: [{ k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['pricing', 'support', 'security'] }],
    faq: [],   // the full list: HOME_FAQ below
  },
  terms: {
    name: b('شروط الموقع', 'Website terms'), teaser: b('استخدام هذا الموقع', 'Using this website'), noindex: true, legal: true,
    title: b('شروط استخدام موقع KUW1', 'KUW1 Website Terms'),
    desc: b('شروط استخدام موقع KUW1 التعريفي: ما يعرضه الموقع، والأسعار، والعلامات، وكيف يُتفق على شروط الاشتراك نفسه.', 'Terms for using the KUW1 marketing website: what it shows, prices, trademarks, and how the terms of a subscription are agreed.'),
    h1: b('شروط استخدام الموقع', 'Website terms'),
    sub: b('تخص هذه الصفحة الموقع التعريفي فقط. شروط الاشتراك في النظام يُتفق عليها كتابة قبل البدء، وللحساب التجريبي الذي تفتحه بنفسك شروط التجربة.', 'This page covers the public website only. The terms of a subscription are agreed in writing before you start, and a trial account you open yourself has the trial terms.'),
    blocks: [
      { k: 'text', h: b('محتوى الموقع', 'What the site shows'), paras: [
        b('نحرص على أن تكون المعلومات صحيحة، وقد تتغير مع تطور النظام. ما عليه علامة «قريبًا» ليس متاحًا، ولا يُعد عرضًا ملزمًا أو وعدًا بتاريخ.', 'We work to keep the information correct, and it may change as the system develops. Anything marked “Coming soon” is not available and is neither a binding offer nor a promise of a date.'),
        b('الأسماء والأرقام في صور الشاشات بيانات تجريبية ولا تخص أشخاصًا أو شركات حقيقية.', 'Names and figures in the screenshots are sample data and do not belong to real people or companies.')] },
      { k: 'text', tone: 'soft', h: b('الأسعار', 'Prices'), paras: [
        b('تُعرض الأسعار بالدينار الكويتي شهريًا من إعدادات الاشتراك الحالية. السعر الملزم هو المذكور في فاتورتك أو اتفاقك المكتوب.', 'Prices are shown per month in Kuwaiti dinars, from the current subscription settings. The binding price is the one on your invoice or in your written agreement.')] },
      { k: 'text', h: b('الاستخدام والعلامات', 'Use and trademarks'), paras: [
        b('لا تستخدم النموذج لإرسال بيانات غيرك دون إذنه، أو لإرسال محتوى آلي أو ضار.', 'Do not use the form to send someone else’s details without permission, or automated or harmful content.'),
        b('KNET وWhatsApp وExcel وAndroid علامات لأصحابها. ذكرها لا يعني شراكة أو اعتمادًا منهم.', 'KNET, WhatsApp, Excel and Android are trademarks of their owners. Mentioning them does not mean a partnership with or approval by them.')] },
      { k: 'text', tone: 'soft', h: b('الخصوصية', 'Privacy'), paras: [
        b('سياسة الخصوصية تشرح ما نجمعه عند إرسال النموذج وكيف نستخدمه.', 'The privacy policy explains what we collect when you send the form and how we use it.')] }],
    faq: [],
  },
  // A draft: the owner or a lawyer reads it before sign-up on the site is opened. A new wording gets a new TERMS_VERSION (backend services/signup.py).
  'trial-terms': {
    name: b('شروط التجربة', 'Trial terms'), teaser: b('الحساب التجريبي الذي تفتحه بنفسك', 'The trial account you open yourself'), noindex: true, legal: true,
    title: b('شروط التجربة المجانية لنظام KUW1', 'KUW1 Free Trial Terms'),
    desc: b('شروط الحساب التجريبي الذي يفتحه صاحب العمل بنفسه في KUW1: المدة، وما يتاح خلالها، وما يحدث لبياناتك بعدها، ومسؤوليات الطرفين.', 'Terms of the trial account you open on KUW1: how long it lasts, what it includes, what happens to your data afterwards, and who is responsible for what.'),
    h1: b('شروط التجربة المجانية', 'Free trial terms'),
    sub: b('توافق على هذه الشروط عندما تفتح حسابًا تجريبيًا بنفسك من الموقع.', 'You accept these terms when you open a trial account yourself on the site.'),
    blocks: [
      { k: 'text', h: b('التجربة', 'The trial'), paras: [
        b('التجربة مجانية ولا تطلب بطاقة. تظهر مدتها عند التسجيل وداخل حسابك، ولا تتحول إلى اشتراك مدفوع من تلقاء نفسها.', 'The trial is free and asks for no card. Its length is shown when you sign up and inside your account, and it never turns into a paid subscription by itself.'),
        b('يفتح الحساب شخص مخوّل من صاحب النشاط، باسم نشاط حقيقي ورقم واتساب يخصه. حساب واحد لكل نشاط.', 'The account is opened by someone authorised by the business, with the name of a real business and a WhatsApp number of their own. One account for each business.'),
        b('نذكّرك على واتساب قبل نهاية التجربة بأسبوع وقبلها بيوم.', 'We remind you on WhatsApp a week before the trial ends and the day before.')] },
      { k: 'text', tone: 'soft', h: b('مراجعة الحساب', 'Review of the account'), paras: [
        b('يبدأ الحساب في وضع التدريب، ويراجعه فريقنا قبل تفعيل عنوانه على الإنترنت ودعوة الموظفين وربط واتساب. ويبدأ فريقنا العمل الفعلي بعد الاتفاق معك.', 'The account starts in training mode. Our team reviews it before its web address works and before staff are invited or WhatsApp is connected, and goes live for you once you agree.'),
        b('قد نرفض اسمًا يخص جهة أخرى، أو نوقف حسابًا يُستخدم للإضرار بالآخرين أو لإرسال رسائل مزعجة أو لنشاط يخالف القانون.', 'We may refuse a name that belongs to someone else, or stop an account used to harm others, to send unwanted messages or for an unlawful activity.'),
        b('عند بدء العمل الفعلي تُمسح مبيعات التدريب وعملاؤه نهائيًا، ويبقى ما جهّزته من منتجات وخدمات وإعدادات.', 'Going live erases the practice sales and customers for good, and keeps the products, services and settings you prepared.')] },
      { k: 'text', h: b('بعد نهاية التجربة', 'After the trial'), paras: [
        b('إن لم تشترك يصبح الحساب للقراءة فقط: ترى بياناتك ولا تضيف إليها. وعند الاشتراك يعود كما كان، ولا تُحاسب عن مدة التوقف.', 'If you do not subscribe, the account becomes read-only: you see your data and add nothing to it. When you subscribe it works again, and you are not charged for the time it was closed.'),
        b('نحتفظ ببياناتك 90 يومًا على الأقل بعد نهاية التجربة، ثم نراجع مصيرها، ولا تُحذف تلقائيًا. تستطيع في أي وقت أن تطلب نسخة منها أو حذفها.', 'We keep your data for at least 90 days after the trial ends, then decide what to do with it; nothing is deleted automatically. You can ask for a copy of it, or for its deletion, at any time.'),
        b('الاشتراك المدفوع يبدأ باتفاق معك على الباقة والسعر.', 'A paid subscription starts with an agreement with you on the plan and the price.')] },
      { k: 'text', tone: 'soft', h: b('المسؤولية', 'Responsibilities'), paras: [
        b('بياناتك ملك لك. أنت مسؤول عن صحة ما تدخله، وعن إذن عملائك وموظفيك باستخدام بياناتهم، وعن سرية كلمة المرور.', 'Your data is yours. You are responsible for the accuracy of what you enter, for having your customers’ and staff’s permission to use their details, and for keeping your password secret.'),
        b('التجربة للتعرف على النظام وتُقدَّم كما هي. لا تعتمد عليها وحدها في حساباتك أو التزاماتك القانونية قبل أن تشترك وتبدأ العمل الفعلي.', 'The trial is for getting to know the system and is provided as it is. Do not rely on it alone for your accounts or legal obligations before you subscribe and go live.')] },
      { k: 'text', h: b('الخصوصية والتغييرات', 'Privacy and changes'), paras: [
        b('سياسة الخصوصية تشرح ما نجمعه عند التسجيل ومدة حفظه. إذا تغيّرت هذه الشروط ننشر النسخة الجديدة هنا، ونحفظ مع حسابك رقم النسخة التي وافقت عليها.', 'The privacy policy explains what we collect when you sign up and how long we keep it. If these terms change we publish the new version here, and your account records which version you accepted.')] }],
    faq: [],
  },
}

/** Home shows the first ones; /faq shows them all. Keep the answers in step with the product. */
export const HOME_FAQ: SitePage['faq'] = [
  [b('ما هو KUW1؟', 'What is KUW1?'), b('KUW1 منصة لإدارة الأعمال في الكويت تجمع البيع والمخزون والحسابات والعملاء والتقارير. للمحلات والبقالات وتجار الجملة، وللصالونات ومحلات الحلاقة.', 'KUW1 is a business management platform for Kuwait that brings together sales, stock, accounts, customers and reports. It is for shops, groceries and wholesalers, and for salons and barbershops.')],
  [b('كيف أبدأ؟', 'How do I get started?'), b('اطلب عرضًا أو تجربة من الموقع. يتصل بك فريقنا ويفتح الحساب ويستورد بياناتك.', 'Request a demo or trial on this site. Our team calls you, opens the account and imports your data.')],
  [b('كم سعر الاشتراك؟', 'How much does it cost?'), b('تبدأ الباقات من {from} شهريًا، وأول {trial} يومًا مجانًا دون بطاقة. تختلف الباقات في عدد الفروع والمستخدمين والمزايا.', 'Plans start from {from} a month, and the first {trial} days are free with no card. Plans differ in branches, users and features.')],
  [b('ما الأجهزة التي أحتاجها؟', 'What hardware do I need?'), b('جهاز لوحي أو حاسوب بمتصفح حديث. الطابعة الحرارية اختيارية، ويدعم تطبيق أندرويد طابعات 58 و80 مم.', 'A tablet or computer with a modern browser. A thermal printer is optional; the Android app supports 58 and 80 mm printers.')],
  [b('هل المحاسبة حقيقية أم مجرد تقارير؟', 'Is it real accounting or just reports?'), b('قيد مزدوج كامل: كل فاتورة ومرتجع وشراء يُنشئ قيدًا متوازنًا، ومنه ميزان المراجعة وقائمة الدخل والمركز المالي. ويبقى دور محاسبك في المراجعة.', 'Full double entry: each sale, return and purchase creates a balanced entry, which feeds the trial balance, income statement and balance sheet. Your accountant still reviews it.')],
  [b('هل أستطيع نقل بياناتي من نظام آخر؟', 'Can I move my data from another system?'), b('نعم، العملاء والخدمات من ملف إكسل. الفواتير القديمة تبقى في نظامك السابق.', 'Yes, customers and services from an Excel file. Old invoices stay in your previous system.')],
  [b('كيف تعمل إدارة الفروع؟', 'How does branch management work?'), b('لكل فرع صندوقه ومخزونه وموظفوه، والأسعار والعملاء والتقارير مشتركة. ترى الفروع كلها في شاشة واحدة.', 'Each branch has its own drawer, stock and staff, while prices, customers and reports are shared. You see every branch on one screen.')],
  [b('هل يعمل دون إنترنت؟', 'Does it work offline?'), b('الكاشير نعم، على الجهاز الذي تفعّله لذلك، وللدفع نقدًا أو كي نت. التقارير والبيع الآجل تحتاج إلى الاتصال.', 'The till does, on devices you enable for it, for cash and KNET sales. Reports and credit sales need a connection.')],
  [b('هل النظام بالعربية بالكامل؟', 'Is it fully in Arabic?'), b('نعم، بالعربية والإنجليزية، ويختار كل مستخدم لغته. الإيصالات أيضًا باللغتين.', 'Yes, in Arabic and English, and each user picks their own language. Receipts come in both too.')],
  [b('ما طرق الدفع التي أقبلها من عملائي؟', 'Which payments can I take from customers?'), b('نقد وكي نت وتحويل بنكي وآجل وأقساط، وأي طريقة أخرى تضيفها. جهاز كي نت لا يرتبط مباشرة، ويُسجَّل رقم الموافقة في الفاتورة.', 'Cash, KNET, bank transfer, credit, instalments and any other method you add. The KNET terminal is not linked directly; the approval code goes on the invoice.')],
  [b('كيف أحصل على الدعم؟', 'How do I get support?'), b('من شاشة الدعم داخل النظام، وتتابع الرد في المكان نفسه. لا نعلن مدة رد مضمونة حاليًا.', 'From the Support screen inside the system, where you also follow the reply. We do not publish a guaranteed response time at the moment.')],
  [b('كيف أدفع الاشتراك، وماذا لو أردت التوقف؟', 'How do I pay, and what if I want to stop?'), b('فاتورة شهرية بالدينار، بتحويل بنكي أو كي نت. تتوقف متى شئت، وتستطيع طلب نسخة من بياناتك.', 'A monthly invoice in KWD, paid by bank transfer or KNET. Stop whenever you like, and ask for a copy of your data.')],
]
COMPANY.faq.faq = HOME_FAQ
