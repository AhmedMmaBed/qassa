---
title: "Discounts Above the Limit: Approve Without Sharing Passwords"
description: "How to control cashier discounts in a shop: a limit for each person, a manager’s PIN for one invoice only, and a record of who discounted and who approved."
slug: manager-discount-approval
lang: en
category: operations
tags: ["discounts", "cashier permissions", "manager approval", "shop till"]
date: 2026-12-27
updated: 2026-12-29
author: "KUW1 team"
image: manager-approval-en.webp
image_alt: "Manager approval window for a discount on the KUW1 till, using sample data"
cta: "Control discounts without slowing the till"
draft: false
sources: []
---

**Short answer:** give each cashier a discount limit they can use alone, and have a manager approve anything above it on that invoice. Never share the manager’s password. Once you do, you can no longer tell who gave the discount.

## Three common ways, and what goes wrong

| The way | What happens |
|---|---|
| Cashiers discount as they like | Friends get discounts nobody notices |
| No discounts at all | The customer waits while a manager is called over for half a dinar |
| The cashier knows the manager’s password | Every discount carries the manager’s name, even those they never saw |

The third is the worst, because the record looks right and is wrong.

## A limit for each person

Say the cashier’s limit is 10%.

| Invoice | Discount | Approval needed? |
|---|---|---|
| KWD 14.800 | KWD 1.000 (about 7%) | No |
| KWD 14.800 | KWD 2.000 (about 14%) | Yes |

Start low and watch how often approval is asked for. Ten times a day for reasonable discounts means the limit is too low. Never at all may mean it is too high.

## What exactly is the manager approving?

A spoken “yes, give him something off” fixes neither the amount nor the items. A good approval answers four questions:

1. **Which invoice?** With its items and quantities.
2. **What is the total after the discount?**
3. **Who approved it?** Under their own name.
4. **When?** And it lapses if not used.

## How it works on the KUW1 shop till

1. The cashier enters the discount or price and presses charge.
2. If it is above their limit, an “Ask a manager” button appears.
3. The manager sees the total on the same screen, picks their name and types their quick PIN. The cashier stays signed in.
4. The approval works once, within five minutes, for this invoice only. If an item, quantity, price or customer changes, a new one is needed.

The system works out the total itself at that moment and does not rely on what the screen shows. The manager, the cashier, the total and the discount go into the audit log.

**What you need first:** the device must be registered as a till for the branch, and the manager must choose a quick PIN in their account. Accounts that must use two-step sign-in cannot use a quick PIN. This approval is available on the shop till, not the salon till. Shops have a second way too: [a card the manager scans at the till](/blog/en/manager-approval-card), which also covers returns.

## Review discounts every week

- Who gives the most?
- Does one customer keep getting them?
- Is the same item always discounted? Its price may be the problem.

If everyone ends up getting the same discount, make it [an offer the till applies by itself](/en/products/loyalty) with clear conditions, not a decision at each invoice.

## Frequently asked questions

### Can a quotation be approved this way too?
Yes, but separately. What a manager approved for a quotation cannot be used for a sale.

### What if the sale fails after the approval?
The approval is not lost. The cashier fixes the cause and carries on, as long as the invoice is unchanged and the five minutes have not passed.

### Can a manager go beyond their own permissions with the PIN?
No. The PIN gives nothing beyond what their permissions allow, and those are checked again at the sale.

### What if someone guesses the PIN?
After five wrong attempts the PIN stops for a while. If the wrong attempts continue it is cleared, and the manager has to choose a new one.
