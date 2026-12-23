# Feature matrix

Generated from `backend/apps/features/catalogue.py` (the starter list; the platform console may change it later).
`ecommerce`, `delivery` and `pharmacy` are listed but not built: they are switched off for everyone.
**Baseline** features exist for every company today. The others need a plan or an agreement.

| Feature | Group | Needs | Kind |
|---|---|---|---|
| Service sales (`service_sales`) | sales | — | baseline |
| Appointments (`appointments`) | sales | service_sales | baseline |
| Product sales (`product_sales`) | sales | — | baseline |
| Prepaid packages (`packages`) | sales | service_sales | baseline |
| Cashier shifts (`cashier_shifts`) | sales | — | baseline |
| Installments (`installments`) | sales | — | baseline |
| Offline POS (`offline_pos`) | sales | — | baseline |
| Staff commissions (`commissions`) | people | — | baseline |
| Coupons (`coupons`) | marketing | — | baseline |
| Loyalty programs (`loyalty`) | marketing | — | baseline |
| Purchases (`purchasing`) | stock | — | baseline |
| Accounting (`accounting`) | finance | — | baseline |
| Retail POS (`retail_pos`) | sales | product_sales, product_catalogue | paid |
| Held sales (`held_sales`) | sales | retail_pos | paid |
| Quotations (`quotations`) | sales | retail_pos | paid |
| Exchanges (`exchanges`) | sales | retail_pos, store_credit | paid |
| Multiple registers (`registers`) | sales | cashier_shifts | paid |
| Customer display (`customer_display`) | sales | retail_pos | paid |
| Categories and brands (`product_catalogue`) | products | — | paid |
| Barcode scanning (`barcode`) | products | product_catalogue | paid |
| Weighed products (`weighed_products`) | products | barcode, units | paid |
| Units of measurement (`units`) | products | product_catalogue | paid |
| Product variants (`variants`) | products | product_catalogue | paid |
| Price lists (`price_lists`) | products | product_catalogue | paid |
| Wholesale pricing (`wholesale_pricing`) | products | price_lists, customer_groups | paid |
| Import center (`import_center`) | products | product_catalogue | paid |
| Warehouses (`warehouses`) | stock | product_catalogue | paid |
| Stock transfers (`stock_transfers`) | stock | warehouses | paid |
| Stocktaking (`stocktaking`) | stock | product_catalogue | paid |
| Batch tracking (`batches`) | stock | product_catalogue | paid |
| Expiry tracking (`expiry`) | stock | batches | paid |
| Serial numbers (`serials`) | stock | product_catalogue | paid |
| IMEI tracking (`imei`) | stock | serials | paid |
| Warranty (`warranty`) | stock | serials | paid |
| Purchase orders (`purchase_orders`) | stock | purchasing | paid |
| Landed cost (`landed_cost`) | stock | purchase_orders | paid |
| Customer groups (`customer_groups`) | marketing | — | paid |
| Customer credit limits (`credit_limits`) | finance | customer_groups | paid |
| Advanced promotions (`promotions`) | marketing | product_catalogue | paid |
| Gift cards (`gift_cards`) | marketing | — | paid |
| Store credit (`store_credit`) | marketing | — | paid |
| Retail accounting (`retail_accounting`) | finance | accounting | paid |
| Sales tax (`tax`) | finance | accounting | paid, off in every activity |
| Hardware (`hardware`) | devices | — | paid |
| PDA access (`pda`) | devices | barcode | paid |
| Management app (`management_app`) | devices | — | paid |
| Retail reports (`retail_reports`) | reports | product_catalogue | paid |
| Alerts and suggestions (`insights`) | reports | retail_reports | paid |
| Delivery (`delivery`) | channels | ecommerce | paid |
| Online channels (`ecommerce`) | channels | product_catalogue | paid |
| Pharmacy dispensing (`pharmacy`) | stock | batches, expiry | regulated |

## Activities

