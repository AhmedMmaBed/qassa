import type { Lang, Slug } from './config'
import { clothing, electronics, grocery, retail } from './shops'

/** Landing page copy. Every statement here must be something the product does today: the code that backs each one is
 *  listed in docs/website/SEO.md. Do not add ratings, customer counts or promises. */
export type Card = { icon: string; t: string; d: string }
export type Section = { h: string; p?: string; cards?: Card[]; steps?: string[]; table?: { head: string[]; rows: string[][]; note?: string } }
export type Page = {
  biz: 'kids' | 'men' | 'women' | 'retail' | ''   // colour theme, and the type preselected in the form
  title: string; description: string; name: string; teaser: string
  h1: string; sub: string
  mock: { title: string; big: string; rows: [string, string][] }
  sections: Section[]
  faq: [string, string][]
}

const barber: Record<Lang, Page> = {
  ar: {
    biz: 'men', name: 'كاشير صالون رجالي', teaser: 'طابور الكراسي، وباقات الحلاقة، وعمولة كل حلاق',
    title: 'كاشير صالون رجالي في الكويت | قصّة POS',
    description: 'نظام كاشير لصالونات الحلاقة الرجالية في الكويت: طابور للكراسي، بيع بلمسة، باقات جلسات، عمولة وبقشيش لكل حلاق، ويعمل عند انقطاع الإنترنت.',
    h1: 'كاشير صالون رجالي يواكب زحمة نهاية الأسبوع',
    sub: 'زبون ينتظر، وآخر على الكرسي، وثالث يدفع. قصّة يعرض الثلاثة على شاشة واحدة ويحسب نصيب كل حلاق من كل فاتورة.',
    mock: { title: 'الطابور الآن', big: '3 بالانتظار', rows: [['على الكرسي — قص ولحية', 'أحمد'], ['بالانتظار — قص شعر', 'خالد'], ['جاهز للدفع — باقة، بقي 3 جلسات', 'يوسف']] },
    sections: [
      { h: 'من الباب إلى الكاشير دون ورقة وقلم', p: 'معظم زبائن الصالون الرجالي يأتون دون موعد، لذلك يبدأ العمل من الطابور لا من التقويم.', steps: [
        'الزبون الذي دخل دون موعد يُضاف إلى الطابور باسمه فقط، ولا يلزم فتح ملف له.',
        'عند جلوسه تُنقل بطاقته إلى «على الكرسي» مع اسم الحلاق.',
        'عند الانتهاء تنتقل الخدمات نفسها إلى الكاشير، فلا يعيد الموظف إدخالها.',
        'يدفع نقدًا أو كي نت أو بالاثنين معًا، ثم يُطبع الإيصال.'] },
      { h: 'ما يزيد قيمة الزيارة ويعيد الزبون', cards: [
        { icon: 'plus', t: 'اقتراح عند الدفع', d: 'اربط القص بتحديد اللحية مثلًا، فيظهر للكاشير زر لإضافتها إلى الفاتورة.' },
        { icon: 'layers', t: 'باقات جلسات', d: 'بِع عدة حلاقات مقدمًا بسعر واحد وصلاحية محددة، ويخصم النظام جلسة في كل زيارة.' },
        { icon: 'refresh', t: 'حان موعد الحلاقة', d: 'حدد كم يومًا يفصل عادةً بين الزيارات، فتصل رسالة واتساب لمن وافق على الرسائل التسويقية ولم يحجز بعد.' }] },
      { h: 'آخر الليل: صندوق مضبوط وحساب واضح', cards: [
        { icon: 'wallet', t: 'عدّ الصندوق بالفئات', d: 'يعدّ الموظف كل فئة من الأوراق والعملات، ويظهر الفرق، ويعتمده شخص آخر.' },
        { icon: 'percent', t: 'عمولة وبقشيش منفصلان', d: 'عمولة الحلاق تُحسب من صافي الخدمة، والبقشيش يُسجَّل له وحده ولا يختلط بالمبيعات.' },
        { icon: 'bolt', t: 'البيع مستمر دون إنترنت', d: 'بعد تفعيل الجهاز لذلك، يكمل الكاشير البيع والطباعة عند انقطاع الشبكة، ثم تُرسل الإيصالات عند عودتها.' }] },
    ],
    faq: [
      ['هل يجب أن يحجز الزبون موعدًا مسبقًا؟', 'لا. يمكن إضافة من يصل دون موعد إلى الطابور مباشرة باسمه، والحجز المسبق متاح لمن يريده.'],
      ['هل أستطيع معرفة مبيعات كل حلاق؟', 'نعم. تعرض التقارير المبيعات بحسب الموظف، وتعرض شاشة العمولات المستحق لكل واحد.'],
      ['ماذا يحدث للبيع إذا انقطع الإنترنت؟', 'إذا كان الجهاز مفعّلًا للبيع دون إنترنت يستمر البيع نقدًا أو كي نت، ويُحفظ كل إيصال على الجهاز حتى يُرسل. البيع الآجل والتحويل يحتاجان إلى الإنترنت.'],
      ['هل يناسب صالونًا بكرسيين؟', 'نعم، لكل باقة حد للفروع والموظفين، ويمكنك البدء بالأصغر. تبدأ الباقات من {from} شهريًا.'],
    ],
  },
  en: {
    biz: 'men', name: 'Barbershop POS', teaser: 'Chair queue, haircut packages and each barber’s commission',
    title: 'Barbershop POS in Kuwait | Qassa POS',
    description: 'POS for barbershops in Kuwait: a chair queue for walk-ins, one-tap sales, prepaid haircut packages, commission and tips per barber, and offline selling.',
    h1: 'A barbershop POS that keeps up with the weekend rush',
    sub: 'One customer waiting, one in the chair, one paying. Qassa shows all three on one screen and works out each barber’s share of every invoice.',
    mock: { title: 'The queue now', big: '3 waiting', rows: [['In the chair — cut and beard', 'Ahmed'], ['Waiting — haircut', 'Khaled'], ['Ready to pay — package, 3 left', 'Yousef']] },
    sections: [
      { h: 'From the door to the till without pen and paper', p: 'Most barbershop customers walk in, so the day starts from the queue, not the calendar.', steps: [
        'A walk-in joins the queue with just a name. No customer file is needed.',
        'When they sit down, their card moves to “On the chair” with the barber’s name.',
        'When the cut is done, the same services go to the till, so nobody types them again.',
        'They pay by cash, KNET or a mix of both, and the receipt prints.'] },
      { h: 'More from each visit, and a reason to return', cards: [
        { icon: 'plus', t: 'Add-on prompt at the till', d: 'Link a beard trim to a haircut, for example, and the cashier gets a button to add it to the invoice.' },
        { icon: 'layers', t: 'Session packages', d: 'Sell several haircuts up front at one price with an expiry date. One session comes off at each visit.' },
        { icon: 'refresh', t: 'Time for a trim', d: 'Set the usual number of days between visits. Customers who agreed to marketing and have not booked get a WhatsApp message.' }] },
      { h: 'End of the night: a drawer that adds up', cards: [
        { icon: 'wallet', t: 'Count by note and coin', d: 'Staff count each denomination, the system shows the difference, and someone else approves it.' },
        { icon: 'percent', t: 'Commission and tips kept apart', d: 'Commission comes from the net service value. Tips are recorded for the barber and never mixed into sales.' },
        { icon: 'bolt', t: 'Keeps selling offline', d: 'Once a device is enabled for it, the till sells and prints through an outage and sends the receipts afterwards.' }] },
    ],
    faq: [
      ['Do customers have to book ahead?', 'No. Walk-ins go straight into the queue by name, and booking ahead is there for those who want it.'],
      ['Can I see sales per barber?', 'Yes. Reports break sales down by staff member, and the commissions screen shows what each one is owed.'],
      ['What happens to sales when the internet drops?', 'If the device is enabled for offline selling, cash and KNET sales continue and each receipt is kept on the device until it is sent. Credit sales and transfers need the internet.'],
      ['Does it suit a two-chair shop?', 'Yes. Each plan has a branch and staff limit, and you can start with the smallest. Plans start from {from} a month.'],
    ],
  },
}

