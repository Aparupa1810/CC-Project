BASE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Student Portal</title><style>
body{margin:0;font:16px/1.5 Verdana,sans-serif;background:#e8eef2;color:#14283c}
header{background:#14466b;color:#fff;padding:14px 24px;font-weight:bold}
main{max-width:420px;margin:40px auto;background:#fff;padding:28px;border-top:6px solid #e0a100}
h1{font:600 28px Georgia,serif;margin:0 0 16px}label{display:block;margin:12px 0}
input{box-sizing:border-box;width:100%;padding:9px;font:inherit;border:1px solid #789}
button{margin-top:10px;padding:10px 18px;font:inherit;background:#14466b;color:#fff;border:0;cursor:pointer}
.msg{background:#fff3cc;padding:10px}dt{color:#567;margin-top:12px}dd{margin:0}</style>
<header>Student Portal</header><main>{% for m in get_flashed_messages() %}<p class=msg role=alert>{{m}}</p>{% endfor %}
{% block body %}{% endblock %}</main>"""

def page(title, body):
    return '{% extends "base" %}{% block body %}<h1>' + title + "</h1>" + body + "{% endblock %}"

def form(fields, button):
    return '<form method=post><input type=hidden name=csrf value="{{session.csrf}}">' + fields + f"<button>{button}</button></form>"

def field(label, name, kind="text", extra=""):
    return f"<label>{label}<input name={name} type={kind} required {extra}></label>"

email = field("Email", "email", "email", 'value="{{f.email if f else \'\'}}"')
passwords = field("New password (8+ characters, letters and numbers)", "password", "password", "minlength=8") + field("Confirm password", "confirm", "password")
code = field("6-digit code", "code", extra='inputmode=numeric pattern="[0-9]{6}" maxlength=6')

PAGES = {
 "base": BASE,
 "register": page("Create your account", form(field("Full name", "name", extra='value="{{f.name}}" maxlength=60') + email + passwords, "Create account") + "<p><a href=/login>Log in instead</a>"),
 "verify": page("Verify your email", form(code, "Verify email") + "<p><a href=/login>Back to log in</a>"),
 "login": page("Log in", form(email + field("Password", "password", "password"), "Log in") + "<p><a href=/register>Create an account</a><p><a href=/forgot>Forgot password?</a>"),
 "forgot": page("Forgot password", form(field("Email", "email", "email"), "Send code")),
 "reset": page("Reset password", form(code + passwords, "Change password")),
 "dashboard": page("Welcome, {{u.name}}", "<dl><dt>Email<dd>{{u.email}} (verified)<dt>Member since (UTC)<dd>{{u.created}}<dt>Previous login (UTC)<dd>{{previous or 'This is your first login'}}</dl>" + form("", "Log out").replace("method=post", "method=post action=/logout")),
}
