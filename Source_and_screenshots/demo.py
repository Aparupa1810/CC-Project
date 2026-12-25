import os, subprocess, sys, time
from playwright.sync_api import sync_playwright
for f in ("demo.db", "outbox.log"):
    if os.path.exists(f): os.remove(f)
srv = subprocess.Popen([sys.executable, "app.py"], env={**os.environ, "DB_PATH": "demo.db"})
time.sleep(2)
U = "http://127.0.0.1:5000"
def code(): return open("outbox.log").read().split()[-1]
try:
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 800, "height": 700})
        def shot(n): pg.screenshot(path=f"screenshots/{n}.png", full_page=True)
        def fill(**kw):
            for k, v in kw.items(): pg.fill(f"[name={k}]", v)
        def go(): pg.click("main button")
        def see(t): assert t in pg.inner_text("main"), t
        pg.goto(U+"/register"); fill(name="Asha Verma", email="asha@example.com", password="Test1234", confirm="Test9999"); go()
        see("do not match"); shot("1_validation")
        fill(password="Test1234", confirm="Test1234"); go(); see("Verify your email"); shot("2_verify")
        fill(code=code()); go(); see("Email verified")
        fill(email="asha@example.com", password="Test1234"); shot("3_login"); go(); see("Welcome"); shot("4_dashboard")
        go(); see("logged out"); shot("5_logout")
        pg.goto(U+"/dashboard"); see("Log in to continue")
        time.sleep(61)
        pg.goto(U+"/forgot"); fill(email="asha@example.com"); shot("6_forgot"); go()
        fill(code=code(), password="Newpass123", confirm="Newpass123"); shot("7_reset"); go(); see("Password changed"); shot("8_changed")
        fill(email="asha@example.com", password="Newpass123"); go(); see("Welcome")
        print("ALL TESTS PASSED"); b.close()
finally:
    srv.terminate()