const ladies: Record<Lang, Page> = {
  ar: {
    biz: 'women', name: 'نظام صالون نسائي', teaser: 'أكثر من خبيرة في الموعد الواحد، وسعر مفتوح للصبغة',
    title: 'نظام صالون نسائي في الكويت: مواعيد وكاشير | قصّة',
    description: 'نظام لإدارة الصالونات النسائية في الكويت: موعد واحد بأكثر من خدمة وخبيرة، سعر مفتوح للصبغة، منع تعارض المواعيد، ومخزون للمنتجات.',
    h1: 'نظام صالون نسائي يفهم أن الموعد أكثر من خدمة',
    sub: 'قص مع خبيرة، ثم صبغة مع أخرى، ثم أظافر. قصّة يرتب الخدمات بالتتابع في موعد واحد وفاتورة واحدة، ويمنع حجز الخبيرة مرتين في الوقت نفسه.',
    mock: { title: 'موعد واحد', big: '4:00 – 7:30', rows: [['قص وتسريح — 60 دقيقة', 'نورة'], ['صبغة — 120 دقيقة', 'ريم'], ['أظافر — 30 دقيقة', 'دانة']] },
    sections: [
      { h: 'المواعيد الطويلة تحتاج إلى ترتيب مختلف', cards: [
        { icon: 'list', t: 'خدمات متتابعة', d: 'لكل خدمة مدتها وخبيرتها، ويحسب النظام وقت بداية كل واحدة ونهايتها.' },
        { icon: 'user', t: 'كل خبيرة وما تتقنه', d: 'تحدد الخدمات التي تقدمها كل موظفة، فلا تُحجز لخدمة ليست من عملها.' },
        { icon: 'clock', t: 'الدوام والإجازات', d: 'لكل موظفة ساعات دوام وإجازات، ويرفض النظام الحجز خارجها.' }] },
      { h: 'السعر لا يكون ثابتًا دائمًا', p: 'سعر الصبغة يختلف بحسب طول الشعر. اجعل الخدمة بسعر مفتوح، فتكتب الموظفة السعر على الفاتورة، ويبقى سعر القائمة للاسترشاد فقط.', cards: [
        { icon: 'tag', t: 'سعر بتاريخ بداية', d: 'السعر الجديد يبدأ من اليوم الذي تحدده، والفواتير السابقة لا تتغير.' },
        { icon: 'receipt', t: 'دفعات على الفاتورة', d: 'يمكن تقسيم المتبقي على الفاتورة إلى أقساط بمواعيد، دون فوائد أو رسوم يضيفها النظام.' },
        { icon: 'layers', t: 'باقات الجلسات', d: 'بيع جلسات العناية مقدمًا مع تاريخ انتهاء، ويظهر عدد الجلسات المتبقية في ملف العميلة.' }] },
      { h: 'منتجات تُباع وتُحسب', p: 'الشامبو والزيوت على الرف جزء من دخل الصالون.', cards: [
        { icon: 'box', t: 'مخزون لكل فرع', d: 'كل بيع يخصم من مخزون الفرع، ولا يسمح النظام بأن يصبح المخزون سالبًا.' },
        { icon: 'truck', t: 'مشتريات وموردون', d: 'سجّل البضاعة المستلمة وفاتورة المورد وسدادها.' },
        { icon: 'image', t: 'صور للخدمات', d: 'أضف صورة للنتيجة، فتظهر في تطبيق الحجز بجانب الخدمة.' }] },
    ],
    faq: [
      ['هل يمكن حجز أكثر من خدمة مع خبيرات مختلفات؟', 'نعم. من شاشة الحجوزات في الصالون تضيف الموظفة الخدمات بالترتيب وتختار خبيرة لكل خدمة، وتُجمع كلها في موعد واحد.'],
      ['كيف أتعامل مع خدمة يتغير سعرها بحسب العميلة؟', 'فعّل السعر المفتوح لهذه الخدمة، فيطلب الكاشير السعر عند إضافتها إلى الفاتورة.'],
      ['هل تُحفظ ملاحظات العميلة؟', 'نعم، لكل عميلة ملف فيه ملاحظات وباقات ونقاط، ويمكن كتابة ملاحظة على الموعد نفسه.'],
      ['من يستطيع رؤية التقارير والأرباح؟', 'لكل موظفة دور وصلاحيات، وملخص الأرباح لا يظهر إلا لمن لديه صلاحية التكاليف.'],
    ],
  },
  en: {
    biz: 'women', name: 'Ladies’ salon system', teaser: 'Several specialists in one appointment, open price for colour',
    title: 'Ladies’ Salon Software in Kuwait | Qassa POS',
    description: 'Software for ladies’ salons in Kuwait: one appointment with several services and specialists, open pricing for colour, no double booking, and product stock.',
    h1: 'Salon software that knows an appointment is more than one service',
    sub: 'A cut with one specialist, colour with another, then nails. Qassa lines the services up in one appointment and one invoice, and never books a specialist twice at the same time.',
    mock: { title: 'One appointment', big: '4:00 – 7:30', rows: [['Cut and style — 60 min', 'Noura'], ['Colour — 120 min', 'Reem'], ['Nails — 30 min', 'Dana']] },
    sections: [
      { h: 'Long appointments need different planning', cards: [
        { icon: 'list', t: 'Services back to back', d: 'Each service has its own length and specialist, and the system works out when each one starts and ends.' },
        { icon: 'user', t: 'Who does what', d: 'Set the services each specialist performs, so she is never booked for something outside her work.' },
        { icon: 'clock', t: 'Shifts and time off', d: 'Each specialist has working hours and time off, and bookings outside them are refused.' }] },
      { h: 'Prices are not always fixed', p: 'Colour depends on hair length. Mark the service as open price and the cashier types the amount on the invoice, with the list price as a guide.', cards: [
        { icon: 'tag', t: 'Prices with a start date', d: 'A new price starts on the day you choose. Past invoices never change.' },
        { icon: 'receipt', t: 'Split the balance', d: 'What is left on an invoice can be split into dated instalments. The system adds no interest or fees.' },
        { icon: 'layers', t: 'Session packages', d: 'Sell treatment sessions up front with an expiry date. The customer’s file shows how many are left.' }] },
      { h: 'Products sold and counted', p: 'The shampoo and oils on the shelf are part of the salon’s income too.', cards: [
        { icon: 'box', t: 'Stock per branch', d: 'Every sale comes off that branch’s stock, and stock is never allowed to go below zero.' },
        { icon: 'truck', t: 'Purchases and suppliers', d: 'Record goods received, the supplier’s bill and its payment.' },
        { icon: 'image', t: 'Photos of your work', d: 'Add a photo of the result and it shows next to the service in the booking app.' }] },
    ],
    faq: [
      ['Can one booking have several services with different specialists?', 'Yes. On the salon’s bookings screen, staff add the services in order and choose a specialist for each. They stay in one appointment.'],
      ['How do I handle a service whose price depends on the customer?', 'Turn on open price for that service and the till asks for the amount when it is added to the invoice.'],
      ['Are customer notes kept?', 'Yes. Each customer has a file with notes, packages and points, and you can write a note on the appointment itself.'],
      ['Who can see reports and profit?', 'Every staff member has a role with permissions. The profit summary only shows to people allowed to see costs.'],
    ],
  },
}

