import type { Lang } from '../config'
import type { Page } from './salons'

/** Landing pages for shops. The same rule as salons.ts: only what the product does today, with the code behind each
 *  statement listed in docs/website/SEO.md. No device models are promised: none was tried yet (docs/retail/HARDWARE_INTEGRATION.md). */
export const clothing: Record<Lang, Page> = {
  ar: {
    biz: 'retail', name: 'كاشير محلات الملابس والأحذية', teaser: 'مقاسات وألوان، واستبدال في خطوة واحدة',
    title: 'كاشير محلات ملابس وأحذية في الكويت | KUW1',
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
    title: 'Clothing and Shoe Store POS in Kuwait | KUW1',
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
    title: 'كاشير محلات هواتف وإلكترونيات في الكويت | KUW1',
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
    title: 'Phone and Electronics Store POS in Kuwait | KUW1',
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
