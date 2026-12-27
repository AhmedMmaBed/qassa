import { b, type L } from '../config'

export type Pose = 'till' | 'stock' | 'reports' | 'loyalty' | 'support' | 'success' | 'warning' | 'retail' | 'grocery' | 'kids' | 'barber' | 'salon' | 'restaurant' | 'face'
export type Chapter = { key: 'pos' | 'stock' | 'reports' | 'loyalty'; pose: Pose; icon: string; to: string; tab: L; h: [L, L]; p: L; more: L; accent: string; glow: string }

/** The scroll tour at the top of the home page. The first chapter's headline and text can be replaced in Platform > Settings. */
export const TOUR: Chapter[] = [
  { key: 'pos', pose: 'till', icon: 'receipt', to: 'products/pos', accent: '#6BA6FF', glow: '#1474ED', tab: b('نقاط البيع', 'Point of sale'), h: [b('أعمالك.', 'Your business.'), b('بلا حدود.', 'Without limits.')],
    p: b('من أول عملية بيع إلى آخر تقرير: كاشير ومخزون وحسابات وعملاء في منصة واحدة، مصممة لأصحاب الأعمال في الكويت.', 'From the first sale to the final report: till, stock, accounts and customers on one platform, designed for businesses in Kuwait.'), more: b('اكتشف نقاط البيع', 'Explore point of sale') },
  { key: 'stock', pose: 'stock', icon: 'box', to: 'products/inventory', accent: '#68E0B6', glow: '#12A782', tab: b('المخزون', 'Inventory'), h: [b('كل صنف.', 'Every item.'), b('في مكانه.', 'In its place.')],
    p: b('امسح الباركود عند الاستلام والبيع والجرد، واعرف رصيد كل فرع ومخزن في لحظته.', 'Scan the barcode when goods arrive, sell or get counted, and know what each branch and warehouse holds right now.'), more: b('اكتشف المخزون', 'Explore inventory') },
  { key: 'reports', pose: 'reports', icon: 'chart', to: 'products/analytics', accent: '#C6B4FF', glow: '#8161F0', tab: b('التقارير', 'Analytics'), h: [b('من الأرقام.', 'From numbers.'), b('إلى قرارات أوضح.', 'To clearer decisions.')],
    p: b('الأكثر مبيعًا، وساعات الذروة، وأداء كل فرع وموظف، من فواتيرك نفسها ولأي فترة تختارها.', 'Best sellers, peak hours, and how each branch and person is doing, from your own invoices and for any dates you pick.'), more: b('اكتشف التقارير', 'Explore analytics') },
  { key: 'loyalty', pose: 'loyalty', icon: 'gift', to: 'products/loyalty', accent: '#FFD77D', glow: '#C98A1E', tab: b('الولاء', 'Loyalty'), h: [b('علاقة أقوى.', 'Stronger ties.'), b('مع كل عميل.', 'With every customer.')],
    p: b('نقاط وبطاقات أختام وعروض، يكسبها العميل برقم هاتفه ويستخدمها على الفاتورة نفسها.', 'Points, stamp cards and offers that customers earn with a phone number and use on the same invoice.'), more: b('اكتشف الولاء', 'Explore loyalty') },
]
/** What the small cards beside the falcon say. An illustration, labelled as one on the page. */
export const CARDS = {
  receipt: { title: b('فاتورة', 'Receipt'), lines: [[b('قميص قطن', 'Cotton shirt'), '6.500'], [b('كوب سفر', 'Travel mug'), '3.500']] as [L, string][], total: b('المجموع', 'Total'), sum: '10.000', paid: b('مدفوعة بالكي نت', 'Paid by KNET') },
  scan: { title: b('قهوة مطحونة 250 غ', 'Ground coffee 250 g'), rows: [[b('الرف', 'Shelf'), '24'], [b('المخزن', 'Warehouse'), '96']] as [L, string][], ok: b('تم التعرف على الصنف', 'Item found') },
  chart: { title: b('مبيعات الأسبوع', 'This week’s sales'), bars: [46, 40, 52, 58, 72, 100, 84], best: b('الأعلى: الخميس', 'Best day: Thursday') },
  stamps: { title: b('بطاقة القهوة', 'Coffee card'), have: 7, of: 10, left: b('باقي 3 أختام على المكافأة', '3 stamps to go for the reward') },
  note: b('مشاهد توضيحية بأرقام للمثال', 'Illustrations with example figures'),
  nav: b('فصول الجولة', 'Tour chapters'), skip: b('تخطي الجولة', 'Skip the tour'), hint: b('مرّر لاستكشاف المنصة', 'Scroll to explore'), label: b('جولة في منصة KUW1', 'A tour of KUW1'),
}