const kids: Record<Lang, Page> = {
  ar: {
    biz: 'kids', name: 'نظام صالون أطفال', teaser: 'ملف لكل طفل تحت رقم ولي أمر واحد، وملاحظات قبل القص',
    title: 'نظام صالون أطفال في الكويت: كاشير وحجز | قصّة',
    description: 'نظام لصالونات الأطفال في الكويت: ملف لكل طفل تحت رقم ولي الأمر، ملاحظات الحساسية والخوف من الماكينة، حجز من الجوال، وهدية نقاط لعيد الميلاد.',
    h1: 'نظام صالون أطفال: رقم واحد لولي الأمر، وملف لكل طفل',
    sub: 'ولي الأمر هو من يحجز ويدفع، والطفل هو من يجلس على الكرسي. قصّة يفصل بين الاثنين، فتعرف من زارك ومتى وما الذي يحتاجه.',
    mock: { title: 'أطفال أم سالم', big: '3 أطفال', rows: [['سالم — 7 سنوات', 'آخر زيارة قبل 3 أسابيع'], ['نورة — 5 سنوات', 'تخاف من الماكينة'], ['يوسف — سنتان', 'لم يزرنا بعد']] },
    sections: [
      { h: 'ما يحتاج الحلاق إلى معرفته قبل أن يبدأ', cards: [
        { icon: 'info', t: 'ملاحظات لكل طفل', d: 'حساسية، أو خوف من الماكينة، أو قصة مفضلة: تُكتب في ملف الطفل نفسه لا في ملف ولي الأمر.' },
        { icon: 'users', t: 'الإخوة معًا', d: 'كل الأطفال تحت رقم جوال واحد، ويمكن البحث باسم الطفل أو باسم ولي الأمر.' },
        { icon: 'clock', t: 'سجل الزيارات', d: 'عدد زيارات كل طفل وآخر زيارة له، ومن انقطع عن الصالون.' }] },
      { h: 'كيف يحجز ولي الأمر لطفله', steps: [
        'يفتح رابط الصالون من جواله ويدخل برمز يصله على واتساب.',
        'يختار الخدمة والفرع والوقت المتاح.',
        'يحدد لأي طفل هذا الموعد، ويمكنه إضافة طفل جديد.',
        'يصل الموعد إلى طابور الفرع باسم الطفل.'] },
      { h: 'أسباب بسيطة للعودة', cards: [
        { icon: 'sparkle', t: 'نقاط عيد الميلاد', d: 'فعّل هدية نقاط مرة في السنة في عيد الميلاد، بالعدد الذي تحدده.' },
        { icon: 'award', t: 'هدية أول زيارة', d: 'نقاط ترحيبية تُضاف بعد أول فاتورة مدفوعة.' },
        { icon: 'layers', t: 'رصيد جلسات للعائلة', d: 'الباقة تُسجَّل على ملف ولي الأمر، ويظهر المتبقي منها عند الدفع.' }] },
    ],
    faq: [
      ['لدي ملف إكسل بأسماء الأطفال وأرقام أولياء الأمور، هل يمكن نقله؟', 'نعم. يستورد النظام ملف إكسل أو CSV فيه الاسم ورقم الجوال واسم الطفل وتاريخ ميلاده، ويعرض معاينة قبل الحفظ. الرقم الموجود لا يتكرر، بل يُضاف الطفل إليه.'],
      ['هل يجب تسجيل تاريخ ميلاد الطفل؟', 'لا، الحقل اختياري. تسجيله يفيد في معرفة العمر وهدية عيد الميلاد.'],
      ['هل يستطيع ولي الأمر أن يحجز لنفسه أيضًا؟', 'نعم، يمكن تفعيل ذلك في ملفه إذا كان يتلقى خدمات من الصالون.'],
      ['هل تُرسل رسائل تسويقية لكل أولياء الأمور؟', 'لا. رسائل العروض تُرسل فقط لمن وافق عليها، والعملاء المستوردون من ملف لا يُعدّون موافقين.'],
    ],
  },
  en: {
    biz: 'kids', name: 'Kids’ salon system', teaser: 'A file for each child under one parent’s number, with notes before the cut',
    title: 'Kids’ Salon Software in Kuwait | Qassa POS',
    description: 'Software for children’s salons in Kuwait: a file per child under the parent’s number, notes on allergies or fear of clippers, mobile booking and birthday points.',
    h1: 'Kids’ salon software: one number for the parent, a file for each child',
    sub: 'The parent books and pays, but the child sits in the chair. Qassa keeps the two apart, so you know who visited, when, and what they need.',
    mock: { title: 'Um Salem’s children', big: '3 children', rows: [['Salem — 7 years', 'last visit 3 weeks ago'], ['Noura — 5 years', 'afraid of clippers'], ['Yousef — 2 years', 'no visit yet']] },
    sections: [
      { h: 'What the stylist should know before starting', cards: [
        { icon: 'info', t: 'Notes for each child', d: 'An allergy, a fear of clippers or a favourite cut goes in the child’s own file, not the parent’s.' },
        { icon: 'users', t: 'Siblings together', d: 'All the children sit under one mobile number. Search by the child’s name or the parent’s.' },
        { icon: 'clock', t: 'Visit history', d: 'How often each child came, the last visit, and who has stopped coming.' }] },
      { h: 'How a parent books for a child', steps: [
        'They open the salon’s link on their phone and sign in with a code sent on WhatsApp.',
        'They choose the service, the branch and a free time.',
        'They say which child it is for, and can add a new one.',
        'The booking lands in the branch queue under the child’s name.'] },
      { h: 'Simple reasons to come back', cards: [
        { icon: 'sparkle', t: 'Birthday points', d: 'Turn on a points gift once a year on the birthday, in the amount you choose.' },
        { icon: 'award', t: 'First-visit gift', d: 'Welcome points are added after the first paid invoice.' },
        { icon: 'layers', t: 'Sessions for the family', d: 'A package is kept on the parent’s file, and what is left shows at checkout.' }] },
    ],
    faq: [
      ['I have an Excel file of children and parents’ numbers. Can I bring it in?', 'Yes. The system imports an Excel or CSV file with name, mobile, child and birth date, and shows a preview before saving. An existing number is not duplicated: the child is added to it.'],
      ['Do I have to record a child’s birth date?', 'No, it is optional. It helps with the child’s age and the birthday gift.'],
      ['Can the parent book for themselves too?', 'Yes, this can be turned on in their file if they also receive services.'],
      ['Do all parents get marketing messages?', 'No. Offers go only to people who agreed to them, and customers imported from a file are not counted as agreed.'],
    ],
  },
}

