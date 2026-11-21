"""Synthetic, fully fictional screenshot-text generator with ground-truth labels.

Each document = list of text lines + labelled spans:
    (line, char_start, char_end, category, sensitive)
"sensitive=False" spans are deliberate *decoys*: values that LOOK private but are not
(order IDs shaped like phone numbers, 13-digit transaction IDs shaped like CNICs, masked card
endings, amounts, years, postal codes, consumer numbers, PNRs ...).

Training styles (18): chat, receipt, portal, order, otp_sms, profile, bank_app, wallet, bank_sms,
    utility_bill, cv, form, social_dm, card_screen, payout, food_delivery, flight, group_chat
Held-out styles (4, never used for training): email, courier, hospital, classified

Usage:  python -m ml.generate_dataset            (defaults below, writes data/synthetic.jsonl.gz)
All names, numbers and companies are invented.
"""
from __future__ import annotations

import argparse
import gzip
import json
import random
from pathlib import Path

from core.validators import make_iban, make_iban_pk, make_luhn

FIRST = ["Ali", "Ahmed", "Usman", "Hamza", "Bilal", "Ayesha", "Fatima", "Zainab", "Hira", "Sana", "Omar",
         "Hassan", "Saad", "Mehwish", "Iqra", "Danish", "Farhan", "Maryam", "Noor", "Taha", "Areeba", "Zoya",
         "Fahad", "Kashif", "Rabia", "Anam", "Waqas", "Shahzad", "Nimra", "Komal", "Junaid", "Sobia"]
LAST = ["Khan", "Ahmed", "Malik", "Butt", "Chaudhry", "Sheikh", "Qureshi", "Raza", "Iqbal", "Siddiqui", "Mirza",
        "Javed", "Rana", "Bhatti", "Abbasi", "Hashmi", "Akhtar", "Shah", "Naqvi", "Gill"]
BANKS = ["MEZN", "HABB", "UNIL", "ALFH", "BAHL", "MUCB", "SCBL", "ASCM", "BKIP", "FAYS", "SONE", "JSBL"]
SHOPS = ["ShopEase", "DarazMart", "KhaadiLane", "CityMart", "BuyHub", "Zaraab", "CartPK", "MegaBazar"]  # fictional
DOMAINS_PERSONAL = ["gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "icloud.com", "live.com",
                    "proton.me", "lhr.nu.edu.pk", "student.uet.edu.pk"]
DOMAINS_ORG = ["shopease.pk", "uni.edu.pk", "paylink.pk", "fastcourier.pk", "buyhub.com", "careplus.pk",
               "skyfly.pk", "powerco.pk"]
ROLES = ["support", "info", "noreply", "no-reply", "help", "admissions", "billing", "sales", "careers", "hr",
         "contact", "team", "notifications", "hello"]
CHAT_FILLER = ["ok", "thanks", "acha theek hai", "kal milte hain", "sure bro", "done", "on my way",
               "sent", "please check", "jee", "great", "haha", "will do", "np", "theek hai bhai",
               "kab tak aaye ga?", "shukriya", "g bilkul", "acha", "check kar ke batao"]
# foreign IBAN formats: country, BBAN letters, BBAN digits (gives the real lengths)
FOREIGN_IBAN = [("GB", 4, 14), ("AE", 0, 19), ("SA", 0, 20), ("DE", 0, 18), ("TR", 0, 22), ("QA", 4, 21)]
FOREIGN_PHONES = [("+44", ["7700 900{}", "7911 123{}"]), ("+1", ["(415) 555-0{}", "212 555 0{}"]),
                  ("+971", ["50 123 {}", "55 987 {}"]), ("+966", ["55 123 {}", "50 765 {}"])]


class Doc:
    def __init__(self, style: str):
        self.style = style
        self.lines: list[str] = []
        self.spans: list[tuple] = []

    def nl(self, *parts):
        """Add a line made of parts; a part is str or (value, category, sensitive)."""
        text = ""
        li = len(self.lines)
        for p in parts:
            if p is None or p == "":
                continue
            if text:
                text += " "
            if isinstance(p, tuple):
                val, cat, sens = p[0], p[1], p[2]
                self.spans.append((li, len(text), len(text) + len(val), cat, sens))
                text += val
            else:
                text += p
        self.lines.append(text)

    def to_json(self):
        return {"style": self.style, "lines": self.lines, "spans": [list(s) for s in self.spans]}


