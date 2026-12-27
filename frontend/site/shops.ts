import type { Lang } from './config'
import type { Page } from './content'

/** Landing pages for shops. The same rule as content.ts: only what the product does today, with the code behind each
 *  statement listed in docs/website/SEO.md. No device models are promised: none was tried yet (docs/retail/HARDWARE_INTEGRATION.md). */
export const retail: Record<Lang, Page> = {
  ar: {
    biz: 'retail', name: 'نظام كاشير للمحلات', teaser: 'باركود ومخزون ومشتريات وعروض، لأي محل يبيع منتجات',
    title: 'نظام كاشير ومخزون للمحلات في الكويت | قصّة POS',
    description: 'نظام نقاط بيع للمحلات في الكويت: بيع بالباركود، مخزون لكل فرع ومخزن، مشتريات وموردون، عروض وكروت هدايا، استبدال ومرتجع، وحسابات تلقائية.',
    h1: 'كاشير ومخزون وحسابات محلك في نظام واحد',
    sub: 'تمسح الباركود فينزل المنتج على الفاتورة، ويُخصم من الرف، ويُسجَّل في الحسابات. لا تُدخل العملية نفسها مرتين.',
    mock: { title: 'فاتورة الآن', big: '7.250 د.ك', rows: [['دفتر ملاحظات × 3', '2.250'], ['حقيبة مدرسية', '6.000'], ['عرض: خصم على الحقائب', '-1.000']] },
    sections: [
      { h: 'على الكاشير', cards: [
        { icon: 'scan', t: 'مسح أو بحث', d: 'امسح الباركود أو اكتب جزءًا من اسم المنتج. مسح المنتج نفسه مرة ثانية يزيد الكمية.' },
        { icon: 'clock', t: 'تعليق الفاتورة', d: 'نسي الزبون شيئًا؟ علّق فاتورته واخدم من بعده، ثم ارجع إليها كما كانت.' },
        { icon: 'refresh', t: 'استبدال ومرتجع', d: 'أرجع قطعة وخذ غيرها في عملية واحدة، والفرق يُدفع أو يُحفظ رصيدًا للزبون.' },
        { icon: 'wallet', t: 'أكثر من طريقة دفع', d: 'نقد وكي نت وتحويل وكرت هدية، ويمكن تقسيم الفاتورة بينها.' }] },
      { h: 'خلف الكاشير', cards: [
        { icon: 'box', t: 'مخزون بحركات واضحة', d: 'كل زيادة أو نقص لها سجل وسبب. ولا يسمح النظام بأن يصبح المخزون سالبًا.' },
        { icon: 'truck', t: 'طلبات الشراء', d: 'اطلب من المورد، واستلم على دفعات، وتابع فاتورته وما بقي له عندك.' },
        { icon: 'list', t: 'جرد دون إغلاق المحل', d: 'يعدّ أكثر من موظف في الوقت نفسه، والبيع أثناء الجرد لا يفسد النتيجة.' },
        { icon: 'book', t: 'حسابات تلقائية', d: 'البيع والشراء والجرد تُسجَّل قيودًا دون إدخال يدوي.' }] },
      { h: 'أسباب ليعود الزبون', cards: [
        { icon: 'percent', t: 'عروض تعمل وحدها', d: 'اشترِ اثنين والثالث مجانًا، أو ثلاث قطع بسعر واحد، أو خصم في ساعات محددة. يطبقها الكاشير تلقائيًا.' },
        { icon: 'gift', t: 'كروت هدايا', d: 'تُباع من الكاشير وتُستخدم على أكثر من مرة، ويظهر الرصيد المتبقي.' },
        { icon: 'award', t: 'نقاط وبطاقة أختام', d: 'يجمع الزبون نقاطًا أو أختامًا مع كل شراء ويستبدلها في المحل.' }] },
    ],
    faq: [
      ['ما أنواع المحلات التي يناسبها؟', 'البقالات والسوبرماركت، والملابس والأحذية، والهواتف والإلكترونيات، والعطور ومستحضرات التجميل، والهدايا والألعاب والقرطاسية، والمستلزمات المنزلية ومواد البناء. تختار النشاط عند فتح الحساب فتُجهَّز الأقسام والوحدات المناسبة له.'],
      ['لدي قائمة منتجات في إكسل، هل أستطيع نقلها؟', 'نعم. يستورد النظام المنتجات والباركود والأسعار والكميات من ملف إكسل، ويعرض معاينة بالأخطاء قبل الحفظ.'],
      ['هل يعمل مع قارئ الباركود والطابعة؟', 'يعمل قارئ الباركود الذي يرسل الرقم كأنه لوحة مفاتيح، ويمكن الطباعة من نافذة المتصفح على أي طابعة معرّفة على الجهاز. أرسل لنا موديل أجهزتك لنجرّبها معك قبل البدء.'],
      ['ماذا يحدث إذا انقطع الإنترنت؟', 'إذا كان الجهاز مفعّلًا للبيع دون إنترنت يستمر البيع نقدًا أو كي نت، ويُحفظ كل إيصال على الجهاز حتى يُرسل. المرتجع وكروت الهدايا والبيع الآجل تحتاج إلى الإنترنت.'],
    ],
  },
  en: {
    biz: 'retail', name: 'POS for shops', teaser: 'Barcodes, stock, purchases and offers for any shop that sells products',
    title: 'Retail POS and Stock System in Kuwait | Qassa POS',
    description: 'Point of sale for shops in Kuwait: barcode checkout, stock per branch and warehouse, purchases and suppliers, offers, gift cards, exchanges and automatic accounts.',
    h1: 'Your shop’s till, stock and accounts in one system',
    sub: 'Scan a barcode and the product goes on the invoice, comes off the shelf and is posted to the accounts. Nothing is typed twice.',
    mock: { title: 'Invoice now', big: '7.250 KWD', rows: [['Notebook × 3', '2.250'], ['School bag', '6.000'], ['Offer: money off bags', '-1.000']] },
    sections: [
      { h: 'At the till', cards: [
        { icon: 'scan', t: 'Scan or search', d: 'Scan the barcode or type part of the name. Scanning the same product again adds one more.' },
        { icon: 'clock', t: 'Hold an invoice', d: 'Customer forgot something? Hold the invoice, serve the next person, then pick it up as it was.' },
        { icon: 'refresh', t: 'Exchanges and returns', d: 'Take one piece back and give another in one step. The difference is paid or kept as the customer’s credit.' },
        { icon: 'wallet', t: 'Several ways to pay', d: 'Cash, KNET, transfer and gift card, and one invoice can be split between them.' }] },
      { h: 'Behind the till', cards: [
        { icon: 'box', t: 'Stock you can trace', d: 'Every increase or decrease has a record and a reason, and stock is never allowed to go below zero.' },
        { icon: 'truck', t: 'Purchase orders', d: 'Order from a supplier, receive in parts, and follow the bill and what you still owe.' },
        { icon: 'list', t: 'Count without closing', d: 'Several people can count at once, and sales made during the count do not spoil the result.' },
        { icon: 'book', t: 'Automatic accounts', d: 'Sales, purchases and counts are posted as journal entries with no manual typing.' }] },
      { h: 'Reasons to come back', cards: [
        { icon: 'percent', t: 'Offers that apply themselves', d: 'Buy two and get the third free, any three for one price, or a discount at certain hours. The till applies them.' },
        { icon: 'gift', t: 'Gift cards', d: 'Sold at the till, spent over several visits, with the remaining balance shown.' },
        { icon: 'award', t: 'Points and stamp cards', d: 'Customers collect points or stamps as they buy and use them in the shop.' }] },
    ],
    faq: [
      ['Which kinds of shop does it suit?', 'Groceries and supermarkets, clothes and shoes, phones and electronics, perfume and cosmetics, gifts, toys and stationery, home supplies and building materials. You choose the activity when the account is opened, and suitable sections and units are set up.'],
      ['My products are in an Excel list. Can I bring them in?', 'Yes. The system imports products, barcodes, prices and quantities from an Excel file and shows a preview with any errors before saving.'],
      ['Does it work with a barcode scanner and a printer?', 'Scanners that type the number like a keyboard work, and receipts can be printed from the browser on any printer set up on the computer. Send us your device models and we will try them with you before you start.'],
      ['What happens when the internet drops?', 'If the device is enabled for offline selling, cash and KNET sales continue and each receipt is kept on the device until it is sent. Returns, gift cards and sales on account need the internet.'],
    ],
  },
}

