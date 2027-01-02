import { b } from '../config'
import type { SitePage } from './types'

/** Every statement must match docs/KUW1_FEATURE_VERIFICATION.md. Something not released yet carries `needs` or `soon`. */
export const PRODUCTS: Record<string, SitePage> = {
  'products/pos': {
    name: b('KUW1 POS', 'KUW1 POS'), teaser: b('بيع وتحصيل وإيصالات وورديات', 'Sell, take payment, print and close the shift'), parent: 'products', product: 'pos', shot: 'retail-pos',
    title: b('نظام نقاط البيع والكاشير في الكويت | KUW1 POS', 'POS System in Kuwait | KUW1 POS'),
    desc: b('نظام نقاط بيع في الكويت: نقدي وكي نت وآجل في الفاتورة الواحدة، مرتجعات منظمة، إقفال وردية بالفئات، وبيع مستمر عند انقطاع الإنترنت.', 'A point of sale for Kuwait: cash, KNET and credit on one invoice, controlled returns, shift closing by denomination, and sales that continue offline.'),
    h1: b('كاشير سريع وقت الزحمة، ودقيق وقت الإقفال', 'Fast at the counter, exact at closing time'),
    sub: b('يبيع الموظف بلمسات قليلة، وتنتقل كل فاتورة وحدها إلى الصندوق والمخزون والحسابات. لا أحد يعيد كتابة شيء آخر الليل.', 'Staff sell in a few taps, and every invoice reaches the drawer, the stock and the books by itself. Nobody retypes anything at night.'),
    blocks: [
      { k: 'rows', h: b('ما يحتاجه الكاشير كل يوم', 'What a cashier needs every day'), items: [
        { t: b('دفع مقسّم', 'Split payment'), d: b('جزء نقدًا وجزء كي نت والباقي آجل أو بطريقة دفع تضيفها أنت، في فاتورة واحدة.', 'Part cash, part KNET, the rest on credit or by a method you add yourself, all on one invoice.') },
        { t: b('خصم وكوبون وبقشيش', 'Discounts, coupons and tips'), d: b('خصم على البند، وكود خصم بشروطه، وبقشيش يُسجَّل للموظف وحده ولا يختلط بالمبيعات.', 'Line discounts, coupon codes with their own rules, and tips recorded for the staff member, never mixed into sales.') },
        { t: b('المرتجعات', 'Returns'), d: b('المرتجع إشعار دائن مرتبط بفاتورته الأصلية، فلا يُرجَع أكثر مما بيع ولا تُحذف فاتورة.', 'A return is a credit note tied to its original invoice, so nothing goes back beyond what was sold and no invoice disappears.') },
        { t: b('الأقساط والآجل', 'Instalments and credit'), d: b('رصيد كل عميل وما تبقى عليه، وتذكير بالأقساط المستحقة.', 'Each customer’s balance, what is still owed, and reminders for instalments that fall due.') },
        { t: b('الإيصال', 'Receipts'), d: b('طباعة حرارية بالعربية والإنجليزية، أو إرسال الإيصال على واتساب.', 'Thermal printing in Arabic and English, or the receipt sent by WhatsApp.') },
        { t: b('كاشير الباركود للمتاجر', 'Barcode till for shops'), d: b('مسح الباركود، وتعليق الفاتورة، والاستبدال، والوحدات والمقاسات.', 'Barcode scanning, held invoices, exchanges, units and sizes.'), needs: 'retail' }] },
      { k: 'steps', tone: 'soft', h: b('وردية كاملة، من الفتح إلى الاعتماد', 'One shift, from opening to approval'), items: [
        [b('فتح الصندوق', 'Open the drawer'), b('يعدّ الموظف العهدة ويفتح ورديته باسمه. وإن اختلفت عن آخر عدّ يُذكر السبب.', 'The cashier counts the float and opens the shift in their own name. If it differs from the last count, the reason is recorded.')],
        [b('البيع', 'Sell'), b('كل عملية نقد تُحسب على هذه الوردية: بيع، ومرتجع، ومصروف من الصندوق.', 'Every cash movement counts against this shift: sales, returns and money taken out.')],
        [b('العدّ بالفئات', 'Count by denomination'), b('يكتب الموظف عدد كل فئة من الأوراق والعملات، ويحسب النظام المجموع والفرق.', 'The cashier enters how many of each note and coin; the system works out the total and the difference.')],
        [b('اعتماد شخص آخر', 'A second person approves'), b('لا يعتمد الموظف فرق صندوقه بنفسه. يراجعه شخص ثانٍ بصلاحية الاعتماد.', 'Nobody signs off their own difference. A second person with that permission reviews it.')]] },
      { k: 'shot', shot: 'retail-cash', h: b('الفرق يظهر في يومه', 'A difference shows up the same day'), p: b('ترى الورديات المفتوحة والمقفلة لكل فرع، والمتوقع مقابل المعدود، ومن أقفل ومن اعتمد.', 'See open and closed shifts per branch, expected against counted, who closed and who approved.') },
      { k: 'drawer', tone: 'soft', h: b('شاهد النقد من البيع إلى الخزنة', 'Watch the cash go from the sale to the safe'), p: b('اضغط وتابع ما يحدث للمتوقع في الدرج في كل خطوة.', 'Press the button and see what each step does to the expected cash.'),
        alt: b('كاونتر متجر عليه شاشة الكاشير وطابعة إيصالات ودرج نقد وخزنة', 'A shop counter with the till screen, a receipt printer, a cash drawer and a safe'), steps: [
          { t: b('فاتورة جاهزة للتحصيل', 'An invoice ready to be paid'), d: b('في الدرج 45.000 د.ك منذ فتح الوردية، والفاتورة 17.875 د.ك نقدًا.', 'The drawer has held KWD 45.000 since the shift opened. The invoice is KWD 17.875 in cash.'), go: b('حصّل الفاتورة', 'Take the payment'), drawer: 45, safe: 60 },
          { t: b('خرج الإيصال وفُتح الدرج', 'The receipt prints and the drawer opens'), d: b('زاد المتوقع في الدرج بمبلغ الفاتورة. في الدرج الآن أكثر مما يحتاج، فانقل منه 40.000 د.ك.', 'The expected cash went up by the invoice. The drawer now holds more than it needs, so move KWD 40.000 out.'), go: b('انقل إلى الخزنة', 'Move it to the safe'), drawer: 62.875, safe: 60 },
          { t: b('النقد في الخزنة، ولا عجز على الكاشير', 'The cash is in the safe, and the cashier is not short'), d: b('نقص المتوقع في الدرج بالمبلغ نفسه، فيتطابق العدّ آخر الوردية.', 'The expected cash went down by the same amount, so the count still matches at the end of the shift.'), go: b('أعد من البداية', 'Start again'), drawer: 22.875, safe: 100 }] },
      { k: 'shot', shot: 'retail-treasury', h: b('من الدرج إلى الخزنة إلى البنك', 'From the drawer to the safe to the bank'), p: b('انقل النقد بين الدرج والخزنة والمصروف النثري والبنك. ما يخرج من الدرج ينقص من المتوقع فيه، فلا يظهر عجزًا على الكاشير.', 'Move cash between the drawer, the safe, petty cash and the bank. What leaves the drawer lowers what is expected in it, so it never looks like the cashier’s shortage.'),
        points: [b('الإيداع يبقى «في الطريق إلى البنك» حتى يُسجَّل إيصاله', 'A deposit stays “on its way to the bank” until its slip is recorded'), b('نقل الكاشير ينتظر المدير، مع حد تختاره للمبالغ الصغيرة', 'A cashier’s move waits for a manager, with a limit you choose for small amounts'), b('الوردية الجديدة تبدأ بما عُدّ في الدرج آخر مرة', 'A new shift starts from the last count of the drawer')] },
      { k: 'shot', shot: 'retail-approval', h: b('المدير يوافق برمزه، والكاشير في مكانه', 'The manager approves with a PIN, and the cashier stays signed in'), p: b('خصم أكبر من المسموح أو سعر مختلف؟ يكتب المدير رمزه على جهاز الكاشير في المتجر.', 'A discount above the limit, or a different price? In a shop, the manager types a PIN on the cashier’s till.'),
        points: [b('الموافقة لهذه الفاتورة بأصنافها وإجماليها فقط', 'Good for this invoice only, with its items and total'), b('تُستخدم مرة واحدة خلال خمس دقائق', 'Used once, within five minutes'), b('تُسجَّل باسم المدير', 'Recorded under the manager’s name')] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-card', h: b('كرت المسؤول: يمسحه المدير ويوافق', 'The manager’s card: scan it to approve'), p: b('كرت بباركود لكل مدير، تطبعه من النظام. يمسحه عند الكاشير ليسمح بمرتجع أو قفل وردية، وفي المتاجر أيضًا باستبدال أو خصم أو حذف صنف.', 'A barcode card for each manager, printed from the system. Scanned at the till it allows a return or the close of a shift and, in shops, also an exchange, a discount or the removal of an item.'),
        points: [b('رقم سري مع الكرت حيث يتحرك المال، وننصح بتشغيله', 'A PIN with the card where money moves, which we recommend'), b('كل موافقة مسجّلة باسم المدير والكاشير', 'Each approval is recorded with the manager and the cashier'), b('ضاع الكرت؟ أصدر بديلًا فيتوقف القديم فورًا', 'Lost a card? Issue a new one and the old one stops at once')] },
      { k: 'shot', shot: 'retail-till', h: b('ثوانٍ أقل عند الدفع', 'Seconds saved at payment'), p: b('ضغطة للمبلغ بالضبط أو للأوراق التي تغطيه، والباقي للعميل محسوب. وفي المتاجر يقترح الكاشير ما يُشترى عادة مع آخر صنف.', 'One press for the exact amount or the notes that cover it, with the change worked out. In shops the till also suggests what usually sells with the last item.'),
        points: [b('الصالون: فاتورة مفتوحة ترجع بعد تحديث الصفحة', 'Salons: an open invoice comes back after the page reloads'), b('الصالون: الإيصال يُطبع والدرج يُفتح وحدهما', 'Salons: the receipt prints and the drawer opens by themselves')] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-onepress', h: b('ضغطة واحدة وتنتهي الفاتورة', 'One press and the invoice is done'), p: b('زران كبيران تحت المبلغ: «كاش بالظبط» و«كي نت». كل زر يدفع الفاتورة كاملة ويقفلها.', 'Two large buttons under the total: “Exact cash” and “KNET”. Each pays the whole invoice and finishes it.'),
        points: [b('تضغط «كي نت» بعد أن يقبل جهاز البنك العملية', 'Press KNET once the bank’s terminal has approved'), b('لو طلبت رقم الموافقة، يُكتب قبل إنهاء الفاتورة', 'If you require the approval number, it is typed before the invoice finishes'), b('ضغطتان متتاليتان تسجّلان فاتورة واحدة', 'Pressing twice still records one invoice')] },
      { k: 'shot', shot: 'retail-shift', h: b('إقفال وردية لا يعرف فيه الكاشير الرقم المتوقع', 'Close a shift without showing the expected figure'), p: b('يعدّ الكاشير الدرج أولًا، ويظهر الفرق بعد القفل. وأنت تختار موعد القفل والفرق الذي يُقبل دون سؤال.', 'The cashier counts first, and the difference shows after closing. You choose when shifts close and what difference passes without a question.'),
        points: [b('تنبيه مع إغلاق الفرع أو كل 6 أو 8 أو 12 ساعة، والبيع لا يتوقف', 'A notice when the branch closes or every 6, 8 or 12 hours, while selling goes on'), b('حد مسموح لكل درج في اليوم، وما فوقه ينتظر المدير', 'An allowed difference per drawer per day, and anything above it waits for the manager'), b('إعداد لكل الفروع أو لفرع وحده، ومتوقف حتى تشغّله', 'Set for all branches or for one, and off until you turn it on')] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-tillset', h: b('أنت من يقرر ما يظهر للكاشير', 'You decide what the cashier gets'), p: b('كرت المسؤول وأزرار الكاش والاقتراحات كلها متوقفة حتى يشغّلها المالك، ولكل واحدة زرها في إعدادات الكاشير.', 'The manager’s card, cash buttons and suggestions all stay off until the owner turns them on. Each has its own switch in the till settings.') },
      { k: 'text', h: b('وعندما ينقطع الإنترنت', 'And when the internet drops'), paras: [
        b('الجهاز الذي تفعّل له البيع دون إنترنت يكمل البيع نقدًا أو كي نت ويطبع الإيصال. يُحفظ كل إيصال على الجهاز ثم يُرسل عند عودة الشبكة، مرة واحدة دون تكرار.', 'A device you enable for offline selling keeps taking cash and KNET sales and printing receipts. Each receipt is kept on the device and sent once, never twice, when the connection returns.'),
        b('البيع الآجل والتحويل البنكي يحتاجان إلى الاتصال، لأنهما يعتمدان على رصيد العميل ومراجعة التحويل.', 'Credit sales and bank transfers need a connection, because they depend on the customer’s balance and on checking the transfer.')] },
      { k: 'links', h: b('ما يستفيد من كل فاتورة', 'What every invoice feeds'), to: ['products/inventory', 'products/accounting', 'products/loyalty'] }],
    faq: [
      [b('هل يرتبط النظام بجهاز كي نت؟', 'Does it connect to the KNET terminal?'), b('لا يوجد ربط مباشر حاليًا. يُدخل الكاشير المبلغ على جهاز كي نت ثم يسجّل رقم الموافقة في الفاتورة، وتساعدك شاشة التسويات على مطابقة ما وصل البنك.', 'Not directly at the moment. The cashier keys the amount into the KNET terminal and records the approval code on the invoice, and the settlements screen helps you match what reached the bank.')],
      [b('هل يمكن تعديل فاتورة بعد إصدارها؟', 'Can an invoice be edited after it is issued?'), b('لا. التصحيح يكون بمرتجع مسجّل باسم من نفّذه، فيبقى أثر واضح لكل تغيير.', 'No. Corrections are made with a recorded return under the name of whoever did it, so every change leaves a trace.')],
      [b('على أي جهاز يعمل الكاشير؟', 'What does the till run on?'), b('على متصفح أي حاسوب أو جهاز لوحي، وهناك تطبيق أندرويد للأجهزة اللوحية يطبع مباشرة على الطابعات الحرارية.', 'In the browser of any computer or tablet, and there is an Android tablet app that prints straight to thermal printers.')]],
    cta: { h: b('شاهد وردية كاملة أمامك', 'Watch a full shift from open to close'), p: b('نفتح وردية ونبيع ونُرجع ونقفل الصندوق معك في العرض.', 'In the demo we open a shift, sell, return and close the drawer with you.') },
  },
  'products/inventory': {
    name: b('KUW1 Inventory', 'KUW1 Inventory'), teaser: b('كميات وتكلفة وموردون ومشتريات', 'Quantities, cost, suppliers and purchases'), parent: 'products', product: 'inventory', shot: 'retail-stock',
    title: b('برنامج إدارة المخزون والمشتريات في الكويت | KUW1', 'Inventory Management Software Kuwait | KUW1'),
    desc: b('برنامج إدارة مخزون لكل فرع: كميات محدّثة مع كل بيع، ومتوسط تكلفة، وموردون وفواتير شراء ودفعات، وسجل لكل حركة باسم صاحبها.', 'Stock management per branch: quantities that move with every sale, average cost, suppliers, purchase bills and payments, and a named log of every movement.'),
    h1: b('اعرف ما على الرف، وكم كلّفك', 'Know what is on the shelf, and what it cost you'),
    sub: b('الكمية تنقص مع البيع وتزيد مع الاستلام، والتكلفة تُحدَّث مع كل فاتورة شراء. وكل فرق له سبب وتاريخ واسم.', 'Quantities fall with each sale and rise with each delivery, and cost updates with every purchase. Every difference has a reason, a date and a name.'),
    blocks: [
      { k: 'pairs', h: b('أسئلة يجيب عنها المخزون المضبوط', 'Questions that well-kept stock answers'), heads: [b('السؤال', 'The question'), b('أين الجواب', 'Where the answer is')], items: [
        [b('كم بقي من هذا الصنف في كل فرع؟', 'How many are left in each branch?'), b('رصيد مستقل لكل فرع، يتحرك مع البيع والمرتجع والاستلام.', 'A separate balance per branch, moved by sales, returns and deliveries.')],
        [b('كم ربحت من بيعه فعلًا؟', 'What did I really make on it?'), b('تكلفة البيع محسوبة بمتوسط التكلفة وقت البيع، لا بآخر سعر شراء.', 'Cost of sale uses the average cost at the time of the sale, not the latest purchase price.')],
        [b('كم أدين لهذا المورد؟', 'How much do I owe this supplier?'), b('فواتيره المفتوحة ودفعاتها، وعمر كل مبلغ متبقٍ.', 'Open bills and the payments against them, with the age of what remains.')],
        [b('أين ذهبت القطع الناقصة؟', 'Where did the missing pieces go?'), b('سجل حركة لكل صنف: متى، وكم، ولماذا، ومن.', 'A movement log per item: when, how many, why and who.')]] },
      { k: 'steps', tone: 'soft', h: b('من المورد إلى الرف إلى الحساب', 'From supplier to shelf to ledger'), items: [
        [b('سجّل فاتورة الشراء', 'Record the purchase'), b('المورد والأصناف والكميات والأسعار.', 'Supplier, items, quantities and prices.')],
        [b('استلم في الفرع', 'Receive at the branch'), b('تزيد الكمية ويُعاد حساب متوسط التكلفة.', 'Quantities go up and the average cost is worked out again.')],
        [b('تابع المستحق', 'Follow what you owe'), b('تظهر الفاتورة في حساب المورد حتى تُدفع كاملة أو على دفعات.', 'The bill stays on the supplier’s account until it is paid, in full or in parts.')],
        [b('راجع القيود', 'Check the entries'), b('قيمة المخزون ودَين المورد مسجّلان في الحسابات تلقائيًا.', 'Stock value and the supplier’s balance are already in the books.')]] },
      { k: 'rows', h: b('للمتاجر والمستودعات', 'For shops and warehouses'), p: b('تُفتح لأنشطة المتاجر والجملة، ولا تظهر لمن لا يحتاجها.', 'Switched on for shops and wholesalers, and hidden from anyone who does not need them.'), items: [
        { t: b('مستودعات وتحويلات', 'Warehouses and transfers'), d: b('تحويل بين الفروع والمستودعات بإرسال واستلام وفرق واضح بينهما.', 'Move stock between branches and warehouses, with sending, receiving and any gap between them.'), needs: 'retail' },
        { t: b('الجرد', 'Stocktaking'), d: b('عدّ كلي أو جزئي، ثم مراجعة الفروق قبل اعتمادها.', 'Full or partial counts, with differences reviewed before they are applied.'), needs: 'retail' },
        { t: b('أوامر الشراء', 'Purchase orders'), d: b('طلب ثم استلام جزئي أو كامل، مع توزيع تكاليف الشحن على الأصناف.', 'Order, then receive in part or in full, with freight costs spread over the items.'), needs: 'retail' },
        { t: b('الصلاحية والأرقام التسلسلية', 'Expiry dates and serial numbers'), d: b('دفعات بتاريخ انتهاء، وتتبع IMEI والضمان للأجهزة.', 'Batches with expiry dates, and IMEI and warranty tracking for devices.'), needs: 'retail' }] },
      { k: 'shot', shot: 'retail-units', h: b('الحبة والباكيت والكرتون، بسعر واحد تغيّره', 'Piece, pack and carton from one price'), p: b('اختر الوحدة فيُملأ عددها، ويُحسب سعرها من سعر الحبة. وإن كان للكرتون سعر خاص فاكتبه، ويبقى كما كتبته.', 'Choose a unit and its count is filled in, with a price worked out from the piece price. If the carton has a price of its own, type it and it stays as typed.'),
        points: [b('باركود لكل وحدة، والمخزون يُخصم بالحبة', 'A barcode for each unit, with stock counted in pieces'), b('السعر المكتوب يظهر بجانبه السعر التلقائي للمقارنة', 'A typed price shows the automatic one beside it to compare')] },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-buy', h: b('استلم بالمسح، بالحبة أو بالكرتون', 'Receive by scanning, by the piece or the carton'), p: b('في المتاجر، اكتب سعر الكرتون كما في فاتورة المورد. عدد الحبات وتكلفة الواحدة محسوبان، والمجموع هو ما كتبته بالضبط.', 'In shops, type the carton’s price as it is on the supplier’s bill. The pieces and the cost of one are worked out, and the total is exactly what you typed.'),
        points: [b('الباركود غير المسجّل يُسأل عنه قبل إضافة صنف جديد', 'An unknown barcode is asked about before a product is added'), b('مسح باركود الكرتون يُحسب كرتونًا في الطلبات والتحويلات أيضًا', 'A scanned carton counts as a carton in orders and transfers too')] },
      { k: 'shot', shot: 'retail-buyback', h: b('اشترِ الجهاز من عميلك مرة أخرى', 'Buy a device back from your customer'), p: b('في المتاجر، قطعة بعتها برقم تسلسلي تعود إلى مخزونك بسعر اليوم، وتبقى الفاتورة القديمة في سجل العميل.', 'In shops, a piece you sold by serial number comes back into stock at today’s price, and the old invoice stays in the customer’s history.'),
        points: [b('الضمان القديم والمرتجع يُقفلان على هذه القطعة', 'The old warranty and return are closed for that piece'), b('شاشة المرتجع تنبّه حتى لا يُدفع ثمنها مرتين', 'The return screen warns, so its money is not given twice')] },
      { k: 'shot', tone: 'soft', shot: 'retail-transfers', h: b('البضاعة في الطريق لها حالة', 'Goods on the move have a status'), p: b('طلب، ثم موافقة، ثم إرسال، ثم استلام. تعرف أين كل تحويل ومن ينتظر ماذا.', 'Requested, approved, sent, received. You know where each transfer is and who is waiting for what.') },
      { k: 'shot', flip: true, shot: 'retail-expiry', h: b('الصلاحية أمامك قبل أن تصبح خسارة', 'See expiry before it becomes a loss'), p: b('كل تشغيلة بتاريخها وكميتها وموردها، وما اقترب انتهاؤه في أعلى القائمة.', 'Every batch with its date, quantity and supplier, the soonest to expire at the top.') },
      { k: 'shot', shot: 'retail-purchasing', h: b('أوامر الشراء من الطلب إلى الاستلام', 'Purchase orders, from request to delivery'), p: b('ما ينتظر اعتمادك، وما اعتُمد، وما وصل جزء منه، وما لم تصل فاتورته بعد.', 'What is waiting for your approval, what is approved, what arrived in part and which invoice is still missing.') },
      { k: 'shot', tone: 'soft', flip: true, shot: 'retail-suppliers', h: b('كشف حساب لكل مورد، وبراءة ذمة', 'A statement for every supplier, and a clearance'), p: b('ما استلمته منه، وما دفعته، وما رجّعته، والرصيد بعد كل حركة. اطبع الكشف، وبعد السداد الكامل اطبع براءة الذمة ليوقّعها الطرفان.', 'What came from them, what you paid, what went back, and the balance after each move. Print the statement and, once all is settled, a clearance for both sides to sign.'),
        points: [b('مصادقة على الرصيد ما دام هناك مبلغ باقٍ', 'A balance confirmation while something is still owed'), b('بضاعة لم تُسجَّل فاتورتها تظهر وحدها', 'Goods without a recorded invoice are shown apart'), b('لكل مورد رقم، ومنه يبدأ كود أصنافه الجديدة', 'Each supplier has a number, and the codes of their new items start with it')] },
      { k: 'shot', shot: 'retail-history', h: b('قصة كل صنف في صفحة واحدة', 'Every item’s story on one page'), p: b('بيع ومرتجع وشراء وتسوية وجرد وتحويل، ومع كل حركة مستندها ومن سجّلها والرصيد بعدها.', 'Sales, returns, purchases, adjustments, stocktakes and transfers, each with its document, who recorded it and the balance after it.') },
      { k: 'links', tone: 'soft', h: b('يعمل مع', 'Works with'), to: ['products/pos', 'products/accounting', 'products/stock'] }],
    faq: [
      [b('كيف تُحسب تكلفة المخزون؟', 'How is stock cost calculated?'), b('بمتوسط التكلفة المرجّح لكل فرع، ويُعاد حسابه مع كل استلام.', 'By weighted average cost per branch, worked out again at each delivery.')],
      [b('هل أستطيع تصحيح كمية خاطئة؟', 'Can I correct a wrong quantity?'), b('نعم، بتسوية لها سبب مكتوب، وتبقى ظاهرة في سجل الحركة وفي الحسابات.', 'Yes, with an adjustment that needs a written reason and stays visible in the movement log and the books.')],
      [b('هل يمكن قراءة الباركود؟', 'Can it read barcodes?'), b('نعم للمتاجر: باركود لكل وحدة ومقاس ولون، بأي ماسح يعمل كلوحة مفاتيح. الصالونات تستخدم رمز الصنف (SKU).', 'Yes, for shops: a barcode for each unit, size and colour, with any scanner that types like a keyboard. Salons use item codes (SKU).')]],
    cta: { h: b('أحضر قائمة أصنافك إلى العرض', 'Bring your item list to the demo'), p: b('نريك كيف تدخل أصنافك ومورّدوك، وما الذي يظهر بعد أول فاتورة شراء.', 'We show you how your items and suppliers go in, and what you see after the first purchase.') },
  },
  'products/accounting': {
    name: b('KUW1 Accounting', 'KUW1 Accounting'), teaser: b('قيود تلقائية وقوائم مالية ومصروفات', 'Automatic entries, statements and expenses'), parent: 'products', product: 'accounting', shot: 'retail-trial',
    title: b('برنامج محاسبة ومخزون ونقاط بيع في الكويت | KUW1', 'Accounting and POS Software in Kuwait | KUW1'),
    desc: b('محاسبة بالقيد المزدوج مرتبطة بالكاشير: قيود تلقائية لكل فاتورة ومرتجع وشراء، وميزان مراجعة وقائمة دخل ومركز مالي، ومتابعة للموردين.', 'Double-entry accounting tied to the till: automatic entries for every sale, return and purchase, trial balance, income statement, balance sheet and payables.'),
    h1: b('الحسابات تُكتب وأنت تبيع', 'The books write themselves while you sell'),
    sub: b('كل فاتورة ومرتجع ومصروف وشراء يتحول إلى قيد متوازن في لحظته. فيبدأ المحاسب من المراجعة، لا من الإدخال.', 'Every sale, return, expense and purchase becomes a balanced entry as it happens. Your accountant starts with reviewing, not typing.'),
    blocks: [
      { k: 'table', h: b('فاتورة واحدة كما يراها المحاسب', 'One invoice, as the accountant sees it'), p: b('عميل دفع 16.000 د.ك بالكي نت: خدمة بـ 12.000 ومنتج بـ 4.000 تكلفته 1.800.', 'A customer pays 16.000 KWD by KNET: a service at 12.000 and a product at 4.000 that cost 1.800.'),
        head: [b('الحساب', 'Account'), b('مدين', 'Debit'), b('دائن', 'Credit')], rows: [
          [b('كي نت تحت التسوية', 'KNET awaiting settlement'), b('16.000', '16.000'), b('', '')],
          [b('إيراد الخدمات', 'Service revenue'), b('', ''), b('12.000', '12.000')],
          [b('إيراد المنتجات', 'Product revenue'), b('', ''), b('4.000', '4.000')],
          [b('تكلفة المنتجات المباعة', 'Cost of products sold'), b('1.800', '1.800'), b('', '')],
          [b('المخزون', 'Inventory'), b('', ''), b('1.800', '1.800')]],
        note: b('مثال للتوضيح، بالدينار الكويتي. لم يكتب أحد هذه السطور يدويًا.', 'An illustration in Kuwaiti dinars. Nobody typed these lines.') },
      { k: 'rows', tone: 'soft', h: b('ما الذي يجده المحاسب', 'What your accountant finds'), items: [
        { t: b('القوائم المالية', 'Financial statements'), d: b('ميزان المراجعة وقائمة الدخل والمركز المالي لأي فترة، وقائمة الدخل لكل فرع أيضًا.', 'Trial balance, income statement and balance sheet for any period, with the income statement per branch too.') },
        { t: b('المصروفات والأصول', 'Expenses and assets'), d: b('مصروفات بتصنيفها، وأصول ثابتة بإهلاكها الشهري.', 'Expenses by category, and fixed assets with monthly depreciation.') },
        { t: b('حركة النقد', 'Cash on the move'), d: b('نقل النقد بين الدرج والخزنة والبنك قيد متوازن، لا بيع ولا مصروف. والإيداع يبقى في الطريق حتى إيصال البنك.', 'Cash moved between the drawer, the safe and the bank is a balanced entry, neither a sale nor an expense. A deposit stays in transit until the bank slip.') },
        { t: b('تسوية الكي نت', 'KNET settlement'), d: b('طابق ما باعه الكاشير مع ما وصل حسابك في البنك، وسجّل رسوم الخدمة.', 'Match what the till sold with what reached your bank account, and record the fees.') },
        { t: b('المستحق لك وعليك', 'Owed to you and by you'), d: b('أرصدة العملاء الآجلة، وأعمار ديون الموردين.', 'Customer credit balances, and how old each supplier debt is.') },
        { t: b('إقفال الفترات', 'Closing periods'), d: b('بعد إقفال الشهر لا يدخل عليه قيد جديد، وللسنة إقفالها.', 'Once a month is closed nothing new can be posted to it, and the year has its own close.') }] },
      { k: 'shot', tone: 'soft', shot: 'retail-statements', h: b('قائمة الدخل من القيود نفسها', 'An income statement from the entries themselves'), p: b('الإيراد والتكلفة ومجمل الربح وصافيه لأي فترة، ومعها الميزانية. الأرقام تحتاج مراجعة محاسبك قبل الاعتماد عليها.', 'Revenue, cost, gross and net profit for any period, with the balance sheet beside it. Your accountant should review the figures before you rely on them.') },
      { k: 'text', h: b('حدود نذكرها بوضوح', 'Limits we state plainly'), paras: [
        b('يُعدّ النظام مسودة بيانات مالية بصيغة XBRL لوزارة التجارة والصناعة، لكنها مسودة يجب أن يراجعها مدقق حساباتك قبل التقديم.', 'The system prepares a draft XBRL financial filing for the Ministry of Commerce and Industry, but it is a draft: your auditor must review it before you submit.'),
        b('برنامجنا لا يحل محل المحاسب. هو يوفر عليه الإدخال ويترك له الحكم.', 'The software does not replace your accountant. It removes the typing and leaves the judgement to them.')] },
      { k: 'links', tone: 'soft', h: b('من أين تأتي القيود', 'Where the entries come from'), to: ['products/pos', 'products/inventory', 'products/analytics'] }],
    faq: [
      [b('هل يحتاج الموظف إلى معرفة بالمحاسبة؟', 'Do staff need to know accounting?'), b('لا. الكاشير يبيع والمشتري يسجل فاتورته، والقيود تُنشأ خلفهما.', 'No. The cashier sells, the buyer records a purchase, and the entries are created behind them.')],
      [b('هل أستطيع إعطاء المحاسب صلاحية محددة؟', 'Can I give my accountant limited access?'), b('نعم. للمحاسب دور يرى الحسابات والتقارير دون شاشة البيع، ويمكنك تعديل صلاحياته.', 'Yes. There is an accountant role that sees the books and reports without the till, and you can adjust its permissions.')],
      [b('هل يدعم ضريبة القيمة المضافة؟', 'Does it handle VAT?'), b('لا توجد ضريبة قيمة مضافة مطبقة في الكويت حاليًا. إعدادات ضريبة المبيعات موجودة للمتاجر، ومغلقة حتى تحتاج إليها.', 'Kuwait does not currently apply VAT. Sales tax settings exist for shops and stay off until you need them.')]],
    cta: { h: b('ادعُ محاسبك إلى العرض', 'Invite your accountant to the demo'), p: b('نعرض القيود والقوائم على بيانات تجريبية ونجيب عن أسئلته مباشرة.', 'We go through the entries and statements on sample data and answer their questions directly.') },
  },
  'products/loyalty': {
    name: b('KUW1 Loyalty', 'KUW1 Loyalty'), teaser: b('ملفات عملاء ونقاط وباقات وكوبونات', 'Customer files, points, packages and coupons'), parent: 'products', product: 'loyalty', shot: 'retail-loyalty',
    title: b('برنامج ولاء ونقاط للعملاء في الكويت | KUW1 Loyalty', 'Customer Loyalty Software Kuwait | KUW1 Loyalty'),
    desc: b('برنامج ولاء مرتبط بالكاشير: نقاط تُكسب وتُستبدل عند الدفع، ومستويات، وباقات مدفوعة مقدمًا، وكوبونات، ورسائل لمن وافق على استقبالها.', 'Loyalty built into the till: points earned and redeemed at payment, tiers, prepaid packages, coupons, and messages only to customers who agreed.'),
    h1: b('اجعل الزيارة الثانية أسهل من الأولى', 'Make the second visit easier than the first'),
    sub: b('يعرف الكاشير العميل برقم هاتفه، ويرى رصيده وباقاته، ويستبدل نقاطه في الفاتورة نفسها. لا بطاقات ورقية ولا ملف منفصل.', 'The cashier finds the customer by phone number, sees their balance and packages, and redeems points on the same invoice. No paper cards, no separate list.'),
    blocks: [
      { k: 'grid', h: b('أربع طرق لعودة العميل', 'Four ways to bring a customer back'), items: [
        { t: b('النقاط', 'Points'), d: b('تحدد كم نقطة لكل دينار، وقيمة النقطة، وأقل رصيد للاستبدال، ومدة الصلاحية، وهدية أول زيارة وعيد الميلاد.', 'You decide points per dinar, what a point is worth, the minimum to redeem and when points expire. New customers and birthdays can earn a gift.') },
        { t: b('المستويات', 'Tiers'), d: b('يرتقي العميل كلما زاد تعامله، ويكسب نقاطًا أسرع.', 'Customers move up as they spend and earn points faster.') },
        { t: b('الباقات المدفوعة مقدمًا', 'Prepaid packages'), d: b('عدد من الجلسات بسعر واحد، تُخصم جلسة عند كل زيارة.', 'Several sessions at one price, with one taken off at each visit.') },
        { t: b('الكوبونات', 'Coupons'), d: b('كود بنسبة أو مبلغ، بحد أدنى وتاريخ انتهاء وعدد مرات استخدام.', 'A code for a percentage or amount, with a minimum spend, an end date and a usage limit.') }] },
      { k: 'steps', tone: 'soft', h: b('كيف تُستبدل النقاط', 'How points are redeemed'), items: [
        [b('رقم الهاتف', 'Phone number'), b('يبحث الكاشير عن العميل فيظهر رصيده وما يساويه بالدينار.', 'The cashier looks the customer up and sees the balance and what it is worth in dinars.')],
        [b('خصم في الفاتورة', 'A discount on the invoice'), b('تُستبدل النقاط قبل الدفع، ويُسجَّل الاستبدال باسم الموظف.', 'Points come off before payment, and the redemption is recorded under the staff member’s name.')],
        [b('نقاط جديدة', 'New points'), b('يكسب العميل نقاطًا على ما دفعه، وتُعكس إن أُرجعت الفاتورة.', 'The customer earns points on what they paid, and they are reversed if the invoice is returned.')]] },
      { k: 'shot', shot: 'retail-rewards', h: b('كارت أختام على هاتف العميل', 'A stamp card on the customer’s phone'), p: b('ختم مع كل زيارة، ومكافأة عند اكتمال الكارت. تنشره أنت، ويشترك العميل من رابط أو رمز QR، ثم يرى أختامه من هاتفه دون تطبيق.', 'A stamp for each visit and a reward when the card is full. You publish it, customers join from a link or QR code, and they see their stamps on the phone with no app.'),
        points: [b('الموظف يضيف الختم من شاشة المشتركين', 'Staff add the stamp from the members screen'), b('الاشتراك من الهاتف يحتاج رمزًا على واتساب من رقم نشاطك', 'Joining by phone needs a WhatsApp code from your business number'), b('يستطيع الموظف إضافة العميل بنفسه', 'Staff can also add the customer themselves')] },
      { k: 'shot', tone: 'soft', shot: 'retail-promotions', h: b('عروض تعمل وحدها في الكاشير', 'Offers the till applies by itself'), p: b('اشترِ اثنين والثالث مجانًا، أو خصم على قسم، أو خصم عند مبلغ معيّن. وأمام كل عرض عدد مرات استخدامه وما كلّفك.', 'Buy two and get the third free, a discount on a category, or money off above an amount. Each offer shows how often it was used and what it cost you.') },
      { k: 'shot', flip: true, shot: 'retail-gifts', h: b('كروت الهدايا برصيد واضح', 'Gift cards with a clear balance'), p: b('كل كرت بقيمته ورصيده وحالته، ومجموع ما لم يُصرف بعد.', 'Each card with its value, balance and status, and the total not spent yet.') },
      { k: 'rows', h: b('التواصل مع العملاء باحترام', 'Contacting customers with respect'), items: [
        { t: b('موافقة أولًا', 'Consent first'), d: b('الرسائل التسويقية لمن وافق عليها فقط، والموافقة محفوظة في ملف العميل.', 'Marketing messages go only to customers who agreed, and the consent is kept in their file.') },
        { t: b('رسائل في وقتها', 'Messages at the right time'), d: b('تذكير بالموعد، وإيصال، ورسالة لمن طال غيابه، من رقم واتساب نشاطك.', 'An appointment reminder, a receipt, a note after a long absence, sent from your business WhatsApp number.') },
        { t: b('رقم مخصص', 'A dedicated number'), d: b('ربط واتساب غير رسمي وقد توقف ميتا الرقم، لذلك ننصح برقم مخصص للنشاط.', 'The WhatsApp link is unofficial and Meta may ban a number, so we recommend one kept for the business.') },
        { t: b('كروت الهدايا ورصيد المتجر', 'Gift cards and store credit'), d: b('بيع كرت هدية واستخدامه على دفعات، ورصيد بدل الاسترداد النقدي.', 'Sell a gift card and spend it in parts, or give store credit instead of a cash refund.'), needs: 'retail' }] },
      { k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['products/pos', 'products/analytics', 'solutions/salons'] }],
    faq: [
      [b('هل يحتاج العميل إلى تطبيق؟', 'Do customers need an app?'), b('لا. يكفي رقم الهاتف. وللصالونات رابط يحجز منه العميل ويرى رصيده.', 'No. A phone number is enough. Salons also get a link where customers book and see their balance.')],
      [b('هل تظهر النقاط في الحسابات؟', 'Do points show in the accounts?'), b('خصم النقاط يُسجَّل كخصم على الفاتورة، فتظهر المبيعات بصافيها الصحيح.', 'Redeemed points are recorded as a discount on the invoice, so sales show their correct net.')],
      [b('هل أستطيع إيقاف البرنامج لاحقًا؟', 'Can I stop the programme later?'), b('نعم، من إعدادات البرنامج، وتبقى حركات النقاط السابقة محفوظة.', 'Yes, from the programme’s settings, and past point movements are kept.')]],
    cta: { h: b('صمّم برنامجك معنا', 'Design your programme with us'), p: b('أخبرنا بمتوسط فاتورتك وكم مرة يعود العميل، ونجرّب القواعد أمامك.', 'Tell us your average invoice and how often customers return, and we try the rules out with you.') },
  },
  'products/analytics': {
    name: b('KUW1 Analytics', 'KUW1 Analytics'), teaser: b('مبيعات وأفرع وموظفون وأوقات ذروة', 'Sales, branches, staff and peak hours'), parent: 'products', product: 'analytics', shot: 'retail-reports',
    title: b('نظام إدارة المبيعات والتقارير في الكويت | KUW1', 'Sales Analytics and Reports Kuwait | KUW1 Analytics'),
    desc: b('تقارير مبيعات من الفواتير نفسها: مقارنة الفروع والموظفين لأي فترة، وأوقات الذروة، والأكثر مبيعًا، وطرق الدفع، مع تصدير إلى إكسل.', 'Sales reports straight from your invoices: compare branches, staff and periods, find peak hours and best sellers, split by payment method, and export to CSV.'),
    h1: b('قرارك التالي موجود في فواتير هذا الأسبوع', 'Your next decision is in this week’s invoices'),
    sub: b('لا تنتظر ملفًا آخر الشهر. افتح أي فترة وشاهد ما الذي صنع الرقم: الصنف أو الموظف أو الساعة.', 'Stop waiting for a month-end file. Open any period and see what made the number: the item, the person or the hour.'),
    blocks: [
      { k: 'pairs', h: b('من السؤال إلى التقرير', 'From the question to the report'), heads: [b('تسأل', 'You ask'), b('تفتح', 'You open')], items: [
        [b('أي فرع تراجع هذا الشهر؟', 'Which branch slowed down this month?'), b('مقارنة الفروع جنبًا إلى جنب، لليوم وللشهر.', 'Branches side by side, for today and for the month.')],
        [b('متى أحتاج إلى موظف إضافي؟', 'When do I need an extra person?'), b('أوقات الذروة: عدد الفواتير في كل ساعة.', 'Peak hours: how many invoices each hour brings.')],
        [b('ما الذي يشتريه الناس فعلًا؟', 'What do people really buy?'), b('الأكثر مبيعًا من الخدمات والمنتجات، بالعدد وبالقيمة.', 'Best-selling services and products, by count and by value.')],
        [b('كم وصلني نقدًا وكم كي نت؟', 'How much came in cash, how much by KNET?'), b('المبيعات حسب طريقة الدفع.', 'Sales by payment method.')],
        [b('من صنع هذه المبيعات؟', 'Who made those sales?'), b('مبيعات كل موظف، ومعها عمولته.', 'Sales per staff member, with their commission.')]] },
      { k: 'shot', tone: 'soft', shot: 'retail-company', h: b('الشركة كلها في شاشة', 'The whole company on one screen'), p: b('مبيعات اليوم والشهر لكل الفروع معًا، ثم تفاصيل كل فرع. الأرقام من الفواتير نفسها، فلا يوجد إدخال ثانٍ يختلف عنها.', 'Today’s and this month’s sales for every branch together, then each one in detail. The figures come from the invoices themselves, so there is no second entry to disagree with them.') },
      { k: 'shot', flip: true, shot: 'retail-insights', h: b('تنبيهات بما يستحق انتباهك', 'Alerts on what deserves your attention'), p: b('بضاعة قد تنتهي قبل بيعها، وأخرى راكدة، وأصناف تُشترى معًا. محسوبة من سجلاتك أنت، ولا تُرسل إلى أي جهة.', 'Goods that may expire unsold, slow movers, and items bought together. Worked out from your own records and sent nowhere.') },
      { k: 'rows', h: b('أرقام يمكن الوثوق بها', 'Figures you can rely on'), items: [
        { t: b('المرتجع محسوب', 'Returns are counted'), d: b('الصافي بعد المرتجعات والخصومات، لا إجمالي مضلل.', 'Net of returns and discounts, not a flattering gross.') },
        { t: b('كل شخص يرى ما يخصه', 'Everyone sees their share'), d: b('مدير الفرع يرى فرعه، والمالك يرى الجميع.', 'A branch manager sees their branch; the owner sees them all.') },
        { t: b('تصدير', 'Export'), d: b('ملف CSV يفتح في إكسل عندما تريد التحليل بطريقتك.', 'A CSV file that opens in Excel when you want to work on it your own way.') },
        { t: b('تحليلات المتاجر', 'Retail analysis'), d: b('ربحية الصنف، والراكد، واقتراح إعادة الطلب.', 'Item profitability, slow movers and reorder suggestions.'), needs: 'retail' }] },
      { k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['products/business', 'products/accounting', 'solutions/multi-branch'] }],
    faq: [
      [b('كل كم تتحدث الأرقام؟', 'How often do the figures update?'), b('تُحسب من الفواتير المسجّلة وقت فتح التقرير. مبيعات الجهاز الذي يعمل دون إنترنت تظهر بعد إرسالها.', 'They are worked out from the recorded invoices when you open the report. Sales from a device that is offline appear once they are sent.')],
      [b('هل أستطيع اختيار أي فترة؟', 'Can I pick any dates?'), b('نعم، من تاريخ إلى تاريخ حتى سنة كاملة، وهناك اختصارات لليوم والأسبوع والشهر الماضي.', 'Yes, any two dates up to a year apart, with shortcuts for today, the last 7 days and last month.')],
      [b('هل يوجد تنبؤ بالمبيعات؟', 'Does it forecast sales?'), b('لا. التقارير تعرض ما حدث، ولا نقدّم توقعات.', 'No. The reports show what happened; we do not offer forecasts.')]],
    cta: { h: b('أحضر سؤالًا واحدًا عن عملك', 'Bring one question about your business'), p: b('نفتح التقرير الذي يجيب عنه في العرض.', 'In the demo we open the report that answers it.') },
  },
  'products/business': {
    name: b('KUW1 Business', 'KUW1 Business'), teaser: b('متابعة المالك من الجوال', 'The owner’s view, from a phone'), parent: 'products', product: 'business', shot: 'mobile-company',
    title: b('متابعة فروعك ومبيعاتك من الجوال | KUW1 Business', 'Run Your Business from Your Phone | KUW1 Business'),
    desc: b('للمالك والمدير: مبيعات اليوم لكل فرع، والاعتمادات المعلقة، والتقارير من متصفح الجوال، بصلاحيات تحددها وحماية بخطوتين.', 'For owners and managers: today’s sales by branch, pending approvals and reports in a phone browser, with permissions you set and two-step sign-in.'),
    h1: b('خارج المحل، وعلى اطلاع', 'Away from the shop, still in the picture'),
    sub: b('افتح KUW1 من متصفح جوالك وشاهد مبيعات اليوم لكل فرع، وما الذي ينتظر موافقتك، دون أن تتصل بأحد.', 'Open KUW1 in your phone’s browser to see today’s sales by branch and what is waiting for your approval, without calling anyone.'),
    blocks: [
      { k: 'steps', h: b('خمس دقائق مع القهوة', 'Five minutes with your coffee'), items: [
        [b('نظرة عامة', 'Overview'), b('مبيعات اليوم والشهر، وترتيب الفروع.', 'Today’s and this month’s sales, and how branches rank.')],
        [b('الصناديق', 'The drawers'), b('أي وردية ما زالت مفتوحة، وأي فرق ينتظر اعتمادك.', 'Which shifts are still open, and which differences are waiting for your approval.')],
        [b('الفرع المتأخر', 'The branch that is behind'), b('افتح تقريره لآخر 7 أيام وشاهد أين تراجع.', 'Open its report for the last 7 days and see where it slipped.')]] },
      { k: 'shot', tone: 'soft', shot: 'mobile-reports', flip: true, h: b('الشاشات نفسها، على مقاس الجوال', 'The same screens, sized for a phone'), p: b('لا نسخة مختصرة ولا أرقام مختلفة. ما تراه على الحاسوب تراه على الجوال.', 'Not a cut-down version and not different figures. What you see on the computer is what you see on the phone.') },
      { k: 'rows', h: b('من يرى ماذا', 'Who sees what'), items: [
        { t: b('أدوار جاهزة', 'Ready-made roles'), d: b('مالك ومدير فرع وكاشير ومحاسب وغيرها، ولكل دور صلاحيات يمكن تعديلها.', 'Owner, branch manager, cashier, accountant and more, each with permissions you can change.') },
        { t: b('دخول بخطوتين', 'Two-step sign-in'), d: b('رمز من تطبيق المصادقة أو عبر واتساب عند الدخول من جهاز جديد.', 'A code from an authenticator app or WhatsApp when signing in on a new device.') },
        { t: b('تطبيق للجوال وتنبيهات', 'A phone app and alerts'), d: b('تطبيق إدارة مستقل نعمل عليه. المتاح اليوم هو نسخة المتصفح.', 'A separate management app is in progress. What is available today is the browser version.'), needs: 'apps' }] },
      { k: 'links', tone: 'soft', h: b('اقرأ أيضًا', 'Read next'), to: ['products/analytics', 'solutions/multi-branch', 'security'] }],
    faq: [
      [b('هل يوجد تطبيق في متجر التطبيقات؟', 'Is there an app in the app stores?'), b('ليس بعد. تعمل المتابعة من متصفح الجوال، ويمكنك إضافة الصفحة إلى الشاشة الرئيسية.', 'Not yet. The owner’s view works in the phone’s browser, and you can add it to your home screen.')],
      [b('هل تصلني تنبيهات فورية؟', 'Do I get push notifications?'), b('لا توجد تنبيهات فورية على الجوال حاليًا. تظهر الأمور المعلقة عند فتح النظام.', 'There are no phone push notifications at the moment. Pending items show when you open the system.')],
      [b('هل يرى المدير كل الفروع؟', 'Does a manager see every branch?'), b('يرى الفروع التي تختارها له فقط.', 'Only the branches you choose for them.')]],
    cta: { h: b('جرّب نسخة المالك على جوالك', 'Try the owner’s view on your phone'), p: b('نرسل لك حسابًا تجريبيًا بعد العرض وتتصفحه بنفسك.', 'After the demo we set you up with a trial account to look around yourself.') },
  },
  'products/stock': {
    name: b('KUW1 Stock', 'KUW1 Stock'), teaser: b('جرد واستلام وتحويل بجهاز محمول', 'Counts, deliveries and transfers on a handheld'), parent: 'products', product: 'stock', shot: 'retail-stock', soon: 'stock',
    soonText: b('التطبيق قيد التطوير ولم يُجرَّب بعد على أجهزة حقيقية لدى عملاء. سجّل اهتمامك ونتواصل معك عند توفره.', 'The app is still in development and has not been used on real devices at a customer’s site. Register your interest and we will contact you when it is ready.'),
    title: b('تطبيق جرد المخزون بالباركود | KUW1 Stock', 'Barcode Stocktaking App | KUW1 Stock'),
    desc: b('تطبيق قادم لموظفي المستودع: مسح الباركود والجرد واستلام المشتريات والتحويل بين الفروع من جهاز محمول. سجّل اهتمامك الآن.', 'An upcoming app for warehouse staff: scan barcodes, count stock, receive purchases and move goods between branches on a handheld. Register your interest.'),
    h1: b('المستودع في يد الموظف', 'The warehouse in your team’s hands'),
    sub: b('بدل الورقة ثم الإكسل ثم النظام، يمسح الموظف الباركود أمام الرف وتصل الكمية مباشرة.', 'Instead of paper, then a spreadsheet, then the system, staff scan at the shelf and the quantity goes straight in.'),
    blocks: [
      { k: 'steps', h: b('كيف سيعمل الجرد', 'How a count will work'), items: [
        [b('افتح جلسة جرد', 'Open a count'), b('لمستودع كامل أو لقسم واحد.', 'For a whole warehouse or one section.')],
        [b('امسح وعُدّ', 'Scan and count'), b('أكثر من موظف في الجلسة نفسها.', 'Several people can work on the same count.')],
        [b('راجع الفروق', 'Review differences'), b('المتوقع مقابل المعدود، وقيمة الفرق.', 'Expected against counted, and what the gap is worth.')],
        [b('اعتمد', 'Approve'), b('تُسجَّل التسوية في المخزون والحسابات.', 'The adjustment is posted to stock and accounts.')]] },
      { k: 'grid', tone: 'soft', h: b('مهام المستودع الأخرى', 'The other warehouse jobs'), items: [
        { t: b('الاستلام', 'Receiving'), d: b('مطابقة ما وصل مع أمر الشراء، وتسجيل الناقص والزائد.', 'Match what arrived with the purchase order, and record short or extra items.') },
        { t: b('التحويل', 'Transfers'), d: b('إرسال من مستودع واستلام في فرع، ولكل طرف توقيعه.', 'Send from a warehouse, receive at a branch, each side confirming its part.') },
        { t: b('الاستعلام', 'Lookup'), d: b('مسح صنف لمعرفة سعره ورصيده في كل موقع.', 'Scan an item to see its price and balance in every location.') }] },
      { k: 'links', h: b('المتاح منه اليوم', 'What you can use today'), to: ['products/inventory', 'products/pos'] }],
    faq: [
      [b('متى سيتوفر؟', 'When will it be available?'), b('لا نعلن تاريخًا قبل الانتهاء من التجربة على الأجهزة. نتواصل مع من سجّل اهتمامه أولًا.', 'We will not announce a date until device testing is done. People who registered hear from us first.')],
      [b('على أي أجهزة سيعمل؟', 'Which devices will it run on?'), b('نستهدف أجهزة أندرويد المحمولة ذات القارئ المدمج، وننشر قائمة الأجهزة المجرّبة بعد اختبارها.', 'We are aiming at Android handhelds with a built-in scanner, and will publish the list of tested devices after testing.')]],
    cta: { h: b('سجّل اهتمامك بـ KUW1 Stock', 'Register your interest in KUW1 Stock'), p: b('أخبرنا بعدد المواقع والأصناف لديك، ونخبرك عند بدء التجربة.', 'Tell us how many locations and items you have, and we will let you know when trials begin.') },
  },
}