const booking: Record<Lang, Page> = {
  ar: {
    biz: '', name: 'حجوزات الصالون', teaser: 'رابط حجز باسم صالونك، وتذكير واتساب، دون تعارض',
    title: 'نظام حجز مواعيد للصالونات في الكويت | قصّة',
    description: 'نظام حجز مواعيد للصالونات: رابط حجز باسم صالونك، أوقات متاحة محسوبة من دوام الموظفين، تأكيد وتذكير عبر واتساب، ومنع الحجز المزدوج.',
    h1: 'حجز مواعيد الصالون من جوال العميل إلى طابور الفرع',
    sub: 'بدل الرد على الرسائل طوال اليوم، أرسل رابطًا واحدًا. يرى العميل الأوقات المتاحة فعلًا ويحجز بنفسه.',
    mock: { title: 'الأوقات المتاحة اليوم', big: '5:15 م', rows: [['قص شعر — 30 دقيقة', 'أي موظف متاح'], ['التأكيد', 'واتساب'], ['التذكير', 'قبل الموعد بساعات']] },
    sections: [
      { h: 'ما الذي يجعل الوقت «متاحًا»؟', p: 'لا يعرض النظام أوقاتًا ثابتة، بل يحسبها كل مرة من أربعة أشياء:', cards: [
        { icon: 'store', t: 'ساعات عمل الفرع', d: 'حتى إن كان الفرع يغلق بعد منتصف الليل.' },
        { icon: 'user', t: 'من يقدم الخدمة', d: 'تُعرض أوقات الموظفين الذين يقدمون هذه الخدمة في هذا الفرع فقط.' },
        { icon: 'clock', t: 'الدوام والإجازة', d: 'ساعات كل موظف وإجازاته تُستبعد تلقائيًا.' },
        { icon: 'calendar', t: 'المواعيد القائمة', d: 'ومدة الخدمة كاملة، لا وقت البداية وحده. تُعرض الأوقات كل 15 دقيقة.' }] },
      { h: 'رحلة الموعد', steps: [
        'يفتح العميل رابط الصالون. لا يحتاج إلى متجر تطبيقات، ويمكنه إضافة الرابط إلى شاشة جواله.',
        'يختار الخدمة والفرع والموظف، أو «أي موظف متاح».',
        'يصله تأكيد على واتساب من رقم الصالون، ثم تذكير قبل الموعد بالمدة التي تحددها، من ساعة إلى 48 ساعة.',
        'عند وصوله ينتقل في الطابور من «محجوز» إلى «وصل» ثم «على الكرسي» ثم الكاشير.'] },
      { h: 'الغياب والتغيير', cards: [
        { icon: 'x-circle', t: 'إلغاء من العميل', d: 'يستطيع العميل الإلغاء بنفسه حتى ساعة قبل الموعد، فيعود الوقت متاحًا لغيره.' },
        { icon: 'refresh', t: 'تغيير الموعد', d: 'يغيّر الموظف الموعد من الشاشة نفسها، ويصل التغيير إلى العميل على واتساب.' },
        { icon: 'alert', t: 'تسجيل الغياب', d: 'يُسجَّل «لم يحضر» مع السبب، فتعرف حجم المشكلة بدل تخمينها.' }] },
    ],
    faq: [
      ['هل يمكن أن يحجز عميلان الموظف نفسه في الوقت نفسه؟', 'لا. قاعدة البيانات نفسها ترفض أي تداخل بين موعدين للموظف، حتى لو ضغط العميلان في اللحظة نفسها.'],
      ['هل تعمل رسائل واتساب من رقمي؟', 'نعم، تربط رقم الصالون بمسح رمز من جواله. الربط غير رسمي وقد توقف ميتا الرقم، لذلك ننصح برقم مخصص للصالون ومراسلة من وافق فقط.'],
      ['هل أستطيع إيقاف الحجز الإلكتروني لفرع معين؟', 'نعم، لكل فرع خيار مستقل للحجز الإلكتروني.'],
      ['هل يحل محل الحجز بالهاتف؟', 'لا يلزم ذلك. يسجل موظف الاستقبال حجوزات الهاتف والزيارات دون موعد في الطابور نفسه.'],
    ],
  },
  en: {
    biz: '', name: 'Salon booking', teaser: 'A booking link in your salon’s name, WhatsApp reminders, no clashes',
    title: 'Salon Booking System in Kuwait | Qassa POS',
    description: 'Online booking for salons: a link in your salon’s name, free times worked out from staff shifts, WhatsApp confirmation and reminders, and no double booking.',
    h1: 'Salon booking, from the customer’s phone to the branch queue',
    sub: 'Instead of answering messages all day, send one link. Customers see the times that are really free and book for themselves.',
    mock: { title: 'Free times today', big: '5:15 pm', rows: [['Haircut — 30 min', 'Anyone available'], ['Confirmation', 'WhatsApp'], ['Reminder', 'hours before']] },
    sections: [
      { h: 'What makes a time “free”?', p: 'The system does not show a fixed list. It works the times out on each request from four things:', cards: [
        { icon: 'store', t: 'Branch opening hours', d: 'Including branches that close after midnight.' },
        { icon: 'user', t: 'Who does the service', d: 'Only staff who perform that service in that branch are offered.' },
        { icon: 'clock', t: 'Shifts and time off', d: 'Each person’s hours and days off are taken out automatically.' },
        { icon: 'calendar', t: 'Existing bookings', d: 'And the full length of the service, not just its start. Times are offered every 15 minutes.' }] },
      { h: 'The life of a booking', steps: [
        'The customer opens the salon’s link. No app store is needed, and they can add it to their home screen.',
        'They choose the service, branch and staff member, or “Anyone available”.',
        'A WhatsApp confirmation comes from the salon’s number, then a reminder as long before as you set, from 1 to 48 hours.',
        'On the day they move through the queue from “Booked” to “Arrived”, “On the chair” and the till.'] },
      { h: 'No-shows and changes', cards: [
        { icon: 'x-circle', t: 'Customers can cancel', d: 'They can cancel by themselves up to an hour before, and the time opens up for someone else.' },
        { icon: 'refresh', t: 'Moving a booking', d: 'Staff move it on the same screen, and the customer is told on WhatsApp.' },
        { icon: 'alert', t: 'No-shows recorded', d: '“No-show” is saved with a reason, so you know the size of the problem instead of guessing.' }] },
    ],
    faq: [
      ['Can two customers book the same person at the same time?', 'No. The database itself refuses overlapping bookings for a staff member, even if both customers tap at the same moment.'],
      ['Do WhatsApp messages come from my number?', 'Yes. You link the salon’s number by scanning a code from its phone. The link is unofficial and Meta may ban a number, so we advise a dedicated salon number and messaging only people who agreed.'],
      ['Can I turn online booking off for one branch?', 'Yes. Each branch has its own online booking switch.'],
      ['Does it replace phone bookings?', 'It does not have to. Reception adds phone bookings and walk-ins to the same queue.'],
    ],
  },
}

