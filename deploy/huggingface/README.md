---
title: DealBridge
emoji: 🤝
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
short_description: Two AI agents negotiate B2B deals inside company rules
---

# DealBridge

A mini project of the Department of CSE (AI & ML), Vidyavardhaka College of Engineering, Mysuru.

A buyer's AI and a seller's AI negotiate a business deal for their companies. Every offer either AI or a person makes is checked in
code against the company's written rules before it is sent; deals that are agreed then go to the right people for sign-off
(by value and risk), and on to the purchase order, the goods received note, the GST tax invoice and the payment.

**Open the site in its own tab: {{SITE_URL}}** Logins work best there, and two people can use it at once from two phones or
laptops, one for each company.

Please note:

- All companies, people, customers and figures are made up for the demonstration. The demo logins are one click and public.
- The free machine sleeps after 48 hours without visitors (the first visit then takes a minute or two), and every restart goes back
  to the same clean demo data: deals made here are not kept.
- The AIs' wording comes from a free language model with a daily limit. When the limit is used up, the AIs still negotiate inside
  the rules, in plain sentences.
