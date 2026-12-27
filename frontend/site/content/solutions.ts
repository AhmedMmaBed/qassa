import { b } from '../config'
import type { SitePage } from './types'

const retailNow = b('لم تُفتح نسخة المتاجر للعملاء بعد. الصور ببيانات تجريبية.', 'The shop edition is not open to customers yet. Screens use sample data.')

export const SOLUTIONS: Record<string, SitePage> = {
  'solutions/retail': {
    name: b('محلات التجزئة', 'Retail shops'), teaser: b('ملابس وعطور وإلكترونيات وهدايا وأجهزة', 'Fashion, perfume, electronics, gifts and phones'), parent: 'solutions', industry: 'retail', shot: 'retail-pos', soon: 'retail', soonText: retailNow,
    title: b('برنامج إدارة المحلات والتجزئة في الكويت | KUW1', 'Retail Management Software Kuwait | KUW1'),
    desc: b('برنامج إدارة المحلات في الكويت: كاشير بالباركود، ومقاسات وألوان، وضمان وأرقام تسلسلية، وعروض وكروت هدايا، ومخزون لكل فرع وحسابات تلقائية.', 'Retail management software for Kuwait: barcode till, sizes and colours, serial numbers and warranty, offers and gift cards, stock per branch and automatic accounts.'),
    h1: b('المقاس الموجود، والسعر الصحيح، من أول مسحة', 'The right size and the right price, from the first scan'),
    sub: b('لمحلات الملابس والعطور والإلكترونيات والهواتف والهدايا والعدد: كل قطعة معروفة بمقاسها ولونها ورقمها التسلسلي، في كل فرع.', 'For fashion, perfume, electronics, phone, gift and hardware shops: every piece known by size, colour or serial number, in every branch.'),
    blocks: [
      { k: 'pairs', h: b('ما يحدث في المحل كل يوم', 'What happens in a shop every day'), heads: [b('الموقف', 'The situation'), b('ما يفعله KUW1', 'What KUW1 does')], items: [
        [b('العميل يسأل عن مقاس L باللون الأسود، والموظف يبحث في المخزن.', 'A customer asks for a black L, and the assistant goes to look in the back.'), b('رصيد كل مقاس ولون في كل فرع أمام الكاشير.', 'The cashier sees the balance of each size and colour in every branch.')],
        [b('جهاز رجع للصيانة، ولا أحد يعرف متى بيع.', 'A device comes back for repair, and nobody knows when it was sold.'), b('ابحث بالرقم التسلسلي أو IMEI فتظهر الفاتورة ومدة الضمان.', 'Search by serial number or IMEI to find the invoice and the warranty period.')],
        [b('العميل يريد الاستبدال لا الاسترداد.', 'The customer wants an exchange, not a refund.'), b('استبدال في عملية واحدة، يدفع أو يسترد الفرق فقط.', 'An exchange in one step, paying or receiving only the difference.')],
        [b('تخفيضات نهاية الموسم على نصف الأصناف.', 'End-of-season prices on half the items.'), b('عروض بتاريخ بداية ونهاية تُطبَّق وحدها عند المسح.', 'Promotions with start and end dates that apply by themselves at the scan.')]] },
      { k: 'shot', tone: 'soft', shot: 'retail-variants', h: b('كتالوج يفهم المقاسات', 'A catalogue that understands sizes'), p: b('منتج واحد بكل مقاساته وألوانه، ولكل منها باركود وسعر ورصيد.', 'One product with all its sizes and colours, each with its own barcode, price and balance.') },
      { k: 'steps', h: b('رحلة قطعة واحدة', 'The journey of one piece'), items: [
        [b('تصل من المورد', 'It arrives'), b('تُستلم على أمر الشراء ويُطبع ملصق الباركود.', 'Received against its purchase order, with a barcode label printed.')],
        [b('توزَّع على الفروع', 'It moves'), b('تحويل من المستودع يؤكده الفرع عند الاستلام.', 'Transferred from the warehouse and confirmed by the branch on arrival.')],
        [b('تُباع', 'It sells'), b('مسحة، دفع، إيصال. والرصيد ينقص في لحظته.', 'A scan, a payment, a receipt. The balance drops at once.')],
        [b('تدخل التقرير', 'It is counted'), b('هامش الصنف، وسرعة بيعه، وهل يستحق إعادة الطلب.', 'Its margin, how fast it sells and whether to order it again.')]] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-serials', h: b('كل جهاز برقمه وضمانه', 'Every device with its number and warranty'), p: b('امسح الرقم التسلسلي عند البيع، وتعرف لاحقًا متى بيع وإلى متى يسري ضمانه.', 'Scan the serial number at the sale, and later see when it was sold and how long its warranty runs.') },
      { k: 'grid', h: b('أسباب ليعود الزبون', 'Reasons to come back'), items: [
        { t: b('عروض تعمل وحدها', 'Offers that apply themselves'), d: b('اشترِ اثنين والثالث مجانًا، أو ثلاث قطع بسعر واحد، أو خصم في ساعات محددة.', 'Buy two and get the third free, any three for one price, or a discount at certain hours.') },
        { t: b('كروت هدايا', 'Gift cards'), d: b('تُباع من الكاشير وتُستخدم على أكثر من مرة، ويظهر الرصيد المتبقي.', 'Sold at the till, spent over several visits, with the remaining balance shown.') },
        { t: b('نقاط وبطاقة أختام', 'Points and stamp cards'), d: b('يجمعها الزبون مع كل شراء ويستبدلها في المحل.', 'Customers collect them as they buy and use them in the shop.') }] },
      { k: 'links', tone: 'soft', h: b('صفحة لنشاطك', 'A page for your trade'), to: ['clothing-store-pos', 'electronics-store-pos', 'solutions/supermarkets', 'solutions/wholesale'] },
      { k: 'links', h: b('المنتجات المناسبة لمحلك', 'Products that fit your shop'), to: ['products/pos', 'products/inventory', 'products/loyalty'] }],
    faq: [
      [b('ما أنواع المحلات التي يناسبها؟', 'Which kinds of shop does it suit?'), b('الملابس والأحذية، والهواتف والإلكترونيات، والعطور ومستحضرات التجميل، والهدايا والألعاب والقرطاسية، والمستلزمات المنزلية ومواد البناء. تختار النشاط عند فتح الحساب فتُجهَّز الأقسام والوحدات المناسبة له.', 'Clothes and shoes, phones and electronics, perfume and cosmetics, gifts, toys and stationery, home supplies and building materials. You choose the activity when the account is opened, and suitable sections and units are set up.')],
      [b('هل أستورد أصنافي من إكسل؟', 'Can I import my items from Excel?'), b('نعم. يستورد النظام المنتجات والباركود والأسعار والكميات، ويعرض معاينة بالأخطاء قبل الحفظ.', 'Yes. The system imports products, barcodes, prices and quantities, and shows a preview with any errors before saving.')],
      [b('ماذا يحدث إذا انقطع الإنترنت؟', 'What happens when the internet drops?'), b('إذا كان الجهاز مفعّلًا للبيع دون إنترنت يستمر البيع نقدًا أو كي نت، ويُحفظ كل إيصال على الجهاز حتى يُرسل. المرتجع وكروت الهدايا والبيع الآجل تحتاج إلى الإنترنت.', 'If the device is enabled for offline selling, cash and KNET sales continue and each receipt is kept on the device until it is sent. Returns, gift cards and sales on account need the internet.')],
      [b('هل يرتبط بمتجري الإلكتروني؟', 'Does it connect to my online shop?'), b('لا. لا يوجد ربط مع المتاجر الإلكترونية حاليًا.', 'No. There is no link to online shops at the moment.')]],
    cta: { h: b('جرّبه على بضاعتك', 'Try it on your own goods'), p: b('أرسل لنا عيّنة من قائمة أصنافك، ونعرض عليك النظام وهي داخله.', 'Send us a sample of your item list, and we will show you the system with it inside.') },
  },
  'solutions/supermarkets': {
    name: b('البقالات والسوبرماركت', 'Groceries and supermarkets'), teaser: b('بقالات وأسواق مركزية وجمعيات', 'Mini markets, supermarkets and co-ops'), parent: 'solutions', industry: 'supermarket', shot: 'retail-products', soon: 'retail', soonText: retailNow,
    title: b('نظام كاشير سوبر ماركت وبقالة في الكويت | KUW1', 'Supermarket POS Kuwait | KUW1'),
    desc: b('نظام كاشير سوبر ماركت وبقالة في الكويت: مسح سريع، وأصناف بالوزن، وتواريخ صلاحية بالدفعة ومنع بيع المنتهي، وكرتون وحبة، وأوامر شراء للموردين.', 'Supermarket and grocery POS for Kuwait: fast scanning, items by weight, expiry dates by batch with expired goods blocked, carton and piece units, and purchase orders.'),
    h1: b('طابور أقصر، وصلاحية تحت السيطرة', 'Shorter queues, expiry dates under control'),
    sub: b('آلاف الأصناف، وهوامش صغيرة، وبضاعة لها تاريخ. النظام مصمم لهذه الثلاثة معًا.', 'Thousands of items, thin margins and goods with a date on them. The system is designed for all three at once.'),
    blocks: [
      { k: 'grid', h: b('أين يضيع ربح البقالة', 'Where a grocery loses its margin'), items: [
        { t: b('منتج انتهت صلاحيته على الرف', 'Goods that expire on the shelf'), d: b('كل دفعة بتاريخها، وقائمة بما يقترب انتهاؤه، والبيع من الأقدم أولًا.', 'Each batch keeps its date, near-expiry items are listed, and the oldest goes first.') },
        { t: b('سعر قديم عند الكاشير', 'An old price at the till'), d: b('السعر يتغير في مكان واحد ويصل كل صندوق.', 'Change the price once and every till has it.') },
        { t: b('كرتون بيع كحبة', 'A carton sold as a piece'), d: b('لكل وحدة باركود وسعر: حبة، وشدّة، وكرتون.', 'Each unit has its own barcode and price: piece, pack and carton.') },
        { t: b('رف فارغ وصنف مطلوب', 'An empty shelf for a popular item'), d: b('حد إعادة طلب واقتراح كمية من سرعة البيع.', 'Reorder levels, and a suggested quantity from how fast it sells.') }] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-pos', h: b('كاشير لا يحتاج إلى الفأرة', 'A till that does not need a mouse'), p: b('المسح يضيف الصنف، ومفتاح واحد يفتح الدفع. الفاتورة المعلّقة تعود متى رجع العميل بما نسيه.', 'Scanning adds the item and one key opens payment. A held invoice comes back when the customer returns with what they forgot.'), points: [b('أصناف بالوزن من ملصق الميزان', 'Weighed items from the scale’s label'), b('خصومات الكمية والعروض تلقائية', 'Quantity deals and offers applied automatically'), b('تقسيم الدفع بين نقد وكي نت', 'Payment split between cash and KNET')] },
      { k: 'steps', h: b('الصلاحية من الاستلام إلى الرف', 'Expiry, from delivery to shelf'), items: [
        [b('تُسجَّل', 'Recorded'), b('رقم التشغيلة وتاريخ انتهائها عند استلام البضاعة.', 'The batch number and its expiry date, when goods arrive.')],
        [b('تُباع بالترتيب', 'Sold in order'), b('يخصم البيع من التشغيلة الأقرب انتهاءً.', 'Sales come off the batch that expires first.')],
        [b('تُنبّهك', 'Flagged'), b('ما قارب على الانتهاء في قائمة، لتخفّضه أو ترجعه.', 'What is close to expiring is listed, to discount or send back.')],
        [b('تتوقف', 'Blocked'), b('التشغيلة المنتهية يرفضها الكاشير.', 'The till refuses an expired batch.')]] },
      { k: 'shot', flip: true, shot: 'retail-expiry', h: b('الصلاحية أمامك قبل أن تصبح خسارة', 'See expiry before it becomes a loss'), p: b('كل تشغيلة بتاريخها وكميتها وموردها، وما اقترب انتهاؤه في أعلى القائمة.', 'Every batch with its date, quantity and supplier, the soonest to expire at the top.') },
      { k: 'shot', tone: 'soft', shot: 'retail-promotions', h: b('عروض تعمل وحدها في الكاشير', 'Offers the till applies by itself'), p: b('اشترِ اثنين والثالث مجانًا، أو خصم على قسم، أو خصم عند مبلغ معيّن. وأمام كل عرض عدد مرات استخدامه وما كلّفك.', 'Buy two and get the third free, a discount on a category, or money off above an amount. Each offer shows how often it was used and what it cost you.') },
      { k: 'steps', tone: 'soft', h: b('يوم التوريد', 'Delivery day'), items: [
        [b('أمر الشراء', 'Purchase order'), b('جاهز من النواقص، ويرسل إلى المورد.', 'Prepared from what is running low and sent to the supplier.')],
        [b('الاستلام', 'Receiving'), b('الكمية والتاريخ والسعر، صنفًا صنفًا.', 'Quantity, date and price, item by item.')],
        [b('الفرق', 'Differences'), b('الناقص والتالف يُسجَّلان قبل توقيع الفاتورة.', 'Short and damaged goods are recorded before the invoice is signed.')],
        [b('حساب المورد', 'Supplier account'), b('ما عليك ومتى يستحق.', 'What you owe and when it is due.')]] },
      { k: 'links', h: b('المنتجات المناسبة لك', 'Products that fit you'), to: ['products/pos', 'products/inventory', 'products/loyalty'] }],
    faq: [
      [b('هل يقرأ ملصقات الميزان؟', 'Does it read scale labels?'), b('نعم، يقرأ الباركود الذي يحمل الوزن أو السعر بعد تعريف صيغته مرة واحدة. لم نجرّب بعد موازين بعينها، ونختبر ميزانك معك قبل أن تعتمد عليه.', 'Yes, it reads barcodes that carry the weight or the price once their format is set up. We have not tested specific scales yet, and will test yours with you before you rely on it.')],
      [b('هل يجب تسجيل تاريخ الصلاحية لكل المنتجات؟', 'Do all products need an expiry date?'), b('لا. تفعّل المتابعة للمنتجات التي تحتاجها، مثل الألبان، وتترك غيرها.', 'No. Turn it on for the products that need it, such as dairy, and leave the rest.')],
      [b('هل يناسب الجمعيات التعاونية؟', 'Does it suit co-operative societies?'), b('البيع والمخزون والموردون نعم. حسابات المساهمين وأرباحهم غير موجودة، ولا نعد بها.', 'For sales, stock and suppliers, yes. Shareholder accounts and dividends are not included, and we do not promise them.')],
      [b('ماذا لو انقطع الإنترنت في الذروة؟', 'What if the internet drops at peak time?'), b('إذا كان الجهاز مفعّلًا للبيع دون إنترنت يستمر البيع نقدًا أو كي نت، وتُرسل الإيصالات عند عودة الاتصال. المرتجع وكروت الهدايا والبيع الآجل تنتظر الإنترنت.', 'If the device is enabled for offline selling, cash and KNET sales continue and the receipts are sent when the connection is back. Returns, gift cards and sales on account wait for the internet.')]],
    cta: { h: b('شاركنا أصعب ساعة في يومك', 'Tell us about your hardest hour'), p: b('نعرض عليك النظام على أصنافك وعدد صناديقك، لا على أمثلة عامة.', 'We will show you the system with your items and number of tills, not with general examples.') },
  },
  'solutions/restaurants': {
    name: b('المطاعم والمقاهي', 'Restaurants and cafés'), teaser: b('ضمن الخطة، وليست متاحة بعد', 'Planned, not available yet'), parent: 'solutions', industry: 'restaurant', soon: 'restaurants', noindex: true,
    soonText: b('لا توجد لدينا نسخة للمطاعم اليوم، ولا تاريخ لإطلاقها. هذه الصفحة تشرح ما نفكر فيه وتجمع رأيك.', 'We have no restaurant edition today and no launch date. This page explains what we are considering and asks for your view.'),
    title: b('برنامج نقاط بيع المطاعم والمقاهي | KUW1', 'Restaurant and Café POS | KUW1'),
    desc: b('نسخة المطاعم والمقاهي من KUW1 ما زالت فكرة ضمن الخطة وليست متاحة. أخبرنا كيف يعمل مطعمك لنبني ما يحتاجه فعلًا.', 'The restaurant and café edition of KUW1 is planned, not available. Tell us how your kitchen and counter work so we build what you really need.'),
    h1: b('للمطاعم والمقاهي: لسنا جاهزين بعد', 'Restaurants and cafés: we are not ready yet'),
    sub: b('الطاولات وشاشة المطبخ والإضافات على الطبق تحتاج إلى نظام صُمم لها. ولن نبيعك كاشير محلات باسم مطعم.', 'Tables, a kitchen screen and dish add-ons need a system designed for them. We will not sell you a shop till with a restaurant label on it.'),
    blocks: [
      { k: 'rows', h: b('ما ندرس بناءه', 'What we are considering'), items: [
        { t: b('الطلب', 'Orders'), d: b('داخل المحل وسفري، مع إضافات وملاحظات لكل صنف.', 'Dine-in and takeaway, with add-ons and notes per item.'), needs: 'restaurants' },
        { t: b('المطبخ', 'Kitchen'), d: b('وصول الطلب إلى المحطة المناسبة ومتابعة وقته.', 'Orders reaching the right station, with their timing.'), needs: 'restaurants' },
        { t: b('الوصفات', 'Recipes'), d: b('خصم المكونات من المخزون مع كل طبق، ومعرفة تكلفته.', 'Ingredients taken from stock with each dish, and its cost.'), needs: 'restaurants' }] },
      { k: 'text', tone: 'soft', h: b('ساعدنا أن نبدأ من المكان الصحيح', 'Help us start in the right place'), paras: [
        b('المقهى الصغير وعربة الطعام والمطبخ السحابي لا يعملون بالطريقة نفسها. نصف ساعة معك تفيدنا أكثر من قائمة مزايا طويلة.', 'A small café, a food truck and a cloud kitchen do not work the same way. Half an hour with you is worth more to us than a long feature list.'),
        b('إن كنت تحتاج إلى نظام هذا الشهر، فاختر نظامًا مخصصًا للمطاعم متاحًا اليوم.', 'If you need a system this month, choose a restaurant system that is available today.')] },
      { k: 'links', h: b('المتاح اليوم من KUW1', 'Available from KUW1 today'), to: ['products/accounting', 'solutions/salons'] }],
    faq: [
      [b('هل أستطيع استخدام الكاشير الحالي في مقهى؟', 'Could I use the current till in a café?'), b('لا ننصح بذلك. الكاشير المتاح اليوم مصمم للصالونات، ولا يدعم الطاولات أو طلبات المطبخ.', 'We do not recommend it. Today’s till is designed for salons and has no tables or kitchen orders.')],
      [b('هل سترتبطون بتطبيقات التوصيل؟', 'Will you connect to delivery apps?'), b('لا يوجد ربط حاليًا، ولا نعد به قبل أن يُبنى ويُجرَّب.', 'There is no such link today, and we will not promise one before it is built and tested.')]],
    cta: { h: b('احكِ لنا كيف يعمل مطعمك', 'Tell us how your place works'), p: b('نقرأ كل رد، ونتواصل معك إذا بدأنا البناء.', 'We read every reply and will be in touch if we start building.') },
  },
  'solutions/multi-branch': {
    name: b('الشركات متعددة الفروع', 'Multi-branch businesses'), teaser: b('إدارة مركزية وصلاحيات لكل فرع', 'Central management, permissions per branch'), parent: 'solutions', industry: 'multi_branch', shot: 'retail-company',
    title: b('برنامج إدارة الفروع في الكويت | KUW1', 'Multi-Branch Management Software Kuwait | KUW1'),
    desc: b('برنامج إدارة فروع متاح اليوم للصالونات: أسعار وعروض مركزية، ومخزون وصندوق لكل فرع، ومقارنة يومية بين الفروع، وصلاحيات حسب الفرع.', 'Branch management available today for salons: central prices and offers, a drawer and stock per branch, daily branch comparison and permissions by branch.'),
    h1: b('الفرع الخامس بوضوح الفرع الأول', 'Run the fifth branch as clearly as the first'),
    sub: b('تُدار الأسعار والعروض والموظفون من مكان واحد، ويبقى لكل فرع صندوقه ومخزونه ومديره.', 'Prices, offers and staff are managed in one place, while each branch keeps its own drawer, stock and manager.'),
    blocks: [
      { k: 'table', h: b('ما يبقى مركزيًا وما يبقى للفرع', 'What is central and what belongs to the branch'), head: [b('', ''), b('الإدارة', 'Head office'), b('الفرع', 'Branch')], rows: [
        [b('الأسعار والخدمات', 'Prices and services'), b('يحددها، مع سعر خاص لفرع إن لزم', 'Sets them, with a special branch price if needed'), b('يبيع بها', 'Sells at them')],
        [b('الصندوق', 'Cash drawer'), b('يعتمد الفروق', 'Approves differences'), b('يفتح ويعدّ ويقفل', 'Opens, counts and closes')],
        [b('المخزون', 'Stock'), b('يرى الأرصدة كلها', 'Sees every balance'), b('يستلم ويبيع من رصيده', 'Receives and sells from its own')],
        [b('العملاء والنقاط', 'Customers and points'), b('قاعدة واحدة', 'One customer base'), b('يخدم العميل أينما جاء', 'Serves the customer wherever they come')],
        [b('الحسابات', 'Accounts'), b('الشركة كلها، ونتيجة كل فرع', 'The whole company, and each branch’s result'), b('لا يراها إلا بصلاحية', 'Hidden unless permitted')]] },
      { k: 'steps', tone: 'soft', h: b('صباح مدير العمليات', 'An operations manager’s morning'), items: [
        [b('افتح نظرة الشركة', 'Open the company view'), b('مبيعات اليوم والشهر لكل فرع في جدول واحد.', 'Today’s and this month’s sales per branch in one table.')],
        [b('لاحظ المختلف', 'Notice what is off'), b('فرع لم يفتح صندوقه، أو مبيعاته أقل من المعتاد.', 'A branch that has not opened its drawer, or is selling less than usual.')],
        [b('ادخل إلى الفرع', 'Step into the branch'), b('من القائمة نفسها تنتقل إلى شاشاته بصفتك المالك.', 'Use the same menu to move into its screens as the owner.')],
        [b('اتخذ الإجراء', 'Act'), b('اعتمد فرقًا، أو عدّل سعرًا، أو انقل موظفًا.', 'Approve a difference, change a price or move a staff member.')]] },
      { k: 'shot', tone: 'soft', shot: 'retail-transfers', h: b('البضاعة في الطريق لها حالة', 'Goods on the move have a status'), p: b('طلب، ثم موافقة، ثم إرسال، ثم استلام. تعرف أين كل تحويل ومن ينتظر ماذا.', 'Requested, approved, sent, received. You know where each transfer is and who is waiting for what.') },
      { k: 'rows', h: b('للسلاسل الأكبر', 'For larger chains'), items: [
        { t: b('مستودع مركزي وتحويلات', 'Central warehouse and transfers'), d: b('توزيع البضاعة على الفروع مع تأكيد الاستلام.', 'Distribute goods to branches with confirmed delivery.'), needs: 'retail' },
        { t: b('أسعار حسب قائمة الفرع', 'Price lists by branch'), d: b('قائمة أسعار لفرع أو لفئة عملاء أو لفترة محددة.', 'A price list for one branch, one customer group or a set period.'), needs: 'retail' },
        { t: b('عدد الفروع', 'How many branches'), d: b('لكل باقة حد للفروع، وتجد الحدود الحالية في صفحة الأسعار.', 'Each plan has a branch limit; see the pricing page for the current ones.') }] },
      { k: 'links', tone: 'soft', h: b('الأكثر فائدة لشركة بفروع', 'Most useful with several branches'), to: ['products/analytics', 'products/business', 'products/accounting'] }],
    faq: [
      [b('لمن تتوفر إدارة الفروع اليوم؟', 'Who can use branch management today?'), b('للصالونات والمتاجر. وللمتاجر فوق ذلك مستودعات وتحويل بضاعة بين الفروع.', 'Salons and shops. Shops also get warehouses and stock transfers between branches.')],
      [b('هل يمكن أن يعمل موظف في فرعين؟', 'Can someone work in two branches?'), b('نعم، تحدد الفروع التي يعمل فيها كل موظف، والفروع التي يراها كل مستخدم.', 'Yes. You choose the branches each staff member works in, and the ones each user can see.')],
      [b('هل يدعم الامتياز التجاري؟', 'Does it support franchises?'), b('يمكن إدارة الفروع ضمن شركة واحدة. حساب رسوم الامتياز وتقاريرها غير موجود.', 'You can manage branches within one company. Franchise fees and royalty reports are not included.')]],
    cta: { h: b('اعرض علينا خريطة فروعك', 'Show us your branches'), p: b('نبني معك هيكل الفروع والصلاحيات في العرض، على بيانات تجريبية.', 'In the demo we set up your branches and permissions with you, on sample data.') },
  },
  'solutions/wholesale': {
    name: b('الجملة والتوزيع', 'Wholesale and distribution'), teaser: b('تجار جملة وموزعون وموردون', 'Wholesalers, distributors and suppliers'), parent: 'solutions', industry: 'wholesale', shot: 'retail-purchasing', soon: 'retail', soonText: retailNow,
    title: b('برنامج إدارة الجملة والتوزيع في الكويت | KUW1', 'Wholesale and Distribution Software Kuwait | KUW1'),
    desc: b('برنامج لتجار الجملة والموزعين في الكويت: قوائم أسعار لكل فئة عملاء، وحد ائتمان، وعروض أسعار تتحول إلى فواتير، ومستودعات وتكلفة وصول.', 'Software for wholesalers and distributors in Kuwait: customer price lists, credit limits, quotations that become invoices, warehouses and landed cost.'),
    h1: b('لكل عميل سعره، ولكل عميل حدّه', 'Every customer has a price, and a limit'),
    sub: b('في الجملة، الخطأ ليس في البيع بل في السعر الخطأ والدين المتأخر. هنا يعرف النظام الاثنين قبل إصدار الفاتورة.', 'In wholesale the costly mistakes are the wrong price and the late debt. Here the system knows both before the invoice is issued.'),
    blocks: [
      { k: 'steps', h: b('من عرض السعر إلى التحصيل', 'From quotation to collection'), items: [
        [b('عرض السعر', 'Quotation'), b('بأسعار العميل نفسه وتاريخ صلاحية.', 'At that customer’s own prices, with an end date.')],
        [b('الفاتورة', 'Invoice'), b('يتحول العرض إلى فاتورة دون إعادة إدخال.', 'The quotation becomes an invoice without retyping.')],
        [b('فحص الائتمان', 'Credit check'), b('إذا تجاوز العميل حدّه يتوقف البيع الآجل حتى يوافق المخوّل.', 'If the customer is over their limit, the credit sale waits for someone authorised.')],
        [b('التحصيل', 'Collection'), b('دفعات جزئية، وكشف حساب واضح لكل عميل.', 'Part payments, and a clear statement for each customer.')]] },
      { k: 'rows', tone: 'soft', h: b('ما يخص تاجر الجملة', 'What matters to a wholesaler'), items: [
        { t: b('قوائم أسعار', 'Price lists'), d: b('سعر لكل عميل أو فئة عملاء، وسعر حسب الكمية، بالكرتون أو بالحبة.', 'A price per customer or customer group and by quantity, by carton or by piece.') },
        { t: b('مستودعات', 'Warehouses'), d: b('رصيد كل موقع، وتحويلات بينها، ومعرفة المحجوز والمتاح.', 'A balance per location, transfers between them, and what is reserved against what is free.') },
        { t: b('تكلفة الوصول', 'Landed cost'), d: b('الشحن والجمارك توزَّع على الأصناف، فيظهر الربح الحقيقي.', 'Freight and customs spread over the items, so the profit is real.') },
        { t: b('مرتجع المورد', 'Returns to suppliers'), d: b('أرجع التالف أو الزائد، فينقص المخزون وحساب المورد معًا.', 'Send back damaged or extra goods, and both the stock and the supplier’s balance go down.') }] },
      { k: 'shot', shot: 'retail-rreports', h: b('تقارير البيع والمخزون والمشتريات', 'Reports on sales, stock and purchasing'), p: b('اختر الفترة والفرع والقسم، وقارن بفترة سابقة، وصدّر إلى إكسل.', 'Choose the period, branch and category, compare with an earlier period, and export to Excel.') },
      { k: 'pairs', h: b('أسئلة صاحب التوزيع', 'A distributor’s questions'), heads: [b('السؤال', 'The question'), b('الجواب في النظام', 'The answer in the system')], items: [
        [b('من تأخر في السداد؟', 'Who is late?'), b('أرصدة العملاء مرتبة حسب عمر الدين.', 'Customer balances by how old the debt is.')],
        [b('أي صنف يربح وأيها يشغل المستودع؟', 'Which items earn, and which just take up space?'), b('هامش كل صنف وسرعة دورانه.', 'Margin per item and how fast it moves.')],
        [b('كم أستطيع أن أبيع الآن فعلًا؟', 'How much can I really sell right now?'), b('المتاح بعد خصم المحجوز.', 'What is on hand after what is reserved.')]] },
      { k: 'links', tone: 'soft', h: b('المنتجات المناسبة لك', 'Products that fit you'), to: ['products/inventory', 'products/accounting', 'products/analytics'] }],
    faq: [
      [b('هل يوجد تطبيق لمندوبي المبيعات؟', 'Is there an app for sales reps?'), b('لا، لا يوجد تطبيق مندوبين ولا تتبع لمسارات التوزيع.', 'No. There is no sales-rep app and no route tracking.')],
      [b('هل يستطيع عملائي الطلب عبر الإنترنت؟', 'Can my customers order online?'), b('لا توجد بوابة طلبات للعملاء حاليًا.', 'There is no customer ordering portal at the moment.')],
      [b('هل أستورد أرصدة عملائي ومورديّ؟', 'Can I bring in my customers and suppliers?'), b('نستورد قوائم العملاء والأصناف من إكسل، ونراجع معك الأرصدة الافتتاحية قبل أول فاتورة.', 'We import customer and item lists from Excel, and go through opening balances with you before the first invoice.')]],
    cta: { h: b('أخبرنا كيف تسعّر وكيف تحصّل', 'Tell us how you price and collect'), p: b('نجهّز العرض على قوائم أسعارك وحدود عملائك.', 'We prepare the demo around your price lists and customer limits.') },
  },
  'solutions/salons': {
    name: b('الصالونات ومحلات الحلاقة', 'Salons and barbershops'), teaser: b('رجالي ونسائي وأطفال', 'Men’s, women’s and kids’'), parent: 'solutions', industry: 'salon', shot: 'salon-bookings',
    title: b('نظام إدارة الصالونات في الكويت | KUW1', 'Salon Management Software Kuwait | KUW1'),
    desc: b('نظام صالونات متاح اليوم في الكويت: حجوزات وطابور وكاشير وباقات وعمولات وحسابات، لصالونات الرجال والنساء والأطفال، بالعربية والإنجليزية.', 'Salon software available today in Kuwait: bookings, queue, till, packages, commissions and accounts for men’s, women’s and kids’ salons, in Arabic and English.'),
    h1: b('من الحجز إلى العمولة، والصالون يسير وحده', 'From the booking to the commission, one flow'),
    sub: b('يحجز العميل من جواله، ويجلس على الكرسي، ويدفع مرة واحدة. والباقي يحدث وحده: العمولة والنقاط والمخزون والحسابات.', 'A customer books from their phone, sits down and pays once. The rest follows by itself: commission, points, stock and accounts.'),
    blocks: [
      { k: 'links', h: b('اختر ما يشبه صالونك', 'Pick what looks like your salon'), p: b('لكل نوع صفحة تشرح تفاصيله.', 'Each has a page of its own with the details.'), to: ['barber-pos', 'ladies-salon-pos', 'kids-salon-pos'] },
      { k: 'pairs', tone: 'soft', h: b('ما يتغير في الصالون', 'What changes in the salon'), heads: [b('قبل', 'Before'), b('مع KUW1', 'With KUW1')], items: [
        [b('الحجز على دفتر أو في محادثات واتساب', 'Bookings in a notebook or in chats'), b('رابط يعرض الأوقات المتاحة فعلًا، ويمنع حجز الموظف مرتين', 'A link with the times that are really free, which never books someone twice')],
        [b('العمولات تُحسب بالآلة الحاسبة آخر الشهر', 'Commissions on a calculator at month end'), b('عمولة كل موظف محسوبة مع كل فاتورة', 'Each person’s commission worked out with every invoice')],
        [b('باقات العملاء على بطاقات ورقية', 'Packages on paper cards'), b('الجلسات المتبقية في ملف العميل', 'Remaining sessions in the customer’s file')],
        [b('لا أحد يعرف لماذا نقص الصندوق', 'Nobody knows why the drawer is short'), b('عدّ بالفئات وفرق يعتمده شخص آخر', 'A count by denomination, and a difference someone else approves')]] },
      { k: 'shot', tone: 'soft', shot: 'salon-pos', h: b('كاشير يعرف الخدمة ومن قدّمها', 'A till that knows the service and who gave it'), p: b('الخدمات أمام الكاشير، ولكل خدمة موظفها، والفاتورة تُحسب له عمولته.', 'Services in front of the cashier, each with its staff member, and the invoice works out their commission.') },
      { k: 'shot', shot: 'salon-commissions', flip: true, h: b('لكل موظف حسابه', 'Everyone’s account in the open'), p: b('المستحق والمدفوع والمتبقي لكل موظف، والبقشيش في رصيد منفصل.', 'Earned, paid and still owed for each person, with tips kept in a balance of their own.'), link: [b('كيف تُحسب العمولات', 'How commissions work'), 'salon-commissions'] },
      { k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['salon-booking', 'salon-commissions', 'products/loyalty'] }],
    faq: [
      [b('كم يستغرق البدء؟', 'How long does it take to start?'), b('يعتمد على جاهزية قوائمك. يفتح فريقنا الحساب ويستورد العملاء والخدمات من ملف إكسل، وتبدأ بعد مراجعتها.', 'It depends on how ready your lists are. Our team opens the account and imports customers and services from an Excel file, and you start once you have checked them.')],
      [b('هل أحتاج إلى جهاز خاص؟', 'Do I need special hardware?'), b('لا. يعمل على أي جهاز لوحي أو حاسوب محمول، والطابعة الحرارية اختيارية.', 'No. Any tablet or laptop works, and a thermal printer is optional.')],
      [b('كم التكلفة؟', 'What does it cost?'), b('تبدأ الباقات من {from} شهريًا، وأول {trial} يومًا مجانًا دون بطاقة.', 'Plans start from {from} a month, and the first {trial} days are free with no card.')]],
    cta: { h: b('جهّز صالونك هذا الأسبوع', 'Get your salon ready'), p: b('اترك بياناتك ويتصل بك فريقنا ليفتح الحساب ويستورد عملاءك.', 'Leave your details and our team will call to open the account and import your customers.') },
  },
}