/** The falcon dresses for each trade. `to` must be a page. */
export const TRADES: { to: string; pose: Pose; tab: L; c: string; tint: string; h: L; p: L; points: L[] }[] = [
  { to: 'solutions/retail', pose: 'retail', c: '#6C45B5', tint: '#EDE4FF', tab: b('محلات التجزئة', 'Retail shops'), h: b('تجارة أسهل. تجربة تسوق أفضل.', 'Simpler selling. Better shopping.'), p: b('ملابس وعطور وإلكترونيات وهدايا.', 'Fashion, perfume, electronics and gifts.'),
    points: [b('مقاسات وألوان، ولكل قطعة باركود', 'Sizes and colours, a barcode for each piece'), b('استبدال ومرتجع في خطوة واحدة', 'Exchanges and returns in one step'), b('أرقام تسلسلية وضمان للأجهزة', 'Serial numbers and warranty for devices')] },
  { to: 'solutions/supermarkets', pose: 'grocery', c: '#08704F', tint: '#D9F5E7', tab: b('البقالة والسوبرماركت', 'Groceries'), h: b('كل صنف محسوب. كل بيع أوضح.', 'Every item counted. Every sale clear.'), p: b('بقالات وأسواق وجمعيات.', 'Mini markets, supermarkets and co-ops.'),
    points: [b('حبة وعلبة وكرتون، وبيع بالوزن', 'Piece, pack and carton, and sales by weight'), b('تواريخ صلاحية، والمنتهي لا يُباع', 'Expiry dates, and expired goods never sell'), b('حد إعادة طلب وأوامر شراء للموردين', 'Reorder levels and purchase orders')] },
  { to: 'barber-pos', pose: 'barber', c: '#6E5722', tint: '#EFE7D6', tab: b('الحلاقة الرجالية', 'Barbershops'), h: b('ركّز على الكرسي، والباقي مرتّب.', 'Mind the chair. The rest is in order.'), p: b('محلات الحلاقة والعناية الرجالية.', 'Barbers and men’s grooming.'),
    points: [b('طابور وحجوزات على شاشة واحدة', 'Queue and bookings on one screen'), b('عمولة كل حلاق محسوبة وحدها', 'Each barber’s commission works itself out'), b('إقفال الصندوق بعدّ الفئات', 'Close the drawer by counting notes')] },
  { to: 'ladies-salon-pos', pose: 'salon', c: '#B4305F', tint: '#FFE3EC', tab: b('الصالونات النسائية', 'Women’s salons'), h: b('تجربة أجمل لكِ ولعميلاتك.', 'A better day for you and your clients.'), p: b('صالونات التجميل والعناية.', 'Beauty and care salons.'),
    points: [b('حجز من الجوال وتذكير بالموعد', 'Booking by phone, with a reminder'), b('باقات جلسات مدفوعة مقدمًا', 'Prepaid session packages'), b('ملف لكل عميلة وزياراتها', 'A file for each client and her visits')] },
  { to: 'kids-salon-pos', pose: 'kids', c: '#8A5A00', tint: '#FFF1BF', tab: b('صالونات الأطفال', 'Kids’ salons'), h: b('زيارة يحبها الطفل وترتاح لها الأم.', 'A visit children like and parents trust.'), p: b('صالونات حلاقة وعناية للأطفال.', 'Haircuts and care for children.'),
    points: [b('ملف لكل طفل تحت رقم ولي أمره', 'A file for each child under a parent’s number'), b('ملاحظات الحساسية والخوف من الماكينة', 'Notes on allergies or fear of clippers'), b('هدية نقاط في عيد الميلاد', 'Birthday points')] },
  { to: 'solutions/wholesale', pose: 'stock', c: '#1157CF', tint: '#DEEAFF', tab: b('الجملة والتوزيع', 'Wholesale'), h: b('من المخزن إلى العميل.', 'From the warehouse to the customer.'), p: b('تجار جملة وموزعون وموردون.', 'Wholesalers, distributors and suppliers.'),
    points: [b('قائمة أسعار لكل فئة عملاء', 'A price list for each customer group'), b('حد ائتمان وكشف حساب', 'Credit limits and statements'), b('مستودعات وتحويلات بينها', 'Warehouses and transfers between them')] },
]

/** The falcon at the top of the other pages: its pose, and the light of the stage. `prop`: one of the tour's cards beside it. */
export type Stage = { pose: Pose; accent: string; glow: string; prop?: Chapter['key'] }
const lights = { blue: ['#6BA6FF', '#1474ED'], green: ['#68E0B6', '#12A782'], violet: ['#C6B4FF', '#8161F0'], gold: ['#FFD77D', '#C98A1E'], pink: ['#FFA9C6', '#D6396F'], orange: ['#FFB37A', '#E0651A'] } as const
const on = (pose: Pose, light: keyof typeof lights, prop?: Stage['prop']): Stage => ({ pose, accent: lights[light][0], glow: lights[light][1], prop })
export const STAGE: Record<string, Stage> = {
  products: on('till', 'blue'), 'products/pos': on('till', 'blue', 'pos'), 'products/inventory': on('stock', 'green', 'stock'), 'products/loyalty': on('loyalty', 'gold', 'loyalty'),
  'products/analytics': on('reports', 'violet', 'reports'), 'products/accounting': on('success', 'blue'), 'products/business': on('reports', 'green'), 'products/stock': on('stock', 'gold'),
  solutions: on('success', 'violet'), 'solutions/retail': on('retail', 'violet'), 'solutions/supermarkets': on('grocery', 'green'), 'solutions/wholesale': on('stock', 'blue'), 'solutions/restaurants': on('restaurant', 'orange'),
  'solutions/salons': on('salon', 'pink'), 'solutions/multi-branch': on('reports', 'blue'),
  'clothing-store-pos': on('retail', 'violet'), 'electronics-store-pos': on('till', 'blue'), 'barber-pos': on('barber', 'gold'), 'ladies-salon-pos': on('salon', 'pink'), 'kids-salon-pos': on('kids', 'gold'),
  'salon-booking': on('salon', 'pink'), 'salon-commissions': on('success', 'green'),
  features: on('success', 'green'), pricing: on('loyalty', 'gold'), integrations: on('support', 'blue'), hardware: on('till', 'green'), about: on('success', 'blue'), security: on('success', 'violet'),
  support: on('support', 'blue'), faq: on('support', 'violet'), contact: on('support', 'blue'), demo: on('success', 'blue'),
}