const commissions: Record<Lang, Page> = {
  ar: {
    biz: '', name: 'عمولات الموظفين', teaser: 'عمولة تُحسب من صافي الخدمة وتُعدَّل مع المرتجع',
    title: 'حساب عمولات موظفي الصالون تلقائيًا | قصّة POS',
    description: 'احسب عمولة كل موظف في الصالون تلقائيًا من صافي الخدمة بعد الخصم، مع عكسها عند المرتجع، وفصل البقشيش، وسجل للمدفوع والمتبقي.',
    h1: 'عمولات موظفي الصالون دون ملف إكسل آخر الشهر',
    sub: 'مع كل فاتورة تُحسب عمولة من قدّم الخدمة. وفي نهاية الشهر تجد لكل موظف المستحق والمدفوع والمتبقي.',
    mock: { title: 'عمولة خدمة واحدة', big: '2.160 د.ك', rows: [['سعر الخدمة', '12.000'], ['خصم 10%', '-1.200'], ['نسبة الموظف', '20%']] },
    sections: [
      { h: 'مثال محسوب', p: 'موظف عمولته 20%. هكذا يحسب النظام عمولته في أربع حالات:', table: {
        head: ['الحالة', 'أساس الحساب', 'العمولة'],
        rows: [
          ['خدمة بسعر 12.000 د.ك دون خصم', '12.000', '2.400'],
          ['الخدمة نفسها بعد خصم 10%', '10.800', '2.160'],
          ['إرجاع نصف قيمة الفاتورة المخفّضة', '-5.400', '-1.080'],
          ['جلسة من باقة 5 جلسات بسعر 20.000 د.ك', '4.000', '0.800']],
        note: 'المبالغ بالدينار الكويتي، والأرقام مثال للتوضيح.' } },
      { h: 'القواعد التي يتبعها النظام', cards: [
        { icon: 'percent', t: 'نسبة لكل موظف', d: 'تُحفظ النسبة مع كل عملية وقت البيع، فتغييرها اليوم لا يغيّر عمولات الأمس.' },
        { icon: 'undo', t: 'المرتجع يعكس العمولة', d: 'إذا أُرجعت الخدمة كلها أو جزء منها، نقصت العمولة بالنسبة نفسها.' },
        { icon: 'layers', t: 'الباقات عند التنفيذ', d: 'العمولة لمن نفّذ الجلسة وقت تنفيذها، لا لمن باع الباقة.' }] },
      { h: 'من الحساب إلى الصرف', p: 'العمولات ليست تقريرًا فقط، بل مبلغ على الصالون لموظفيه.', cards: [
        { icon: 'bank', t: 'صرف بمرجع', d: 'يُسجَّل الصرف بتحويل بنكي مع رقم المرجع، ولا يمكن صرف أكثر من الرصيد المستحق.' },
        { icon: 'wallet', t: 'البقشيش وحده', d: 'له رصيد منفصل لكل موظف، ويُصرف نقدًا من الصندوق أو بتحويل أو مع الراتب.' },
        { icon: 'book', t: 'قيود تلقائية', d: 'كل عمولة تُسجَّل في الحسابات مصروفًا ومبلغًا مستحقًا، فيراها المحاسب دون إدخال يدوي.' }] },
    ],
    faq: [
      ['هل يمكن تحديد نسبة مختلفة لكل خدمة؟', 'حاليًا لكل موظف نسبة واحدة تطبق على خدماته، وليست هناك نسبة مستقلة لكل خدمة.'],
      ['هل تُحسب عمولة على بيع المنتجات؟', 'لا، تُحسب العمولة على الخدمات فقط.'],
      ['هل تُحسب العمولة قبل الخصم أم بعده؟', 'بعده، أي على المبلغ الصافي للخدمة في الفاتورة.'],
      ['ماذا لو كانت نسبة الموظف صفرًا؟', 'لا تُسجَّل له عمولة، وتبقى مبيعاته ظاهرة في التقارير.'],
    ],
  },
  en: {
    biz: '', name: 'Staff commissions', teaser: 'Worked out on the net service value and reversed on returns',
    title: 'Automatic Salon Staff Commissions | Qassa POS',
    description: 'Work out each salon employee’s commission automatically from the net service value after discount, reversed on returns, with tips kept apart and payouts recorded.',
    h1: 'Salon commissions without a month-end spreadsheet',
    sub: 'Every invoice works out the commission of whoever did the service. At month end you see what each person earned, was paid and is still owed.',
    mock: { title: 'Commission on one service', big: '2.160 KWD', rows: [['Service price', '12.000'], ['10% discount', '-1.200'], ['Staff rate', '20%']] },
    sections: [
      { h: 'A worked example', p: 'A staff member on 20%. This is how the system treats four cases:', table: {
        head: ['Case', 'Worked out on', 'Commission'],
        rows: [
          ['A 12.000 KWD service, no discount', '12.000', '2.400'],
          ['The same service after a 10% discount', '10.800', '2.160'],
          ['Half of the discounted invoice returned', '-5.400', '-1.080'],
          ['One session of a 5-session package sold at 20.000 KWD', '4.000', '0.800']],
        note: 'Amounts in Kuwaiti dinars. The figures are an example.' } },
      { h: 'The rules it follows', cards: [
        { icon: 'percent', t: 'A rate per person', d: 'The rate is saved with each sale, so changing it today does not touch yesterday’s commissions.' },
        { icon: 'undo', t: 'Returns take it back', d: 'If all or part of a service is returned, the commission drops in the same proportion.' },
        { icon: 'layers', t: 'Packages when delivered', d: 'Commission goes to whoever gives the session, when it is given, not to whoever sold the package.' }] },
      { h: 'From figures to payment', p: 'Commission is more than a report: it is money the salon owes its staff.', cards: [
        { icon: 'bank', t: 'Paid with a reference', d: 'Payouts are recorded as bank transfers with a reference number, and never above the balance owed.' },
        { icon: 'wallet', t: 'Tips on their own', d: 'Each person has a separate tips balance, paid from the drawer, by transfer or with the salary.' },
        { icon: 'book', t: 'Automatic entries', d: 'Each commission is booked as an expense and an amount owed, so the accountant types nothing.' }] },
    ],
    faq: [
      ['Can each service have its own rate?', 'Not at the moment. Each staff member has one rate that applies to their services.'],
      ['Is there commission on product sales?', 'No. Commission is worked out on services only.'],
      ['Is commission taken before or after the discount?', 'After. It is based on the net amount of the service on the invoice.'],
      ['What if a staff member’s rate is zero?', 'No commission is recorded for them, and their sales still show in the reports.'],
    ],
  },
}

