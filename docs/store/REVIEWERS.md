# حساب المراجعين

جوجل وآبل لازم يدخلوا التطبيق ويجرّبوه. استخدم **صالون تجريبي في وضع التدريب** بس: ما فيهوش عملاء حقيقيين وما بيبعتش رسايل. ما تستخدمش صالون شغّال.

## التجهيز (مرة واحدة)
1. من لوحة المنصة اعمل صالون جديد باسم «KUW1 Demo». سيبه في وضع التدريب.
2. ضيف فرع مفتوح للحجز أونلاين، وموظفين، و 5 خدمات بأسعار، بأسماء من عندك.
3. اعمل مستخدم **كاشير** بإيميل وكلمة مرور قوية خاصة بيه. ما تديش المراجع حساب المالك، لأنه بيطلب كود واتساب.
4. افتح وردية وسيبها مفتوحة.
5. لتطبيق الحجز، بعد نشر PR السيرفر، حط في إعدادات السيرفر (Coolify):
   - `QASSA_REVIEW_SALON` = كود الصالون التجريبي
   - `QASSA_REVIEW_PHONE` = رقم بكود الدولة، مش رقم حد حقيقي
   - `QASSA_REVIEW_CODE` = 6 أرقام من اختيارك
6. جرّب الدخول بنفسك في التطبيقين قبل التقديم. الخطوات دي ما اتجربتش على السيرفر الحقيقي.

الكود الثابت بيشتغل للرقم ده، في الصالون ده، وهو في وضع التدريب بس. لو الصالون اتحوّل لحقيقي بيقف لوحده. ما تكتبش الكود ولا كلمة المرور في GitHub، حطهم في خانات المتجر بس.

## النص اللي يتحط في خانة المراجعة

### KUW1 Booking (booking app)
```
KUW1 Booking is a booking app for customers of hair salons in Kuwait.
1. On the first screen enter the salon code: <DEMO SALON CODE>
2. Mobile number: <REVIEW PHONE>. Tap send.
3. Code: <REVIEW CODE>. This number always takes this code; no WhatsApp message is sent.
4. If asked, enter any name. You can now book, see and cancel appointments.
Delete account: My account > Delete my account.
Payments are for services given in person at the salon. Location is optional and only sorts branches by distance.
The demo salon has no real customers.
```

### KUW1 POS (till)
```
KUW1 POS is the till used by salon staff, on tablets only. Staff accounts are created by the salon, not in the app.
1. Salon code: <DEMO SALON CODE>
2. Email: <CASHIER EMAIL>   Password: <CASHIER PASSWORD>
3. Tap a service, open the invoice, choose cash and complete the sale.
A receipt printer is not needed: skip printing. Bluetooth and local network are used only to find the receipt printer.
The demo salon has no real customers.
```

### KUW1 (management)
```
KUW1 is used by the owner and staff of a business. Accounts are created by the business, not in the app.
1. Address: <DEMO COMPANY ADDRESS>
2. Email: <REVIEW MANAGER EMAIL>   Password: <PASSWORD>
3. The bottom bar shows today's figures, approvals and more; tap the company name at the top to change the branch or workspace.
A barcode scanner or label printer is not needed. The camera reads product barcodes only.
The demo company has no real customers.
```
الحساب ده مدير فرع في شركة تجريبية على باقة فيها التطبيق، ومن غير تحقق بخطوتين، لأن المراجع مش هيوصله رمز واتساب.