export const grocery: Record<Lang, Page> = {
  ar: {
    biz: 'retail', name: 'كاشير بقالة وسوبرماركت', teaser: 'بيع بالوزن وبالكرتون، ومنع بيع المنتهي',
    title: 'كاشير بقالة وسوبرماركت في الكويت | قصّة POS',
    description: 'نظام كاشير للبقالات والسوبرماركت في الكويت: مسح سريع بالباركود، بيع بالوزن وبالكرتون، تواريخ صلاحية، منع بيع المنتهي، وتنبيه بالأصناف الناقصة.',
    h1: 'كاشير بقالة يعرف الكيلو والكرتون وتاريخ الصلاحية',
    sub: 'العلبة والكرتون منتج واحد بسعرين، والتفاح يُباع بالوزن، والحليب المنتهي لا يمر من الكاشير.',
    mock: { title: 'تنبيهات اليوم', big: '3 أصناف', rows: [['حليب 1 لتر', 'ينتهي بعد 4 أيام'], ['أرز 5 كيلو', 'بقي 2'], ['عصير برتقال', 'منتهٍ — موقوف']] },
    sections: [
      { h: 'منتج واحد بأكثر من وحدة', p: 'تشتري بالكرتون وتبيع بالحبة. عرّف العلاقة بينهما مرة واحدة، فيبقى المخزون صحيحًا مهما كانت طريقة البيع.', cards: [
        { icon: 'layers', t: 'حبة وعلبة وكرتون', d: 'لكل وحدة باركود وسعر، والخصم من المخزون بالوحدة الأساسية.' },
        { icon: 'tag', t: 'بيع بالوزن', d: 'اكتب الوزن على الكاشير، أو امسح ملصق الميزان الذي يحمل الوزن أو السعر.' },
        { icon: 'percent', t: 'سعر للكمية', d: 'قائمة أسعار مختلفة لمن يشتري كمية أكبر أو لمجموعة من العملاء.' }] },
      { h: 'الصلاحية من الاستلام إلى الرف', steps: [
        'عند استلام البضاعة تُسجَّل رقم التشغيلة وتاريخ انتهائها.',
        'يخصم البيع من التشغيلة الأقرب انتهاءً.',
        'يظهر تنبيه بما قارب على الانتهاء لتعرضه بخصم أو ترجعه للمورد.',
        'التشغيلة المنتهية يرفضها الكاشير.'] },
      { h: 'الطلب قبل أن يفرغ الرف', cards: [
        { icon: 'alert', t: 'حد إعادة الطلب', d: 'تحدد أقل كمية لكل صنف، فيظهر ما نقص عنها في قائمة واحدة.' },
        { icon: 'truck', t: 'من التنبيه إلى الطلب', d: 'حوّل الأصناف الناقصة إلى طلب شراء دون كتابتها من جديد.' },
        { icon: 'users', t: 'حسابات الزبائن', d: 'بيع آجل بحد ائتمان لكل عميل، وكشف حساب، وسداد على دفعات.' }] },
    ],
    faq: [
      ['هل يقرأ ملصقات الميزان؟', 'نعم، يقرأ الباركود الذي يحمل الوزن أو السعر بعد تعريف صيغته مرة واحدة. ربط الميزان بالكاشير مباشرة يعتمد على موديله، ونجرّبه معك قبل البدء.'],
      ['هل يجب تسجيل تاريخ الصلاحية لكل المنتجات؟', 'لا. تفعّل المتابعة للمنتجات التي تحتاجها فقط، مثل الألبان، وتترك غيرها.'],
      ['هل يناسب بقالة بكاشير واحد؟', 'نعم. الأدوات الخاصة بالمخازن والتحويلات لا تظهر إلا إذا احتجت إليها. تبدأ الباقات من {from} شهريًا.'],
      ['هل يستطيع الكاشير تغيير السعر أو حذف صنف؟', 'بحسب صلاحياته. يمكن طلب موافقة المدير برمزه السري، وتُسجَّل كل عملية باسم من قام بها.'],
    ],
  },
  en: {
    biz: 'retail', name: 'Grocery and supermarket POS', teaser: 'Sell by weight or carton, and stop expired goods',
    title: 'Grocery and Supermarket POS in Kuwait | Qassa POS',
    description: 'POS for groceries and supermarkets in Kuwait: fast barcode checkout, sales by weight and by the carton, expiry dates, no expired sales and low-stock alerts.',
    h1: 'A grocery till that knows kilos, cartons and expiry dates',
    sub: 'A can and a carton are one product with two prices, apples are sold by weight, and expired milk does not get past the till.',
    mock: { title: 'Alerts today', big: '3 products', rows: [['Milk 1 L', 'expires in 4 days'], ['Rice 5 kg', '2 left'], ['Orange juice', 'expired — blocked']] },
    sections: [
      { h: 'One product, several units', p: 'You buy by the carton and sell by the piece. Set the relation once, and stock stays right however it is sold.', cards: [
        { icon: 'layers', t: 'Piece, pack and carton', d: 'Each unit has its own barcode and price, and stock comes off in the base unit.' },
        { icon: 'tag', t: 'Sales by weight', d: 'Type the weight at the till, or scan a scale label that carries the weight or the price.' },
        { icon: 'percent', t: 'Quantity prices', d: 'A different price list for larger quantities or for a group of customers.' }] },
      { h: 'Expiry, from delivery to shelf', steps: [
        'When goods arrive, the batch number and its expiry date are recorded.',
        'Sales come off the batch that expires first.',
        'An alert shows what is close to expiring, so you can discount it or send it back.',
        'The till refuses an expired batch.'] },
      { h: 'Order before the shelf is empty', cards: [
        { icon: 'alert', t: 'Reorder level', d: 'Set the lowest quantity for each product, and everything below it shows in one list.' },
        { icon: 'truck', t: 'From alert to order', d: 'Turn the missing products into a purchase order without typing them again.' },
        { icon: 'users', t: 'Customer accounts', d: 'Sales on account with a credit limit per customer, a statement, and payment in parts.' }] },
    ],
    faq: [
      ['Does it read scale labels?', 'Yes, it reads barcodes that carry the weight or the price once their format is set. Connecting the scale straight to the till depends on its model, and we try it with you before you start.'],
      ['Do I have to record an expiry date for everything?', 'No. Turn tracking on only for products that need it, such as dairy, and leave the rest.'],
      ['Does it suit a grocery with one till?', 'Yes. Warehouse and transfer tools only show if you need them. Plans start from {from} a month.'],
      ['Can a cashier change a price or remove an item?', 'That depends on their permissions. A manager can be asked to approve with a PIN, and every action is recorded under the name of whoever did it.'],
    ],
  },
}

