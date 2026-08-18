import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
from dotenv import load_dotenv

load_dotenv()

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
TO_EMAIL = os.getenv("TO_EMAIL")

def send_email_alert(items):
    if not items:
        return
        
    if not SMTP_USER or not SMTP_PASS or not TO_EMAIL:
        print("Email credentials not set in .env file. Printing updates to console instead:")
        for item in items:
            print(f"[{item['source']}] {item['title']} - {item['link']}")
        return

    msg = MIMEMultipart()
    msg['From'] = SMTP_USER
    msg['To'] = TO_EMAIL
    msg['Subject'] = f"Optiwave Tracker: {len(items)} New Competitor Updates!"

    body = "New updates detected:\n\n"
    for item in items:
        body += f"[{item['source']}] {item['title']}\nLink: {item['link']}\n\n"

    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)
        server.quit()
        print(f"Successfully sent email with {len(items)} updates to {TO_EMAIL}.")
    except Exception as e:
        print(f"Failed to send email: {e}")