Shared by every shop: product_sales, cashier_shifts, offline_pos, coupons, loyalty, purchasing, accounting, installments, retail_pos, held_sales, exchanges, store_credit, registers, product_catalogue, barcode, import_center, stocktaking, customer_groups, promotions, gift_cards, retail_accounting, hardware, retail_reports, insights.

| Activity | Till layout | Added to the shared set |
|---|---|---|
| Grocery store (`grocery`) | fast | units, price_lists, weighed_products, batches, expiry |
| Minimarket (`minimarket`) | touch | units, price_lists, weighed_products, batches, expiry |
| Supermarket (`supermarket`) | fast | units, price_lists, weighed_products, batches, expiry, warehouses, stock_transfers, purchase_orders, customer_display |
| Hypermarket (`hypermarket`) | fast | units, price_lists, weighed_products, batches, expiry, warehouses, stock_transfers, purchase_orders, customer_display, landed_cost |
| Convenience store (`convenience`) | fast | units, price_lists, batches, expiry |
| Bakery (`bakery`) | touch | units, price_lists, weighed_products, batches, expiry |
| Fashion and clothing (`clothing`) | fashion | variants, price_lists, warehouses, stock_transfers, purchase_orders |
| Shoes and accessories (`shoes`) | fashion | variants, price_lists, warehouses, stock_transfers, purchase_orders |
| Sports equipment (`sports`) | fashion | variants, price_lists |
| Electronics (`electronics`) | electronics | serials, warranty, price_lists, warehouses, stock_transfers, purchase_orders |
| Mobile phones (`mobiles`) | electronics | serials, warranty, imei, price_lists, warehouses, stock_transfers, purchase_orders |
| Computers and accessories (`computers`) | electronics | serials, warranty, price_lists, warehouses, stock_transfers, purchase_orders |
| Home appliances (`appliances`) | electronics | serials, warranty, price_lists, warehouses, stock_transfers, purchase_orders |
| Perfumes (`perfumes`) | touch | variants, batches, expiry, price_lists |
| Cosmetics (`cosmetics`) | touch | variants, batches, expiry, price_lists |
| Beauty products (`beauty_products`) | touch | variants, batches, expiry, price_lists |
| Jewelry and accessories (`jewelry`) | electronics | serials, warranty, weighed_products, units |
| Watches (`watches`) | electronics | serials, warranty |
| General retail (`general_retail`) | touch | units, price_lists |
| Gift store (`gifts`) | touch | variants |
| Toys (`toys`) | touch | variants |
| Stationery and books (`stationery`) | fast | units, price_lists |
| Pet supplies (`pets`) | touch | units, price_lists, batches, expiry |
| Flowers (`flowers`) | touch | — |
| Furniture (`furniture`) | electronics | variants, warehouses, stock_transfers, purchase_orders, warranty, serials, quotations, price_lists |
| Home supplies (`home_supplies`) | touch | units, price_lists, variants |
| Hardware store (`hardware_store`) | fast | units, price_lists, variants, quotations |
| Building materials (`building_materials`) | wholesale | units, price_lists, warehouses, stock_transfers, purchase_orders, wholesale_pricing, credit_limits, quotations, landed_cost |
| Auto spare parts (`auto_parts`) | fast | units, price_lists, warehouses, stock_transfers, purchase_orders, quotations, serials, warranty |
| Health and wellness (`wellness`) | touch | batches, expiry, price_lists |
| Pharmacy (`pharmacy`) | fast | units, price_lists, batches, expiry |
| Wholesale (`wholesale`) | wholesale | units, price_lists, warehouses, stock_transfers, purchase_orders, wholesale_pricing, credit_limits, quotations, landed_cost |
| Distribution (`distribution`) | wholesale | units, price_lists, warehouses, stock_transfers, purchase_orders, wholesale_pricing, credit_limits, quotations, landed_cost |
| Multi-branch retail chain (`retail_chain`) | fast | units, price_lists, variants, warehouses, stock_transfers, purchase_orders, customer_display, landed_cost |