export const clothing: Record<Lang, Page> = {
  ar: {
    biz: 'retail', name: 'كاشير محلات الملابس والأحذية', teaser: 'مقاسات وألوان، واستبدال في خطوة واحدة',
    title: 'كاشير محلات ملابس وأحذية في الكويت | قصّة POS',
    description: 'نظام لمحلات الملابس والأحذية في الكويت: مقاسات وألوان لكل موديل، باركود لكل قطعة، استبدال في خطوة واحدة، إيصال هدية، وتحويل بين الفروع.',
    h1: 'كاشير ملابس يجيب عن سؤال: هل يوجد مقاس آخر؟',
    sub: 'موديل واحد بكل مقاساته وألوانه، ولكل قطعة باركود وكمية. يعرف الموظف المتوفر دون الذهاب إلى المخزن.',
    mock: { title: 'فستان صيفي', big: '4 قطع', rows: [['أزرق — S', '1'], ['أزرق — M', '0'], ['أبيض — M', '3']] },
    sections: [
      { h: 'الموديل والمقاس واللون', cards: [
        { icon: 'grid', t: 'كل المقاسات دفعة واحدة', d: 'اكتب المقاسات والألوان، فينشئ النظام منها القطع كلها.' },
        { icon: 'tag', t: 'باركود وملصق', d: 'رقم لكل قطعة وملصق بالاسم والسعر والمقاس تطبعه من النظام.' },
        { icon: 'search', t: 'المتوفر أمام الموظف', d: 'اختر الموديل على الكاشير فتظهر مقاساته وألوانه وكمية كل واحد.' }] },
      { h: 'الاستبدال دون إلغاء وإعادة', steps: [
        'ابحث عن الفاتورة برقمها أو برقم جوال الزبون.',
        'اختر القطعة المرتجعة، ثم امسح البديلة.',
        'يحسب النظام الفرق: يدفعه الزبون أو يُحفظ له رصيدًا.',
        'ترجع القطعة إلى المخزون ويخرج إيصال واحد.'] },
      { h: 'الموسم والفروع', cards: [
        { icon: 'percent', t: 'تخفيضات بتاريخ', d: 'خصم على قسم أو ماركة يبدأ وينتهي وحده، مع حد أدنى للسعر لا ينزل عنه.' },
        { icon: 'gift', t: 'إيصال هدية', d: 'إيصال دون أسعار يسهّل على من وصلته الهدية أن يستبدلها.' },
        { icon: 'store', t: 'تحويل بين الفروع', d: 'يُرسَل الطلب وتُستلم القطع بالعدد، وأي نقص يظهر قبل إغلاق التحويل.' }] },
    ],
    faq: [
      ['هل أستطيع وضع سعر مختلف لمقاس معين؟', 'نعم، لكل مقاس ولون سعره وباركوده وكميته.'],
      ['ماذا لو فقد الزبون الإيصال؟', 'يمكن البحث عن الفاتورة برقم جواله إذا سُجّل عند البيع، أو بتاريخ الشراء.'],
      ['هل أعرف ما الذي لا يُباع؟', 'نعم. تقرير الأصناف الراكدة يعرض ما لم يتحرك منذ مدة وقيمته، لتقرر تخفيضه.'],
      ['هل تطبع الملصقات من النظام؟', 'نعم، من نافذة المتصفح أو على طابعة ملصقات. أرسل لنا الموديل لنجرّبه معك قبل البدء.'],
    ],
  },
  en: {
    biz: 'retail', name: 'Clothing and shoe store POS', teaser: 'Sizes and colours, and exchanges in one step',
    title: 'Clothing and Shoe Store POS in Kuwait | Qassa POS',
    description: 'Software for clothes and shoe shops in Kuwait: sizes and colours per style, a barcode per piece, one-step exchanges, gift receipts and transfers between branches.',
    h1: 'A clothing till that answers “do you have another size?”',
    sub: 'One style with all its sizes and colours, each with its own barcode and quantity. Staff see what is there without a trip to the stockroom.',
    mock: { title: 'Summer dress', big: '4 pieces', rows: [['Blue — S', '1'], ['Blue — M', '0'], ['White — M', '3']] },
    sections: [
      { h: 'Style, size and colour', cards: [
        { icon: 'grid', t: 'All sizes at once', d: 'Type the sizes and colours, and the system creates every piece from them.' },
        { icon: 'tag', t: 'Barcode and label', d: 'A number for each piece, and a label with name, price and size that you print from the system.' },
        { icon: 'search', t: 'What is there, on screen', d: 'Pick the style at the till to see its sizes and colours and how many of each.' }] },
      { h: 'Exchange without cancelling and starting over', steps: [
        'Find the invoice by its number or the customer’s mobile.',
        'Choose the piece coming back, then scan its replacement.',
        'The system works out the difference: the customer pays it or keeps it as credit.',
        'The piece goes back to stock and one receipt prints.'] },
      { h: 'Seasons and branches', cards: [
        { icon: 'percent', t: 'Dated sales', d: 'Money off a section or brand that starts and ends by itself, with a lowest price it never goes under.' },
        { icon: 'gift', t: 'Gift receipt', d: 'A receipt without prices, so whoever got the gift can exchange it easily.' },
        { icon: 'store', t: 'Transfers between branches', d: 'Pieces are sent and received by count, and anything missing shows before the transfer closes.' }] },
    ],
    faq: [
      ['Can one size have a different price?', 'Yes. Each size and colour has its own price, barcode and quantity.'],
      ['What if the customer lost the receipt?', 'You can find the invoice by mobile number, if it was recorded at the sale, or by date.'],
      ['Can I see what is not selling?', 'Yes. The slow stock report shows what has not moved for a while and its value, so you can decide on a discount.'],
      ['Can I print labels from the system?', 'Yes, from the browser’s print window or on a label printer. Send us the model and we will try it with you before you start.'],
    ],
  },
}