class Gen:
    def __init__(self, seed: int, ocr_noise: float = 0.10):
        self.r = random.Random(seed)
        self.noise = ocr_noise

    # --- primitives ---------------------------------------------------------
    def d(self, n):
        return "".join(str(self.r.randint(0, 9)) for _ in range(n))

    def pick(self, *xs):
        return self.r.choice(xs)

    def name(self):
        return f"{self.r.choice(FIRST)} {self.r.choice(LAST)}"

    def ocr_err(self, s: str) -> str:
        """Simulate an OCR misread of one digit (breaks checksums, still sensitive)."""
        if self.r.random() >= self.noise:
            return s
        idx = [i for i, ch in enumerate(s) if ch.isdigit()][2:]
        if not idx:
            return s
        i = self.r.choice(idx)
        return s[:i] + str((int(s[i]) + self.r.randint(1, 9)) % 10) + s[i + 1:]

    def phone(self):
        op = self.r.choice(["300", "301", "302", "303", "304", "305", "306", "307", "308", "309", "310", "311",
                            "312", "313", "314", "315", "320", "321", "322", "323", "330", "331", "332", "333",
                            "334", "335", "336", "340", "341", "342", "343", "344", "345", "346", "347"])
        rest = self.d(7)
        return self.ocr_err(self.r.choice([
            f"0{op}-{rest}", f"0{op}{rest}", f"+92 {op} {rest}", f"+92{op}{rest}", f"0{op} {rest}",
            f"+92-{op}-{rest[:3]}-{rest[3:]}", f"0{op} {rest[:3]} {rest[3:]}", f"+92 {op} {rest[:3]} {rest[3:]}",
            f"0092 {op} {rest}", f"92{op}{rest}", f"0{op}-{rest[:3]}-{rest[3:]}"]))

    def intl_phone(self):
        cc, forms = self.r.choice(FOREIGN_PHONES)
        return f"{cc} " + self.r.choice(forms).format(self.d(3))

    def cnic(self):
        s = str(self.r.randint(1, 7)) + self.d(12)
        return self.ocr_err(self.r.choice([f"{s[:5]}-{s[5:12]}-{s[12]}", s, f"{s[:5]}-{s[5:12]}-{s[12]}",
                                           f"{s[:5]} {s[5:12]} {s[12]}"]))

    def iban(self):
        v = make_iban_pk(self.r.choice(BANKS), self.d(16))
        if self.r.random() < 0.4:
            v = " ".join(v[i:i + 4] for i in range(0, 24, 4))
        return self.ocr_err(v)

    def foreign_iban(self):
        cc, nl, nd = self.r.choice(FOREIGN_IBAN)
        letters = "".join(self.r.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(nl))
        v = make_iban(cc, letters + self.d(nd))
        if self.r.random() < 0.5:
            v = " ".join(v[i:i + 4] for i in range(0, len(v), 4))
        return self.ocr_err(v)

    def card(self):
        if self.r.random() < 0.12:                                   # Amex 4-6-5
            num = make_luhn(self.r.choice(["34", "37"]), 15, self.r)
            return self.ocr_err(f"{num[:4]} {num[4:10]} {num[10:]}")
        num = make_luhn(self.r.choice(["4", "51", "52", "53", "54", "55", "62", "2221"]), 16, self.r)
        return self.ocr_err(self.r.choice([" ".join(num[i:i + 4] for i in range(0, 16, 4)), num,
                                           "-".join(num[i:i + 4] for i in range(0, 16, 4))]))

    def cvv(self):
        return self.d(3) if self.r.random() < 0.9 else self.d(4)

    def expiry(self):
        return f"{self.r.randint(1, 12):02d}/{self.r.randint(26, 31)}"

    def account(self):
        if self.r.random() < 0.3:                                    # dashed bank formats
            return self.r.choice([f"{self.d(4)}-{self.d(10)}", f"{self.d(4)}-{self.d(8)}-{self.d(2)}",
                                  f"{self.d(5)}-{self.d(9)}", f"{self.d(4)}-{self.d(7)}-{self.d(3)}"])
        return self.ocr_err(self.d(self.r.choice([10, 11, 12, 13, 14, 16, 18])))

    def otp(self):
        return self.d(self.r.choice([4, 4, 5, 6, 6, 6, 6, 8]))

    def personal_email(self):
        f, l = self.r.choice(FIRST).lower(), self.r.choice(LAST).lower()
        dom = self.r.choice(DOMAINS_PERSONAL)
        if dom.endswith("edu.pk"):
            local = self.r.choice([f"{self.r.randint(20, 25)}l{self.d(4)}", f"l{self.r.randint(20, 25)}{self.d(4)}",
                                   f"{f}.{l}"])
        else:
            local = self.r.choice([f"{f}.{l}", f"{f}{l}{self.r.randint(1, 99)}", f"{f}_{l}",
                                   f"{f}{self.r.randint(90, 2005)}", f"{f[0]}{l}{self.d(2)}", f"{f}.{l}.{self.d(2)}"])
        return f"{local}@{dom}"

    def role_email(self):
        return f"{self.r.choice(ROLES)}@{self.r.choice(DOMAINS_ORG)}"

    # --- decoys (sensitive=False) ------------------------------------------
    def phone_like_id(self):
        return "03" + str(self.r.randint(0, 4)) + self.d(8)

    def cnic_like_id(self):
        return str(self.r.randint(1, 7)) + self.d(12)

    def card_like_id(self):
        if self.r.random() < 0.3:
            return make_luhn(str(self.r.randint(1, 9)), 16, self.r)
        return self.d(16)

    def masked_card(self):
        last4 = self.d(4)
        return self.r.choice([f"****{last4}", f"**** **** **** {last4}", f"XXXX-XXXX-XXXX-{last4}",
                              f"xxxx {last4}", f"*{last4}"]), last4

    def small_number(self):
        return self.r.choice([str(self.r.randint(2019, 2026)), str(self.r.randint(1000, 99999)),
                              str(self.r.randint(10000, 79999)), self.d(4)])

    def time(self):
        return f"{self.r.randint(1, 12)}:{self.r.randint(0, 59):02d} {self.r.choice(['AM', 'PM', 'am', 'pm'])}"

    def date(self):
        return self.r.choice([f"{self.r.randint(1, 28):02d}/{self.r.randint(1, 12):02d}/{self.r.randint(2023, 2026)}",
                              f"{self.r.randint(1, 28)} {self.r.choice(['Jan', 'Mar', 'Jun', 'Sep', 'Nov'])} {self.r.randint(2023, 2026)}",
                              f"{self.r.randint(2023, 2026)}-{self.r.randint(1, 12):02d}-{self.r.randint(1, 28):02d}"])

    def amount(self):
        n = self.r.randint(150, 250000)
        return self.r.choice([f"Rs. {n:,}", f"PKR {n:,}", f"Rs {n}", f"{n:,}.00", f"Rs.{n}"])

    # --- original training styles ------------------------------------------
    def style_chat(self):
        d = Doc("chat")
        d.nl(self.name(), self.pick("online", "last seen today", "typing..."))
        for _ in range(self.r.randint(4, 10)):
            k = self.r.random()
            t = self.time()
            if k < 0.13:
                d.nl(self.pick("mera number", "my number is", "call me on", "whatsapp me at", "contact:",
                               "is number pe call karo", "mera whatsapp"), (self.phone(), "PHONE", True), t)
            elif k < 0.19:
                d.nl(self.pick("CNIC", "mera cnic", "ID card no"), (self.cnic(), "CNIC", True), t)
            elif k < 0.26:
                d.nl(self.pick("send it to", "account number", "IBAN", "is account mein bhej do"),
                     (self.iban(), "IBAN", True) if self.r.random() < .5 else (self.account(), "BANK_ACCOUNT", True), t)
            elif k < 0.32:
                d.nl(self.pick("code is", "the otp is", "verification code", "otp batao", "ye code hai"),
                     (self.otp(), "OTP", True), t)
            elif k < 0.37:
                d.nl(self.pick("email me at", "mail karo", "my email"), (self.personal_email(), "EMAIL", True), t)
            elif k < 0.52:
                c = self.r.random()
                if c < 0.3:
                    d.nl("order id", (self.phone_like_id(), "PHONE", False), "deliver hua?", t)
                elif c < 0.6:
                    d.nl("it was", (self.amount(), "OTP", False), "total", t)
                else:
                    d.nl("meeting in room", (self.small_number(), "OTP", False), "at", t)
            else:
                d.nl(self.r.choice(CHAT_FILLER), t)
        return d

    def style_receipt(self):
        d = Doc("receipt")
        d.nl(self.pick("PayLink", "QuickPay", "BankEasy"), "Transfer Successful")
        d.nl("Amount", self.amount())
        d.nl("Date", self.date(), self.time())
        d.nl(self.pick("Transaction ID", "TID", "Ref No.", "Trx ID", "Reference"),
             (self.cnic_like_id() if self.r.random() < .6 else self.card_like_id(), "CNIC", False))
        d.nl("From", self.name())
        if self.r.random() < .6:
            d.nl(self.pick("Account", "A/C", "From Account"), (self.account(), "BANK_ACCOUNT", True))
        else:
            d.nl("Mobile Account", (self.phone(), "PHONE", True))
        d.nl("To", self.name())
        if self.r.random() < .5:
            d.nl("IBAN")
            d.nl((self.iban(), "IBAN", True))
        else:
            d.nl(self.pick("Account Number", "Beneficiary Account"))
            d.nl((self.account(), "BANK_ACCOUNT", True))
        if self.r.random() < .4:
            d.nl("Card", (self.card(), "CARD", True))
        d.nl("Fee", self.amount(), "Balance", self.amount())
        d.nl("Helpline 111-222-333")
        return d

    def style_portal(self):
        d = Doc("portal")
        d.nl("Student Portal", "Profile")
        d.nl("Name", self.name())
        d.nl("Roll No", f"{self.r.randint(20, 25)}L-{self.d(4)}")
        d.nl("Batch", (str(self.r.randint(2019, 2025)), "OTP", False))
        d.nl(self.pick("CNIC", "CNIC No:", "B-Form / CNIC"), (self.cnic(), "CNIC", True))
        d.nl(self.pick("Mobile", "Cell No", "Phone"), (self.phone(), "PHONE", True))
        d.nl("Email", (self.personal_email(), "EMAIL", True))
        d.nl("Registration", (self.cnic_like_id(), "CNIC", False))
        d.nl("Fee Challan", (self.d(self.r.choice([6, 8])), "OTP", False), "Amount", self.amount())
        d.nl("Postal Code", (str(self.r.randint(10000, 79999)), "OTP", False))
        d.nl("Queries:", (self.role_email(), "EMAIL", False))
        return d

    def style_order(self):
        d = Doc("order")
        d.nl(self.r.choice(SHOPS), "Order Confirmed")
        d.nl("Order #", (self.phone_like_id() if self.r.random() < .5 else self.d(9), "PHONE", False))
        d.nl("Items", str(self.r.randint(1, 5)), "Qty", str(self.r.randint(1, 3)))
        d.nl("SKU", (self.d(self.r.choice([5, 6, 8])), "OTP", False))
        d.nl("Total", self.amount())
        d.nl("Ship to", self.name())
        d.nl("Phone", (self.phone(), "PHONE", True))
        if self.r.random() < .5:
            d.nl("Paid with card", (self.card(), "CARD", True))
        else:
            m, last4 = self.masked_card()
            d.nl("Paid with card", m.replace(last4, ""), (last4, "OTP", False))
        d.nl("Tracking", (self.card_like_id(), "CARD", False))
        d.nl("Questions?", (self.role_email(), "EMAIL", False))
        return d

    def style_otp_sms(self):
        d = Doc("otp_sms")
        d.nl("Messages", self.time())
        d.nl(self.pick("Your OTP is", "Your verification code is", "Use", "Login code:", "Your one time password is",
                       "Aap ka OTP hai"),
             (self.otp(), "OTP", True), self.pick("Do not share it with anyone.", "valid for 5 min",
                                                  "to verify your account", "Never share this code."))
        d.nl(self.r.choice(SHOPS), "order", (self.phone_like_id(), "PHONE", False), "has been shipped")
        d.nl("Your balance is", self.amount())
        d.nl("Sale! Use code at checkout. Ends", (str(self.r.randint(2024, 2026)), "OTP", False))
        if self.r.random() < .5:
            d.nl("PIN", (self.d(4), "OTP", True), "for card ending", (self.d(4), "OTP", False))
        return d

    def style_profile(self):
        d = Doc("profile")
        d.nl("Freelancer Profile", self.name())
        d.nl("Contact", (self.phone(), "PHONE", True))
        d.nl("Email:", (self.personal_email(), "EMAIL", True))
        d.nl("Followers", (str(self.r.randint(1000, 99999)), "OTP", False), "Views", (self.d(4), "OTP", False))
        d.nl("Payout account")
        d.nl((self.iban(), "IBAN", True) if self.r.random() < .5 else (self.account(), "BANK_ACCOUNT", True))
        d.nl("Member since", (str(self.r.randint(2015, 2025)), "OTP", False))
        return d

    # --- new training styles -------------------------------------------------
    def style_bank_app(self):
        d = Doc("bank_app")
        d.nl(self.pick("MyBank", "Meezan Digital", "HBL Mobile", "Alfa App"), self.pick("Home", "Accounts"))
        d.nl("Welcome,", self.name())
        d.nl("Available Balance", self.amount())
        d.nl(self.pick("Account No", "Account Number", "A/C No."), (self.account(), "BANK_ACCOUNT", True))
        d.nl("IBAN", (self.iban(), "IBAN", True))
        d.nl("Branch Code", (self.d(4), "OTP", False))
        m, last4 = self.masked_card()
        d.nl("Debit Card", m.replace(last4, ""), (last4, "OTP", False))
        d.nl("Raast ID", (self.phone(), "PHONE", True))
        d.nl("Last login", self.date(), self.time())
        return d

    def style_wallet(self):
        d = Doc("wallet")
        d.nl(self.pick("JazzCash", "Easypaisa", "SadaPay", "NayaPay"), self.pick("Money Sent", "Payment Successful"))
        d.nl("Amount", self.amount())
        d.nl("Sent to", self.name())
        d.nl(self.pick("Mobile Account", "Wallet Number", "Account"), (self.phone(), "PHONE", True))
        d.nl(self.pick("TID", "Transaction ID", "Trx ID"), (self.d(self.r.choice([10, 11, 12, 13])), "BANK_ACCOUNT", False))
        d.nl("Date & Time", self.date(), self.time())
        d.nl("Fee", self.amount())
        if self.r.random() < .4:
            d.nl("From CNIC", (self.cnic(), "CNIC", True))
        return d

    def style_bank_sms(self):
        d = Doc("bank_sms")
        d.nl("Bank Alerts", self.time())
        m, last4 = self.masked_card()
        d.nl(f"Rs.{self.r.randint(100, 90000)} debited from your A/C", m.replace(last4, ""), (last4, "OTP", False),
             "on", self.date())
        d.nl(self.pick("Your OTP for online purchase is", "OTP for transaction:", "Use OTP"), (self.otp(), "OTP", True),
             "Do not share.")
        d.nl("Avl Bal Rs.", (str(self.r.randint(1000, 500000)), "OTP", False))
        d.nl("Call", "111-225-111", "for help")
        return d

    def style_utility_bill(self):
        d = Doc("utility_bill")
        d.nl(self.pick("PowerCo Electricity Bill", "City Gas Bill", "Water Board Bill"))
        d.nl("Consumer No", (self.d(self.r.choice([10, 12, 14])), "BANK_ACCOUNT", False))
        d.nl("Reference No", (self.d(self.r.choice([13, 14])), "CNIC", False))
        d.nl("Meter No", (self.d(self.r.choice([6, 8])), "OTP", False))
        d.nl("Name", self.name())
        d.nl("Units consumed", str(self.r.randint(80, 900)), "Amount due", self.amount())
        d.nl("Due date", self.date())
        if self.r.random() < .6:
            d.nl("Registered mobile", (self.phone(), "PHONE", True))
        return d

    def style_cv(self):
        d = Doc("cv")
        d.nl(self.name())
        d.nl(self.pick("Software Engineer", "Graphic Designer", "BS Computer Science student"))
        d.nl(self.pick("Phone:", "Mobile:", "Cell:"), (self.phone(), "PHONE", True))
        d.nl(self.pick("Email:", "E-mail:"), (self.personal_email(), "EMAIL", True))
        if self.r.random() < .5:
            d.nl("CNIC:", (self.cnic(), "CNIC", True))
        d.nl("Experience", (str(self.r.randint(2018, 2025)), "OTP", False), "-", "Present")
        d.nl("Skills: Python, SQL, React")
        if self.r.random() < .3:
            d.nl("UK contact", (self.intl_phone(), "PHONE", True))
        return d

    def style_form(self):
        d = Doc("form")
        d.nl(self.pick("Admission Form", "Job Application", "Scholarship Form"))
        d.nl("Applicant", self.name())
        d.nl("Father Name", self.name())
        d.nl(self.pick("CNIC / B-Form", "CNIC Number"), (self.cnic(), "CNIC", True))
        d.nl("Date of Birth", self.date())
        d.nl("Contact", (self.phone(), "PHONE", True), "Alt", (self.phone(), "PHONE", True))
        d.nl("Email", (self.personal_email(), "EMAIL", True))
        d.nl("Form No", (self.d(6), "OTP", False), "Seat No", (self.d(5), "OTP", False))
        return d

    def style_social_dm(self):
        d = Doc("social_dm")
        d.nl(self.pick("Instagram", "Facebook Messenger", "Snapchat"), "@" + self.r.choice(FIRST).lower() + self.d(2))
        for _ in range(self.r.randint(3, 6)):
            k = self.r.random()
            if k < 0.3:
                d.nl(self.pick("dm me on whatsapp", "my number", "text me"), (self.phone(), "PHONE", True))
            elif k < 0.45:
                d.nl(self.pick("send pics here", "mail me"), (self.personal_email(), "EMAIL", True))
            elif k < 0.6:
                d.nl("post has", (self.small_number(), "OTP", False), "likes")
            else:
                d.nl(self.r.choice(CHAT_FILLER))
        return d

    def style_card_screen(self):
        d = Doc("card_screen")
        d.nl(self.pick("Add payment method", "Card details", "Checkout"))
        d.nl("Card number", (self.card(), "CARD", True))
        d.nl("Expiry", self.expiry(), self.pick("CVV", "CVC", "CVV2"), (self.cvv(), "OTP", True))
        d.nl("Name on card", self.name())
        d.nl("Order total", self.amount())
        d.nl("Postal code", (str(self.r.randint(10000, 79999)), "OTP", False))
        return d

    def style_payout(self):
        d = Doc("payout")
        d.nl(self.pick("Payoneer", "Wise", "Upwork"), self.pick("Withdrawal details", "Receiving account"))
        d.nl("Account holder", self.name())
        if self.r.random() < .6:
            d.nl("IBAN", (self.foreign_iban(), "IBAN", True))
        else:
            d.nl("IBAN", (self.iban(), "IBAN", True))
        d.nl("SWIFT", self.pick("HABBPKKA", "MEZNPKKA", "BARCGB22"))
        d.nl("Email", (self.personal_email(), "EMAIL", True))
        d.nl("Client phone", (self.intl_phone(), "PHONE", True))
        d.nl("Contract ID", (self.d(8), "OTP", False))
        return d

    def style_food_delivery(self):
        d = Doc("food_delivery")
        d.nl(self.pick("FoodNow", "QuickBite"), "Your order is on the way")
        d.nl("Order #", (self.d(self.r.choice([7, 9, 11])), "OTP", False))
        d.nl("Rider", self.name(), (self.phone(), "PHONE", True))
        d.nl("Delivery PIN", (self.d(4), "OTP", True))
        d.nl("Total", self.amount())
        d.nl("Support", (self.role_email(), "EMAIL", False))
        return d

    def style_flight(self):
        d = Doc("flight")
        d.nl("SkyFly", "Booking Confirmed")
        d.nl("PNR", self.r.choice(["X7K2PQ", "ZQ93LM", "AB12CD"]), "Flight", f"PK-{self.r.randint(200, 899)}")
        d.nl("Passenger", self.name())
        d.nl("CNIC", (self.cnic(), "CNIC", True))
        d.nl("Contact", (self.phone(), "PHONE", True))
        d.nl("Ticket No", (self.d(13), "CNIC", False))
        d.nl("Seat", f"{self.r.randint(1, 40)}{self.r.choice('ABCDEF')}", "Gate", str(self.r.randint(1, 30)))
        return d

    def style_group_chat(self):
        d = Doc("group_chat")
        d.nl(self.pick("BSCS Section B", "Family Group", "Hostel Room 12"), f"{self.r.randint(5, 250)} members")
        for _ in range(self.r.randint(4, 9)):
            who = self.r.choice(FIRST)
            k = self.r.random()
            if k < 0.15:
                d.nl(f"{who}:", self.pick("mera new number", "save my number"), (self.phone(), "PHONE", True))
            elif k < 0.22:
                d.nl(f"{who}:", "fee is account mein", (self.account(), "BANK_ACCOUNT", True))
            elif k < 0.40:
                d.nl(f"{who}:", "quiz on page", (str(self.r.randint(100, 999)), "OTP", False), "room",
                     (str(self.r.randint(1000, 4999)), "OTP", False))
            else:
                d.nl(f"{who}:", self.r.choice(CHAT_FILLER))
        return d

    # --- held-out styles (never used for training) -------------------------
    def style_email(self):
        d = Doc("email")
        d.nl("From:", (self.personal_email(), "EMAIL", True))
        d.nl("To:", (self.role_email(), "EMAIL", False))
        d.nl("Subject: Payment details for invoice", (self.d(6), "OTP", False))
        d.nl("Hi team, please transfer the fee to my account")
        d.nl("IBAN:", (self.iban(), "IBAN", True))
        d.nl("You can also reach me at", (self.phone(), "PHONE", True))
        if self.r.random() < .5:
            d.nl("My CNIC is", (self.cnic(), "CNIC", True), "for verification.")
        d.nl("Invoice total", self.amount(), "due", self.date())
        d.nl("Regards,", self.name())
        return d

    def style_courier(self):
        d = Doc("courier")
        d.nl("FastCourier", "Shipment Status")
        d.nl("CN", (self.cnic_like_id() if self.r.random() < .5 else self.phone_like_id(), "CNIC", False))
        d.nl("Booking date", self.date())
        d.nl("Consignee", self.name())
        d.nl("Cell", (self.phone(), "PHONE", True))
        d.nl("Weight 2 kg", "Pieces", str(self.r.randint(1, 4)))
        d.nl("COD Amount", self.amount())
        d.nl("Delivery code", (self.otp(), "OTP", True), "share with rider only")
        d.nl("Postal code", (str(self.r.randint(10000, 79999)), "OTP", False))
        return d

    def style_hospital(self):
        d = Doc("hospital")
        d.nl("CarePlus Hospital", "Patient Record")
        d.nl("MR No", (self.d(self.r.choice([7, 8, 10])), "OTP", False))
        d.nl("Patient", self.name(), "Age", str(self.r.randint(5, 80)))
        d.nl("CNIC", (self.cnic(), "CNIC", True))
        d.nl("Attendant mobile", (self.phone(), "PHONE", True))
        d.nl("Room", (str(self.r.randint(100, 4999)), "OTP", False), "Bed", str(self.r.randint(1, 20)))
        d.nl("Bill", self.amount())
        d.nl("Reports sent to", (self.personal_email(), "EMAIL", True))
        return d

    def style_classified(self):
        d = Doc("classified")
        d.nl(self.pick("Honda City 2018 for sale", "iPhone 13 Pro 256GB", "Room available for rent"))
        d.nl("Price", self.amount())
        d.nl("Ad ID", (self.d(self.r.choice([9, 10])), "BANK_ACCOUNT", False))
        d.nl("Posted", self.date(), "Views", (str(self.r.randint(100, 9999)), "OTP", False))
        d.nl("Seller", self.name())
        d.nl(self.pick("Call", "Contact", "WhatsApp"), (self.phone(), "PHONE", True))
        if self.r.random() < .4:
            d.nl("or email", (self.personal_email(), "EMAIL", True))
        return d

    TRAIN_STYLES = ["chat", "receipt", "portal", "order", "otp_sms", "profile", "bank_app", "wallet", "bank_sms",
                    "utility_bill", "cv", "form", "social_dm", "card_screen", "payout", "food_delivery", "flight",
                    "group_chat"]
    HELDOUT_STYLES = ["email", "courier", "hospital", "classified"]

    def hard_extras(self, d: Doc):
        """Ambiguous lines mixed into every style so the model cannot rely on templates."""
        fill = lambda: self.r.choice(["", "pls", "bhai", "here:", "->", "note", "fyi", "ok so", "yeh lo", "btw"])
        for _ in range(self.r.randint(0, 4)):
            k = self.r.randint(0, 21)
            if k == 0:
                d.nl(fill(), "Postal code", (str(self.r.randint(10000, 79999)), "OTP", False))
            elif k == 1:
                d.nl(fill(), "card ending", (self.d(4), "OTP", False))
            elif k == 2:
                d.nl(fill(), "course code", (self.d(4), "OTP", False), "section", self.r.choice("ABCD"))
            elif k == 3:
                d.nl(fill(), (self.phone(), "PHONE", True))
            elif k == 4:
                d.nl(fill(), (self.cnic(), "CNIC", True))
            elif k == 5:
                d.nl(fill(), "pay the fee to", (self.iban(), "IBAN", True))
            elif k == 6:
                d.nl(fill(), "for the order total send to account", (self.account(), "BANK_ACCOUNT", True))
            elif k == 7:
                d.nl(fill(), "verification for order", (self.phone_like_id(), "PHONE", False))
            elif k == 8:
                d.nl(fill(), "code", (self.otp(), "OTP", True), "expires soon")
            elif k == 9:
                d.nl(fill(), "contact", (self.role_email(), "EMAIL", False))
            elif k == 10:
                d.nl(fill(), "booking ref", (self.cnic_like_id(), "CNIC", False))
            elif k == 11:
                d.nl(fill(), "page", (str(self.r.randint(1000, 9999)), "OTP", False), "of results")
            elif k == 12:
                d.nl(fill(), (self.personal_email(), "EMAIL", True))
            elif k == 13:
                d.nl(fill(), "abroad number", (self.intl_phone(), "PHONE", True))
            elif k == 14:
                d.nl(fill(), "card", (self.card(), "CARD", True), "cvv", (self.cvv(), "OTP", True))
            elif k == 15:
                d.nl(fill(), "invoice", (self.d(self.r.choice([10, 12])), "BANK_ACCOUNT", False), "paid")
            elif k == 16:
                d.nl(fill(), "version", (str(self.r.randint(1000, 9999)), "OTP", False))
            elif k == 17:
                d.nl(fill(), "bhai account no", (self.account(), "BANK_ACCOUNT", True))
            elif k == 18:
                d.nl(fill(), "received", self.amount(), "on", self.date())
            elif k == 19:
                d.nl(fill(), "transfer to", (self.foreign_iban(), "IBAN", True))
            elif k == 20:      # "branch" next to a REAL account (so "branch" alone never means "safe")
                d.nl(fill(), "Branch", self.pick("Gulberg", "Saddar", "DHA Phase 5", "Main Blvd"),
                     self.pick("A/C", "Account No"), (self.account(), "BANK_ACCOUNT", True))
            else:
                d.nl(fill(), "Branch Code", (self.d(4), "OTP", False), "IBAN", (self.iban(), "IBAN", True))

    def make(self, style: str) -> Doc:
        d = getattr(self, f"style_{style}")()
        self.hard_extras(d)
        return d


def open_jsonl(path, mode="rt"):
    """Read/write .jsonl or .jsonl.gz transparently."""
    path = Path(path)
    return gzip.open(path, mode, encoding="utf-8") if path.suffix == ".gz" else path.open(mode[0], encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=24000, help="documents of TRAIN styles (80%% train / 20%% test)")
    ap.add_argument("--n_heldout", type=int, default=4000, help="documents of HELD-OUT styles")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data/synthetic.jsonl.gz")
    a = ap.parse_args()
    g = Gen(a.seed)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open_jsonl(out, "wt") as f:
        for i in range(a.n):
            doc = g.make(g.r.choice(Gen.TRAIN_STYLES)).to_json()
            doc["split"] = "test" if i % 5 == 0 else "train"
            f.write(json.dumps(doc) + "\n")
        for _ in range(a.n_heldout):
            doc = g.make(g.r.choice(Gen.HELDOUT_STYLES)).to_json()
            doc["split"] = "heldout"
            f.write(json.dumps(doc) + "\n")
    print(f"wrote {a.n + a.n_heldout} docs -> {out}")


if __name__ == "__main__":
    main()
