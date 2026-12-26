import { b, type L } from '../config'
import type { Item, Shot } from './types'

export const HOME = {
  title: b('KUW1 | نظام نقاط بيع ومحاسبة ومخزون في الكويت', 'KUW1 | POS, Accounting and Inventory for Kuwait'),
  desc: b('كويت ون منصة لإدارة الأعمال في الكويت: كاشير ومخزون وحسابات وعملاء وتقارير في مكان واحد. متاحة اليوم للصالونات، ونسخة المتاجر قريبًا.', 'Kuwait One: sales, stock, accounts, customers and reports on one platform built in Kuwait. Available for salons today, with a retail edition coming soon.'),
  h1: b('منصة واحدة. لكل أعمالك.', 'One Platform. Every Business.'),
  sub: b('أدر مبيعاتك ومخزونك وحساباتك وعملاءك وجميع عملياتك التجارية من خلال منصة موحدة مصممة لأصحاب الأعمال في الكويت.', 'Manage your sales, inventory, accounting, customers, and business operations from one unified platform built for businesses in Kuwait.'),
  status: b('متاحة اليوم للصالونات ومحلات الحلاقة. نسخة المتاجر قيد الاختبار.', 'Available today for salons and barbershops. The retail edition is being tested.'),
  industries: { h: b('حلول تناسب طبيعة أعمالك.', 'Built for the Way You Do Business.'), p: b('اختر نشاطك. نقول لك ما هو جاهز اليوم وما هو قادم.', 'Pick your business. We tell you what is ready today and what is on its way.') },
  flow: {
    h: b('كل ما تحتاجه لإدارة أعمالك، في مكان واحد.', 'Everything Your Business Needs. Connected.'), p: b('هذه فاتورة واحدة بـ 16.000 د.ك. تابع ما يحدث بعد أن يضغط الكاشير زر التحصيل.', 'Here is one invoice for 16.000 KWD. Follow what happens after the cashier takes payment.'),
    receipt: { title: b('فاتورة', 'Invoice'), lines: [[b('قص وتسريح', 'Cut and style'), '12.000'], [b('شامبو', 'Shampoo'), '4.000']] as [L, string][], total: b('المجموع', 'Total'), paid: b('مدفوعة بالكي نت', 'Paid by KNET') },
    steps: [
      { to: 'products/pos', t: b('الكاشير', 'Point of sale'), d: b('تُصدر الفاتورة برقم متسلسل، وتُحسب على وردية الموظف.', 'The invoice gets its number and counts against the cashier’s shift.'), v: '16.000', n: b('مبيعات الوردية', 'Shift sales') },
      { to: 'products/inventory', t: b('المخزون', 'Inventory'), d: b('ينقص رصيد الشامبو في هذا الفرع بتكلفته وقت البيع.', 'Shampoo drops by one in this branch, at its cost at that moment.'), v: '-1', n: b('رصيد الصنف', 'Item balance') },
      { to: 'products/accounting', t: b('الحسابات', 'Accounting'), d: b('يُنشأ قيد متوازن: 16.000 كي نت مقابل الإيراد، و1.800 تكلفة مقابل المخزون.', 'A balanced entry is created: 16.000 KNET against revenue, 1.800 cost against stock.'), v: '17.800', n: b('مدين = دائن', 'Debit = credit') },
      { to: 'products/loyalty', t: b('العملاء', 'Customers'), d: b('تُضاف الزيارة إلى ملف العميل ومعها نقاطه.', 'The visit joins the customer’s file, with the points it earned.'), v: '+32', n: b('نقطة، بواقع نقطتين للدينار', 'points, at 2 per dinar') },
      { to: 'products/analytics', t: b('التقارير', 'Analytics'), d: b('يراها المالك ضمن مبيعات الفرع اليوم، من جواله.', 'The owner sees it in the branch’s sales for today, from a phone.'), v: '+16.000', n: b('مبيعات اليوم', 'Today’s sales') }],
    note: b('مثال للتوضيح. لم يُدخل أحد أي رقم مرة ثانية.', 'An illustration. Nobody entered any figure twice.'),
  },
  tabs: { h: b('شاهد الشاشات نفسها', 'See the screens themselves'), items: [
    { t: b('نقاط البيع', 'Point of Sale'), shot: 'salon-pos', to: 'products/pos', d: b('بيع بلمسات قليلة، ودفع مقسّم، ومرتجع مرتبط بفاتورته، وإيصال بالعربية والإنجليزية.', 'Sell in a few taps, split the payment, return against the original invoice and print in Arabic and English.') },
    { t: b('المخزون', 'Inventory'), shot: 'salon-inventory', to: 'products/inventory', d: b('كمية كل صنف وتكلفته في كل فرع، وسجل بكل حركة.', 'What each branch holds and what it cost, with a log of every movement.') },
    { t: b('المحاسبة', 'Accounting'), shot: 'salon-trial', to: 'products/accounting', d: b('ميزان مراجعة يتكوّن من العمليات نفسها، لا من ملف آخر الشهر.', 'A trial balance built from the transactions themselves, not a month-end file.') },
    { t: b('الولاء', 'Loyalty'), shot: 'salon-loyalty', to: 'products/loyalty', d: b('نقاط ومستويات وباقات يراها الكاشير برقم هاتف العميل.', 'Points, tiers and packages the cashier sees from a phone number.') },
    { t: b('تحليلات الأعمال', 'Business Analytics'), shot: 'salon-reports', to: 'products/analytics', d: b('الأكثر مبيعًا، وساعات الذروة، وأداء كل موظف، لأي فترة تختارها.', 'Best sellers, peak hours and each person’s results, for any dates you pick.') }] as { t: L; d: L; shot: Shot; to: string }[] },
  benefits: { h: b('ما الذي يتغير في يومك', 'What changes in your day'), items: [
    { t: b('عمل يدوي أقل', 'Less manual work'), d: b('الفاتورة تُكتب مرة واحدة، والعمولة والقيد والمخزون يتبعونها.', 'The invoice is entered once. Commission, entries and stock follow it.') },
    { t: b('إدارة من مكان واحد', 'One place to manage'), d: b('الأسعار والعروض والموظفون لكل الفروع من شاشة واحدة.', 'Prices, offers and staff for every branch from one screen.') },
    { t: b('صورة أوضح', 'A clearer picture'), d: b('تعرف حال اليوم اليوم، لا بعد إقفال الشهر.', 'You know about today, today, and not after the month closes.') },
    { t: b('البيع والحسابات متفقان', 'Sales and accounts agree'), d: b('مصدرهما واحد، فلا أحد يبحث عن الفرق بينهما.', 'They come from the same record, so nobody hunts for the gap between them.') },
    { t: b('ضبط أفضل للمخزون', 'Better control of stock'), d: b('كل نقص له سبب واسم وتاريخ.', 'Every shortage has a reason, a name and a date.') },
    { t: b('قرار مبني على رقم', 'Decisions with a number behind them'), d: b('أي فرع، أي خدمة، أي ساعة. الجواب من فواتيرك.', 'Which branch, which service, which hour. The answer comes from your invoices.') }] as Item[] },
  branches: { h: b('كل الفروع أمامك، ولكل فرع مسؤوله', 'Every branch in view, each with its own manager'), p: b('مدير الفرع يفتح صندوقه ويستلم بضاعته ويرى أرقامه. وأنت ترى الجميع، وتنتقل إلى أي فرع من القائمة نفسها.', 'A branch manager opens their drawer, receives their goods and sees their own figures. You see them all, and step into any branch from the same menu.'),
    points: [b('أسعار مركزية، مع سعر خاص لفرع عند الحاجة', 'Central prices, with a special price for a branch when needed'), b('صندوق ومخزون مستقلان لكل فرع', 'A separate drawer and stock for each branch'), b('مقارنة مبيعات الفروع لليوم والشهر', 'Branch sales compared for today and the month')] },
  hardware: { h: b('يعمل على الأجهزة التي تعرفها', 'Runs on hardware you already know'), p: b('لا جهاز خاص تشتريه منا. هذه الفئات ووضع كل منها اليوم.', 'No special box to buy from us. These are the categories, and where each stands today.'), items: [
    { t: b('أجهزة الكاشير', 'POS terminals'), d: b('حاسوب أو جهاز لوحي، وتطبيق أندرويد', 'A computer or tablet, plus an Android app') },
    { t: b('طابعات الإيصالات', 'Receipt printers'), d: b('حرارية 58 و80 مم، USB وبلوتوث وشبكة', 'Thermal 58 and 80 mm, over USB, Bluetooth or network') },
    { t: b('أجهزة الدفع', 'Payment terminals'), d: b('جهاز كي نت من بنكك، دون ربط مباشر', 'Your bank’s KNET terminal, with no direct link') },
    { t: b('ماسحات الباركود', 'Barcode scanners'), d: b('مع نسخة المتاجر', 'With the retail edition'), needs: 'retail' },
    { t: b('أدراج النقود', 'Cash drawers'), d: b('تُفتح عبر الطابعة', 'Opened through the printer'), needs: 'retail' },
    { t: b('شاشات العميل', 'Customer displays'), d: b('شاشة ثانية للفاتورة', 'A second screen for the invoice'), needs: 'retail' },
    { t: b('أجهزة الجرد المحمولة', 'Handheld stock devices'), d: b('تطبيق KUW1 Stock', 'The KUW1 Stock app'), needs: 'stock' }] as Item[] },
  owner: { h: b('محلك في جيبك', 'Your business, in your pocket'), p: b('افتح المتصفح على جوالك. مبيعات كل فرع اليوم، والورديات المفتوحة، والفروق التي تنتظر اعتمادك.', 'Open your phone’s browser. Each branch’s sales today, open shifts, and differences waiting for your approval.') },
  security: { h: b('ضوابط موجودة، لا شعارات', 'Controls that exist, not badges'), items: [
    { t: b('صلاحيات لكل دور وفرع', 'Permissions by role and branch'), d: b('كل موظف يرى ما يحتاجه لعمله فقط.', 'Everyone sees only what their job needs.') },
    { t: b('عزل بيانات الشركات', 'Companies kept apart'), d: b('كل طلب مقيّد بشركة صاحبه.', 'Every request is limited to its own company.') },
    { t: b('سجل تدقيق', 'Audit log'), d: b('من فعل ماذا ومتى، للعمليات الحساسة.', 'Who did what and when, for sensitive actions.') },
    { t: b('دخول بخطوتين', 'Two-step sign-in'), d: b('تطبيق مصادقة أو رمز واتساب.', 'An authenticator app or a WhatsApp code.') }] as Item[] },
  why: { h: b('لماذا KUW1', 'Why KUW1'), items: [
    { t: b('مبني حول عمل الكويت', 'Built around how Kuwait works'), d: b('الدينار بثلاث خانات، وكي نت وتسوياته، ويوم عمل يمتد بعد منتصف الليل.', 'Three-decimal dinars, KNET and its settlements, and a business day that runs past midnight.') },
    { t: b('عربي وإنجليزي معًا', 'Arabic and English together'), d: b('كل مستخدم يختار لغته، والإيصال باللغتين.', 'Each user picks a language, and receipts carry both.') },
    { t: b('مصمم للنشاط', 'Designed for the trade'), d: b('الصالون له طابوره وعمولاته وباقاته، لا شاشة عامة معدّلة.', 'A salon gets its queue, commissions and packages, not a generic screen with a new label.') },
    { t: b('يكبر معك', 'Room to grow'), d: b('ابدأ بفرع واحد، وأضف فروعًا ومستخدمين بتغيير الباقة.', 'Start with one branch, and add branches and users by changing plan.') },
    { t: b('ناس حقيقيون يفتحون حسابك', 'Real people set you up'), d: b('فريقنا يجهّز الحساب ويستورد عملاءك وخدماتك.', 'Our team prepares the account and imports your customers and services.') }] as Item[] },
  pricing: { h: b('أسعار معلنة بالدينار', 'Prices in the open, in dinars'), p: b('شهريًا، وأول {trial} يومًا مجانًا دون بطاقة.', 'Monthly, with the first {trial} days free and no card.'), all: b('قارن الباقات بالتفصيل', 'Compare plans in detail') },
}
