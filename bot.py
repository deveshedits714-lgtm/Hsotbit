"""
Inline-button Telegram storefront bot for lawful digital products/services.
Set BOT_TOKEN and ADMIN_IDS before running.
Install: pip install -r requirements.txt
Run: python bot.py

Telegram Bot API does not support custom-emoji entities inside inline-button labels.
The supplied custom emoji IDs are therefore used in message text/headings; inline
buttons use ordinary emoji/text. This bot does not sell accounts, credentials or OTPs.
"""
import asyncio, html, io, secrets, sqlite3, string
from datetime import datetime, timezone
from urllib.parse import quote

import qrcode
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    BufferedInputFile
)

# ---------------- CONFIG ----------------
BOT_TOKEN = "9102462108:AAER31kim9KacsrLjtTc3AiKhXjvnyWcPyE"
ADMIN_IDS = [8601101339]  # Replace with your numeric Telegram user ID
UPI_ID = "devendra3289@fam"
SUPPORT_USERNAME = "okdruv"
DB_PATH = "bot_data.sqlite3"
# ----------------------------------------

EMOJI = {
    "terms": "5346192285799302524",
    "phishing": "5445260044398524944",
    "autoreg": "5348536444589719796",
    "premium": "5350439235360932475",
    "no_refund": "5348110675891731556",
    "fake_tag": "5348322993305044654",
    "back": "5447506720316225765",
    "next": "5447181973544008180",
    "welcome": "5348343042212381365",
    "id": "5346024704765347251",
    "wallet": "5348418461838098123",
    "stock": "5350618807943576963",
    "secure": "5350491749926058609",
    "instant": "5445059250382469069",
    "home": "5257963315258204021",
}
dp = Dispatcher()
states = {}
db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row

def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

def is_admin(uid):
    return uid in ADMIN_IDS

def ce(key, fallback="•"):
    eid = EMOJI.get(key)
    return f'<tg-emoji emoji-id="{eid}">{html.escape(fallback)}</tg-emoji>' if eid else fallback

def init_db():
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, balance REAL NOT NULL DEFAULT 0, joined_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS codes(code TEXT PRIMARY KEY, amount REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, redeemed_by INTEGER);
    CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, amount REAL NOT NULL, utr TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'PENDING', created_at TEXT NOT NULL, reviewed_at TEXT);
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, category TEXT NOT NULL, price REAL NOT NULL, stock INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    db.commit()

def ensure_user(uid):
    db.execute("INSERT OR IGNORE INTO users(user_id,joined_at) VALUES(?,?)",(uid,now()))
    db.commit()

def get_balance(uid):
    ensure_user(uid)
    return float(db.execute("SELECT balance FROM users WHERE user_id=?",(uid,)).fetchone()["balance"])

def add_balance(uid, amount):
    ensure_user(uid)
    db.execute("UPDATE users SET balance=balance+? WHERE user_id=?",(amount,uid))
    db.commit()

def get_setting(key, default=""):
    r=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
    return r["value"] if r else default

def set_setting(key,value):
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,value))
    db.commit()

def btn(text, data):
    return InlineKeyboardButton(text=text, callback_data=data)

def home_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🛍 Browse Products","menu:browse")],
        [btn("📦 My Orders","menu:orders"),btn("👤 Profile","menu:profile")],
        [btn("💰 Recharge","menu:recharge"),btn("🎟 Redeem Code","menu:code")],
        [btn("📋 Terms & Conditions","menu:terms"),btn("🆘 Support","menu:support")],
    ])

def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("➕ Add Product","adm:addproduct"),btn("📦 Product List","adm:products")],
        [btn("🎬 Set Welcome Media","adm:media"),btn("🗑 Delete Media","adm:delmedia")],
        [btn("💳 Set UPI ID","adm:upi")],
        [btn("🎟 Create Code","adm:createcode"),btn("📜 Code History","adm:codes")],
        [btn("🧾 Pending Payments","adm:payments")],
        [btn("🏠 Home","menu:home")]
    ])

def welcome_text(uid,name):
    stock=db.execute("SELECT COALESCE(SUM(stock),0) n FROM products WHERE active=1").fetchone()["n"]
    return (f'{ce("welcome","✨")} <b>Welcome, {html.escape(name or "User")}!</b>\n'
            f'{ce("id","🪪")} <b>ID:</b> <code>{uid}</code>\n'
            f'{ce("wallet","💲")} <b>Wallet:</b> ₹{get_balance(uid):.2f}\n'
            f'{ce("stock","⚡")} <b>Live stock:</b> {stock}\n'
            f'{ce("secure","🔒")} <b>Secure:</b> {ce("instant","Instant OTP")}\n'
            '<i>Browse our lawful digital products and services.</i>')