export const PAGES: Record<Slug, Record<Lang, Page>> = {
  'retail-pos': retail, 'grocery-pos': grocery, 'clothing-store-pos': clothing, 'electronics-store-pos': electronics,
  'barber-pos': barber, 'ladies-salon-pos': ladies, 'kids-salon-pos': kids, 'salon-booking': booking, 'salon-commissions': commissions,
}

export const HOME: Record<Lang, { title: string; description: string; faq: [string, string][] }> = {
  ar: { title: 'قصّة POS | نظام كاشير للمحلات والصالونات في الكويت', description: 'نظام كاشير في الكويت للمحلات والصالونات: بيع بالباركود، ومخزون ومشتريات، وحجوزات وطابور، وولاء وعروض وعمولات وحسابات، بالعربية والإنجليزية.', faq: [
    ['ما هو قصّة POS؟', 'قصّة POS نظام لإدارة المحلات والصالونات في الكويت. للمحلات كاشير بالباركود ومخزون ومشتريات وعروض، وللصالونات حجوزات وطابور وباقات وعمولات، ومعهما حسابات وتقارير، بالعربية والإنجليزية.'],
    ['كم سعر الاشتراك؟', 'تبدأ الباقات من {from} شهريًا، وأول {trial} يومًا مجانًا دون بطاقة. تختلف الباقات في عدد الفروع والموظفين والمميزات.']] },
  en: { title: 'Qassa POS | POS for Shops and Salons in Kuwait', description: 'POS for shops and salons in Kuwait: barcode checkout, stock and purchases, bookings and queue, loyalty, offers, commissions and accounting, in Arabic and English.', faq: [
    ['What is Qassa POS?', 'Qassa POS is software for running shops and salons in Kuwait. Shops get a barcode till, stock, purchases and offers; salons get bookings, a queue, packages and commissions. Both get accounting and reports, in Arabic and English.'],
    ['How much does it cost?', 'Plans start from {from} a month, and the first {trial} days are free with no card. Plans differ in branches, staff and features.']] },
}