export const electronics: Record<Lang, Page> = {
  ar: {
    biz: 'retail', name: 'كاشير محلات الهواتف والإلكترونيات', teaser: 'رقم تسلسلي وIMEI وضمان لكل جهاز',
    title: 'كاشير محلات هواتف وإلكترونيات في الكويت | قصّة',
    description: 'نظام لمحلات الهواتف والإلكترونيات في الكويت: رقم تسلسلي وIMEI لكل جهاز، ضمان من تاريخ البيع، منع بيع الجهاز مرتين، وعروض أسعار للشركات.',
    h1: 'كاشير هواتف وإلكترونيات يتذكر كل جهاز بعته',
    sub: 'امسح الرقم التسلسلي فتعرف من أي مورد جاء الجهاز، ومتى بيع، ولمن، وهل ما زال في الضمان.',
    mock: { title: 'بحث برقم الجهاز', big: 'في الضمان', rows: [['تاريخ البيع', '2026-03-14'], ['ينتهي الضمان', '2027-03-14'], ['حالة الصيانة', 'لا توجد']] },
    sections: [
      { h: 'كل جهاز برقمه', cards: [
        { icon: 'scan', t: 'مسح عند الاستلام والبيع', d: 'تُسجَّل الأرقام عند وصول البضاعة، ولا يكتمل البيع قبل تحديد رقم الجهاز.' },
        { icon: 'shield', t: 'لا يُباع مرتين', d: 'الجهاز المباع يخرج من المخزون، ولا يقبل الكاشير رقمه مرة أخرى.' },
        { icon: 'phone', t: 'التحقق من IMEI', d: 'يرفض النظام رقم IMEI المكتوب خطأ قبل أن يُحفظ.' }] },
      { h: 'الضمان من البيع إلى الإغلاق', steps: [
        'يبدأ الضمان تلقائيًا من تاريخ البيع وبالمدة التي حددتها للمنتج.',
        'عند رجوع الزبون ابحث برقم الجهاز، ولا يلزم الإيصال الورقي.',
        'افتح طلب صيانة وتابع حالته حتى التسليم.',
        'عند الاستبدال يأخذ الجهاز الجديد ما بقي من الضمان الأصلي.'] },
      { h: 'بيع أكبر من فاتورة عادية', cards: [
        { icon: 'receipt', t: 'عروض أسعار', d: 'جهّز عرض سعر بمدة صلاحية، وحوّله إلى فاتورة عند الموافقة.' },
        { icon: 'calendar', t: 'أقساط بمواعيد', d: 'قسّم المتبقي على دفعات بتواريخ، دون فوائد أو رسوم يضيفها النظام.' },
        { icon: 'plus', t: 'أصناف مجمّعة', d: 'جهاز مع غطاء وشاحن بسعر واحد، ويُخصم كل صنف من مخزونه.' }] },
    ],
    faq: [
      ['هل يلزم رقم تسلسلي لكل المنتجات؟', 'لا. تفعّله للأجهزة، وتبيع الأغطية والشواحن بالباركود العادي.'],
      ['هل أبيع الأجهزة عند انقطاع الإنترنت؟', 'المنتجات ذات الرقم التسلسلي تحتاج إلى الإنترنت حتى لا يُباع الرقم نفسه من جهاز آخر. بقية المنتجات يمكن بيعها.'],
      ['هل يمكن منع الدفع نقدًا؟', 'نعم. يمكن ضبط النظام ليرفض النقد كله أو فوق مبلغ تحدده، ويطلب وسيلة دفع أخرى.'],
      ['كيف أعرف ربح كل جهاز؟', 'تعرض التقارير الإيراد والتكلفة والربح بحسب المنتج والقسم لمن لديه صلاحية رؤية التكاليف.'],
    ],
  },
  en: {
    biz: 'retail', name: 'Phone and electronics store POS', teaser: 'Serial number, IMEI and warranty for each device',
    title: 'Phone and Electronics Store POS in Kuwait | Qassa',
    description: 'Software for phone and electronics shops in Kuwait: serial number and IMEI per device, warranty from the sale date, no double selling, and quotations for companies.',
    h1: 'A phone and electronics till that remembers every device you sold',
    sub: 'Scan the serial number to see which supplier it came from, when it was sold, to whom, and whether it is still under warranty.',
    mock: { title: 'Search by device number', big: 'Under warranty', rows: [['Sold on', '2026-03-14'], ['Warranty ends', '2027-03-14'], ['Repairs', 'none']] },
    sections: [
      { h: 'Every device by its number', cards: [
        { icon: 'scan', t: 'Scanned in and out', d: 'Numbers are recorded when goods arrive, and a sale is not complete until the device is named.' },
        { icon: 'shield', t: 'Never sold twice', d: 'A sold device leaves stock, and the till will not take its number again.' },
        { icon: 'phone', t: 'IMEI check', d: 'A mistyped IMEI is refused before it is saved.' }] },
      { h: 'Warranty, from sale to close', steps: [
        'The warranty starts by itself on the sale date, for the period you set on the product.',
        'When the customer returns, search by device number. The paper receipt is not needed.',
        'Open a repair and follow it until it is handed back.',
        'If the device is replaced, the new one takes what is left of the original warranty.'] },
      { h: 'More than an ordinary invoice', cards: [
        { icon: 'receipt', t: 'Quotations', d: 'Prepare a quotation with an expiry date and turn it into an invoice when it is accepted.' },
        { icon: 'calendar', t: 'Dated instalments', d: 'Split what is left into dated payments. The system adds no interest or fees.' },
        { icon: 'plus', t: 'Bundles', d: 'A device with a case and charger at one price, each coming off its own stock.' }] },
    ],
    faq: [
      ['Does everything need a serial number?', 'No. Turn it on for devices, and sell cases and chargers by ordinary barcode.'],
      ['Can I sell devices when the internet is down?', 'Products with a serial number need the internet, so the same number is not sold from another till. Everything else can be sold.'],
      ['Can cash be refused?', 'Yes. The system can be set to refuse all cash, or cash above an amount you choose, and ask for another way to pay.'],
      ['How do I see the profit on each device?', 'Reports show revenue, cost and profit by product and section to people allowed to see costs.'],
    ],
  },
}