TERMS = (
    f'{ce("terms","📋")} <b>Terms of Service</b>\n'
    '<i>By using this bot you agree to all terms below.</i>\n\n'
    f'{ce("no_refund","•")} <b>1. Refund Policy</b>\nRefunds are handled according to applicable law and the product listing.\n\n'
    '<b>2. Product Details</b>\nCheck the product description, price and availability before ordering.\n\n'
    '<b>3. Delivery</b>\nDelivery details are confirmed by the administrator.\n\n'
    '<b>4. Availability</b>\nPrices and stock may change without notice.\n\n'
    '<b>5. Payments</b>\nNever share your UPI PIN, password or OTP. UTRs are manually checked against bank/UPI records.\n\n'
    '<b>6. Liability</b>\nUse lawful products and services only. Contact Support for help.\n\n'
    '<i>Developed by - Admin</i>'
)

async def show_home_message(message):
    uid=message.from_user.id
    ensure_user(uid)
    media_id=get_setting("welcome_media")
    media_type=get_setting("welcome_media_type")
    text=welcome_text(uid,message.from_user.first_name)
    if media_id and media_type=="video":
        await message.answer_video(media_id,caption=text,reply_markup=home_kb())
    elif media_id and media_type=="photo":
        await message.answer_photo(media_id,caption=text,reply_markup=home_kb())
    else:
        await message.answer(text,reply_markup=home_kb())

async def show_home_callback(c):
    uid=c.from_user.id
    ensure_user(uid)
    await c.message.answer(welcome_text(uid,c.from_user.first_name),reply_markup=home_kb())
    await c.answer()

@dp.message(CommandStart())
async def start(m:Message):
    await show_home_message(m)

@dp.message(Command("admin"))
async def admin_panel(m:Message):
    if not is_admin(m.from_user.id):
        return await m.answer("Not authorized.")
    await m.answer("<b>Admin Panel</b>\nManage catalog, welcome media, UPI and redeem codes.",reply_markup=admin_kb())