/** Strings the pages need that the app's own translation files don't have. */
export const UI = {
  ar: { other: 'English', otherShort: 'EN', solutions: 'حلول لكل نشاط', shops: 'للمحلات', salons: 'للصالونات', solutionsSub: 'اقرأ ما يناسب نشاطك بالتفصيل', more: 'التفاصيل', home: 'الرئيسية', faq: 'أسئلة شائعة', blog: 'المدونة', example: 'مثال',
    privacy: 'سياسة الخصوصية', del: 'حذف الحساب', skip: 'انتقل إلى المحتوى', related: 'اقرأ أيضًا', from: 'تبدأ الباقات من {from} شهريًا، وأول {trial} يومًا مجانًا.', allPrices: 'قارن الباقات', pricesDown: 'تعذّر عرض الأسعار الآن. اترك بياناتك وسنرسلها لك.',
    nfTitle: 'الصفحة غير موجودة', nfSub: 'قد يكون الرابط قديمًا أو فيه خطأ.' },
  en: { other: 'العربية', otherShort: 'ع', solutions: 'For your kind of business', shops: 'For shops', salons: 'For salons', solutionsSub: 'Read the details that fit your business', more: 'Details', home: 'Home', faq: 'Common questions', blog: 'Blog', example: 'Example',
    privacy: 'Privacy policy', del: 'Delete account', skip: 'Skip to content', related: 'Read next', from: 'Plans start from {from} a month, and the first {trial} days are free.', allPrices: 'Compare plans', pricesDown: 'Prices can’t be shown right now. Leave your details and we’ll send them.',
    nfTitle: 'Page not found', nfSub: 'The link may be old or mistyped.' },
}