@dp.callback_query(F.data.startswith("menu:"))
async def menu_router(c:CallbackQuery,bot:Bot):
    action=c.data.split(":",1)[1]
    uid=c.from_user.id
    ensure_user(uid)
    if action=="home":
        await show_home_callback(c); return
    if action=="browse":
        cats=db.execute("SELECT DISTINCT category FROM products WHERE active=1 AND stock>0 ORDER BY category").fetchall()
        if not cats:
            await c.message.answer("No products are currently listed.",reply_markup=home_kb())
        else:
            rows=[[btn("📂 "+r["category"],"cat:"+r["category"])] for r in cats]
            rows.append([btn("🏠 Home","menu:home")])
            await c.message.answer(f'{ce("stock","📦")} <b>Browse Products</b>\nChoose a category:',reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    elif action=="profile":
        n=db.execute("SELECT COUNT(*) n FROM payments WHERE user_id=? AND status='APPROVED'",(uid,)).fetchone()["n"]
        spent=db.execute("SELECT COALESCE(SUM(amount),0) n FROM payments WHERE user_id=? AND status='APPROVED'",(uid,)).fetchone()["n"]
        text=(f'<b>👤 PROFILE</b>\n\n<b>ID:</b> <code>{uid}</code>\n━━━━━━━━━━━━━━\n'
              f'<b>Wallet Balance ›</b> ₹{get_balance(uid):.2f}\n\n'
              f'<b>Approved Recharges ›</b> {n}\n<b>Total Recharged ›</b> ₹{float(spent):.2f}')
        await c.message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [btn("💰 Recharge","menu:recharge"),btn("📦 My Orders","menu:orders")],
            [btn("🏠 Home","menu:home")]]))
    elif action=="orders":
        rows=db.execute("SELECT id,amount,status FROM payments WHERE user_id=? ORDER BY id DESC LIMIT 15",(uid,)).fetchall()
        text="<b>Recharge History</b>\n"+("\n".join(f'#{r["id"]} · ₹{r["amount"]:.2f} · {r["status"]}' for r in rows) if rows else "No recharge records yet.")
        await c.message.answer(text,reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
    elif action=="terms":
        await c.message.answer(TERMS,reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
    elif action=="support":
        await c.message.answer(f"Support: https://t.me/{SUPPORT_USERNAME}",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
    elif action=="recharge":
        states[uid]={"step":"amount"}
        await c.message.answer("Enter the exact recharge amount in ₹.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    elif action=="code":
        states[uid]={"step":"redeem"}
        await c.message.answer("Enter your redeem code.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    await c.answer()

@dp.callback_query(F.data.startswith("cat:"))
async def category(c:CallbackQuery):
    cat=c.data[4:]
    rows=db.execute("SELECT id,name,price,stock FROM products WHERE active=1 AND stock>0 AND category=? ORDER BY id",(cat,)).fetchall()
    if not rows:
        await c.answer("No available items.",show_alert=True); return
    buttons=[[btn(f'🛒 {r["name"]} | ₹{r["price"]:.2f} | {r["stock"]} left',f'prod:{r["id"]}')] for r in rows]
    buttons.append([btn("⬅ Back","menu:browse"),btn("🏠 Home","menu:home")])
    await c.message.answer(f'<b>{html.escape(cat)}</b>\nTap an item to view details.',reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await c.answer()

@dp.callback_query(F.data.startswith("prod:"))
async def product_detail(c:CallbackQuery):
    pid=int(c.data.split(":")[1])
    r=db.execute("SELECT * FROM products WHERE id=? AND active=1",(pid,)).fetchone()
    if not r or r["stock"]<1:
        await c.answer("Item unavailable.",show_alert=True); return
    body=(f'<b>Product Details</b>\n\n<b>Name:</b> {html.escape(r["name"])}\n'
          f'<b>Category:</b> {html.escape(r["category"])}\n<b>Price:</b> ₹{r["price"]:.2f}\n'
          f'<b>Available:</b> {r["stock"]}\n\n<i>Lawful digital products/services only.</i>')
    kb=InlineKeyboardMarkup(inline_keyboard=[[btn("🛒 Request Purchase",f"buy:{pid}")],[btn("⬅ Back","menu:browse"),btn("🏠 Home","menu:home")]])
    await c.message.answer(body,reply_markup=kb); await c.answer()

@dp.callback_query(F.data.startswith("buy:"))
async def buy_request(c:CallbackQuery,bot:Bot):
    pid=int(c.data.split(":")[1]); uid=c.from_user.id
    r=db.execute("SELECT * FROM products WHERE id=? AND active=1 AND stock>0",(pid,)).fetchone()
    if not r:
        await c.answer("Out of stock.",show_alert=True); return
    if get_balance(uid)<r["price"]:
        await c.answer("Insufficient wallet balance. Recharge first.",show_alert=True); return
    add_balance(uid,-float(r["price"]))
    db.execute("UPDATE products SET stock=stock-1 WHERE id=?",(pid,)); db.commit()
    await c.message.answer("Purchase request recorded. Admin will contact you about lawful product delivery.",reply_markup=home_kb())
    for aid in ADMIN_IDS:
        try: await bot.send_message(aid,f'<b>Purchase request</b>\nUser: <code>{uid}</code>\nProduct: {html.escape(r["name"])}\nPrice: ₹{r["price"]:.2f}')
        except Exception: pass
    await c.answer("Request submitted")

@dp.callback_query(F.data=="action:cancel")
async def cancel_action(c:CallbackQuery):
    states.pop(c.from_user.id,None)
    await c.message.edit_text("Action cancelled.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
    await c.answer("Cancelled")

@dp.callback_query(F.data.startswith("payflow:"))
async def payflow(c:CallbackQuery):
    uid=c.from_user.id
    action=c.data.split(":")[1]
    st=states.get(uid,{})
    if action=="cancel":
        states.pop(uid,None)
        try: await c.message.edit_caption(caption="Recharge cancelled.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
        except Exception: await c.message.edit_text("Recharge cancelled.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("🏠 Home","menu:home")]]))
        await c.answer("Cancelled"); return
    if action=="paid":
        if st.get("step")!="await_paid":
            await c.answer("This recharge session is no longer active.",show_alert=True); return
        states[uid]={"step":"utr","amount":st["amount"]}
        await c.message.answer("Please enter your UTR / transaction reference number.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
        await c.answer("Continue")

@dp.callback_query(F.data.startswith("adm:"))
async def admin_action(c:CallbackQuery):
    if not is_admin(c.from_user.id):
        await c.answer("Not authorized",show_alert=True); return
    act=c.data.split(":")[1]; uid=c.from_user.id
    if act=="addproduct":
        states[uid]={"step":"addproduct"}
        await c.message.answer("Send product as: Name | Category | Price | Stock\nExample: Design Template | Templates | 49 | 20",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    elif act=="products":
        rows=db.execute("SELECT id,name,category,price,stock,active FROM products ORDER BY id DESC LIMIT 40").fetchall()
        text="<b>Products</b>\n"+("\n".join(f'#{r["id"]} {html.escape(r["name"])} · {html.escape(r["category"])} · ₹{r["price"]:.2f} · stock {r["stock"]} · {"ON" if r["active"] else "OFF"}' for r in rows) if rows else "No products added.")
        await c.message.answer(text,reply_markup=admin_kb())
    elif act=="media":
        states[uid]={"step":"media"}
        await c.message.answer("Send a welcome photo or video.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    elif act=="delmedia":
        set_setting("welcome_media",""); set_setting("welcome_media_type","")
        await c.message.answer("Welcome media deleted.",reply_markup=admin_kb())
    elif act=="upi":
        states[uid]={"step":"upi"}
        await c.message.answer(f'Current UPI: <code>{html.escape(UPI_ID)}</code>\nSend new UPI ID.',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    elif act=="createcode":
        states[uid]={"step":"codeamount"}
        await c.message.answer("Enter redeem code value in ₹.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
    elif act=="codes":
        rows=db.execute("SELECT code,amount,active FROM codes ORDER BY created_at DESC LIMIT 30").fetchall()
        text="<b>Redeem Code History</b>\n"+("\n".join(f'<code>{r["code"]}</code> · ₹{r["amount"]:.2f} · {"ACTIVE" if r["active"] else "USED/INACTIVE"}' for r in rows) if rows else "No codes yet.")
        await c.message.answer(text,reply_markup=admin_kb())
    elif act=="payments":
        rows=db.execute("SELECT id,user_id,amount,utr FROM payments WHERE status='PENDING' ORDER BY id").fetchall()
        if not rows: await c.message.answer("No pending payments.",reply_markup=admin_kb())
        for r in rows:
            kb=InlineKeyboardMarkup(inline_keyboard=[[btn("✅ Approve",f"payok:{r['id']}"),btn("❌ Reject",f"payno:{r['id']}")]])
            await c.message.answer(f'Payment #{r["id"]}\nUser: <code>{r["user_id"]}</code>\n₹{r["amount"]:.2f}\nUTR: <code>{html.escape(r["utr"])}</code>\nVerify in bank/UPI records.',reply_markup=kb)
    await c.answer()

@dp.callback_query(F.data.startswith(("payok:","payno:")))
async def payment_review(c:CallbackQuery,bot:Bot):
    if not is_admin(c.from_user.id):
        await c.answer("Not authorized",show_alert=True); return
    action,pid=c.data.split(":")
    r=db.execute("SELECT * FROM payments WHERE id=?",(int(pid),)).fetchone()
    if not r or r["status"]!="PENDING":
        await c.answer("Already reviewed.",show_alert=True); return
    ok=action=="payok"; status="APPROVED" if ok else "REJECTED"
    db.execute("UPDATE payments SET status=?,reviewed_at=? WHERE id=?",(status,now(),int(pid)))
    if ok: add_balance(r["user_id"],float(r["amount"]))
    db.commit()
    try: await bot.send_message(r["user_id"],f'Recharge #{pid}: {status}'+(f'\n₹{r["amount"]:.2f} credited to wallet.' if ok else "\nPlease contact Support if needed."))
    except Exception: pass
    await c.message.edit_reply_markup(reply_markup=None); await c.answer(status)

@dp.message(F.photo|F.video)
async def media_receiver(m:Message):
    st=states.get(m.from_user.id,{})
    if st.get("step")!="media" or not is_admin(m.from_user.id): return
    if m.video: set_setting("welcome_media",m.video.file_id); set_setting("welcome_media_type","video")
    else: set_setting("welcome_media",m.photo[-1].file_id); set_setting("welcome_media_type","photo")
    states.pop(m.from_user.id,None)
    await m.answer("Welcome media saved. It will appear on next /start.",reply_markup=admin_kb())

@dp.message()
async def state_router(m:Message):
    global UPI_ID
    uid=m.from_user.id; st=states.get(uid)
    if not st or not m.text: return
    value=m.text.strip(); step=st.get("step")
    if step=="amount":
        try:
            amount=round(float(value),2)
            if amount<1 or amount>100000: raise ValueError
        except ValueError:
            return await m.answer("Enter an amount from ₹1 to ₹100000.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
        states[uid]={"step":"await_paid","amount":amount}
        upi=get_setting("upi_id",UPI_ID)
        uri=f"upi://pay?pa={quote(upi)}&pn=Wallet%20Recharge&am={amount:.2f}&cu=INR"
        qr=qrcode.make(uri); bio=io.BytesIO(); qr.save(bio,format="PNG"); bio.seek(0)
        kb=InlineKeyboardMarkup(inline_keyboard=[[btn("✅ I've Paid","payflow:paid"),btn("✖ Cancel","payflow:cancel")]])
        await m.answer_photo(BufferedInputFile(bio.read(),filename="upi_qr.png"),
            caption=f"<b>Recharge QR</b>\nPay exactly ₹{amount:.2f}\nUPI: <code>{html.escape(upi)}</code>\nAfter payment tap the I have Paid button and submit UTR. Wallet credit is subject to admin verification.",
            reply_markup=kb)
    elif step=="utr":
        if not value.isalnum() or not 6<=len(value)<=40:
            return await m.answer("Send a valid transaction reference.",reply_markup=InlineKeyboardMarkup(inline_keyboard=[[btn("✖ Cancel","action:cancel")]]))
        amount=st["amount"]
        cur=db.execute("INSERT INTO payments(user_id,amount,utr,created_at) VALUES(?,?,?,?)",(uid,amount,value,now()))
        db.commit(); pid=cur.lastrowid; states.pop(uid,None)
        await m.answer(f"Recharge request #{pid} submitted for manual verification.",reply_markup=home_kb())
        for aid in ADMIN_IDS:
            try:
                kb=InlineKeyboardMarkup(inline_keyboard=[[btn("✅ Approve",f"payok:{pid}"),btn("❌ Reject",f"payno:{pid}")]])
                await m.bot.send_message(aid,f'Payment #{pid}\nUser: <code>{uid}</code>\n₹{amount:.2f}\nUTR: <code>{html.escape(value)}</code>\nVerify in actual bank/UPI records.',reply_markup=kb)
            except Exception: pass
    elif step=="redeem":
        row=db.execute("SELECT * FROM codes WHERE code=? AND active=1",(value.upper(),)).fetchone()
        if not row: return await m.answer("Invalid or already used code.")
        db.execute("UPDATE codes SET active=0,redeemed_by=? WHERE code=?",(uid,value.upper()))
        add_balance(uid,float(row["amount"])); db.commit(); states.pop(uid,None)
        await m.answer(f'Code redeemed. ₹{row["amount"]:.2f} added. Balance: ₹{get_balance(uid):.2f}',reply_markup=home_kb())
    elif step=="addproduct" and is_admin(uid):
        try:
            name,cat,price,stock=[x.strip() for x in value.split("|")]
            price=float(price); stock=int(stock)
            if not name or not cat or price<=0 or stock<0: raise ValueError
        except Exception:
            return await m.answer("Format: Name | Category | Price | Stock")
        db.execute("INSERT INTO products(name,category,price,stock) VALUES(?,?,?,?)",(name,cat,price,stock))
        db.commit(); states.pop(uid,None); await m.answer("Product added.",reply_markup=admin_kb())
    elif step=="upi" and is_admin(uid):
        if "@" not in value: return await m.answer("Enter a valid UPI ID.")
        UPI_ID=value; set_setting("upi_id",value); states.pop(uid,None)
        await m.answer("UPI ID updated and saved.",reply_markup=admin_kb())
    elif step=="codeamount" and is_admin(uid):
        try:
            amount=round(float(value),2)
            if amount<=0: raise ValueError
        except ValueError: return await m.answer("Enter a positive amount.")
        code="CP"+"".join(secrets.choice(string.ascii_uppercase+string.digits) for _ in range(10))
        db.execute("INSERT INTO codes(code,amount,created_at) VALUES(?,?,?)",(code,amount,now()))
        db.commit(); states.pop(uid,None)
        await m.answer(f'Code created: <code>{code}</code>\nValue: ₹{amount:.2f}',reply_markup=admin_kb())

async def main():
    if BOT_TOKEN=="PASTE_YOUR_BOT_TOKEN_HERE":
        raise RuntimeError("Set BOT_TOKEN in bot.py before running.")
    init_db()
    bot=Bot(BOT_TOKEN,default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    await dp.start_polling(bot)

if __name__=="__main__":
    asyncio.run(main())
